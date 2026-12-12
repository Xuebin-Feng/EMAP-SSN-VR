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

"""Not available in the VR viewer: live 2D SSN simulation, repacking and the cutoff slider need the desktop viewer.

Running it explains why and what to use instead, rather than half-running or crashing.

The main program's ``layout`` drives three desktop-only facilities:

* ``layout play`` starts continuous 2D SSN physics through ``desktop.Viewer_Live_Sim``
  (which imports PySide6 lazily, so top-level import probing does not catch it) or
  computes 2D trajectories on ``pos[:, :2]``.
* ``layout repack`` packs connected components on a 2D boolean grid, leaving 3D
  coordinates inconsistent, and the VR protocol sends node positions once during the
  initial binary handshake rather than streaming updated coordinates to the headset.
* ``layout cutoff`` / ``layout threshold`` drives the desktop viewer's bottom cutoff
  slider and Effective Cutoff switch, neither of which exists in the headless VR viewer.

This module shadows it so the user gets one clear explanation instead.
OVERRIDE_REASON is read by Command_Compatibility_VR, which would otherwise consider
this override redundant because upstream's Qt import is lazy and its viewer accesses
are guarded.
"""

import Command_Engine

OVERRIDE_REASON = (
    "live 2D SSN physics, 2D grid repacking, and the desktop cutoff slider do not exist in the 3D headless VR viewer"
)

MESSAGE = """layout is not available in the VR viewer.

Why:
  Upstream's 'layout' controls the desktop 2D viewer's live SSN physics
  simulation ('layout play'), 2D boolean-grid component repacking
  ('layout repack'), and bottom similarity cutoff slider ('layout cutoff' /
  'layout threshold'). The VR viewer is headless and three-dimensional: node
  positions and edges are sent to the headset once during the initial binary
  handshake, and there is no live 2D simulator or cutoff slider here.

What to use instead:
  - Open the network in the desktop EMAP-SSN viewer to run live 2D physics
    refinement, component repacking, or interactive cutoff filtering.
  - Adjust edge filtering (Similarity Threshold / Top Edge %) and Simulation &
    Physics parameters in EMAP-SSN VR Configuration before generating a 3D
    layout cache.
"""


def run(viewer, args):
    Command_Engine.print_help(viewer, MESSAGE)
    Command_Engine.command_failed(viewer, "layout is not available in the VR viewer.")
