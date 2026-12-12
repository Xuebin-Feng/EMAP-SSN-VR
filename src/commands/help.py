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

"""List the available commands, or describe one.

The terminal banner has always told users to type ``help``, but no such
command existed, so it printed "Unknown command: help".

Descriptions are read from the main program's ``desktop/Command_Metadata.py``
rather than duplicated here, so VR help text cannot drift from the desktop
viewer's. That module is descriptive only and imports no handlers and no Qt.

The main program has a ``help`` command of its own: it lists the desktop Viewer's
commands and shows one command's help by running that command's own ``help``. This
one describes the VR viewer's commands instead (the ones VR replaces say so, and
the terminal's own words, exit and quit, are listed), reading each description
without running any command.

OVERRIDE_REASON is read by Command_Compatibility_VR, which would otherwise take this
override for a redundant one: the main program's module loads in this process, and
lists what this viewer does not have.
"""

import ast
import os

import Command_Declarations
import Command_Engine
from desktop.Command_Metadata import entry

# What `help` says of this command (read from the source, without importing it).
CATALOG_ENTRY = entry('List the available commands, or describe one.')

OVERRIDE_REASON = "it lists and describes the VR viewer's commands, which differ from the desktop Viewer's"

try:
    from desktop.Command_Metadata import (
        COMMAND_METADATA,
        alias_map,
        core_command_names,
        declarations,
        get_command_metadata,
    )
except Exception:  # pragma: no cover - only if the parent checkout is broken
    COMMAND_METADATA = {}

    def alias_map():
        return None

    def core_command_names():
        return ()

    def declarations(name):
        return None

    def get_command_metadata(name):
        raise KeyError(name)


TERMINAL_COMMANDS = Command_Engine.TERMINAL_COMMANDS


def _available_commands():
    """Every available command (VR overrides, built-in core commands, and upstream plugins), and whether VR overrides it.

    ``commands.__path__`` holds this package's directory followed by the main
    program's ``src/commands``, while built-in core commands live in
    ``src/Core_Commands.py``. The same precedence the dispatcher uses is
    reproduced here. The terminal's own words are listed as VR's.
    """
    import commands

    local_dir = os.path.dirname(os.path.abspath(__file__))
    found = {}
    local_scanned = False
    for entry in commands.__path__:
        try:
            names = sorted(os.listdir(entry))
        except OSError:
            continue
        is_local = os.path.abspath(entry) == local_dir
        for filename in names:
            if not filename.endswith(".py") or filename.startswith("_"):
                continue
            name = filename[:-3]
            # First path entry wins, matching dispatch resolution.
            found.setdefault(name, is_local)
        if is_local:
            local_scanned = True
            for name in core_command_names():
                found.setdefault(name, False)
    if not local_scanned:
        for name in core_command_names():
            found.setdefault(name, False)
    for name in TERMINAL_COMMANDS:
        found.setdefault(name, True)
    return found


def _local_docstring(name):
    """First line of a local command module's docstring, read without importing.

    Parsing the source keeps `help` cheap and side-effect free: listing every
    command must not execute any of them.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (OSError, SyntaxError, ValueError):
        return ""
    doc = ast.get_docstring(tree)
    if not doc:
        return ""
    first = doc.strip().splitlines()[0].strip()
    return first


def _local_summary(name):
    """A VR command's own one-liner: its CATALOG_ENTRY's summary, else its docstring's first line.

    The entry is read from the module's source by the main program's reader, which
    looks in this folder first, so a command declares it here as the main program's do.
    """
    declared = declarations(name)
    entry = getattr(declared, "catalog_entry", None)
    if entry and entry.get("summary"):
        return entry["summary"]
    return _local_docstring(name)


def _summary(name, is_local=False):
    """Describe a command, preferring the local override's own words.

    A VR command that shadows an upstream one usually does something
    different - `agent`, `esmfold` and `zoom` explain why they are desktop-only,
    and `print` why figures are not available yet - so showing the upstream
    one-liner for them would actively mislead.
    """
    if name in TERMINAL_COMMANDS:
        return TERMINAL_COMMANDS[name]
    if is_local:
        local = _local_summary(name)
        if local:
            return local
    try:
        return get_command_metadata(name)["summary"]
    except Exception:
        return ""


def _aliases_of(name):
    """The aliases the command declares (ALIASES in its module, main's or VR's), which the listing shows beside it."""
    try:
        return alias_map().by_command.get(name, ())
    except Exception:
        return ()


def _label(name):
    aliases = _aliases_of(name)
    return f"{name} ({', '.join(aliases)})" if aliases else name


def _describe(name, is_local=False):
    lines = [_label(name)]
    if name in TERMINAL_COMMANDS:
        lines.append(f"  {TERMINAL_COMMANDS[name]}")
        return "\n".join(lines)
    if is_local:
        # A local override's own summary beats upstream's description, which
        # may describe behaviour this command deliberately does not have.
        local = _local_summary(name)
        if local:
            lines.append(f"  {local}")
            lines.append("")
            lines.append("  (VR-specific implementation)")
            if name != "help":
                # Its usage may differ from the desktop viewer's, so point at
                # the command's own help rather than upstream's argument list.
                lines.append(f"  Run '{name} help' for its usage in this viewer.")
            return "\n".join(lines)
    try:
        metadata = get_command_metadata(name)
    except Exception:
        lines.append("  (no description available)")
        return "\n".join(lines)

    lines.append(f"  {metadata['summary']}")
    arguments = metadata.get("arguments") or []
    if arguments:
        lines.append("")
        lines.append("  Arguments:")
        for item in arguments:
            lines.append(f"    {item['name']}")
            lines.append(f"      {item['description']}")
            choices = item.get("choices") or []
            if choices:
                rendered = []
                for choice in choices:
                    aliases = choice.get("aliases") or []
                    rendered.append(
                        choice["value"] + (f" ({', '.join(aliases)})" if aliases else "")
                    )
                lines.append(f"      Choices: {', '.join(rendered)}")
    return "\n".join(lines)


def run(viewer, args):
    # -h and --help ask for help, which bare `help` already gives.
    if args and args[0].lower() in ("-h", "--help"):
        args = args[1:]
    if args:
        name = args[0].lower().lstrip("-")
        if name.startswith("vr_"):
            name = name[3:]
        name = Command_Declarations.canonical_command(name)
        available = _available_commands()
        if name not in available and name not in COMMAND_METADATA:
            Command_Engine.print_help(
                viewer, f"Unknown command: {name}. Type 'help' for the full list."
            )
            return
        Command_Engine.print_help(
            viewer, _describe(name, available.get(name, False))
        )
        return

    available = _available_commands()
    if not available:
        Command_Engine.print_help(viewer, "No commands were found.")
        return

    width = max(len(_label(name)) for name in available)
    lines = [
        "EMAP-SSN VR viewer commands",
        "",
        "  Type 'help <command>' for arguments and options.",
        "",
    ]
    for name in sorted(available):
        marker = " " if available[name] else "*"
        summary = _summary(name, available[name])
        lines.append(f"  {marker} {_label(name).ljust(width)}  {summary}")

    lines.append("")
    lines.append(
        "  * = provided by the main EMAP-SSN program; not VR-specific, and may "
        "behave differently"
    )
    lines.append("    outside a desktop viewer.")
    Command_Engine.print_help(viewer, "\n".join(lines))
