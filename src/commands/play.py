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

"""Run, inspect, or stop Qt-free live 3D SSN physics simulation in the VR viewer.

Streams live 3D node positions (``POSITIONS_F32``) and HUD telemetry
(``STATUS_JSON``) to Protocol v2 VR clients at ~30-60 Hz while respecting
``effective_cutoff`` and interactive 3D pinned-node grabbing.
"""

import math

import Command_Engine
import Live_Sim_3D_VR
import Settings_VR as cfg
from desktop.Command_Metadata import entry
from desktop.Viewer_State import capture_cutoff_snapshot, knn_topology_layout

CATALOG_ENTRY = entry(
    "Run, inspect, or stop live 3D SSN physics simulation (SSN mode only)."
)

OVERRIDE_REASON = (
    "drives the VR viewer's Qt-free 3D live SSN physics simulator and Protocol v2 streaming"
)

_HELP_WORDS = frozenset({"help", "-h", "--help", "-?"})

USAGE = f"""Play (Live 3D SSN Physics Simulation)
=====================================
Usage:
  play
  play stop
  play until <rmsd> [max_steps]
  play <steps>
  play status
  play help

Description:
  Controls Qt-free 3D force-directed SSN physics simulation (SSN mode only;
  UMAP/PaCMAP layouts are refused). Connected Protocol v2 headsets receive live
  3D coordinates and RMSD telemetry in real time, and grabbed nodes stay pinned
  while connected neighbors respond elastically.

  play
      Starts continuous live 3D SSN physics in the background and returns
      immediately.
  play stop
      Stops continuous or target-driven 3D simulation, prints final RMSD,
      records 1 undo step, and broadcasts final coordinates.
  play until <rmsd> [max_steps]
      Runs 3D physics until the rolling moving-average RMSD falls below <rmsd>
      (positive finite number, e.g. 1e-3 or 1e-4) or [max_steps] iterations
      complete (default cap: {Live_Sim_3D_VR.DEFAULT_PLAY_UNTIL_MAX_STEPS}).
  play <steps>
      Runs 3D physics for an exact positive integer number of steps and records
      1 undo step.
  play status
      Reports whether live 3D simulation is running or idle, step count,
      rolling RMSD, active cutoff state, and compute device.

Examples:
  play
  play until 1e-3
  play until 1e-4 5000
  play 200
  play status
  play stop
"""


def _fail(viewer, message, *, usage=None):
    full = f"{message}\nUsage: {usage}" if usage else message
    Command_Engine.command_failed(viewer, message)
    Command_Engine.print_help(viewer, full, report_message=False)


def _succeed(viewer, message):
    Command_Engine.print_help(viewer, message, report_message=False)
    Command_Engine.command_succeeded(viewer, message)


def _parse_positive_int(token):
    text = str(token).strip()
    if not text or not text.lstrip("+").isdigit():
        return None
    try:
        value = int(text, 10)
    except ValueError:
        return None
    return value if value >= 1 else None


def _parse_positive_float(token):
    try:
        value = float(str(token).strip())
    except ValueError:
        return None
    if not math.isfinite(value) or value <= 0.0:
        return None
    return value


def _format_summary(summary, *, prefix="Live 3D SSN simulation"):
    if summary.steps <= 0 or summary.avg_rmsd is None:
        return f"{prefix} stopped before any step completed."
    rmsd_str = Live_Sim_3D_VR.format_rmsd(summary.avg_rmsd)
    if summary.stop_reason == "converged":
        return (
            f"{prefix} converged after {summary.steps:,} steps ({summary.elapsed:.2f} s); "
            f"moving-average RMSD ({summary.rmsd_window}-step): {rmsd_str}."
        )
    if summary.stop_reason == "max_steps":
        return (
            f"{prefix} completed {summary.steps:,} steps ({summary.elapsed:.2f} s); "
            f"moving-average RMSD ({summary.rmsd_window}-step): {rmsd_str}."
        )
    return (
        f"{prefix} stopped after {summary.steps:,} steps ({summary.elapsed:.2f} s); "
        f"final moving-average RMSD ({summary.rmsd_window}-step): {rmsd_str}."
    )


def _run_status(viewer, args):
    if len(args) > 1:
        _fail(viewer, f"Error: Unexpected argument '{args[1]}' for 'play status'.", usage="play status")
        return
    sim = getattr(viewer, "live_sim", None)
    snap = capture_cutoff_snapshot(viewer)
    cutoff_state = (
        f"Effective Cutoff: ON ({snap.effective_edge_count:,} / {snap.loaded_edge_count:,} edges)"
        if snap.active
        else f"Effective Cutoff: OFF ({snap.loaded_edge_count:,} edges)"
    )
    if sim is None:
        _succeed(viewer, f"Live 3D SSN simulation: idle. {cutoff_state}.")
        return
    st = sim.status_snapshot()
    state_label = f"running ({st['mode']})" if st["running"] else "idle"
    rmsd_part = (
        f", RMSD ({st['rmsd_window']}-step): {Live_Sim_3D_VR.format_rmsd(st['avg_rmsd'])}"
        if st["avg_rmsd"] is not None
        else ""
    )
    msg = (
        f"Live 3D SSN simulation: {state_label} | steps: {st['steps']:,}{rmsd_part} "
        f"| device: {st['device_spec']} | {cutoff_state}."
    )
    _succeed(viewer, msg)


def _run_stop(viewer, args):
    if len(args) > 1:
        _fail(viewer, f"Error: Unexpected argument '{args[1]}' for 'play stop'.", usage="play stop")
        return
    sim = getattr(viewer, "live_sim", None)
    if sim is None or not sim.running:
        viewer.push_status(playing=False)
        _succeed(viewer, "No live SSN simulation is running.")
        return
    summary = sim.stop(push_undo=True)
    if summary is None:
        _succeed(viewer, "No live SSN simulation is running.")
        return
    if summary.error:
        _fail(viewer, f"Error: {summary.error}")
        return
    _succeed(viewer, _format_summary(summary))


def _run_start(viewer):
    if knn_topology_layout(cfg):
        viewer.push_status(playing=False, status_text="SSN mode only")
        _fail(viewer, "Error: Live SSN simulation is available in SSN mode only (not UMAP/PaCMAP layouts).")
        return
    sim = viewer.get_live_sim()
    if sim.running:
        _succeed(viewer, "Live SSN simulation is already running.")
        return
    ok, msg = sim.start()
    if not ok:
        viewer.push_status(playing=False, status_text=msg[:100])
        _fail(viewer, f"Error: {msg}")
        return
    _succeed(viewer, msg)


def _run_target(viewer, *, target_rmsd, max_steps):
    if knn_topology_layout(cfg):
        viewer.push_status(playing=False, status_text="SSN mode only")
        _fail(viewer, "Error: Live SSN simulation is available in SSN mode only (not UMAP/PaCMAP layouts).")
        return
    sim = viewer.get_live_sim()
    summary = sim.run_target(target_rmsd=target_rmsd, max_steps=max_steps)
    if summary.error:
        _fail(viewer, f"Error: {summary.error}")
        return
    msg = _format_summary(summary)
    if summary.stop_reason == "stopped":
        Command_Engine.print_help(viewer, msg, report_message=False)
        Command_Engine.command_cancelled(viewer, msg)
        return
    _succeed(viewer, msg)


def run(viewer, args):
    args = list(args or ())
    if not args:
        _run_start(viewer)
        return

    head = str(args[0]).lower()
    if head in _HELP_WORDS:
        Command_Engine.print_help(viewer, USAGE, report_message=False)
        Command_Engine.command_succeeded(viewer, "Help information printed to the terminal.")
        return

    if head == "stop":
        _run_stop(viewer, args)
        return

    if head == "status":
        _run_status(viewer, args)
        return

    if head == "until":
        if len(args) < 2:
            _fail(
                viewer,
                "Error: 'play until' requires a target RMSD threshold (e.g. 'play until 1e-3').",
                usage="play until <rmsd> [max_steps]",
            )
            return
        if len(args) > 3:
            _fail(
                viewer,
                f"Error: Unexpected argument '{args[3]}' for 'play until'.",
                usage="play until <rmsd> [max_steps]",
            )
            return
        target_rmsd = _parse_positive_float(args[1])
        if target_rmsd is None:
            _fail(
                viewer,
                f"Error: Invalid target RMSD '{args[1]}'. Provide a positive finite number (e.g. 1e-3).",
                usage="play until <rmsd> [max_steps]",
            )
            return
        max_steps = Live_Sim_3D_VR.DEFAULT_PLAY_UNTIL_MAX_STEPS
        if len(args) == 3:
            parsed_cap = _parse_positive_int(args[2])
            if parsed_cap is None:
                _fail(
                    viewer,
                    f"Error: Invalid max_steps '{args[2]}'. Provide a positive integer.",
                    usage="play until <rmsd> [max_steps]",
                )
                return
            max_steps = parsed_cap
        _run_target(viewer, target_rmsd=target_rmsd, max_steps=max_steps)
        return

    if len(args) > 1:
        _fail(
            viewer,
            f"Error: Unexpected argument '{args[1]}' for 'play'.",
            usage="play [stop | status | until <rmsd> [max_steps] | <steps>]",
        )
        return

    steps = _parse_positive_int(args[0])
    if steps is None:
        _fail(
            viewer,
            f"Error: Invalid play argument '{args[0]}'. Use 'play', 'play stop', 'play status', "
            "'play until <rmsd> [max_steps]', or 'play <steps>'.",
            usage="play [stop | status | until <rmsd> [max_steps] | <steps>]",
        )
        return
    _run_target(viewer, target_rmsd=None, max_steps=steps)
