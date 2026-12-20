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

"""Repack 3D connected SSN components into a compact voxel volume in the VR viewer.

Stops any active live 3D simulation first, packs active connected components
(respecting Effective Cutoff) using ``Layout_Engine_SSN.pack_components_to_voxels``,
streams updated 3D positions to Protocol v2 clients, and records 1 undo step.
"""

import Command_Engine
import Live_Sim_3D_VR
import Settings_VR as cfg
from desktop.Command_Metadata import entry
from desktop.Viewer_State import format_cutoff_summary, knn_topology_layout

CATALOG_ENTRY = entry(
    "Repack 3D connected SSN components into a compact voxel volume (repack [square|circle])."
)

OVERRIDE_REASON = (
    "packs 3D SSN components into a voxel grid via Qt-free Live_Sim_3D_VR and streams Protocol v2 updates"
)

_HELP_WORDS = frozenset({"help", "-h", "--help", "-?"})
_GEOMETRIES = {
    "square": "Square",
    "cube": "Square",
    "circle": "Circle",
    "sphere": "Circle",
    "ball": "Circle",
}

USAGE = """Repack (3D Voxel Component Packing)
===================================
Usage:
  repack
  repack [square|circle]
  repack help

Description:
  Stops any running live 3D SSN simulation and packs connected components into
  a compact 3D voxel grid (SSN mode only; UMAP/PaCMAP layouts are refused).
  Omit the geometry to use the cache's saved PACKING_GEOMETRY, or pass 'square'
  (cube envelope) or 'circle' (spherical envelope) explicitly. Respects
  Effective Cutoff and records 1 undo step when coordinates change.

Examples:
  repack
  repack square
  repack circle
"""


def _fail(viewer, message, *, usage=None):
    full = f"{message}\nUsage: {usage}" if usage else message
    Command_Engine.command_failed(viewer, message)
    Command_Engine.print_help(viewer, full, report_message=False)


def _succeed(viewer, message):
    Command_Engine.print_help(viewer, message, report_message=False)
    Command_Engine.command_succeeded(viewer, message)


def run(viewer, args):
    args = list(args or ())
    geometry = None

    if args:
        head = str(args[0]).lower()
        if head in _HELP_WORDS:
            Command_Engine.print_help(viewer, USAGE, report_message=False)
            Command_Engine.command_succeeded(viewer, "Help information printed to the terminal.")
            return
        if len(args) > 1:
            _fail(
                viewer,
                f"Error: Unexpected argument '{args[1]}' for 'repack'.",
                usage="repack [square|circle]",
            )
            return
        geometry = _GEOMETRIES.get(head)
        if geometry is None:
            _fail(
                viewer,
                f"Error: Unknown packing geometry '{args[0]}'. Supported geometries: square, circle.",
                usage="repack [square|circle]",
            )
            return

    if knn_topology_layout(cfg):
        viewer.push_status(status_text="Repack: SSN mode only")
        _fail(viewer, "Error: Repack layout is available in SSN mode only (not UMAP/PaCMAP layouts).")
        return

    result = Live_Sim_3D_VR.repack_3d(viewer, geometry=geometry)
    if result.error:
        viewer.push_status(status_text=f"Error: {result.error[:90]}")
        _fail(viewer, f"Error: {result.error}")
        return

    if not result.changed:
        _succeed(viewer, f"Layout is already packed ({result.geometry}).")
        return

    if result.cutoff_metadata is not None:
        summary = format_cutoff_summary(result.cutoff_metadata)
        _succeed(viewer, f"Repacked 3D layout ({result.geometry}; {summary}).")
    else:
        _succeed(viewer, f"Repacked 3D layout ({result.geometry}).")
