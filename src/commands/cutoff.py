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

"""Inspect, set, toggle, or reset the live 3D edge similarity cutoff in the VR viewer.

Updates ``viewer.current_slider_threshold`` and ``viewer.slider_cutoff_active``
(Effective Cutoff), notifies live 3D simulation, and immediately pushes
``0x05 STATUS_JSON`` so Protocol v2 headsets filter edges on the GPU at 90 fps.
"""

import math
import numpy as np

import Command_Engine
import Settings_VR as cfg
from desktop.Command_Metadata import entry
from desktop.Viewer_State import (
    capture_cutoff_snapshot,
    count_scores_at_or_above,
    knn_topology_layout,
    percent_to_score_threshold,
    score_threshold_to_percent,
    theoretical_max_edges,
    top_edge_percent,
)

ALIASES = ("threshold",)

CATALOG_ENTRY = entry(
    "Inspect, set, toggle, or reset the live 3D edge similarity cutoff (SSN mode only)."
)

OVERRIDE_REASON = (
    "drives the VR viewer's Qt-free edge cutoff state and streams Protocol v2 GPU shader cutoff updates"
)

_HELP_WORDS = frozenset({"help", "-h", "--help", "-?"})
_ON_WORDS = frozenset({"on", "true", "1", "yes", "enable", "enabled"})
_OFF_WORDS = frozenset({"off", "false", "0", "no", "disable", "disabled"})

USAGE = """Cutoff / Threshold (Live 3D Edge Cutoff)
========================================
Usage:
  cutoff
  cutoff status
  cutoff <score>
  cutoff <percent%>
  cutoff effective [on|off]
  cutoff reset
  cutoff help

Alias:
  threshold  (runs cutoff with the same arguments)

Description:
  Inspects, updates, or resets the SSN edge similarity cutoff (SSN mode only;
  UMAP/PaCMAP layouts have no similarity threshold).

  - Setting a numeric score (e.g. 'cutoff 0.85') or top percentage of all
    possible node pairs (e.g. 'cutoff 5%') immediately sends STATUS_JSON to
    Protocol v2 headsets so the GPU edge shader filters edges live at 90 fps.
  - 'cutoff effective on' enables Effective Cutoff so 'play', 'repack',
    'cluster', 'subcluster', and 'hide single' use only edges >= cutoff.
  - 'cutoff effective off' returns topology commands to all loaded edges while
    keeping the visual GPU cutoff intact.
  - 'cutoff reset' (same as 'reset cutoff') restores the layout's baseline
    cutoff and turns Effective Cutoff OFF.

Examples:
  cutoff
  cutoff status
  cutoff 0.75
  cutoff 5%
  cutoff effective on
  cutoff effective off
  cutoff reset
"""


def _fail(viewer, message, *, usage=None):
    full = f"{message}\nUsage: {usage}" if usage else message
    Command_Engine.command_failed(viewer, message)
    Command_Engine.print_help(viewer, full, report_message=False)


def _succeed(viewer, message):
    Command_Engine.print_help(viewer, message, report_message=False)
    Command_Engine.command_succeeded(viewer, message)


def _format_score(value, min_thr=None, max_thr=None):
    val = float(value)
    if not math.isfinite(val):
        return str(val)
    span = abs(float(max_thr) - float(min_thr)) if (min_thr is not None and max_thr is not None) else None
    if span is not None and span < 2.0:
        return f"{val:.4g}"
    return f"{val:.4g}"


def _format_percent(value):
    val = float(value)
    if not math.isfinite(val):
        return "N/A"
    return f"{val:.3g}%"


def _sorted_scores(viewer):
    order, _msf_e, _msf_s = viewer._get_or_build_edge_order_and_msf()
    if order.scores is not None:
        return order.scores
    return np.empty(0, dtype=np.float32)


def _bounds(viewer, sorted_scores):
    lo, hi = viewer.cutoff_bounds()
    if lo is None:
        lo = float(sorted_scores[-1]) if len(sorted_scores) > 0 else 0.0
    if hi is None:
        hi = float(sorted_scores[0]) if len(sorted_scores) > 0 else lo
    if hi < lo:
        hi = lo
    return float(lo), float(hi)


def _run_status(viewer):
    if knn_topology_layout(cfg):
        _fail(
            viewer,
            "Error: Cutoff is available in SSN mode only (UMAP/PaCMAP layouts have no similarity threshold).",
        )
        return

    snap = capture_cutoff_snapshot(viewer)
    sorted_scores = _sorted_scores(viewer)
    n_nodes = int(viewer.n_nodes)
    min_thr, max_thr = _bounds(viewer, sorted_scores)
    threshold = snap.threshold if (snap.threshold is not None and math.isfinite(snap.threshold)) else min_thr

    displayed_count = (
        count_scores_at_or_above(sorted_scores, threshold)
        if len(sorted_scores) > 0
        else snap.loaded_edge_count
    )
    pct_val = (
        snap.percent
        if snap.percent is not None
        else score_threshold_to_percent(threshold, n_nodes, sorted_scores, qualified_count=displayed_count)
    )
    pct_str = _format_percent(pct_val) if theoretical_max_edges(n_nodes) > 0 else "N/A"
    score_str = _format_score(threshold, min_thr, max_thr)

    if snap.active:
        msg = (
            f"Cutoff: score >= {score_str} ({pct_str} of pairs, "
            f"{snap.effective_edge_count:,} / {snap.loaded_edge_count:,} edges; Effective Cutoff: ON)."
        )
    elif displayed_count < snap.loaded_edge_count:
        msg = (
            f"Cutoff: display score >= {score_str} ({pct_str} of pairs, "
            f"{displayed_count:,} / {snap.loaded_edge_count:,} displayed edges; "
            f"Effective Cutoff: OFF, all {snap.loaded_edge_count:,} loaded edges active)."
        )
    else:
        msg = (
            f"Cutoff: score >= {score_str} ({pct_str} of pairs, "
            f"{snap.loaded_edge_count:,} / {snap.loaded_edge_count:,} edges; Effective Cutoff: OFF, baseline)."
        )
    _succeed(viewer, msg)


def _run_effective(viewer, args):
    if knn_topology_layout(cfg):
        _fail(
            viewer,
            "Error: Cutoff is available in SSN mode only (UMAP/PaCMAP layouts have no similarity threshold).",
        )
        return

    if len(args) == 1:
        state = "ON" if viewer.effective_cutoff else "OFF"
        _succeed(viewer, f"Effective Cutoff is currently {state}.")
        return
    if len(args) > 2:
        _fail(
            viewer,
            f"Error: Unexpected argument '{args[2]}' for 'cutoff effective'.",
            usage="cutoff effective [on|off]",
        )
        return

    flag_token = str(args[1]).strip().lower()
    if flag_token in _ON_WORDS:
        active = True
    elif flag_token in _OFF_WORDS:
        active = False
    else:
        _fail(
            viewer,
            f"Error: Invalid effective cutoff value '{args[1]}'. Use 'on' or 'off'.",
            usage="cutoff effective [on|off]",
        )
        return

    # Ensure finite threshold when enabling Effective Cutoff on a baseline cache.
    if active:
        sorted_scores = _sorted_scores(viewer)
        if len(sorted_scores) > 0 and (
            viewer.current_slider_threshold is None
            or not math.isfinite(float(viewer.current_slider_threshold))
        ):
            min_thr, _max_thr = _bounds(viewer, sorted_scores)
            viewer.current_slider_threshold = min_thr

    viewer.set_slider_cutoff_active(active)
    viewer._notify_cutoff_consumers()

    snap = capture_cutoff_snapshot(viewer)
    if active:
        thr_str = _format_score(snap.threshold) if snap.threshold is not None else "baseline"
        _succeed(
            viewer,
            f"Effective Cutoff: ON (score >= {thr_str}; "
            f"{snap.effective_edge_count:,} / {snap.loaded_edge_count:,} active edges).",
        )
    else:
        _succeed(
            viewer,
            f"Effective Cutoff: OFF (all {snap.loaded_edge_count:,} loaded edges active for topology commands).",
        )


def _run_set(viewer, raw_text):
    if knn_topology_layout(cfg):
        _fail(
            viewer,
            "Error: Cutoff is available in SSN mode only (UMAP/PaCMAP layouts have no similarity threshold).",
        )
        return

    edges = getattr(viewer, "edges", None)
    sorted_scores = _sorted_scores(viewer)
    if edges is None or len(edges) == 0 or len(sorted_scores) == 0:
        _fail(viewer, "Error: Cannot set cutoff because this network has no scored edges.")
        return

    n_nodes = int(viewer.n_nodes)
    min_thr, max_thr = _bounds(viewer, sorted_scores)

    if raw_text.endswith("%"):
        num_text = raw_text[:-1].strip()
        try:
            pct = float(num_text)
        except ValueError:
            _fail(viewer, f"Error: Invalid cutoff percentage '{raw_text}'.", usage="cutoff <percent%>")
            return
        if not math.isfinite(pct) or pct <= 0.0 or pct > 100.0:
            _fail(
                viewer,
                f"Error: Cutoff percentage must be greater than 0% and at most 100%; got '{raw_text}'.",
                usage="cutoff <percent%>",
            )
            return
        max_pairs = theoretical_max_edges(n_nodes)
        if max_pairs <= 0.0:
            _fail(viewer, "Error: Cannot compute top-% cutoff with fewer than 2 nodes.")
            return
        loaded_pct = min(100.0, (len(sorted_scores) / max_pairs) * 100.0)
        cfg_top = top_edge_percent(cfg)
        upper_pct = float(cfg_top) if cfg_top is not None else loaded_pct
        if pct > upper_pct + 1e-9:
            _fail(
                viewer,
                f"Error: Requested cutoff {raw_text} exceeds the loaded network's top-{_format_percent(upper_pct)} "
                f"edge range ({len(sorted_scores):,} of {int(max_pairs):,} possible pairs).",
            )
            return
        target_threshold = percent_to_score_threshold(
            pct, upper_pct, n_nodes, sorted_scores, min_thr, max_thr
        )
        slider_percent = float(pct)
    else:
        try:
            score = float(raw_text)
        except ValueError:
            _fail(
                viewer,
                f"Error: Invalid cutoff value '{raw_text}'. Provide a numeric score, a percentage ending with '%', "
                "'effective on|off', 'status', or 'reset'.",
                usage="cutoff [<score|percent%> | effective on|off | status | reset]",
            )
            return
        if not math.isfinite(score):
            _fail(viewer, f"Error: Cutoff score must be a finite number; got '{raw_text}'.", usage="cutoff <score>")
            return

        # Allow small 4-decimal rounding tolerance for VR slider endpoints while rejecting out-of-range values.
        lo_tol = max(1e-4, 1e-5 * max(1.0, abs(min_thr)))
        hi_tol = max(1e-4, 1e-5 * max(1.0, abs(max_thr)))
        if score < min_thr - lo_tol:
            _fail(
                viewer,
                f"Error: Cutoff score {raw_text} is below this layout's baseline threshold "
                f"({_format_score(min_thr)}); edges below {_format_score(min_thr)} are not loaded.",
            )
            return
        if score > max_thr + hi_tol:
            _fail(
                viewer,
                f"Error: Cutoff score {raw_text} exceeds the maximum edge score ({_format_score(max_thr)}). "
                f"Valid range: {_format_score(min_thr)} to {_format_score(max_thr)}.",
            )
            return
        target_threshold = max(min_thr, min(max_thr, float(score)))
        slider_percent = None

    viewer.current_slider_threshold = float(target_threshold)
    viewer.current_slider_percent = slider_percent
    viewer._notify_cutoff_consumers()

    displayed_count = count_scores_at_or_above(sorted_scores, target_threshold)
    pct_val = (
        slider_percent
        if slider_percent is not None
        else score_threshold_to_percent(target_threshold, n_nodes, sorted_scores, qualified_count=displayed_count)
    )
    pct_str = _format_percent(pct_val) if theoretical_max_edges(n_nodes) > 0 else "N/A"
    eff_label = "ON" if viewer.effective_cutoff else "OFF"
    msg = (
        f"Cutoff set to {_format_score(target_threshold, min_thr, max_thr)} "
        f"({pct_str} of pairs, {displayed_count:,} / {len(sorted_scores):,} edges; "
        f"Effective Cutoff: {eff_label})."
    )
    _succeed(viewer, msg)


def run(viewer, args):
    args = list(args or ())
    if not args:
        _run_status(viewer)
        return

    head = str(args[0]).lower()
    if head in _HELP_WORDS:
        Command_Engine.print_help(viewer, USAGE, report_message=False)
        Command_Engine.command_succeeded(viewer, "Help information printed to the terminal.")
        return

    if head == "status":
        if len(args) > 1:
            _fail(viewer, f"Error: Unexpected argument '{args[1]}' for 'cutoff status'.", usage="cutoff status")
            return
        _run_status(viewer)
        return

    if head == "reset":
        Command_Engine.run_reset_shortcut(viewer, args, ("cutoff",), command_name="cutoff")
        return

    if head == "effective":
        _run_effective(viewer, args)
        return

    # Support optional space before '%', e.g. 'cutoff 10 %' as well as 'cutoff 10%'.
    if len(args) == 2 and str(args[1]).strip() == "%":
        raw_text = str(args[0]).strip() + "%"
    elif len(args) == 1:
        raw_text = str(args[0]).strip()
    else:
        _fail(
            viewer,
            f"Error: Unexpected argument '{args[1]}' for 'cutoff'.",
            usage="cutoff [<score|percent%> | effective on|off | status | reset]",
        )
        return

    _run_set(viewer, raw_text)
