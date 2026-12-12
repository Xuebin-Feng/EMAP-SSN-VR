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

"""Not available in the VR viewer: live 2D SSN physics simulation needs the desktop viewer.

Running it explains why and what to use instead, rather than crashing.

The main program's built-in ``play`` command drives real-time and target-driven
2D SSN physics through ``desktop.Viewer_Live_Sim`` (which reaches PySide6) and
mutates 2D coordinates on ``pos[:, :2]``. The VR viewer is headless and three-
dimensional: node positions are sent to the headset once during the initial
binary handshake rather than streamed continuously, and there is no live 2D
simulator here.
"""

import Command_Engine

OVERRIDE_REASON = (
    "live 2D SSN physics simulation does not exist in the 3D headless VR viewer"
)

MESSAGE = """play is not available in the VR viewer.

Why:
  Upstream's 'play' controls the desktop 2D viewer's live and target-driven
  SSN physics simulation ('play', 'play stop', 'play until <rmsd>', 'play
  <steps>'). The VR viewer is headless and three-dimensional: node positions
  are sent to the headset once during the initial binary handshake, and there
  is no live 2D physics simulator here.

What to use instead:
  - Open the network in the desktop EMAP-SSN viewer to run live 2D physics
    refinement.
  - Adjust Simulation & Physics parameters in EMAP-SSN VR Configuration before
    generating a 3D layout cache.
"""


def run(viewer, args):
    if args and args[0].lower() in ("help", "-h", "--help"):
        Command_Engine.print_help(viewer, MESSAGE, report_message=False)
        Command_Engine.command_succeeded(viewer, "Help information printed to the terminal.")
        return
    Command_Engine.print_help(viewer, MESSAGE)
    Command_Engine.command_failed(viewer, "play is not available in the VR viewer.")
