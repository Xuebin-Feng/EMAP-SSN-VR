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

"""Not available in the VR viewer: the interactive edge cutoff slider needs the desktop viewer.

Running it explains why and what to use instead, rather than crashing.

The main program's built-in ``cutoff`` command (alias ``threshold``) drives the
desktop viewer's bottom cutoff slider and Effective Cutoff switch through
``desktop.Viewer_Widgets`` (which reaches PySide6). The headless VR viewer has
no cutoff slider and sends the cache's edge list once during the initial binary
handshake.
"""

import Command_Engine

OVERRIDE_REASON = (
    "the desktop edge cutoff slider and Effective Cutoff switch do not exist in the headless VR viewer"
)

MESSAGE = """cutoff is not available in the VR viewer.

Why:
  Upstream's 'cutoff' (alias 'threshold') controls the desktop 2D viewer's
  bottom similarity cutoff slider and Effective Cutoff switch. The VR viewer is
  headless: rendered and full edge lists are sent to the headset once during
  the initial binary handshake, and there is no interactive cutoff slider here.

What to use instead:
  - Open the network in the desktop EMAP-SSN viewer to explore interactive edge
    cutoff filtering.
  - Adjust edge filtering (Similarity Threshold / Top Edge %) in EMAP-SSN VR
    Configuration before generating a 3D layout cache.
"""


def run(viewer, args):
    if args and args[0].lower() in ("help", "-h", "--help"):
        Command_Engine.print_help(viewer, MESSAGE, report_message=False)
        Command_Engine.command_succeeded(viewer, "Help information printed to the terminal.")
        return
    Command_Engine.print_help(viewer, MESSAGE)
    Command_Engine.command_failed(viewer, "cutoff is not available in the VR viewer.")
