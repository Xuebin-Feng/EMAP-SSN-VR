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

"""Not available in the VR viewer: 2D component repacking needs the desktop viewer.

Running it explains why and what to use instead, rather than crashing.

The main program's built-in ``repack`` command packs connected SSN components
onto a 2D boolean grid through ``desktop.Viewer_Repack`` (which reaches
PySide6). That leaves 3D coordinates inconsistent, and the VR protocol sends
node positions once during the initial binary handshake rather than streaming
updated layouts to the headset.
"""

import Command_Engine

OVERRIDE_REASON = (
    "2D boolean-grid component repacking does not exist in the 3D headless VR viewer"
)

MESSAGE = """repack is not available in the VR viewer.

Why:
  Upstream's 'repack' packs connected SSN components onto a 2D boolean grid
  ('repack [square|circle]'). The VR viewer is headless and three-dimensional:
  node positions are sent to the headset once during the initial binary
  handshake, and 2D grid repacking cannot repack a 3D layout.

What to use instead:
  - Open the network in the desktop EMAP-SSN viewer to repack 2D components.
  - Adjust Packing Geometry and Simulation & Physics parameters in EMAP-SSN VR
    Configuration before generating a 3D layout cache.
"""


def run(viewer, args):
    if args and args[0].lower() in ("help", "-h", "--help"):
        Command_Engine.print_help(viewer, MESSAGE, report_message=False)
        Command_Engine.command_succeeded(viewer, "Help information printed to the terminal.")
        return
    Command_Engine.print_help(viewer, MESSAGE)
    Command_Engine.command_failed(viewer, "repack is not available in the VR viewer.")
