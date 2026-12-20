# Copyright 2026 Xuebin Feng
# Author affiliation: University of Toronto
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Qt-free 3D live SSN physics simulation and 3D voxel component repacking for VR.

Reuses ``Layout_Engine_SSN``'s 3D physics engines (``SSNSimulationCPU`` and
``SSNSimulationGPU``) and 3D voxel packer (``pack_components_to_voxels``)
without importing PySide6 or VisPy. Streams 3D coordinates over Protocol v2
(``POSITIONS_F32`` + ``STATUS_JSON``) at ~30-60 Hz and supports:

  - Continuous live 3D simulation (``play`` / ``play stop`` / ``play status``)
  - Target-driven 3D convergence (``play until <rmsd> [max_steps]`` / ``play <steps>``)
  - Real-time ``effective_cutoff`` topology updates mid-simulation
  - Interactive 3D pinned-node dragging while physics is running
  - 3D voxel component repacking (``repack [square|circle]``) with optional smooth glide
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Optional

import numpy as np

import Settings_VR as cfg


def _ssn_engine():
    """Lazy-import Layout_Engine_SSN so importing Live_Sim_3D_VR stays fast and light."""
    import Layout_Engine_SSN
    return Layout_Engine_SSN
from desktop.Viewer_State import (
    DEFAULTS as VIEWER_DEFAULTS,
    build_maximum_spanning_forest,
    capture_cutoff_snapshot,
    components_from_msf,
    count_scores_at_or_above,
    extract_ssn_packing_params,
    extract_ssn_physics_params,
    format_cutoff_summary,
    knn_topology_layout,
)

# Streaming & adaptive batching cadence for VR live simulation.
TARGET_STREAM_INTERVAL_S = 1.0 / 60.0
STATUS_PUBLISH_INTERVAL_S = 0.10
TARGET_BATCH_COMPUTE_MS = 10.0
MAX_BATCH_STEPS = 24
HIGH_RMSD_THRESHOLD = 0.2
HIGH_RMSD_BATCH_CAP = 4
MEDIUM_RMSD_THRESHOLD = 0.03
MEDIUM_RMSD_BATCH_CAP = 12
PINNED_BATCH_CAP = 4
UNTHROTTLED_BATCH_STEPS = 64
MERGE_SETTLE_STEPS = 12
MERGE_SETTLE_MAX_DISP = 2.0

# Problem-size threshold above which GPU kernels outperform CPU on auto device.
GPU_MIN_ACTIVE_NODES = 512
GPU_MIN_EDGES = 5000

# Default safety cap for `play until <rmsd>`.
DEFAULT_PLAY_UNTIL_MAX_STEPS = 50000

# 3D repack animation defaults.
REPACK_ANIMATION_DURATION_S = 0.35
REPACK_FRAME_INTERVAL_S = 1.0 / 60.0
REPACK_NOOP_EPSILON = 1e-4


def format_rmsd(value) -> str:
    """Format a non-negative RMSD value into a compact fixed-scale string."""
    val = float(value)
    if not math.isfinite(val):
        return "NaN"
    if val == 0.0:
        return "0.00000"
    if 1e-4 <= val < 1000.0:
        return f"{val:.5f}"
    return f"{val:.3e}"


def ease_out_cubic(progress: float) -> float:
    """Monotonic cubic ease-out on ``[0, 1]``."""
    t = max(0.0, min(1.0, float(progress)))
    u = 1.0 - t
    return 1.0 - u * u * u


# ---------------------------------------------------------------------------
# Descending-sorted edge order + MSF helper (Qt-free)
# ---------------------------------------------------------------------------

class SortedEdgeOrderVR:
    """Descending-score-sorted edges for O(log E) cutoff slicing and MSF lookups."""

    def __init__(self, edges, edge_scores=None):
        edge_arr = (
            np.empty((0, 2), dtype=np.int32)
            if edges is None or len(edges) == 0
            else np.ascontiguousarray(edges, dtype=np.int32).reshape(-1, 2)
        )
        if edge_scores is not None and len(edge_scores) == len(edge_arr) and len(edge_arr) > 0:
            scores_arr = np.ascontiguousarray(edge_scores, dtype=np.float32).reshape(-1)
            order = np.argsort(-scores_arr, kind="mergesort")
            self.edges = np.ascontiguousarray(edge_arr[order], dtype=np.int32)
            self.scores: Optional[np.ndarray] = np.ascontiguousarray(scores_arr[order], dtype=np.float32)
        else:
            self.edges = edge_arr
            self.scores = None

    def count_at_or_above(self, threshold: float) -> int:
        if len(self.edges) == 0:
            return 0
        if self.scores is None:
            return len(self.edges)
        return int(count_scores_at_or_above(self.scores, threshold))


def _resolve_msf_k(edge_limit, threshold, total_edges, msf_edges, msf_scores):
    if edge_limit <= 0 or len(msf_edges) == 0:
        return 0
    if threshold is None:
        return len(msf_edges) if edge_limit >= total_edges else None
    if msf_scores is not None:
        return int(count_scores_at_or_above(msf_scores, threshold))
    return len(msf_edges) if edge_limit >= total_edges else None


# ---------------------------------------------------------------------------
# Vectorized 3D local component framing & incremental topology diff
# ---------------------------------------------------------------------------

def build_local_component_frame_3d(
    positions,
    edges,
    box_scale: float,
    *,
    comp_labels=None,
    active_mask=None,
    component_count: Optional[int] = None,
) -> dict:
    """Shift each active 3D connected component into its own origin-centered frame.

    ``SSNSimulationCPU`` and ``SSNSimulationGPU`` clamp positions to
    ``[-box_limit, +box_limit]`` around ``(0, 0, 0)``. Centering each connected
    component on its starting 3D bounding-box midpoint prevents Step-1 wall
    clamping, preserves float32 precision, and isolates independent components.
    """
    pos_xyz = np.ascontiguousarray(np.asarray(positions, dtype=np.float32).reshape(-1, 3))
    n_nodes = len(pos_xyz)
    edge_arr = _ssn_engine()._edge_array(edges, n_nodes).astype(np.int32, copy=False)

    if comp_labels is None or active_mask is None or component_count is None:
        msf_edges, _ = build_maximum_spanning_forest(n_nodes, edge_arr)
        comp_labels, active_mask, component_count = components_from_msf(
            n_nodes, msf_edges, len(msf_edges)
        )
    else:
        comp_labels = np.ascontiguousarray(comp_labels, dtype=np.int32).reshape(-1)
        active_mask = np.ascontiguousarray(active_mask, dtype=np.bool_).reshape(-1)
        component_count = int(component_count)

    node_origins = np.zeros((n_nodes, 3), dtype=np.float32)
    box_limits = np.full(n_nodes, np.float32(100.0), dtype=np.float32)
    comp_origins = np.zeros((component_count, 3), dtype=np.float32)
    comp_box_limits = np.full(component_count, np.float32(100.0), dtype=np.float32)

    if component_count > 0 and n_nodes > 0:
        active_idx = np.flatnonzero(comp_labels >= 0)
        if active_idx.size > 0:
            cids = comp_labels[active_idx]
            pts = pos_xyz[active_idx]
            comp_counts = np.bincount(cids, minlength=component_count)
            min_xyz = np.full((component_count, 3), np.inf, dtype=np.float32)
            max_xyz = np.full((component_count, 3), -np.inf, dtype=np.float32)
            np.minimum.at(min_xyz, cids, pts)
            np.maximum.at(max_xyz, cids, pts)

            valid = comp_counts > 0
            comp_origins[valid] = ((min_xyz[valid] + max_xyz[valid]) * np.float32(0.5)).astype(np.float32)
            half_span = np.max(np.abs(max_xyz[valid] - comp_origins[valid]), axis=1)
            standard_box = (np.sqrt(comp_counts[valid].astype(np.float64)) * 2.5 + 5.0) * float(box_scale)
            span_box = half_span.astype(np.float64) * 1.5 + 10.0
            comp_box_limits[valid] = np.maximum(standard_box, span_box).astype(np.float32)

            node_origins[active_idx] = comp_origins[cids]
            box_limits[active_idx] = comp_box_limits[cids]

    local_pos = np.ascontiguousarray(pos_xyz - node_origins, dtype=np.float32)
    return {
        "local_pos": local_pos,
        "edges": np.ascontiguousarray(edge_arr, dtype=np.int32),
        "active_mask": active_mask,
        "comp_labels": comp_labels,
        "node_origins": node_origins,
        "box_limits": box_limits,
        "comp_origins": comp_origins,
        "comp_box_limits": comp_box_limits,
        "active_count": int(np.count_nonzero(active_mask)),
        "component_count": component_count,
    }


def diff_component_topology_3d(
    old_labels: np.ndarray,
    new_labels: np.ndarray,
    old_comp_origins: np.ndarray,
    old_comp_box_limits: np.ndarray,
    world_pos: np.ndarray,
    old_comp_count: int,
    new_comp_count: int,
    box_scale: float,
):
    """Incrementally update 3D component origins, box limits, and velocity masks.

    - Untouched components keep their exact previous origin and box limit.
    - Split components re-center smoothly around their new 3D midpoint while
      keeping existing velocities.
    - Merged or newly activated components re-center, zero velocities, and flag
      ``had_merge = True``.
    - Newly isolated nodes freeze at ``world_pos`` (origin ``(0, 0, 0)``).
    """
    n_nodes = len(world_pos)
    old_labels = np.asarray(old_labels, dtype=np.int32).reshape(-1)
    new_labels = np.asarray(new_labels, dtype=np.int32).reshape(-1)

    old_active_idx = np.flatnonzero(old_labels >= 0)
    old_counts = (
        np.bincount(old_labels[old_active_idx], minlength=old_comp_count)
        if old_comp_count > 0 and old_active_idx.size > 0
        else np.zeros(old_comp_count, dtype=np.int64)
    )

    new_comp_origins = np.zeros((new_comp_count, 3), dtype=np.float32)
    new_comp_box_limits = np.full(new_comp_count, np.float32(100.0), dtype=np.float32)
    comp_kind = np.zeros(new_comp_count, dtype=np.int8)
    had_merge = False

    new_active_idx = np.flatnonzero(new_labels >= 0)
    if new_comp_count > 0 and new_active_idx.size > 0:
        new_cids = new_labels[new_active_idx]
        old_for_new = old_labels[new_active_idx]
        pts = world_pos[new_active_idx]
        new_counts = np.bincount(new_cids, minlength=new_comp_count)

        min_old = np.full(new_comp_count, np.iinfo(np.int32).max, dtype=np.int32)
        max_old = np.full(new_comp_count, -2, dtype=np.int32)
        np.minimum.at(min_old, new_cids, old_for_new)
        np.maximum.at(max_old, new_cids, old_for_new)

        min_xyz = np.full((new_comp_count, 3), np.inf, dtype=np.float32)
        max_xyz = np.full((new_comp_count, 3), -np.inf, dtype=np.float32)
        np.minimum.at(min_xyz, new_cids, pts)
        np.maximum.at(max_xyz, new_cids, pts)

        single_old = (min_old == max_old) & (min_old >= 0)
        safe_old = np.where(single_old, min_old, 0)
        same_size = single_old & (
            (new_counts == old_counts[safe_old]) if old_comp_count > 0 else False
        )

        # 0 = untouched, 1 = split, 2 = merged / newly activated
        comp_kind[:] = 2
        comp_kind[single_old] = 1
        comp_kind[same_size] = 0
        had_merge = bool(np.any((comp_kind == 2) & (new_counts > 0)))

        if old_comp_count > 0 and np.any(same_size):
            untouched_old = min_old[same_size]
            new_comp_origins[same_size] = old_comp_origins[untouched_old]
            new_comp_box_limits[same_size] = old_comp_box_limits[untouched_old]

        changed_c = (comp_kind != 0) & (new_counts > 0)
        if np.any(changed_c):
            new_comp_origins[changed_c] = (
                (min_xyz[changed_c] + max_xyz[changed_c]) * np.float32(0.5)
            ).astype(np.float32)
            half_span = np.max(np.abs(max_xyz[changed_c] - new_comp_origins[changed_c]), axis=1)
            standard_box = (np.sqrt(new_counts[changed_c].astype(np.float64)) * 2.5 + 5.0) * float(box_scale)
            span_box = half_span.astype(np.float64) * 1.5 + 10.0
            new_comp_box_limits[changed_c] = np.maximum(standard_box, span_box).astype(np.float32)

    node_origins = np.zeros((n_nodes, 3), dtype=np.float32)
    box_limits = np.full(n_nodes, np.float32(100.0), dtype=np.float32)
    pos_changed_mask = np.zeros(n_nodes, dtype=np.bool_)
    zero_vel_mask = np.zeros(n_nodes, dtype=np.bool_)

    if new_active_idx.size > 0:
        new_cids = new_labels[new_active_idx]
        node_origins[new_active_idx] = new_comp_origins[new_cids]
        box_limits[new_active_idx] = new_comp_box_limits[new_cids]
        kinds = comp_kind[new_cids]
        pos_changed_mask[new_active_idx] = kinds != 0
        zero_vel_mask[new_active_idx] = kinds == 2

    newly_isolated = (new_labels < 0) & (old_labels >= 0)
    if np.any(newly_isolated):
        pos_changed_mask[newly_isolated] = True
        zero_vel_mask[newly_isolated] = True

    return (
        node_origins,
        box_limits,
        new_comp_origins,
        new_comp_box_limits,
        pos_changed_mask,
        zero_vel_mask,
        had_merge,
    )


# ---------------------------------------------------------------------------
# Physics & packing parameter resolution (provenance first, cfg/defaults fallback)
# ---------------------------------------------------------------------------

def _finite_float(value, fallback: float, *, positive: bool = False, non_negative: bool = False) -> float:
    if value is None or isinstance(value, bool):
        return float(fallback)
    try:
        num = float(value)
    except (TypeError, ValueError):
        return float(fallback)
    if not math.isfinite(num):
        return float(fallback)
    if positive and num <= 0.0:
        return float(fallback)
    if non_negative and num < 0.0:
        return float(fallback)
    return num


def resolve_physics_params_vr(viewer) -> tuple[Optional[dict], Optional[str]]:
    """Resolve 3D SSN physics parameters from cache provenance or VR settings."""
    if knn_topology_layout(cfg):
        return None, "Live SSN simulation is available in SSN mode only (not UMAP/PaCMAP layouts)."

    provenance = getattr(viewer, "_cache_provenance", None)
    if provenance is not None:
        params, _problem = extract_ssn_physics_params(provenance)
        if params is not None:
            params["LAYOUT_DIMENSIONS"] = 3
            return params, None

    # Fallback for synthetic/minimal sessions or older caches without full provenance.
    params = {
        "SPRING_K": _finite_float(getattr(cfg, "SPRING_K", None), VIEWER_DEFAULTS["SPRING_K"], non_negative=True),
        "COULOMB_K": _finite_float(getattr(cfg, "COULOMB_K", None), VIEWER_DEFAULTS["COULOMB_K"], non_negative=True),
        "COULOMB_CUTOFF": _finite_float(getattr(cfg, "COULOMB_CUTOFF", None), VIEWER_DEFAULTS["COULOMB_CUTOFF"], non_negative=True),
        "DAMPING": _finite_float(getattr(cfg, "DAMPING", None), VIEWER_DEFAULTS["DAMPING"], non_negative=True),
        "DT": _finite_float(getattr(cfg, "DT", None), VIEWER_DEFAULTS["DT"], positive=True),
        "MAX_FORCE_LIMIT": _finite_float(getattr(cfg, "MAX_FORCE_LIMIT", None), VIEWER_DEFAULTS["MAX_FORCE_LIMIT"], non_negative=True),
        "MAX_TOTAL_REPULSION_FORCE": _finite_float(
            getattr(cfg, "MAX_TOTAL_REPULSION_FORCE", None),
            VIEWER_DEFAULTS["MAX_TOTAL_REPULSION_FORCE"],
            non_negative=True,
        ),
        "BOX_SCALE": _finite_float(getattr(cfg, "BOX_SCALE", None), VIEWER_DEFAULTS["BOX_SCALE"], positive=True),
        "RMSD_WINDOW": max(1, int(_finite_float(getattr(cfg, "RMSD_WINDOW", None), VIEWER_DEFAULTS["RMSD_WINDOW"], positive=True))),
        "AUTO_DT": bool(getattr(cfg, "AUTO_DT", VIEWER_DEFAULTS["AUTO_DT"])),
        "LAYOUT_DEVICE_SELECTION": str(
            getattr(cfg, "LAYOUT_DEVICE_SELECTION", VIEWER_DEFAULTS["LAYOUT_DEVICE_SELECTION"]) or "auto"
        ).strip() or "auto",
        "LAYOUT_DIMENSIONS": 3,
    }
    return params, None


def resolve_packing_params_vr(
    viewer,
    requested_geometry: Optional[str] = None,
) -> tuple[Optional[str], Optional[float], Optional[float], Optional[str]]:
    """Resolve 3D voxel packing parameters ``(geometry, grid_size, padding, error)``."""
    if knn_topology_layout(cfg):
        return None, None, None, "Repack layout is available in SSN mode only (not UMAP/PaCMAP layouts)."

    saved = None
    provenance = getattr(viewer, "_cache_provenance", None)
    if provenance is not None:
        saved, _err = extract_ssn_packing_params(provenance)

    if saved is not None:
        geometry = requested_geometry if requested_geometry is not None else saved["PACKING_GEOMETRY"]
        return geometry, float(saved["PACKING_GRID_SIZE"]), float(saved["PACKING_PADDING"]), None

    raw_geom = requested_geometry or getattr(cfg, "PACKING_GEOMETRY", VIEWER_DEFAULTS["PACKING_GEOMETRY"]) or "Square"
    geometry = "Circle" if str(raw_geom).strip().lower() == "circle" else "Square"
    grid_size = _finite_float(getattr(cfg, "PACKING_GRID_SIZE", None), VIEWER_DEFAULTS["PACKING_GRID_SIZE"], positive=True)
    padding = _finite_float(getattr(cfg, "PACKING_PADDING", None), VIEWER_DEFAULTS["PACKING_PADDING"], non_negative=True)
    return geometry, grid_size, padding, None


def _select_live_device_3d(selection, active_count: int, edge_count: int, cached_spec=None, report=print):
    """Select CPU or CUDA/ROCm device quickly for 3D live simulation."""
    ssn_engine = _ssn_engine()
    if not getattr(ssn_engine, "HAS_TORCH", False):
        return None
    from utilities import Hardware_Acceleration as hw
    from utilities import Layout_GPU_Kernels as gpu_kernels

    available = hw.get_available_devices()
    cpu_candidate = next((c for c in available if c.is_cpu), None)
    normalized = hw.normalize_device_selection(selection)
    if normalized != hw.AUTO_DEVICE:
        try:
            return hw.resolve_device_selection(normalized, available)
        except ValueError:
            report(
                f"Live 3D SSN simulation: recorded device '{normalized}' is unavailable; selecting automatically."
            )

    if cached_spec is not None:
        matched = next((c for c in available if c.spec == cached_spec), None)
        if matched is not None:
            return matched

    cuda_candidates = [c for c in available if c.backend == "cuda"]
    if cuda_candidates and (active_count >= GPU_MIN_ACTIVE_NODES or edge_count >= GPU_MIN_EDGES):
        for candidate in cuda_candidates:
            if gpu_kernels.layout_kernels(candidate.device, 3) is not None:
                return candidate

    return cpu_candidate


def _choose_batch_steps(ms_per_step, last_rmsd, has_pinned: bool, uses_gpu_kernels: bool) -> int:
    if ms_per_step is None or not math.isfinite(ms_per_step) or ms_per_step <= 0.0:
        return 1
    budget_k = max(1, int(TARGET_BATCH_COMPUTE_MS / ms_per_step))
    cap = MAX_BATCH_STEPS if uses_gpu_kernels else min(MAX_BATCH_STEPS, 12)
    if has_pinned:
        cap = min(cap, PINNED_BATCH_CAP)
    elif last_rmsd is not None:
        if last_rmsd > HIGH_RMSD_THRESHOLD:
            cap = min(cap, HIGH_RMSD_BATCH_CAP)
        elif last_rmsd > MEDIUM_RMSD_THRESHOLD:
            cap = min(cap, MEDIUM_RMSD_BATCH_CAP)
    return max(1, min(budget_k, cap))


# ---------------------------------------------------------------------------
# 3D Live Simulation Controller (Qt-free)
# ---------------------------------------------------------------------------

@dataclass
class PlaySummary:
    steps: int
    elapsed: float
    avg_rmsd: Optional[float]
    step_rmsd: Optional[float]
    rmsd_window: int
    stop_reason: str
    device_spec: str = "cpu"
    error: Optional[str] = None
    positions_changed: bool = False


class LiveSim3DController:
    """Qt-free 3D live SSN simulation controller attached to ``HeadlessViewer``.

    Drives 3D ``SSNSimulationCPU`` / ``SSNSimulationGPU`` on a daemon worker
    thread (for continuous ``play``) or synchronously with live streaming (for
    ``play until <rmsd>`` and ``play <steps>``). Pushes ``POSITIONS_F32`` and
    ``STATUS_JSON`` to connected Protocol v2 clients and records 1 undo step on
    completion/stop.
    """

    def __init__(self, viewer, *, force_cpu: bool = False, report=print):
        self._viewer = viewer
        self._force_cpu = bool(force_cpu)
        self._report = report

        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._running = False
        self._mode: Optional[str] = None  # "continuous" | "target" | None

        self._pre_play_state: Optional[dict] = None
        self._started_at: float = 0.0
        self._step_count: int = 0
        self._avg_rmsd: Optional[float] = None
        self._step_rmsd: Optional[float] = None
        self._rmsd_window: int = 50
        self._device_spec: str = "cpu"
        self._cached_device_spec: Optional[str] = None
        self._error: Optional[str] = None
        self._last_summary: Optional[PlaySummary] = None

        # Pending latest-wins pin & cutoff commands for the worker loop.
        self._pin_gen: int = 0
        self._pending_pin = None  # ("set" | "clear", gen, indices, world_pos)
        self._active_pin_indices: Optional[np.ndarray] = None
        self._active_pin_world: Optional[np.ndarray] = None

        self._cutoff_gen: int = 0
        self._pending_cutoff = None  # (gen, edge_limit, threshold_or_None)

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def step_count(self) -> int:
        with self._lock:
            return self._step_count

    @property
    def avg_rmsd(self) -> Optional[float]:
        with self._lock:
            return self._avg_rmsd

    @property
    def rmsd_window(self) -> int:
        with self._lock:
            return self._rmsd_window

    @property
    def device_spec(self) -> str:
        with self._lock:
            return self._device_spec

    @property
    def mode(self) -> Optional[str]:
        with self._lock:
            return self._mode

    @property
    def last_summary(self) -> Optional[PlaySummary]:
        with self._lock:
            return self._last_summary

    def status_snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "mode": self._mode,
                "steps": self._step_count,
                "avg_rmsd": self._avg_rmsd,
                "step_rmsd": self._step_rmsd,
                "rmsd_window": self._rmsd_window,
                "device_spec": self._device_spec,
                "error": self._error,
            }

    def _validate_start_inputs(self):
        viewer = self._viewer
        params, err = resolve_physics_params_vr(viewer)
        if err is not None:
            return None, err

        pos = getattr(viewer, "pos", None)
        if pos is None or len(pos) == 0:
            return None, "Live SSN simulation is unavailable because the network has no nodes."
        pos_arr = np.asarray(pos, dtype=np.float32)
        if pos_arr.ndim != 2 or pos_arr.shape[1] != 3 or not np.isfinite(pos_arr).all():
            return None, "Cannot run live 3D SSN simulation because node positions are invalid or non-finite."

        snap = capture_cutoff_snapshot(viewer)
        if snap.loaded_edge_count == 0:
            return None, "Live SSN simulation is unavailable because this network has no edges."
        if snap.effective_edge_count == 0:
            return None, "Live SSN simulation is unavailable because no edges pass the active cutoff."

        edge_order, msf_edges, msf_scores = viewer._get_or_build_edge_order_and_msf()
        edge_limit = snap.effective_edge_count if snap.active else snap.loaded_edge_count
        threshold = snap.threshold if snap.active else None
        return {
            "params": params,
            "start_pos": pos_arr.copy(),
            "edge_order": edge_order,
            "msf_edges": msf_edges,
            "msf_scores": msf_scores,
            "edge_limit": int(edge_limit),
            "threshold": threshold,
        }, None

    def start(self) -> tuple[bool, str]:
        """Start continuous live 3D SSN simulation on a background daemon thread."""
        with self._lock:
            if self._running:
                return True, "Live SSN simulation is already running."

            bundle, err = self._validate_start_inputs()
            if err is not None:
                return False, err

            viewer = self._viewer
            self._pre_play_state = viewer._get_current_state()
            self._stop_event.clear()
            self._wake_event.clear()
            self._running = True
            self._mode = "continuous"
            self._started_at = time.monotonic()
            self._step_count = 0
            self._avg_rmsd = None
            self._step_rmsd = None
            self._rmsd_window = max(1, int(bundle["params"].get("RMSD_WINDOW", 50)))
            self._error = None
            self._pending_cutoff = None

            # Preserve any currently active drag pin so grabbing before/during Play works smoothly.
            active_drag = getattr(viewer, "_active_drag", None)
            if active_drag is not None and len(active_drag.get("indices", ())) > 0:
                idx = np.asarray(active_drag["indices"], dtype=np.int64).copy()
                wpos = np.asarray(viewer.pos[idx], dtype=np.float32).copy()
                self._pin_gen += 1
                self._pending_pin = ("set", self._pin_gen, idx, wpos)
                self._active_pin_indices = idx
                self._active_pin_world = wpos
            else:
                self._pending_pin = None
                self._active_pin_indices = None
                self._active_pin_world = None

            self._thread = threading.Thread(
                target=self._run_loop,
                args=(bundle, None, None),
                name="SSN-Live-Sim-3D",
                daemon=True,
            )
            self._thread.start()

        self._viewer.push_status(playing=True, step=0, rmsd=None)
        return True, "Started live 3D SSN simulation."

    def request_stop(self) -> None:
        """Signal any active continuous or target 3D simulation to stop."""
        self._stop_event.set()
        self._wake_event.set()

    def maybe_interrupt_from_panel(self, cmd_str: str) -> bool:
        """Preempt a running simulation immediately when a panel stop command arrives."""
        if not self.running:
            return False
        parts = str(cmd_str or "").strip().split()
        if len(parts) >= 2 and parts[0].lower() in ("play", "vr_play") and parts[1].lower() == "stop":
            self.request_stop()
            return True
        return False

    def before_viewer_command(self, command_name: str, args) -> None:
        """Stop a running simulation cleanly before commands that reset layout coordinates."""
        if not self.running:
            return
        if command_name == "reset" and any(str(tok).lower() in ("network", "all") for tok in (args or ())):
            self.stop(push_undo=True)

    def stop(self, *, timeout: float = 5.0, push_undo: bool = True, print_summary: bool = False) -> Optional[PlaySummary]:
        """Stop an active live 3D simulation, commit 1 undo step, and broadcast final state."""
        with self._lock:
            thread = self._thread
            was_running = self._running
            mode = self._mode
            if not was_running and (thread is None or not thread.is_alive()):
                return None
            self._stop_event.set()
            self._wake_event.set()

        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)

        # Target runs finalize themselves in run_target; continuous runs finalize here.
        if mode == "continuous":
            return self._finalize_continuous(push_undo=push_undo)

        with self._lock:
            return self._last_summary

    def _finalize_continuous(self, *, push_undo: bool = True) -> PlaySummary:
        viewer = self._viewer
        with self._lock:
            self._running = False
            self._mode = None
            self._thread = None
            steps = self._step_count
            avg_rmsd = self._avg_rmsd
            step_rmsd = self._step_rmsd
            rmsd_window = self._rmsd_window
            elapsed = max(0.0, time.monotonic() - self._started_at)
            device_spec = self._device_spec
            error = self._error
            pre_state = self._pre_play_state
            self._pre_play_state = None
            self._active_pin_indices = None
            self._active_pin_world = None
            self._pending_pin = None

        positions_changed = False
        if pre_state is not None and pre_state.get("pos") is not None:
            positions_changed = not np.array_equal(viewer.pos, pre_state["pos"])
            if push_undo and steps > 0 and positions_changed:
                viewer._push_undo_snapshot(pre_state)

        summary = PlaySummary(
            steps=steps,
            elapsed=elapsed,
            avg_rmsd=avg_rmsd,
            step_rmsd=step_rmsd,
            rmsd_window=rmsd_window,
            stop_reason="error" if error else "stopped",
            device_spec=device_spec,
            error=error,
            positions_changed=positions_changed,
        )
        with self._lock:
            self._last_summary = summary

        viewer.push_positions(viewer.pos)
        viewer.push_status(playing=False, step=steps, rmsd=avg_rmsd)
        return summary

    def run_target(
        self,
        *,
        target_rmsd: Optional[float] = None,
        max_steps: int = DEFAULT_PLAY_UNTIL_MAX_STEPS,
    ) -> PlaySummary:
        """Run 3D SSN physics until ``avg_rmsd < target_rmsd`` or ``max_steps`` steps.

        Streams live ``POSITIONS_F32`` and ``STATUS_JSON`` frames while running
        so a connected Protocol v2 headset renders convergence in real time.
        Can be interrupted cleanly from another thread via ``request_stop()``.
        """
        if self.running:
            self.stop(push_undo=True)

        bundle, err = self._validate_start_inputs()
        if err is not None:
            return PlaySummary(
                steps=0,
                elapsed=0.0,
                avg_rmsd=None,
                step_rmsd=None,
                rmsd_window=50,
                stop_reason="error",
                error=err,
            )

        viewer = self._viewer
        with self._lock:
            pre_state = viewer._get_current_state()
            self._pre_play_state = pre_state
            self._stop_event.clear()
            self._wake_event.clear()
            self._running = True
            self._mode = "target"
            self._started_at = time.monotonic()
            self._step_count = 0
            self._avg_rmsd = None
            self._step_rmsd = None
            self._rmsd_window = max(1, int(bundle["params"].get("RMSD_WINDOW", 50)))
            self._error = None
            self._pending_cutoff = None
            self._pending_pin = None

        viewer.push_status(playing=True, step=0, rmsd=None)
        stop_reason = self._run_loop(bundle, target_rmsd, int(max_steps))

        with self._lock:
            self._running = False
            self._mode = None
            steps = self._step_count
            avg_rmsd = self._avg_rmsd
            step_rmsd = self._step_rmsd
            rmsd_window = self._rmsd_window
            elapsed = max(0.0, time.monotonic() - self._started_at)
            device_spec = self._device_spec
            error = self._error
            self._pre_play_state = None

        positions_changed = False
        if pre_state is not None and pre_state.get("pos") is not None:
            positions_changed = not np.array_equal(viewer.pos, pre_state["pos"])
            if error is None and steps > 0 and positions_changed:
                viewer._push_undo_snapshot(pre_state)
            elif error is not None:
                # Restore clean finite positions if divergence occurred.
                viewer.pos = pre_state["pos"].copy()

        summary = PlaySummary(
            steps=steps,
            elapsed=elapsed,
            avg_rmsd=avg_rmsd,
            step_rmsd=step_rmsd,
            rmsd_window=rmsd_window,
            stop_reason="error" if error else stop_reason,
            device_spec=device_spec,
            error=error,
            positions_changed=positions_changed,
        )
        with self._lock:
            self._last_summary = summary

        viewer.push_positions(viewer.pos)
        viewer.push_status(playing=False, step=steps, rmsd=avg_rmsd)
        return summary

    # --- Live interactive pinning & cutoff updates ---

    def set_pinned_nodes(self, indices, world_positions) -> None:
        """Pin ``indices`` at ``world_positions`` while 3D physics runs."""
        idx = np.asarray(indices, dtype=np.int64).reshape(-1).copy()
        wpos = np.asarray(world_positions, dtype=np.float32).reshape(-1, 3).copy()
        with self._lock:
            self._pin_gen += 1
            self._pending_pin = ("set", self._pin_gen, idx, wpos)
            self._active_pin_indices = idx if idx.size > 0 else None
            self._active_pin_world = wpos if idx.size > 0 else None
        self._wake_event.set()

    def update_pinned_positions(self, indices, world_positions) -> None:
        """Update world coordinates for currently pinned nodes."""
        self.set_pinned_nodes(indices, world_positions)

    def clear_pinned_nodes(self, indices=None, world_positions=None) -> None:
        """Release all pinned nodes, optionally syncing final dropped coordinates."""
        idx = None if indices is None else np.asarray(indices, dtype=np.int64).reshape(-1).copy()
        wpos = None if world_positions is None else np.asarray(world_positions, dtype=np.float32).reshape(-1, 3).copy()
        with self._lock:
            self._pin_gen += 1
            self._pending_pin = ("clear", self._pin_gen, idx, wpos)
            self._active_pin_indices = None
            self._active_pin_world = None
        self._wake_event.set()

    def notify_cutoff_changed(self) -> None:
        """Push updated effective cutoff into a running live 3D simulation."""
        with self._lock:
            if not self._running:
                return
            snap = capture_cutoff_snapshot(self._viewer)
            edge_limit = snap.effective_edge_count if snap.active else snap.loaded_edge_count
            threshold = snap.threshold if snap.active else None
            self._cutoff_gen += 1
            self._pending_cutoff = (self._cutoff_gen, int(edge_limit), threshold)
        self._wake_event.set()

    # --- Internal 3D physics loop ---

    @staticmethod
    def _expand_box_limits_for_pin(sim, frame: dict, indices: np.ndarray, local_pos: np.ndarray) -> None:
        comp_labels = frame["comp_labels"]
        comp_box_limits = frame["comp_box_limits"]
        box_limits = frame["box_limits"]
        touched = np.unique(comp_labels[indices])
        for cid in touched:
            cid_int = int(cid)
            if cid_int < 0:
                continue
            in_comp = comp_labels[indices] == cid_int
            max_abs = float(np.max(np.abs(local_pos[in_comp])))
            cur_limit = float(comp_box_limits[cid_int])
            if max_abs > 0.8 * cur_limit:
                new_limit = float(max(cur_limit, max_abs * 1.5 + 20.0))
                comp_box_limits[cid_int] = new_limit
                members = np.flatnonzero(comp_labels == cid_int)
                box_limits[members] = np.maximum(box_limits[members], np.float32(new_limit))
                sim.update_box_limits(members, new_limit)

    def _build_simulation(self, frame: dict, stage_params: dict, full_edges: np.ndarray, edge_limit: int):
        ssn_engine = _ssn_engine()
        candidate = None
        if not self._force_cpu:
            candidate = _select_live_device_3d(
                stage_params.get("LAYOUT_DEVICE_SELECTION", "auto"),
                max(frame["active_count"], len(frame["local_pos"]) if len(full_edges) else 0),
                len(full_edges),
                cached_spec=self._cached_device_spec,
                report=self._report,
            )
        if candidate is not None and not candidate.is_cpu and getattr(ssn_engine, "HAS_TORCH", False):
            try:
                sim = ssn_engine.SSNSimulationGPU(
                    frame["local_pos"].copy(),
                    full_edges,
                    frame["comp_labels"],
                    frame["box_limits"],
                    stage_params,
                    active_mask=frame["active_mask"],
                    device=candidate.device,
                    build_ranked=True,
                    active_edge_limit=edge_limit,
                )
                return sim, candidate
            except Exception as exc:
                self._report(
                    f"Live 3D SSN simulation: GPU initialization on {candidate.display_name} "
                    f"failed ({exc}); falling back to CPU."
                )
        sim = ssn_engine.SSNSimulationCPU(
            frame["local_pos"].copy(),
            full_edges,
            frame["comp_labels"],
            frame["box_limits"],
            stage_params,
            active_mask=frame["active_mask"],
        )
        sim.set_active_edge_limit(edge_limit, full_edges)
        return sim, None

    def _run_loop(
        self,
        bundle: dict,
        target_rmsd: Optional[float],
        max_steps: Optional[int],
    ) -> str:
        viewer = self._viewer
        ssn_engine = _ssn_engine()
        sim = None
        candidate = None
        stop_reason = "stopped"

        try:
            params = bundle["params"]
            box_scale = float(params.get("BOX_SCALE", 2.0))
            start_pos = bundle["start_pos"]
            n_nodes = len(start_pos)
            edge_order = bundle["edge_order"]
            full_edges = edge_order.edges
            total_edges = len(full_edges)
            msf_edges = bundle["msf_edges"]
            msf_scores = bundle["msf_scores"]

            applied_edge_limit = max(0, min(int(bundle["edge_limit"]), total_edges))
            applied_threshold = bundle["threshold"]
            applied_msf_k = _resolve_msf_k(
                applied_edge_limit, applied_threshold, total_edges, msf_edges, msf_scores
            )
            if applied_msf_k is None:
                sub_msf, _ = build_maximum_spanning_forest(n_nodes, full_edges[:applied_edge_limit])
                comp_labels, active_mask, comp_count = components_from_msf(
                    n_nodes, sub_msf, len(sub_msf)
                )
            else:
                comp_labels, active_mask, comp_count = components_from_msf(
                    n_nodes, msf_edges, applied_msf_k
                )

            frame = build_local_component_frame_3d(
                start_pos,
                full_edges[:applied_edge_limit],
                box_scale,
                comp_labels=comp_labels,
                active_mask=active_mask,
                component_count=comp_count,
            )
            if frame["active_count"] == 0 and (total_edges == 0 or applied_edge_limit == total_edges):
                with self._lock:
                    self._error = "No active connected nodes to simulate."
                return "error"

            stage_params = ssn_engine._stage_params(n_nodes, full_edges, params)
            rmsd_window = max(1, int(stage_params.get("RMSD_WINDOW", 50)))
            with self._lock:
                self._rmsd_window = rmsd_window

            if self._stop_event.is_set():
                return "stopped"

            sim, candidate = self._build_simulation(frame, stage_params, full_edges, applied_edge_limit)
            uses_gpu_kernels = bool(getattr(sim, "uses_kernels", False))
            device_spec = candidate.spec if candidate is not None else "cpu"
            with self._lock:
                self._device_spec = device_spec
                self._cached_device_spec = device_spec

            world_scratch = np.empty((n_nodes, 3), dtype=np.float32)
            rmsd_buffer: deque[float] = deque(maxlen=rmsd_window)
            step = 0
            ema_ms_per_step = None
            last_rmsd = None
            avg_rmsd = None
            has_pinned = False
            active_pin_worker = None  # (indices, world_pos)
            merge_settle_steps = 0
            last_stream_at = 0.0
            last_status_at = 0.0
            is_cpu_sim = isinstance(sim, ssn_engine.SSNSimulationCPU)

            def _read_world_into_scratch():
                np.add(sim.get_pos(), frame["node_origins"], out=world_scratch)
                return world_scratch

            def _apply_pending_pin():
                nonlocal has_pinned, active_pin_worker
                with self._lock:
                    pending = self._pending_pin
                    self._pending_pin = None
                if pending is None:
                    return False
                kind, _gen, indices, wpos = pending
                node_origins = frame["node_origins"]
                local_pos = None
                if indices is not None and indices.size > 0 and wpos is not None:
                    local_pos = np.ascontiguousarray(wpos - node_origins[indices], dtype=np.float32)
                    self._expand_box_limits_for_pin(sim, frame, indices, local_pos)
                if kind == "set" and indices is not None and indices.size > 0:
                    sim.set_pinned(indices, local_pos)
                    has_pinned = True
                    active_pin_worker = (indices, wpos)
                else:
                    sim.clear_pinned(indices, local_pos)
                    has_pinned = False
                    active_pin_worker = None
                return True

            def _reproject_active_pin():
                if not has_pinned or active_pin_worker is None:
                    return
                indices, wpos = active_pin_worker
                if indices is None or indices.size == 0 or wpos is None:
                    return
                local_pos = np.ascontiguousarray(wpos - frame["node_origins"][indices], dtype=np.float32)
                self._expand_box_limits_for_pin(sim, frame, indices, local_pos)
                sim.set_pinned(indices, local_pos)

            def _apply_pending_cutoff():
                nonlocal applied_edge_limit, applied_threshold, applied_msf_k, merge_settle_steps
                with self._lock:
                    pending = self._pending_cutoff
                    self._pending_cutoff = None
                if pending is None:
                    return False
                _gen, req_k, req_threshold = pending
                new_k = max(0, min(int(req_k), total_edges))
                if new_k == applied_edge_limit and req_threshold == applied_threshold:
                    return False
                limit_changed = new_k != applied_edge_limit
                applied_edge_limit = new_k
                applied_threshold = req_threshold
                if not limit_changed:
                    return False

                new_msf_k = _resolve_msf_k(new_k, req_threshold, total_edges, msf_edges, msf_scores)
                if new_msf_k is not None and new_msf_k == applied_msf_k:
                    sim.set_active_edge_limit(new_k, full_edges)
                    return True

                if new_msf_k is None:
                    sub_msf, _ = build_maximum_spanning_forest(n_nodes, full_edges[:new_k])
                    new_labels, new_active, new_comp_count = components_from_msf(
                        n_nodes, sub_msf, len(sub_msf)
                    )
                else:
                    new_labels, new_active, new_comp_count = components_from_msf(
                        n_nodes, msf_edges, new_msf_k
                    )

                world_now = _read_world_into_scratch().copy()
                (
                    new_node_origins,
                    new_box_limits,
                    new_comp_origins,
                    new_comp_box_limits,
                    pos_changed_mask,
                    zero_vel_mask,
                    had_merge,
                ) = diff_component_topology_3d(
                    frame["comp_labels"],
                    new_labels,
                    frame["comp_origins"],
                    frame["comp_box_limits"],
                    world_now,
                    frame["component_count"],
                    new_comp_count,
                    box_scale,
                )
                new_local_pos = np.ascontiguousarray(world_now - new_node_origins, dtype=np.float32)
                frame["comp_labels"] = new_labels
                frame["active_mask"] = new_active
                frame["node_origins"] = new_node_origins
                frame["box_limits"] = new_box_limits
                frame["comp_origins"] = new_comp_origins
                frame["comp_box_limits"] = new_comp_box_limits
                frame["component_count"] = new_comp_count
                frame["active_count"] = int(np.count_nonzero(new_active))
                applied_msf_k = new_msf_k

                sim.update_topology_in_place(
                    full_edges,
                    new_labels,
                    new_active,
                    new_box_limits,
                    active_edge_limit=new_k,
                    new_local_pos=new_local_pos,
                    pos_changed_mask=pos_changed_mask,
                    zero_vel_mask=zero_vel_mask,
                )
                _reproject_active_pin()
                if had_merge:
                    merge_settle_steps = MERGE_SETTLE_STEPS
                    sim.set_max_step_disp(MERGE_SETTLE_MAX_DISP)
                return True

            def _publish_world(force_stream: bool = False):
                nonlocal last_stream_at, last_status_at
                _read_world_into_scratch()
                with self._lock:
                    pin_idx = self._active_pin_indices
                    pin_world = self._active_pin_world
                    self._step_count = step
                    self._avg_rmsd = avg_rmsd
                    self._step_rmsd = last_rmsd
                if pin_idx is not None and pin_world is not None and pin_idx.size > 0:
                    world_scratch[pin_idx] = pin_world
                with viewer._state_lock:
                    viewer.pos[:] = world_scratch
                now = time.monotonic()
                if viewer.client_protocol_version >= 2 and (
                    force_stream or (now - last_stream_at) >= TARGET_STREAM_INTERVAL_S * 0.85
                ):
                    viewer.push_positions(world_scratch, xyzw=True)
                    last_stream_at = now
                if viewer.client_protocol_version >= 2 and (
                    force_stream or (now - last_status_at) >= STATUS_PUBLISH_INTERVAL_S
                ):
                    viewer.push_status(playing=True, step=step, rmsd=avg_rmsd)
                    last_status_at = now

            # Apply any initial pin queued before the loop started.
            _apply_pending_pin()

            while not self._stop_event.is_set():
                if max_steps is not None and step >= max_steps:
                    stop_reason = "max_steps"
                    break

                _apply_pending_cutoff()
                _apply_pending_pin()

                if frame["active_count"] == 0:
                    # Active cutoff filtered out all edges; stay alive in continuous mode so lowering cutoff resumes.
                    if max_steps is not None:
                        stop_reason = "no_active_edges"
                        break
                    _publish_world(force_stream=False)
                    self._wake_event.wait(timeout=0.05)
                    self._wake_event.clear()
                    continue

                is_target = max_steps is not None
                streaming_v2 = viewer.client_protocol_version >= 2
                if is_target and not streaming_v2:
                    k = UNTHROTTLED_BATCH_STEPS
                else:
                    k = _choose_batch_steps(ema_ms_per_step, last_rmsd, has_pinned, uses_gpu_kernels)
                if merge_settle_steps > 0:
                    k = min(k, merge_settle_steps)
                if max_steps is not None:
                    k = min(k, max_steps - step)
                k = max(1, int(k))

                t0 = time.perf_counter()
                if is_cpu_sim and target_rmsd is not None and (len(rmsd_buffer) + k >= rmsd_window):
                    from utilities import Numba_Threads
                    batch_rmsds = []
                    converged_now = False
                    with Numba_Threads.limited_threads(sim.threads):
                        n_threads = ssn_engine.numba.config.NUMBA_NUM_THREADS if ssn_engine.NUMBA_AVAILABLE else 1
                        for _ in range(k):
                            r = float(sim._run_one_step(n_threads))
                            batch_rmsds.append(r)
                            if not math.isfinite(r):
                                break
                            rmsd_buffer.append(r)
                            last_rmsd = r
                            avg_rmsd = sum(rmsd_buffer) / len(rmsd_buffer)
                            step += 1
                            if len(rmsd_buffer) == rmsd_window and avg_rmsd < target_rmsd:
                                converged_now = True
                                break
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    if any(not math.isfinite(r) for r in batch_rmsds):
                        with self._lock:
                            self._error = "Live 3D SSN simulation diverged (non-finite coordinates)."
                        return "error"
                    _read_world_into_scratch()
                    if not np.isfinite(world_scratch).all():
                        with self._lock:
                            self._error = "Live 3D SSN simulation diverged (non-finite coordinates)."
                        return "error"
                    per_step_ms = elapsed_ms / max(len(batch_rmsds), 1)
                    ema_ms_per_step = per_step_ms if ema_ms_per_step is None else (0.7 * ema_ms_per_step + 0.3 * per_step_ms)
                    _publish_world(force_stream=converged_now)
                    if converged_now:
                        stop_reason = "converged"
                        break
                else:
                    can_stop_in_batch = (
                        target_rmsd is not None
                        and k > 1
                        and (len(rmsd_buffer) + k >= rmsd_window)
                        and hasattr(sim, "snapshot_state")
                        and hasattr(sim, "restore_state")
                    )
                    snap_state = sim.snapshot_state() if can_stop_in_batch else None
                    batch_rmsds = sim.step_batch(step, k)
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0

                    if any(not math.isfinite(float(r)) for r in batch_rmsds):
                        with self._lock:
                            self._error = "Live 3D SSN simulation diverged (non-finite coordinates)."
                        return "error"

                    stop_offset = None
                    for offset, raw_r in enumerate(batch_rmsds):
                        val = float(raw_r)
                        rmsd_buffer.append(val)
                        last_rmsd = val
                        avg_rmsd = sum(rmsd_buffer) / len(rmsd_buffer)
                        if target_rmsd is not None and len(rmsd_buffer) == rmsd_window and avg_rmsd < target_rmsd:
                            stop_offset = offset
                            break

                    if stop_offset is not None:
                        if snap_state is not None and stop_offset < len(batch_rmsds) - 1:
                            sim.restore_state(snap_state)
                            sim.step_batch(step, stop_offset + 1)
                            step += stop_offset + 1
                        else:
                            step += len(batch_rmsds)
                        _read_world_into_scratch()
                        if not np.isfinite(world_scratch).all():
                            with self._lock:
                                self._error = "Live 3D SSN simulation diverged (non-finite coordinates)."
                            return "error"
                        _publish_world(force_stream=True)
                        stop_reason = "converged"
                        break

                    step += len(batch_rmsds)
                    if merge_settle_steps > 0:
                        merge_settle_steps = max(0, merge_settle_steps - len(batch_rmsds))
                        if merge_settle_steps == 0:
                            sim.set_max_step_disp(0.0)

                    _read_world_into_scratch()
                    if not np.isfinite(world_scratch).all():
                        with self._lock:
                            self._error = "Live 3D SSN simulation diverged (non-finite coordinates)."
                        return "error"
                    per_step_ms = elapsed_ms / max(len(batch_rmsds), 1)
                    ema_ms_per_step = per_step_ms if ema_ms_per_step is None else (0.7 * ema_ms_per_step + 0.3 * per_step_ms)
                    _publish_world(force_stream=False)

                # Pace continuous mode (and streamed target mode) smoothly around ~60 Hz.
                if not is_target:
                    step_s = time.perf_counter() - t0
                    sleep_s = TARGET_STREAM_INTERVAL_S - step_s
                    if sleep_s > 0.001:
                        self._wake_event.wait(timeout=sleep_s)
                        self._wake_event.clear()

            if max_steps is not None and step >= max_steps and stop_reason == "stopped":
                stop_reason = "max_steps"
            _publish_world(force_stream=True)
            return stop_reason
        except Exception as exc:
            with self._lock:
                self._error = str(exc) or exc.__class__.__name__
            return "error"
        finally:
            if sim is not None:
                del sim
            if candidate is not None and getattr(ssn_engine, "HAS_TORCH", False):
                try:
                    ssn_engine.Hardware_Utils.release_device_cache(candidate)
                except Exception:
                    pass
            # If continuous thread exited on its own (e.g. error), ensure running clears.
            with self._lock:
                if self._mode == "continuous" and self._error is not None:
                    self._running = False
                    self._mode = None
                    viewer.push_status(playing=False, step=self._step_count, rmsd=self._avg_rmsd, status_text=f"Error: {self._error}")


# ---------------------------------------------------------------------------
# 3D Voxel Component Repacking (Qt-free)
# ---------------------------------------------------------------------------

@dataclass
class Repack3DResult:
    changed: bool
    geometry: str
    grid_size: float
    padding: float
    max_delta: float
    cutoff_metadata: Optional[dict] = None
    error: Optional[str] = None


def repack_3d(
    viewer,
    *,
    geometry: Optional[str] = None,
    animate: Optional[bool] = None,
    duration_s: float = REPACK_ANIMATION_DURATION_S,
) -> Repack3DResult:
    """Pack 3D connected SSN components into a compact voxel volume.

    Stops any running live 3D simulation first (keeping simulation and repack
    as distinct undo steps), respects ``effective_cutoff``, pushes 1 undo step
    if positions change, optionally glides smoothly for connected v2 clients,
    and broadcasts final ``POSITIONS_F32`` + ``STATUS_JSON``.
    """
    geom, grid_size, padding, err = resolve_packing_params_vr(viewer, geometry)
    if err is not None:
        return Repack3DResult(False, geometry or "Square", 10.0, 10.0, 0.0, error=err)

    pos = getattr(viewer, "pos", None)
    if pos is None or len(pos) == 0:
        return Repack3DResult(False, geom, grid_size, padding, 0.0, error="Repack layout is unavailable because the network has no nodes.")
    pos_arr = np.asarray(pos, dtype=np.float32)
    if pos_arr.ndim != 2 or pos_arr.shape[1] != 3 or not np.isfinite(pos_arr).all():
        return Repack3DResult(False, geom, grid_size, padding, 0.0, error="Could not repack layout because 3D node positions are not finite.")

    # Stop any running live simulation first so play and repack are separate undo steps.
    live_sim = getattr(viewer, "live_sim", None)
    if live_sim is not None and live_sim.running:
        live_sim.stop(push_undo=True)

    snapshot = capture_cutoff_snapshot(viewer)
    eff_edges, _eff_scores = viewer.effective_edges_and_scores(snapshot)
    edges_snap = (
        np.zeros((0, 2), dtype=np.int32)
        if eff_edges is None or len(eff_edges) == 0
        else np.ascontiguousarray(eff_edges, dtype=np.int32).reshape(-1, 2)
    )
    cutoff_metadata = snapshot.to_metadata()
    if cutoff_metadata is not None:
        print(f"Using active cutoff: {format_cutoff_summary(cutoff_metadata)}.")

    start_pos = pos_arr.copy()
    packed, _box_limit = _ssn_engine().pack_components_to_voxels(
        start_pos.copy(),
        edges_snap,
        len(start_pos),
        grid_size,
        padding,
        packing_geometry=geom,
    )
    target_pos = np.ascontiguousarray(packed, dtype=np.float32)
    if target_pos.shape != start_pos.shape or not np.isfinite(target_pos).all():
        return Repack3DResult(False, geom, grid_size, padding, 0.0, error=f"Invalid packed 3D positions shape {target_pos.shape}.")

    max_delta = float(np.max(np.abs(target_pos - start_pos))) if len(target_pos) else 0.0
    if max_delta < REPACK_NOOP_EPSILON:
        return Repack3DResult(
            changed=False,
            geometry=geom,
            grid_size=grid_size,
            padding=padding,
            max_delta=max_delta,
            cutoff_metadata=cutoff_metadata,
        )

    # Push 1 undo step of pre-repack state.
    viewer._save_state()

    should_animate = (
        bool(animate)
        if animate is not None
        else (viewer.is_connected and viewer.client_protocol_version >= 2 and duration_s > 0.0)
    )
    if should_animate:
        t_start = time.monotonic()
        interp = np.empty_like(start_pos)
        delta_arr = target_pos - start_pos
        while True:
            elapsed = time.monotonic() - t_start
            if elapsed >= duration_s:
                break
            alpha = np.float32(ease_out_cubic(elapsed / duration_s))
            np.multiply(delta_arr, alpha, out=interp)
            interp += start_pos
            with viewer._state_lock:
                viewer.pos[:] = interp
            viewer.push_positions(interp, xyzw=True)
            time.sleep(REPACK_FRAME_INTERVAL_S)

    with viewer._state_lock:
        viewer.pos = target_pos.copy()
    viewer.push_positions(viewer.pos, xyzw=True)
    viewer.push_status(status_text=f"Repacked ({geom})")

    return Repack3DResult(
        changed=True,
        geometry=geom,
        grid_size=grid_size,
        padding=padding,
        max_delta=max_delta,
        cutoff_metadata=cutoff_metadata,
    )


__all__ = [
    "DEFAULT_PLAY_UNTIL_MAX_STEPS",
    "LiveSim3DController",
    "PlaySummary",
    "REPACK_ANIMATION_DURATION_S",
    "REPACK_NOOP_EPSILON",
    "Repack3DResult",
    "SortedEdgeOrderVR",
    "build_local_component_frame_3d",
    "diff_component_topology_3d",
    "ease_out_cubic",
    "format_rmsd",
    "repack_3d",
    "resolve_packing_params_vr",
    "resolve_physics_params_vr",
]
