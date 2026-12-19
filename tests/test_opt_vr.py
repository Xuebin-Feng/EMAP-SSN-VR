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

"""Regression tests for the VR viewer.

Run from the opt_vr directory:

    ../.venv/Scripts/python.exe -m unittest discover -s tests -t .

These lock in the behaviours that are easy to break silently: the settings
layer's alias resolution and type coercion, sys.path precedence between
opt_vr and the main program, the command package's override/fall-through, the
shared Command_Engine API upstream commands depend on, and the load-only
layout cache consumer.
"""

import io
import json
import os
import pathlib
import shutil
import importlib
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

#: The submodule root; VR_SRC is its module tree, mirroring the main
#: program's project-root/src split.
OPT_VR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VR_SRC = os.path.join(OPT_VR, "src")
if VR_SRC not in sys.path:
    sys.path.insert(0, VR_SRC)

# A neutral settings file keeps these tests independent of whatever the user
# last saved in the project's viewer_settings.json.
from tests.neutral_settings import install as _install_neutral_settings  # noqa: E402

_NEUTRAL = _install_neutral_settings()  # removed when this process exits

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import _bootstrap_vr  # noqa: E402
import Command_Engine  # noqa: E402
import Settings_VR as cfg  # noqa: E402

with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
    import EMAPSSN_Viewer_VR as vr_viewer  # noqa: E402

_bootstrap_vr.install_settings_alias(cfg)

from tests.cache_fixtures import publish_cache, use_inputs  # noqa: E402


def for_name():
    """A figure name that would be written if `print` were not disabled."""
    return "parity_check"


def build_viewer(n_nodes=12, seed=0):
    """A populated HeadlessViewer, with no socket and no VR client process."""
    rng = np.random.default_rng(seed)
    headers = [f"sp|P{index:05d}|PROT{index}_TEST" for index in range(n_nodes)]
    full_headers = [f"{h} Test protein {i}" for i, h in enumerate(headers)]
    metadata = {
        "Length": {
            "type": "number",
            "values": rng.integers(100, 500, n_nodes).astype(np.int32),
        },
    }
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        viewer = vr_viewer.HeadlessViewer(n_nodes, headers, full_headers, metadata)
    viewer.pos = (rng.random((n_nodes, 3)).astype(np.float32) - 0.5) * 50.0
    viewer.original_pos = viewer.pos.copy()
    viewer.edges = np.array(
        [(i, (i + 1) % n_nodes) for i in range(n_nodes)], dtype=np.int32
    )
    viewer.edge_scores = np.ones(len(viewer.edges), dtype=np.float32)
    viewer.selected_indices = []
    return viewer


def run_command(viewer, command_string):
    buffer = io.StringIO()
    with redirect_stdout(buffer), redirect_stderr(buffer):
        viewer.process_command(command_string, record_history=False)
    return buffer.getvalue()


class BootstrapTests(unittest.TestCase):
    def test_opt_vr_precedes_the_main_program_on_sys_path(self):
        """opt_vr/src must win, or every local override is ignored."""
        self.assertIn(_bootstrap_vr.VR_SRC_DIR, sys.path)
        self.assertIn(_bootstrap_vr.SRC_DIR, sys.path)
        # First occurrence is what import resolution actually uses.
        self.assertLess(
            sys.path.index(_bootstrap_vr.VR_SRC_DIR),
            sys.path.index(_bootstrap_vr.SRC_DIR),
        )
        # And it must appear exactly once, or a stale duplicate could shadow it.
        self.assertEqual(sys.path.count(_bootstrap_vr.VR_SRC_DIR), 1)

    def test_command_package_is_bound_at_bootstrap(self):
        """The override mechanism must not be left to resolve lazily."""
        self.assertIn("commands", sys.modules)
        self.assertEqual(
            os.path.abspath(sys.modules["commands"].__path__[0]),
            os.path.abspath(os.path.join(_bootstrap_vr.VR_SRC_DIR, "commands")),
        )

    def _bootstrap_subprocess(self, body):
        """Run `body` in a fresh interpreter and return its CompletedProcess.

        These assertions are about a new process's module cache, which this
        one has already populated by importing _bootstrap_vr at module scope.
        """
        preamble = (
            "import sys, os, importlib" + chr(10)
            + "os.environ.setdefault('MPLBACKEND', 'Agg')" + chr(10)
        )
        return subprocess.run(
            [sys.executable, "-c", preamble + textwrap.dedent(body)],
            capture_output=True, text=True, cwd=OPT_VR,
        )

    def test_late_sys_path_reorder_cannot_steal_the_overrides(self):
        """The hazard this bootstrap exists to prevent, exercised end to end.

        sys.path is global and mutable, and `commands` used to be imported
        only when the user typed their first command. Anything that put the
        parent's src back in front in the meantime silently bound the main
        program's package - no error, just the desktop `zoom` reaching for a
        VisPy canvas this process does not have. Binding `commands` during
        bootstrap puts it in sys.modules, where a later path edit cannot
        reach it.
        """
        result = self._bootstrap_subprocess(f"""
            sys.path.insert(0, {_bootstrap_vr.VR_SRC_DIR!r})
            import _bootstrap_vr
            # Hostile reorder, after the bootstrap has had its say.
            sys.path.insert(0, {_bootstrap_vr.SRC_DIR!r})
            import commands
            print(importlib.import_module("commands.zoom").__file__)
            """)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            os.path.abspath(result.stdout.strip()),
            os.path.abspath(
                os.path.join(_bootstrap_vr.VR_SRC_DIR, "commands", "zoom.py")
            ),
            "a late sys.path reorder swapped the VR overrides for upstream's",
        )

    def test_preimported_upstream_command_package_is_refused(self):
        """Losing the race before bootstrap runs must be loud, not silent."""
        result = self._bootstrap_subprocess(f"""
            sys.path.insert(0, {_bootstrap_vr.SRC_DIR!r})
            import commands
            sys.path.insert(0, {_bootstrap_vr.VR_SRC_DIR!r})
            import _bootstrap_vr
            """)
        self.assertNotEqual(
            result.returncode, 0, "bootstrap accepted a shadowed package"
        )
        self.assertIn("imported before", result.stderr)

    def test_settings_alias_is_registered_for_upstream_modules(self):
        """Importing Settings_VR must be enough to register the alias.

        Upstream modules do `import EMAPSSN_Config as cfg`. If the real one
        loads first it drags PySide6 into this headless process, so the alias
        must not depend on any caller getting its import order right.
        """
        self.assertIs(sys.modules.get("EMAPSSN_Config"), cfg)

    def test_alignment_manager_comes_from_the_main_program(self):
        """The local fork was deleted; a stale copy must not come back."""
        import Alignment_Manager

        self.assertIn("src", Alignment_Manager.__file__)
        self.assertFalse(
            os.path.exists(os.path.join(VR_SRC, "Alignment_Manager.py")),
            "opt_vr must not carry its own Alignment_Manager fork",
        )

    def test_embedding_manager_comes_from_the_main_program(self):
        """The embedding is matched to nodes exactly as the desktop viewer does."""
        import Embedding_Manager

        self.assertIs(vr_viewer.Embedding_Manager, Embedding_Manager)
        self.assertEqual(
            os.path.normcase(os.path.dirname(os.path.abspath(Embedding_Manager.__file__))),
            os.path.normcase(os.path.abspath(_bootstrap_vr.SRC_DIR)),
        )
        self.assertFalse(os.path.exists(os.path.join(VR_SRC, "Embedding_Manager.py")))


class SettingsTests(unittest.TestCase):
    def test_file_paths_resolve_directory_aliases(self):
        """INPUT_HDF5 and friends are stored as "$input_file$/..." strings."""
        values = {
            "INPUT_FILE_DIR": os.path.join("X:", os.sep, "data"),
            "INPUT_HDF5": "$input_file$/Networks_EValues/net.h5",
            "MSA_FILE": "$input_file$/Multiple_Alignments/msa_sparse.h5",
        }
        resolved = cfg._resolve_alias(values["INPUT_HDF5"], values)
        self.assertNotIn("$input_file$", resolved)
        self.assertTrue(resolved.endswith("net.h5"))

    def test_values_are_coerced_to_their_upstream_types(self):
        """viewer_settings.json round-trips through Qt widgets, so ints arrive
        as strings and a null threshold arrives as the text "None"."""
        self.assertEqual(cfg._coerce("NODE_SIZE", "15"), 15)
        self.assertIsInstance(cfg._coerce("NODE_SIZE", "15"), int)
        self.assertEqual(cfg._coerce("EDGE_WIDTH", "1.5"), 1.5)
        self.assertIs(cfg._coerce("UMAP_MODE", "false"), False)
        self.assertIsNone(cfg._coerce("SIMILARITY_THRESHOLD", "None"))
        self.assertEqual(cfg._coerce("TOP_EDGE_PERCENT", "5.0"), 5.0)

    def test_renamed_upstream_key_is_republished(self):
        """The VR code and the VR client still use NEIGHBOR_COLOR."""
        self.assertIn("NEIGHBOR_COLOR", cfg.LEGACY_KEY_SOURCES)
        self.assertEqual(cfg.LEGACY_KEY_SOURCES["NEIGHBOR_COLOR"], "INITIAL_NODE_COLOR")

    def test_no_qt_is_imported(self):
        # Always verify in a clean interpreter that importing the VR bootstrap,
        # settings, viewer, and local command modules never pulls in Qt or VisPy.
        command_dir = os.path.join(VR_SRC, "commands")
        local_commands = sorted(
            name[:-3]
            for name in os.listdir(command_dir)
            if name.endswith(".py") and not name.startswith("_")
        )
        script = textwrap.dedent(
            f"""
            import importlib, os, sys
            os.environ.setdefault("MPLBACKEND", "Agg")
            sys.path.insert(0, {VR_SRC!r})
            import _bootstrap_vr
            import Settings_VR as cfg
            _bootstrap_vr.install_settings_alias(cfg)
            import Command_Engine
            import EMAPSSN_Viewer_VR
            for name in {local_commands!r}:
                importlib.import_module("commands." + name)
            bad = sorted(
                name for name in sys.modules
                if name.startswith("PySide6") or name.startswith("vispy")
            )
            assert not bad, f"Unexpected GUI imports: {{bad}}"
            """
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, cwd=OPT_VR, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        # When running the Qt-free VR test suite without VR Config GUI tests in
        # the same process, also assert the current interpreter stayed Qt-free.
        if not any(
            name == "tests.test_vr_config" or name.startswith("tests.test_vr_config_")
            for name in sys.modules
        ):
            self.assertFalse(any(name.startswith("PySide6") for name in sys.modules))
            self.assertFalse(any(name.startswith("vispy") for name in sys.modules))


class CommandPackageTests(unittest.TestCase):
    def test_local_commands_win_and_upstream_falls_through(self):
        import importlib

        import commands

        self.assertGreaterEqual(len(commands.__path__), 2)

        # `zoom` is overridden here and has no plausible route back to
        # upstream's: it drives a VisPy camera on a canvas this process does
        # not have. Naming a command that could later be handed back to
        # upstream - as `color` and `spectrum` were - makes this test fail for
        # the wrong reason on the day that happens.
        local = importlib.import_module("commands.zoom")
        self.assertIn("opt_vr", local.__file__)

        # And the other half of the contract: something with no local copy must
        # resolve to the main program's.
        shared = importlib.import_module("commands.select")
        self.assertNotIn("opt_vr", shared.__file__)

    def test_every_local_command_exposes_run(self):
        import importlib

        directory = os.path.join(VR_SRC, "commands")
        names = sorted(
            name[:-3]
            for name in os.listdir(directory)
            if name.endswith(".py") and not name.startswith("_")
        )
        self.assertTrue(names)
        for name in names:
            with self.subTest(command=name):
                module = importlib.import_module(f"commands.{name}")
                self.assertTrue(
                    callable(getattr(module, "run", None)),
                    f"commands/{name}.py must expose run(viewer, args)",
                )

    def test_unknown_command_is_reported_as_unknown(self):
        viewer = build_viewer()
        self.assertIn("Unknown command", run_command(viewer, "definitelynotacommand"))

    def test_help_lists_commands(self):
        viewer = build_viewer()
        output = run_command(viewer, "help")
        self.assertIn("EMAP-SSN VR viewer commands", output)
        self.assertIn("color", output)

    def test_help_prefers_a_local_override_description(self):
        """A shadowed command must not advertise upstream's behaviour."""
        viewer = build_viewer()
        output = run_command(viewer, "help zoom")
        self.assertIn("headset", output.lower())
        self.assertNotIn("canvas aspect ratio", output)

    def test_help_accepts_a_help_flag(self):
        viewer = build_viewer()
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                output = run_command(viewer, f"help {flag}")
                self.assertIn("EMAP-SSN VR viewer commands", output)
                self.assertNotIn("Unknown command", output)

    def test_help_lists_and_describes_the_terminal_words(self):
        viewer = build_viewer()
        output = run_command(viewer, "help")
        self.assertRegex(output, r"(?m)^ +exit +Shut the viewer down")
        self.assertRegex(output, r"(?m)^ +quit +Same as exit")
        self.assertIn("Shut the viewer down", run_command(viewer, "help exit"))
        self.assertNotIn("Unknown command", run_command(viewer, "help quit"))

    def test_help_describes_local_commands_in_user_words(self):
        viewer = build_viewer()
        export_help = run_command(viewer, "help export")
        self.assertIn("Export sequence subsets", export_help)
        self.assertNotIn("headlessness", export_help)
        meta_help = run_command(viewer, "help meta")
        self.assertIn("Upload, download or delete", meta_help)
        self.assertNotIn("sharing the desktop viewer", meta_help)

    def test_export_accepts_every_help_spelling(self):
        viewer = build_viewer()
        for flag in ("help", "-h", "-?", "--help"):
            with self.subTest(flag=flag):
                output = run_command(viewer, f"export {flag}")
                self.assertIn("FASTA Export Tool", output)
                self.assertNotIn("Unrecognized export target", output)


class AliasTests(unittest.TestCase):
    """A command's declared aliases (ALIASES in its module) run it in the VR viewer too, and `help` shows them."""

    PLUGIN = chr(10).join([
        "ALIASES = ('zzvralias',)",
        "from desktop.Command_Metadata import entry",
        "CATALOG_ENTRY = entry('Prints a marker.')",
        "def run(viewer, args):",
        "    print('zzvr ran', args)",
        "",
    ])

    def setUp(self):
        import commands

        self.folder = tempfile.mkdtemp(prefix="emapssn-vr-alias-")
        pathlib.Path(self.folder, "zzvr_plain.py").write_text(self.PLUGIN, encoding="utf-8")
        commands.__path__.append(self.folder)
        importlib.invalidate_caches()

        def remove():
            commands.__path__.remove(self.folder)
            sys.modules.pop("commands.zzvr_plain", None)
            shutil.rmtree(self.folder, ignore_errors=True)

        self.addCleanup(remove)
        self.viewer = build_viewer()

    def test_a_typed_alias_runs_the_command(self):
        for typed in ("zzvr_plain a b", "zzvralias a b", "ZZVRALIAS a b", "vr_zzvralias a b"):
            with self.subTest(typed=typed):
                self.assertIn("zzvr ran ['a', 'b']", run_command(self.viewer, typed))

    def test_the_history_keeps_what_was_typed(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            self.viewer.process_command("zzvralias x", record_history=True)
        self.assertEqual(self.viewer.command_history[-1], "zzvralias x")
        # The line also reached the history file, which is in a temporary folder.
        with open(self.viewer.history_file, encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines()[-1], "zzvralias x")

    def test_an_unknown_word_still_fails_as_typed(self):
        self.assertIn("Unknown command: zzvrnone", run_command(self.viewer, "zzvrnone"))

    def test_help_lists_the_aliases_beside_the_command_and_describes_it_by_either_name(self):
        self.assertIn("zzvr_plain (zzvralias)", run_command(self.viewer, "help"))
        for name in ("zzvr_plain", "zzvralias"):
            with self.subTest(name=name):
                described = run_command(self.viewer, f"help {name}")
                self.assertIn("zzvr_plain (zzvralias)", described)
                self.assertNotIn("Unknown command", described)


class CommandEngineAPITests(unittest.TestCase):
    """The surface upstream commands call unconditionally."""

    def test_outcome_reporting_is_a_safe_no_op(self):
        viewer = build_viewer()
        self.assertIsNone(Command_Engine.command_succeeded(viewer, "done"))
        self.assertIsNone(Command_Engine.command_failed(viewer, "nope"))
        self.assertIsNone(Command_Engine.command_cancelled(viewer, "stopped"))
        self.assertIsNone(Command_Engine.command_artifact(viewer, "file.txt"))

    def test_print_help_accepts_upstream_keywords_and_prints_all_lines(self):
        viewer = build_viewer()
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            Command_Engine.print_help(viewer, "line one\nline two")
        printed = buffer.getvalue()
        self.assertIn("line one", printed)
        self.assertIn("line two", printed)

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            Command_Engine.print_help(
                viewer, "shown", terminal_msg="override", report_message=False
            )
        self.assertIn("override", buffer.getvalue())

    def test_get_selected_mask(self):
        viewer = build_viewer()
        viewer.selected_indices = [1, 3, 5]
        mask = Command_Engine.get_selected_mask(viewer)
        self.assertEqual(mask.dtype, np.dtype(bool))
        self.assertEqual(sorted(np.flatnonzero(mask).tolist()), [1, 3, 5])

    def test_get_selected_mask_ignores_out_of_range_indices(self):
        viewer = build_viewer(n_nodes=4)
        viewer.selected_indices = [0, 99, -1, "bad"]
        mask = Command_Engine.get_selected_mask(viewer)
        self.assertEqual(np.flatnonzero(mask).tolist(), [0])

    def test_get_alignment_mapping_shape(self):
        viewer = build_viewer()
        mapping, valid = Command_Engine.get_alignment_mapping(viewer)
        self.assertEqual(mapping.shape, (viewer.n_nodes,))
        self.assertEqual(valid.ndim, 1)

    def test_get_embedding_mapping_matches_the_main_programs(self):
        upstream = Command_Engine._upstream
        viewer = build_viewer(n_nodes=4)
        embedded = SimpleNamespace(source=object(), viewer_to_emb=np.array([2, -1, 0, -1]))
        for embedding in (viewer.embedding, None, embedded,
                          SimpleNamespace(source=None, viewer_to_emb=np.array([0, 1, 2, 3])),
                          SimpleNamespace(source=object(), viewer_to_emb=np.array([0, 1]))):
            with self.subTest(embedding=embedding):
                viewer.embedding = embedding
                ours = Command_Engine.get_embedding_mapping(viewer)
                theirs = upstream.get_embedding_mapping(viewer)
                self.assertEqual(ours[0].tolist(), theirs[0].tolist())
                self.assertEqual(ours[1].tolist(), theirs[1].tolist())
        viewer.embedding = embedded
        self.assertEqual(Command_Engine.get_embedding_mapping(viewer)[1].tolist(), [0, 2])

    def test_require_embedding_refuses_through_this_dispatcher_and_terminal(self):
        viewer = build_viewer(n_nodes=4)  # no embedding file is configured
        record = {"status": None}
        token = Command_Engine._DISPATCH.set(record)
        try:
            with redirect_stdout(io.StringIO()) as output:
                self.assertIsNone(Command_Engine.require_embedding(viewer))
        finally:
            Command_Engine._DISPATCH.reset(token)
        self.assertEqual(record["status"], "failed")
        self.assertIn("Error: No embedding loaded in the viewer.", output.getvalue())
        self.assertIs(
            Command_Engine.embedding_unavailable_message,
            Command_Engine._upstream.embedding_unavailable_message,
        )
        viewer.embedding = SimpleNamespace(source=object(), viewer_to_emb=np.array([0, -1, -1, -1]))
        self.assertIs(Command_Engine.require_embedding(viewer), viewer.embedding)

    def test_selection_token_in_expressions(self):
        viewer = build_viewer()
        viewer.selected_indices = [2, 4, 6]
        mapping, valid = Command_Engine.get_alignment_mapping(viewer)
        mask = Command_Engine.parse_advanced_expression(
            "$sele$", mapping, valid, viewer.full_headers,
            selection_mask=Command_Engine.get_selected_mask(viewer),
        )
        self.assertEqual(sorted(np.flatnonzero(mask).tolist()), [2, 4, 6])

        negated = Command_Engine.parse_advanced_expression(
            "!$sele$", mapping, valid, viewer.full_headers,
            selection_mask=Command_Engine.get_selected_mask(viewer),
        )
        self.assertEqual(int(negated.sum()), viewer.n_nodes - 3)

    def test_no_command_spills_the_selection_to_disk(self):
        """$sele$ must resolve in memory.

        Seven commands used to write every selected header to
        HEADER_LIST_DIR/_sele.txt and read it back as @_sele.txt@, which wrote
        into the user's shared header-list directory on every invocation.
        """
        import Settings_VR as settings

        original = getattr(settings, "HEADER_LIST_DIR", None)
        with tempfile.TemporaryDirectory() as folder:
            settings.HEADER_LIST_DIR = folder
            try:
                for command in (
                    "style red $sele$",
                    "hide $sele$",
                    "spectrum $sele$ prop:Length",
                    "group $sele$ g1",
                    "select $sele$",
                ):
                    viewer = build_viewer()
                    viewer.selected_indices = [1, 2, 3]
                    run_command(viewer, command)
                    self.assertEqual(
                        os.listdir(folder), [],
                        f"'{command}' wrote into the header-list directory",
                    )
            finally:
                if original is not None:
                    settings.HEADER_LIST_DIR = original

    def test_selection_token_targets_exactly_the_selection(self):
        viewer = build_viewer()
        viewer.selected_indices = [0, 1]
        run_command(viewer, "style red $sele$")
        red = np.all(
            np.isclose(viewer.current_colors[:, :3], [1.0, 0.0, 0.0]), axis=1
        )
        self.assertEqual(sorted(np.flatnonzero(red).tolist()), [0, 1])

    def test_selection_grammar_is_upstream_not_a_fork(self):
        """The whole grammar must be the main program's objects, not copies.

        opt_vr used to adopt the classifier while keeping a local
        regex-rewrite-and-eval evaluator. The two disagreed: `(RHK)71` and
        `K(-1)` classified as valid and then failed to evaluate, `#Kinase#`
        matched case-sensitively, and a misspelled label selected nothing
        instead of naming the labels that exist. Identity - not merely equal
        behaviour - is asserted so a future edit cannot quietly re-fork one
        predicate and leave the rest shared.
        """
        upstream = Command_Engine._upstream_engine()
        for name in (
            "classify_selection_expression",
            "parse_selection_expression",
            "evaluate_selection_expression",
            "parse_advanced_expression",
            "resolve_label_target",
            "evaluate_string_mask",
            "evaluate_file_mask",
            "evaluate_label_mask",
            "evaluate_aa_mask",
            "evaluate_aa_group_mask",
            "evaluate_metadata_mask",
            "SelectionExpressionError",
            "SelectionContextError",
            "SelectionClassificationKind",
        ):
            with self.subTest(name=name):
                self.assertIs(
                    getattr(Command_Engine, name),
                    getattr(upstream, name),
                    f"Command_Engine.{name} is a local fork of the main program's",
                )

    def test_empty_selection_yields_an_empty_mask(self):
        viewer = build_viewer()
        viewer.selected_indices = []
        mapping, valid = Command_Engine.get_alignment_mapping(viewer)
        mask = Command_Engine.parse_advanced_expression(
            "$sele$",
            mapping,
            valid,
            viewer.full_headers,
            selection_mask=Command_Engine.get_selected_mask(viewer),
        )
        self.assertEqual(int(mask.sum()), 0)

    def test_omitting_the_selection_mask_is_an_error(self):
        """"Nothing selected" is a zero mask, not an absent one.

        The forked evaluator this module used to carry treated a missing
        ``selection_mask`` as an empty selection, so a caller that simply forgot
        to pass one got a silent no-match instead of a diagnosis. Upstream
        raises, and every call site in both command sets passes
        ``get_selected_mask(viewer)``, which returns a zero mask when nothing is
        selected - so the raise is unreachable in normal use and only fires on a
        genuine wiring mistake. Asserted here so the two engines cannot drift
        apart on it again.
        """
        viewer = build_viewer()
        mapping, valid = Command_Engine.get_alignment_mapping(viewer)
        with self.assertRaises(Command_Engine.SelectionContextError):
            Command_Engine.parse_advanced_expression(
                "$sele$", mapping, valid, viewer.full_headers
            )


class DesktopParityTests(unittest.TestCase):
    """Commands handed back to upstream must answer the desktop grammar."""

    def _populated(self):
        viewer = build_viewer()
        viewer.cluster_labels = np.array([0] * 5 + [1] * 5 + [-1] * 2)
        viewer.group_labels = [set() for _ in range(viewer.n_nodes)]
        for index in range(3):
            viewer.group_labels[index].add("kinase")
        return viewer

    def test_style_accepts_the_desktop_syntax(self):
        """Trailing-x scale and shape names, not the old leading-x fork."""
        viewer = self._populated()
        run_command(viewer, "select #cluster_0#")
        run_command(viewer, "style red 2x triangle")

        red = np.flatnonzero(
            np.all(np.isclose(viewer.current_colors[:, :3], [1.0, 0.0, 0.0]), axis=1)
        )
        self.assertEqual(red.tolist(), [0, 1, 2, 3, 4])
        self.assertEqual(sorted(set(viewer.current_sizes.tolist())), [10.0, 20.0])

    def test_shapes_are_recorded_but_never_reach_the_client(self):
        """The VR client has no shape vocabulary, so a shape must be visually inert.

        The desktop grammar is accepted in full - refusing `triangle` would
        make the same script behave differently in the two front ends - but
        the only channel to the headset is update_nodes(), and it must not
        start carrying a field the client cannot render.
        """
        viewer = self._populated()
        run_command(viewer, "select #cluster_0#")
        before = viewer.current_colors.copy()
        run_command(viewer, "style triangle")

        self.assertIn("triangle_up", set(viewer.current_shapes.tolist()))
        # A shape alone changes nothing a viewer can see.
        np.testing.assert_array_equal(viewer.current_colors, before)

        while not viewer.update_queue.empty():
            viewer.update_queue.get()
        viewer.update_nodes()
        packet = viewer.update_queue.get()
        self.assertEqual(
            sorted(packet),
            ["colors", "globalSettings", "sizes", "transformState", "visible"],
            "update_nodes() grew a field the VR client cannot render",
        )

    def test_promote_nodes_tracks_render_order_without_a_renderer(self):
        """Order is inert here but `save` writes it into the layout cache."""
        viewer = self._populated()
        run_command(viewer, "select #cluster_0#")
        run_command(viewer, "style red")
        self.assertEqual(
            viewer.node_render_order.tolist(),
            [5, 6, 7, 8, 9, 10, 11, 0, 1, 2, 3, 4],
        )

    def test_spectrum_uses_the_desktop_grammar_and_stays_quiet(self):
        """Braced property, and no spurious error from the meta follow-up.

        Upstream `spectrum` calls `meta display <prop>` on success, but only
        for a viewer that has a metadata HUD; this one has none. Before
        meta learned that verb it was read as a filename, so a working
        spectrum ended in "Could not find file 'display Length.xlsx'".
        """
        viewer = self._populated()
        output = run_command(viewer, "spectrum {Length}")
        self.assertIn("Spectrum coloring applied", output)
        self.assertNotIn("Could not find file", output)
        # The viewer has no metadata HUD, so spectrum does not even ask for it:
        # `meta display` would print a paragraph about the missing HUD each run.
        self.assertNotIn("Noted", output)
        self.assertNotIn("HUD", output)

        legacy = run_command(viewer, "spectrum prop:Length")
        self.assertIn("Legacy spectrum prefixes", legacy)

    def test_export_uses_label_targets_not_the_legacy_prefix(self):
        viewer = self._populated()
        self.assertIn(
            "Legacy export group:NAME syntax",
            run_command(viewer, "export group:kinase"),
        )
        # A label that does not exist is diagnosed, not silently skipped.
        self.assertIn("does not exist", run_command(viewer, "export #nope#"))


class ExportCacheNameTests(unittest.TestCase):
    """A layout cache's group labels and clustering parameters reach `export`.

    restore_cached_state applies both as the cache stores them, as the desktop
    viewer's loader does, and `export` names its files after group labels and
    a folder after the clustering parameters, so a hand-made cache could
    write outside the export folder.
    """

    def setUp(self):
        from unittest import mock

        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.caches = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.caches, True)
        self.outside = os.path.join(self.root, "outside")
        os.makedirs(self.outside)
        # process_command reloads the command module, which would undo a patch
        # of its SEQUENCE_EXPORT_DIRECTORY, so move the directory its
        # $analysis_result$ prefix resolves to: exports go to
        # <root>/results/Sequence_Export.
        patcher = mock.patch.object(
            cfg, "ANALYSIS_RESULT_DIR", os.path.join(self.root, "results"), create=True
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def open_saved(self, groups, cluster_params, **cache_options):
        """Open a cache carrying `groups` and `cluster_params` as `save` writes them."""
        import h5py

        cache = publish_cache(tempfile.mkdtemp(dir=self.caches), **cache_options)
        with h5py.File(cache.path, "a") as handle:
            handle.create_dataset(
                "cluster_labels", data=np.zeros(len(cache.headers), dtype=np.int32)
            )
            handle.create_dataset("group_labels", data=json.dumps([list(g) for g in groups]))
            handle.attrs["last_cluster_params"] = json.dumps(cluster_params)
        use_inputs(self, cache)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            viewer = vr_viewer.open_layout_session()
        return viewer, cache

    def written(self):
        """Every file under the test folder, relative to it."""
        return sorted(
            os.path.relpath(os.path.join(folder, name), self.root).replace(os.sep, "/")
            for folder, _, names in os.walk(self.root) for name in names
        )

    def test_group_labels_that_are_paths_are_refused(self):
        for label in (
            os.path.join(self.outside, "escaped"),
            os.path.join("..", "..", "..", "..", "outside", "escaped"),
        ):
            # The plain label is mapped first and must not be written either.
            for command in ("export groups", f"export #alpha# #{label}#"):
                with self.subTest(label=label, command=command):
                    viewer, _ = self.open_saved(
                        [{"alpha"}, {label}, set(), set(), set()], ["LEIDEN_1.0", 2]
                    )
                    self.assertEqual(viewer.group_labels[1], {label})
                    output = run_command(viewer, command)
                    self.assertEqual(self.written(), [])
                    self.assertEqual(os.listdir(self.root), ["outside"])
                    if " " in label and command != "export groups":
                        # A typed line is split at its spaces, so a label with
                        # spaces never arrives whole: see the spaced test below.
                        self.assertIn("Unrecognized export target", output)
                    else:
                        self.assertIn(f"Error: Export refused group label '{label}'", output)

    def test_a_group_label_that_is_a_path_with_spaces_is_refused(self):
        """A label whose path holds spaces is refused whatever the machine's temp folder is.

        Typed, the line is split at its spaces, as on the desktop, so the label
        never reaches the export whole and the line is refused as an unknown
        target; given whole (as a script or the agent gives it) the label is
        refused as a path. Either way nothing is written.
        """
        spaced = os.path.join(self.outside, "First Last", "my labels", "escaped")
        groups = [{"alpha"}, {spaced}, set(), set(), set()]
        viewer, _ = self.open_saved(groups, ["LEIDEN_1.0", 2])
        self.assertEqual(viewer.group_labels[1], {spaced})

        output = run_command(viewer, f"export #alpha# #{spaced}#")
        self.assertIn("Unrecognized export target", output)
        self.assertEqual(self.written(), [])

        export = importlib.import_module("commands.export")
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            export.run(viewer, ["#alpha#", f"#{spaced}#"])
        self.assertIn(f"Error: Export refused group label '{spaced}'", buffer.getvalue())
        self.assertEqual(self.written(), [])
        self.assertEqual(os.listdir(self.root), ["outside"])

    def test_clustering_parameters_that_are_paths_are_refused(self):
        # The folder name starts "Score0.45_LEIDEN_1.0_Min", which absorbs one '..'.
        climb = os.path.join("..", "..", "..", "..", "..", "outside", "escaped")
        for params, cache_options in (
            # A UMAP layout has no edge threshold, so the parameters alone name
            # the folder, and an absolute one replaces the export folder.
            ([os.path.join(self.outside, "escaped"), 2], {"umap_neighbors": 15}),
            (["LEIDEN_1.0", climb], {}),
        ):
            with self.subTest(params=params):
                viewer, _ = self.open_saved([set()] * 5, params, **cache_options)
                self.assertEqual(viewer.last_cluster_params, tuple(params))
                output = run_command(viewer, "export clusters")
                self.assertEqual(self.written(), [])
                self.assertEqual(os.listdir(self.root), ["outside"])
                self.assertIn(
                    f"Error: Export refused clustering parameters ({params[0]}, {params[1]})",
                    output,
                )

    def results_ignore_case(self):
        """Whether the export folder's parent, <root>/results, ignores letter case:
        write case-twin and CASE-TWIN in a new subfolder and count the files."""
        twins = tempfile.mkdtemp(dir=os.path.join(self.root, "results"))
        try:
            for name in ("case-twin", "CASE-TWIN"):
                with open(os.path.join(twins, name), "w", encoding="utf-8") as handle:
                    handle.write(name)
            return len(os.listdir(twins)) == 1
        finally:
            shutil.rmtree(twins)

    def test_group_names_differing_only_in_case_are_refused_where_the_folder_ignores_case(self):
        # Windows folders ignore letter case unless fsutil flags them otherwise.
        os.makedirs(os.path.join(self.root, "results"))
        if not self.results_ignore_case():
            self.skipTest("This machine's temporary folder keeps letter case apart.")
        viewer, _ = self.open_saved(
            [{"Alpha"}, {"alpha"}, set(), set(), set()], ["LEIDEN_1.0", 2]
        )
        output = run_command(viewer, "export groups")
        self.assertIn(
            "Error: Export refused: Alpha.fasta and alpha.fasta differ only in letter case, "
            "so this folder would write them to one file.",
            output,
        )
        self.assertEqual(self.written(), [])
        self.assertEqual(sorted(os.listdir(self.root)), ["outside", "results"])
        self.assertEqual(os.listdir(os.path.join(self.root, "results")), [])

    def test_group_names_differing_only_in_case_are_both_written_in_a_case_sensitive_folder(self):
        results = os.path.join(self.root, "results")
        os.makedirs(results)
        try:
            subprocess.run(
                ["fsutil.exe", "file", "setCaseSensitiveInfo", results, "enable"],
                capture_output=True, check=False, timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        viewer, cache = self.open_saved(
            [{"Alpha"}, {"alpha"}, set(), set(), set()], ["LEIDEN_1.0", 2]
        )
        if not self.results_ignore_case():
            self.assertIn("Exported 2 files", run_command(viewer, "export groups"))
            self.assertEqual(
                sorted(path.rsplit("/", 1)[1] for path in self.written()),
                ["Alpha.fasta", "alpha.fasta"],
            )
            return

        # fsutil cannot enable per-folder case sensitivity on this host (needs WSL);
        # exercise the case-sensitive export branch deterministically by patching
        # the folder case probe and recording both FASTA writes in memory.
        export = importlib.import_module("commands.export")
        written_files = {}

        def record_write(path, headers, sequences):
            written_files[os.path.basename(path)] = (list(headers), list(sequences))

        with mock.patch.object(export, "folder_ignores_case", return_value=False), \
             mock.patch.object(export, "write_fasta_atomic", side_effect=record_write):
            output = run_command(viewer, "export groups")
        self.assertIn("Exported 2 files", output)
        self.assertEqual(sorted(written_files), ["Alpha.fasta", "alpha.fasta"])
        self.assertEqual(written_files["Alpha.fasta"][0], [cache.headers[0]])
        self.assertEqual(written_files["alpha.fasta"][0], [cache.headers[1]])

    def test_plain_names_are_exported_as_before(self):
        # The group command accepts '.' and '..'; their files are the plain
        # names '..fasta' and '...fasta'.
        viewer, cache = self.open_saved(
            [{"alpha"}, {".."}, {"."}, {"alpha", ".."}, set()], ["LEIDEN_1.0", 2]
        )
        self.assertIn("Exported 3 files", run_command(viewer, "export groups"))
        self.assertIn("Exported 1 files", run_command(viewer, "export clusters"))

        parts = [path.split("/") for path in self.written()]
        self.assertEqual(
            {(*part[:2], len(part)) for part in parts}, {("results", "Sequence_Export", 5)}
        )
        self.assertEqual(len({part[2] for part in parts}), 1, "one analysis folder")
        self.assertEqual(
            sorted((part[3], part[4]) for part in parts),
            sorted([
                ("Score0.45_GROUPS", "alpha.fasta"),
                ("Score0.45_GROUPS", "...fasta"),
                ("Score0.45_GROUPS", "..fasta"),
                ("Score0.45_LEIDEN_1.0_Min2", "Cluster_0.fasta"),
            ]),
        )
        groups_file = os.path.join(
            self.root, "results", "Sequence_Export", parts[0][2], "Score0.45_GROUPS", "...fasta"
        )
        with open(groups_file, encoding="utf-8") as handle:
            self.assertEqual(
                [line[1:] for line in handle.read().splitlines() if line.startswith(">")],
                [cache.headers[1], cache.headers[3]],
            )

    def test_efi_and_evalue_networks_of_one_set_export_to_folders_of_their_own(self):
        import h5py

        for score_kind in (None, "efi_alignment_score"):
            viewer, cache = self.open_saved([set()] * 5, ["LEIDEN_1.0", 2])
            # The session is open; export reads only the network's metadata.
            with h5py.File(cache.network, "w") as handle:
                handle.attrs["model_name"] = "BLAST"
                if score_kind:
                    handle.attrs["score_kind"] = score_kind
                handle.create_dataset(
                    "headers",
                    data=np.asarray(cache.headers, dtype=object),
                    dtype=h5py.string_dtype(encoding="utf-8"),
                )
                handle.create_dataset("i", data=np.asarray([0], dtype=np.uint16))
                handle.create_dataset("j", data=np.asarray([1], dtype=np.uint16))
                handle.create_dataset("score", data=np.asarray([1e-30]))
            self.assertIn("Exported 1 files", run_command(viewer, "export clusters"))

        # The E-value folder is named as it always was; the EFI one adds "-EFI".
        self.assertEqual(
            self.written(),
            [
                "results/Sequence_Export/set_[BLAST-EFI]/Score0.45_LEIDEN_1.0_Min2/Cluster_0.fasta",
                "results/Sequence_Export/set_[BLAST]/Score0.45_LEIDEN_1.0_Min2/Cluster_0.fasta",
            ],
        )

    def exported(self, command, groups):
        """(output, {file below the analysis folder: its text}) of one export in a fresh results folder."""
        shutil.rmtree(os.path.join(self.root, "results"), ignore_errors=True)
        viewer, _ = self.open_saved(groups, ["LEIDEN_1.0", 2])
        output = run_command(viewer, command)
        files = {}
        for path in self.written():
            with open(os.path.join(self.root, path), encoding="utf-8") as handle:
                files["/".join(path.split("/")[3:])] = handle.read()
        return output, files

    def test_a_bare_label_exports_what_the_label_in_hashes_does(self):
        groups = [{"alpha"}, {"beta", "alpha"}, set(), set(), set()]
        for hashed, bare in (
            ("export #alpha# #cluster_0#", "export alpha cluster_0"),
            ("export #beta#", "export BETA"),
            ("export #alpha# #cluster_0# #alpha#", "export alpha #cluster_0# Cluster_0 #alpha#"),
        ):
            with self.subTest(command=bare):
                _, expected = self.exported(hashed, groups)
                self.assertTrue(expected)
                self.assertEqual(self.exported(bare, groups)[1], expected)

    def test_the_keywords_keep_their_meaning_beside_a_group_with_that_name(self):
        groups = [{"alpha"}, {"groups"}, set(), set(), set()]
        by_keyword = self.exported("export groups", groups)[1]
        self.assertEqual(sorted(path.rsplit("/", 1)[1] for path in by_keyword), ["alpha.fasta", "groups.fasta"])
        self.assertEqual(self.exported("export group", groups)[1], by_keyword)
        self.assertEqual(
            sorted(path.rsplit("/", 1)[1] for path in self.exported("export #groups#", groups)[1]),
            ["groups.fasta"],
        )
        # cluster is clusters, as group is groups.
        self.assertEqual(self.exported("export cluster", groups)[1], self.exported("export clusters", groups)[1])

    def test_what_is_no_label_is_refused_before_anything_is_written(self):
        groups = [{"alpha"}, set(), set(), set(), set()]
        for command, message in (
            ("export {Length>5}", "Unrecognized export target '{Length>5}'"),
            ("export alpha $sele$", "Unrecognized export target '$sele$'"),
            ("export alpha -x", "Unrecognized export target '-x'"),
            ("export alpha help", "Unrecognized export target 'help'"),
            ("export missing", "does not exist"),
            ("export alpha missing", "does not exist"),
            ("export groups alpha", "cannot be combined"),
            ("export group:alpha", "Legacy export group:NAME"),
        ):
            with self.subTest(command=command):
                output, files = self.exported(command, groups)
                self.assertIn(message, output)
                self.assertEqual(files, {})


class MetadataCommandTests(unittest.TestCase):
    """`meta` runs the desktop viewer's own implementation, not a copy."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        settings = importlib.import_module("Settings_VR")
        self.original_dir = getattr(settings, "METADATA_DIR", None)
        settings.METADATA_DIR = self.folder
        if self.original_dir is not None:
            self.addCleanup(setattr, settings, "METADATA_DIR", self.original_dir)

        self.viewer = build_viewer()
        self.viewer.cluster_labels = np.array([0] * 5 + [1] * 5 + [-1] * 2)
        self.viewer.group_labels = [set() for _ in range(self.viewer.n_nodes)]

        frame = pd.DataFrame(
            [["", "Organism", "Score"], ["", "text", "number"]]
            + [[h, f"E. coli {i}", 10 * i]
               for i, h in enumerate(self.viewer.full_headers)]
        )
        self.sheet = os.path.join(self.folder, "extra.csv")
        frame.to_csv(self.sheet, header=False, index=False)

    def test_meta_uses_the_shared_implementation(self):
        """Not a lookalike: the very objects the desktop command calls."""
        import Metadata_Core

        module = importlib.import_module("commands.meta")
        self.assertIs(module.upload_metadata, Metadata_Core.upload_metadata)
        self.assertIs(module.download_metadata, Metadata_Core.download_metadata)
        self.assertIs(
            module.metadata_download_path, Metadata_Core.metadata_download_path
        )
        self.assertIs(
            module.delete_metadata_columns, Metadata_Core.delete_metadata_columns
        )

    def test_upload_accepts_absolute_relative_and_bare_names(self):
        for spelling in (self.sheet, "extra.csv", "extra"):
            with self.subTest(spelling=spelling):
                viewer = build_viewer()
                output = run_command(viewer, f"meta {spelling}")
                self.assertIn("Successfully uploaded metadata", output)
                self.assertIn("Organism", viewer.metadata)
                self.assertIn("Score", viewer.metadata)

    def test_upload_takes_a_path_with_spaces_as_the_desktop_does(self):
        """The line is split at its spaces; the whole remainder is tried as one file first."""
        folder = os.path.join(self.folder, "First Last", "my sheets")
        os.makedirs(folder)
        spaced = os.path.join(folder, "extra data.csv")
        shutil.copy(self.sheet, spaced)
        for command in (
            f"meta {spaced}",
            f"meta upload {spaced}",
            f'meta upload "{spaced}"',
            f"meta import '{spaced}'",
        ):
            with self.subTest(command=command):
                viewer = build_viewer()
                output = run_command(viewer, command)
                self.assertIn("Successfully uploaded metadata", output)
                self.assertIn("Organism", viewer.metadata)

        # Words that name no file together are still separate files.
        viewer = build_viewer()
        output = run_command(viewer, "meta upload extra.csv extra")
        self.assertIn("Successfully uploaded metadata", output)

    def test_upload_reports_a_missing_file_the_way_upstream_does(self):
        output = run_command(self.viewer, "meta upload no_such_file.csv")
        self.assertIn("not found (checked absolute, relative", output)

    def test_the_metadata_folder_is_created_only_by_a_download(self):
        """As on the desktop: nothing but a download makes the folder."""
        settings = importlib.import_module("Settings_VR")
        meta_dir = os.path.join(self.folder, "Meta_Data")
        settings.METADATA_DIR = meta_dir

        for command in (
            "meta", "meta --register-only", "meta help", "meta show Length",
            "meta show off", "meta delete", "meta upload no_such_file.csv",
            f"meta {self.sheet}", "meta delete Organism",
        ):
            with self.subTest(command=command):
                run_command(self.viewer, command)
                self.assertFalse(os.path.exists(meta_dir))

        output = run_command(self.viewer, "meta download table")
        self.assertIn("table.csv", os.listdir(meta_dir))
        self.assertNotIn("Error", output)

    def test_download_auto_names_and_does_not_overwrite(self):
        run_command(self.viewer, "meta extra.csv")
        run_command(self.viewer, "meta download")
        run_command(self.viewer, "meta download")
        written = sorted(os.listdir(self.folder))
        self.assertIn("metadata.csv", written)
        self.assertIn("metadata1.csv", written)

    def test_download_accepts_a_trailing_selection_expression(self):
        """The filter is upstream's `expr` parameter, not a VR grammar."""
        run_command(self.viewer, "meta extra.csv")
        run_command(self.viewer, "meta download filtered.csv #cluster_1#")
        rows = pd.read_csv(
            os.path.join(self.folder, "filtered.csv"), header=None
        )
        # Two header rows, then only the five nodes in cluster 1.
        self.assertEqual(len(rows) - 2, 5)

    def test_a_filename_is_not_mistaken_for_an_expression(self):
        run_command(self.viewer, "meta extra.csv")
        run_command(self.viewer, "meta download plain_name.csv")
        self.assertIn("plain_name.csv", os.listdir(self.folder))
        # A marker character does not make a file name an expression.
        run_command(self.viewer, "meta download run#1.csv")
        self.assertIn("run#1.csv", os.listdir(self.folder))

    def downloaded_rows(self, name):
        """The node rows of a downloaded sheet, after its two header rows."""
        return len(pd.read_csv(os.path.join(self.folder, name), header=None)) - 2

    def test_a_filter_may_hold_spaces(self):
        """Every word after the file name is the filter, not just the last one."""
        run_command(self.viewer, "meta extra.csv")
        # Score is 10 * the node's index: more than 50 holds nodes 6 to 11.
        for command, name in (
            ("meta download spaced.csv {Score > 50}", "spaced.csv"),
            ("meta download spaced_by_one.csv {Score>50}", "spaced_by_one.csv"),
            ("meta download {Score > 50}", "metadata.csv"),
        ):
            with self.subTest(command=command):
                output = run_command(self.viewer, command)
                self.assertNotIn("Error", output)
                self.assertEqual(self.downloaded_rows(name), 6)

        run_command(self.viewer, "meta download either.csv #cluster_0# | #cluster_1#")
        self.assertEqual(self.downloaded_rows("either.csv"), 10)
        run_command(self.viewer, "meta download both.csv {Score > 50} & #cluster_1#")
        self.assertEqual(self.downloaded_rows("both.csv"), 4)

    def test_a_file_name_with_spaces_still_takes_a_filter(self):
        run_command(self.viewer, "meta extra.csv")
        output = run_command(self.viewer, "meta download my sheet.csv {Score > 50}")
        self.assertNotIn("Error", output)
        self.assertEqual(self.downloaded_rows("my sheet.csv"), 6)
        run_command(self.viewer, "meta download my other sheet")
        self.assertIn("my other sheet.csv", os.listdir(self.folder))
        self.assertEqual(self.downloaded_rows("my other sheet.csv"), 12)

    def test_a_broken_filter_is_reported_as_one_and_writes_nothing(self):
        run_command(self.viewer, "meta extra.csv")
        for command in ("meta download bad.csv {Score > 50", "meta download bad.csv {Score > 50} &"):
            with self.subTest(command=command):
                output = run_command(self.viewer, command)
                self.assertIn("Metadata export failed for expression", output)
                self.assertNotIn("unsupported characters", output)
                self.assertNotIn("bad.csv", os.listdir(self.folder))
        # No file name, and a filter that matches nothing, say so as before.
        output = run_command(self.viewer, "meta download none.csv {Score > 5000}")
        self.assertIn("No nodes matched the expression '{Score > 5000}'", output)
        self.assertNotIn("none.csv", os.listdir(self.folder))

    def test_download_refuses_a_path_and_writes_nothing(self):
        """Download names stay in METADATA_DIR, by the desktop's own rule."""
        settings = importlib.import_module("Settings_VR")
        settings.METADATA_DIR = os.path.join(self.folder, "meta")
        run_command(self.viewer, f"meta {self.sheet}")
        outside = os.path.join(self.folder, "outside")
        os.mkdir(outside)
        for name in (os.path.join(outside, "escaped.csv"), r"..\escaped.csv",
                     r"..\escaped.csv #cluster_1#"):
            with self.subTest(name=name):
                self.assertIn(
                    "path separators", run_command(self.viewer, f"meta download {name}")
                )
        self.assertEqual(os.listdir(outside), [])
        self.assertEqual(sorted(os.listdir(self.folder)), ["extra.csv", "meta", "outside"])
        self.assertEqual(os.listdir(settings.METADATA_DIR), [])

    def test_download_writes_csv_and_xlsx_only(self):
        run_command(self.viewer, "meta extra.csv")
        run_command(self.viewer, "meta download book.XLSX")
        self.assertIn("book.XLSX", os.listdir(self.folder))
        self.assertIn(
            "only be downloaded as .csv or .xlsx",
            run_command(self.viewer, "meta download book.xls"),
        )
        self.assertNotIn("book.xls", os.listdir(self.folder))

    def test_delete_matches_upstream_rules(self):
        run_command(self.viewer, "meta extra.csv")
        # Case-insensitive resolution.
        self.assertIn("Deleted metadata columns", run_command(self.viewer, "meta delete organism"))
        self.assertNotIn("Organism", self.viewer.metadata)
        # Upstream refuses these two outright.
        self.assertIn("not found: Nope", run_command(self.viewer, "meta delete Nope"))
        self.assertIn(
            "Deleting all metadata columns at once is not supported",
            run_command(self.viewer, "meta delete all"),
        )

    def test_delete_takes_a_name_in_braces_as_the_bare_name(self):
        run_command(self.viewer, "meta extra.csv")
        self.assertIn("not found: {Nope}", run_command(self.viewer, "meta delete {Nope}"))
        self.assertIn("Organism", self.viewer.metadata)
        self.assertIn("Deleted metadata columns: Organism", run_command(self.viewer, "meta delete {organism}"))
        self.assertNotIn("Organism", self.viewer.metadata)

    def test_display_is_still_an_acknowledged_no_op(self):
        output = run_command(self.viewer, "meta display Length")
        self.assertIn("no on-canvas HUD", output)
        self.assertNotIn("Could not find file", output)

    def test_display_refuses_a_property_the_session_lacks(self):
        output = run_command(self.viewer, "meta show Organsim")
        self.assertIn("Property 'Organsim' not found", output)
        self.assertIn("Available properties: Length.", output)
        self.assertNotIn("Noted", output)

    def test_display_matches_a_property_name_regardless_of_case(self):
        output = run_command(self.viewer, "meta show length")
        self.assertIn("Noted 'length'", output)

    def test_display_with_no_metadata_says_so(self):
        self.viewer.metadata = {}
        output = run_command(self.viewer, "meta show Length")
        self.assertIn("No metadata is loaded in this session", output)

    def test_display_takes_the_property_in_braces_as_the_desktop_does(self):
        output = run_command(self.viewer, "meta show {length}")
        self.assertIn("Noted 'length'", output)

    def test_off_in_braces_names_a_property_rather_than_clearing(self):
        output = run_command(self.viewer, "meta show {off}")
        self.assertIn("Property 'off' not found", output)
        self.assertNotIn("nothing to clear", output)
        self.assertIn("nothing to clear", run_command(self.viewer, "meta show off"))


class SelectSaveNameTests(unittest.TestCase):
    """`select save` keeps its file in HEADER_LIST_DIR, by the desktop's rule.

    The VR viewer runs upstream's `select`, whose output name must be a plain
    file name (utilities.Output_Names). Commands also arrive from `run`
    scripts, which are files that may come from elsewhere, so this pins the
    rule through the VR dispatcher: a future VR copy of `select` cannot drop
    it silently. Drive and UNC names are covered by the main suite's
    test_output_names; without the rule they would write outside any folder
    a test could watch.
    """

    def setUp(self):
        from unittest import mock

        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.header_dir = os.path.join(self.root, "headers")
        self.outside = os.path.join(self.root, "outside")
        os.makedirs(self.outside)
        # process_command reloads commands.select, but the reloaded module
        # reads HEADER_LIST_DIR from the shared settings object at run time,
        # so a patch of the setting holds.
        patcher = mock.patch.object(cfg, "HEADER_LIST_DIR", self.header_dir, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.viewer = build_viewer()
        # Without a selection the command stops before writing, and the
        # nothing-written check would pass whether or not the name was checked.
        self.viewer.selected_indices = [0, 3]

    def written(self):
        """Every file under the test folder, relative to it."""
        return sorted(
            os.path.relpath(os.path.join(folder, name), self.root).replace(os.sep, "/")
            for folder, _, names in os.walk(self.root) for name in names
        )

    def test_a_plain_name_is_saved_in_the_header_list_folder(self):
        output = run_command(self.viewer, "select save picked")
        self.assertIn("Saved 2 headers", output)
        self.assertEqual(self.written(), ["headers/picked.txt"])
        with open(os.path.join(self.header_dir, "picked.txt"), encoding="utf-8") as handle:
            self.assertEqual(
                handle.read().splitlines(),
                [self.viewer.full_headers[0], self.viewer.full_headers[3]],
            )

    def test_a_path_or_stream_name_is_refused_and_nothing_is_written(self):
        for name, reason in (
            (os.path.join(self.outside, "escaped.txt"), "path separators"),
            (os.path.join("..", "outside", "escaped.txt"), "path separators"),
            # An NTFS alternate data stream, hidden inside another file.
            ("picked.txt:hidden", "unsupported characters"),
        ):
            with self.subTest(name=name):
                output = run_command(self.viewer, f"select save {name}")
                self.assertIn("Error: ", output)
                if " " in name:
                    # Typed, a name with spaces is several words, and the
                    # desktop refuses that first: see the spaced test below.
                    self.assertIn("A file name is one word", output)
                else:
                    self.assertIn("Error: Filename", output)
                    self.assertIn(reason, output)
                self.assertEqual(self.written(), [])

    def test_a_path_with_spaces_is_refused_and_nothing_is_written(self):
        spaced = os.path.join(self.outside, "First Last", "my lists", "escaped.txt")
        output = run_command(self.viewer, f"select save {spaced}")
        self.assertIn("A file name is one word", output)
        self.assertEqual(self.written(), [])

        # Given whole, as a script or the agent gives it, it is refused as a path.
        select = importlib.import_module("commands.select")
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            select.run(self.viewer, ["save", spaced])
        self.assertIn("Error: Filename", buffer.getvalue())
        self.assertIn("path separators", buffer.getvalue())
        self.assertEqual(self.written(), [])

class DisabledCommandTests(unittest.TestCase):
    """Commands that refuse must refuse cleanly, not half-run."""

    def test_print_is_disabled_and_writes_nothing(self):
        viewer = build_viewer()
        with tempfile.TemporaryDirectory() as folder:
            before = os.listdir(folder)
            output = run_command(viewer, f"print {os.path.join(folder, for_name())}")
            self.assertIn("not available in the VR viewer yet", output)
            self.assertEqual(os.listdir(folder), before)

    def test_desktop_only_commands_report_failure(self):
        """A refused command reports failure to the outcome portal, as print does."""
        import Viewer_Command_Portal

        class Outcomes:
            def __init__(self):
                self.statuses = []

            def report(self, status, message, artifact):
                self.statuses.append(status)

        viewer = build_viewer()
        for name in ("agent", "cutoff", "esmfold", "play", "print", "repack", "threshold", "tree", "zoom"):
            with self.subTest(command=name):
                outcomes = Outcomes()
                with Viewer_Command_Portal.bind(outcomes):
                    run_command(viewer, name)
                self.assertIn("failed", outcomes.statuses)

    def test_desktop_layout_commands_refuse_cleanly_without_changing_positions(self):
        viewer = build_viewer()
        before_pos = viewer.pos.copy()
        for command, expected in (
            ("play", "play is not available in the VR viewer"),
            ("play stop", "play is not available in the VR viewer"),
            ("repack", "repack is not available in the VR viewer"),
            ("repack circle", "repack is not available in the VR viewer"),
            ("cutoff", "cutoff is not available in the VR viewer"),
            ("cutoff 0.5", "cutoff is not available in the VR viewer"),
            ("threshold 50%", "cutoff is not available in the VR viewer"),
        ):
            with self.subTest(command=command):
                output = run_command(viewer, command)
                self.assertIn(expected, output)
                self.assertNotIn("Traceback", output)
        np.testing.assert_array_equal(viewer.pos, before_pos)

    def test_removed_commands_are_unknown(self):
        viewer = build_viewer()
        for command in ("console", "layout"):
            with self.subTest(command=command):
                output = run_command(viewer, command)
                self.assertIn(f"Unknown command: {command}", output)

    def test_alignment_requires_a_path(self):
        viewer = build_viewer()
        self.assertIn("Please name the alignment file", run_command(viewer, "alignment"))
        self.assertIn(
            "not found (checked absolute, relative",
            run_command(viewer, "alignment no_such_file.fasta"),
        )

class LayoutCacheConsumerTests(unittest.TestCase):
    """opt_vr consumes a cache; it must never generate one."""

    def test_three_dimensional_cache_loads(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = publish_cache(folder, dimensions=3)
            use_inputs(self, cache)
            with redirect_stdout(io.StringIO()):
                result = vr_viewer.load_layout_cache()
            positions, _, _, n_nodes, loaded_headers = result[:5]
            self.assertEqual(positions.shape, (len(cache.headers), 3))
            self.assertEqual(n_nodes, len(cache.headers))
            self.assertEqual(loaded_headers, cache.headers)

    def test_two_dimensional_cache_is_lifted_to_the_z_plane(self):
        """The VR client needs three floats per node, so a 2D cache must not crash."""
        with tempfile.TemporaryDirectory() as folder:
            cache = publish_cache(folder, dimensions=2)
            use_inputs(self, cache)
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                result = vr_viewer.load_layout_cache()
            positions = result[0]
            self.assertEqual(positions.shape[1], 3)
            self.assertTrue(np.all(positions[:, 2] == 0.0))
            self.assertIn("2D layout cache", buffer.getvalue())

    def test_positions_serialise_to_the_client_payload_size(self):
        viewer = build_viewer(n_nodes=7)
        payload = viewer.pos.astype("<f4").tobytes()
        self.assertEqual(len(payload), 12 * viewer.n_nodes)

    def test_missing_cache_selection_explains_how_to_generate_one(self):
        original = cfg.TARGET_CACHE_FILE
        try:
            cfg.TARGET_CACHE_FILE = None
            with self.assertRaises(SystemExit) as raised:
                with redirect_stdout(io.StringIO()):
                    vr_viewer.load_layout_cache()
        finally:
            cfg.TARGET_CACHE_FILE = original
        self.assertIn("Layout_Cache_Generator", str(raised.exception))

    def test_unpinned_cache_is_resolved_from_the_shared_settings(self):
        """With nothing pinned, defer to the resolver the desktop viewer uses.

        opt_vr used to demand an explicit TARGET_CACHE_PATH and refuse to start
        without one, even though the Config GUI already describes the network.
        """
        import tempfile
        import unittest.mock as mock

        original = cfg.TARGET_CACHE_FILE
        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, "version_00.h5")
            open(cache, "w").close()
            try:
                cfg.TARGET_CACHE_FILE = None
                with mock.patch.object(
                    vr_viewer, "resolve_selected_cache", return_value=cache
                ):
                    self.assertEqual(vr_viewer._resolve_cache_path(), cache)
            finally:
                cfg.TARGET_CACHE_FILE = original

    def test_unpinned_cache_uses_the_real_shared_resolver(self):
        """Call the main program's resolve_selected_cache itself, unmocked.

        The mocked tests fix its return value, so they could not notice it change
        from a (path, reference) pair to a bare path; a stale two-value unpack
        then made every unpinned launch exit. An explicit TARGET_CACHE_PATH,
        which the settings loader would normally also pin, takes the resolver's
        shortest branch, so no network file is needed.
        """
        import tempfile
        import unittest.mock as mock

        with tempfile.TemporaryDirectory() as folder:
            cache = os.path.join(folder, "version_00.h5")
            open(cache, "w").close()
            with mock.patch.object(cfg, "TARGET_CACHE_FILE", None), \
                    mock.patch.object(cfg, "TARGET_CACHE_PATH", cache, create=True):
                self.assertEqual(vr_viewer._resolve_cache_path(), cache)

    def test_three_dimensional_layouts_prefer_the_3d_folder(self):
        """The shared resolver names the _3D folder; the 2D one is the fallback."""
        import tempfile
        import unittest.mock as mock

        original_target = cfg.TARGET_CACHE_FILE
        original_dims = getattr(cfg, "LAYOUT_DIMENSIONS", 2)
        with tempfile.TemporaryDirectory() as root:
            flat = os.path.join(root, "Network_Top5.0Pct")
            solid = flat + "_3D"
            for folder in (flat, solid):
                os.makedirs(folder)
                open(os.path.join(folder, "version_00.h5"), "w").close()

            def resolver(settings, layout_dimensions=None):
                # Mirrors resolve_selected_cache: the keyword overrides the setting.
                dimensions = layout_dimensions or settings.LAYOUT_DIMENSIONS
                folder = solid if dimensions == 3 else flat
                return os.path.join(folder, "version_00.h5")

            try:
                cfg.TARGET_CACHE_FILE = None
                cfg.LAYOUT_DIMENSIONS = 3
                with mock.patch.object(
                    vr_viewer, "resolve_selected_cache", side_effect=resolver
                ):
                    self.assertEqual(
                        os.path.dirname(vr_viewer._resolve_cache_path()), solid
                    )
                    os.remove(os.path.join(solid, "version_00.h5"))
                    self.assertEqual(
                        os.path.dirname(vr_viewer._resolve_cache_path()), flat
                    )
            finally:
                cfg.TARGET_CACHE_FILE = original_target
                cfg.LAYOUT_DIMENSIONS = original_dims

    def test_bracketed_cache_folders_are_found(self):
        """Cache folders embed the model tag in brackets, which glob eats."""
        import tempfile

        original = cfg.TARGET_CACHE_FILE
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, "Network_[E1_RA]_Top5.0Pct")
            os.makedirs(folder)
            cache = os.path.join(folder, "version_00.h5")
            open(cache, "w").close()
            try:
                cfg.TARGET_CACHE_FILE = folder
                self.assertEqual(vr_viewer._resolve_cache_path(), cache)
            finally:
                cfg.TARGET_CACHE_FILE = original

    def test_opened_3d_session_saves_beside_the_cache_it_loaded(self):
        """End to end: open a published 3D cache, then run the shared `save`."""
        import h5py

        with tempfile.TemporaryDirectory() as root:
            cache = publish_cache(root, dimensions=3, folder_name="Network_Score0.45_3D")
            folder, manifest_id = cache.folder, cache.manifest_id
            # open_layout_session pins both cache keys; use_inputs restores
            # them, and every setting the viewer adopts, when the test ends.
            use_inputs(self, cache)
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                viewer = vr_viewer.open_layout_session()
                output = run_command(viewer, "save")
            saved = [name for name in os.listdir(folder)
                     if name.endswith(".h5") and name != "version_00.h5"]
            self.assertEqual(len(saved), 1, output)
            with h5py.File(os.path.join(folder, saved[0]), "r") as handle:
                self.assertEqual(handle.attrs["cache_manifest_id"], manifest_id)
                np.testing.assert_array_equal(handle["positions"][:], viewer.pos)

    def test_lifted_2d_session_leaves_save_unavailable(self):
        """A 2D cache lifted onto z = 0 must not be saved back as 3D positions."""
        with tempfile.TemporaryDirectory() as root:
            cache = publish_cache(root, dimensions=2, folder_name="Network_Score0.45")
            folder = cache.folder
            use_inputs(self, cache)
            startup = io.StringIO()
            with redirect_stdout(startup), redirect_stderr(io.StringIO()):
                viewer = vr_viewer.open_layout_session()
                output = run_command(viewer, "save")
            self.assertIn("save is unavailable for a 2D cache", startup.getvalue())
            self.assertIn("no cache manifest binding", output)
            self.assertEqual(
                [name for name in os.listdir(folder) if name.endswith(".h5")],
                ["version_00.h5"],
            )


class LaunchHandoffTests(unittest.TestCase):
    """The GUI hands each launch a private settings snapshot on the argv.

    opt_vr implements the same --settings contract as the desktop viewer, which
    is what lets EMAPSSN_Config's --viewer option point at either front end
    without special-casing one of them.
    """

    def setUp(self):
        self._saved = os.environ.get("SSN_VIEWER_SETTINGS_PATH")

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("SSN_VIEWER_SETTINGS_PATH", None)
        else:
            os.environ["SSN_VIEWER_SETTINGS_PATH"] = self._saved

    def test_settings_argument_sets_the_path_settings_reads(self):
        _bootstrap_vr.apply_settings_argument(["EMAPSSN_Viewer_VR.py", "--settings", "snap.json"])
        self.assertEqual(os.environ["SSN_VIEWER_SETTINGS_PATH"], "snap.json")

    def test_equals_form_is_accepted(self):
        _bootstrap_vr.apply_settings_argument(["EMAPSSN_Viewer_VR.py", "--settings=snap.json"])
        self.assertEqual(os.environ["SSN_VIEWER_SETTINGS_PATH"], "snap.json")

    def test_snapshot_is_only_scheduled_for_deletion_when_asked(self):
        kept = _bootstrap_vr.apply_settings_argument(["EMAPSSN_Viewer_VR.py", "--settings", "a.json"])
        self.assertIsNone(kept)
        doomed = _bootstrap_vr.apply_settings_argument(
            ["EMAPSSN_Viewer_VR.py", "--settings", "b.json", "--delete-settings"]
        )
        self.assertEqual(doomed, "b.json")

    def test_plain_launch_touches_nothing(self):
        os.environ.pop("SSN_VIEWER_SETTINGS_PATH", None)
        self.assertIsNone(_bootstrap_vr.apply_settings_argument(["EMAPSSN_Viewer_VR.py"]))
        self.assertNotIn("SSN_VIEWER_SETTINGS_PATH", os.environ)

    def test_snapshot_is_deleted_once(self):
        import tempfile

        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        )
        handle.close()
        previous = _bootstrap_vr.SETTINGS_SNAPSHOT_TO_DELETE
        try:
            _bootstrap_vr.SETTINGS_SNAPSHOT_TO_DELETE = handle.name
            vr_viewer._consume_launch_snapshot()
            self.assertFalse(os.path.exists(handle.name))
            # Idempotent: a second call must not raise or delete anything else.
            vr_viewer._consume_launch_snapshot()
        finally:
            _bootstrap_vr.SETTINGS_SNAPSHOT_TO_DELETE = previous

    def test_shared_settings_document_is_still_decoded(self):
        """Shared callers can still pass a sectioned desktop document."""
        import tempfile

        from desktop.Viewer_State import DEFAULTS, encode_document

        document = encode_document("viewer", {**DEFAULTS, "NODE_SIZE": 17})
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        )
        json.dump(document, handle)
        handle.close()
        self.addCleanup(lambda: os.path.exists(handle.name) and os.unlink(handle.name))

        import Settings_VR

        self.assertEqual(Settings_VR._read_json(handle.name).get("NODE_SIZE"), 17)

    def test_a_snapshot_embedding_resolves_at_the_project_root_and_empty_stays_empty(self):
        """EMBED_FILE is a file key, so a relative one resolves against the project root like MSA_FILE."""
        import tempfile

        import Settings_VR

        for value, expected in (
            ("Embeddings/set_[esmc_6b]_embeddings.h5",
             os.path.join(_bootstrap_vr.PROJECT_ROOT, "Embeddings", "set_[esmc_6b]_embeddings.h5")),
            ("", ""),
        ):
            with self.subTest(value=value):
                handle = tempfile.NamedTemporaryFile(
                    "w", suffix=".json", delete=False, encoding="utf-8"
                )
                json.dump({"EMBED_FILE": value}, handle)
                handle.close()
                self.addCleanup(lambda name=handle.name: os.path.exists(name) and os.unlink(name))
                os.environ["SSN_VIEWER_SETTINGS_PATH"] = handle.name
                values = Settings_VR.load_settings()
                if expected:
                    self.assertEqual(os.path.normcase(os.path.normpath(values["EMBED_FILE"])),
                                     os.path.normcase(os.path.normpath(expected)))
                else:
                    self.assertEqual(values["EMBED_FILE"], "")
                self.assertEqual(
                    os.path.normcase(values["EMBED_DIR"]),
                    os.path.normcase(os.path.join(_bootstrap_vr.PROJECT_ROOT, "Embeddings")),
                )



class ViewerStateTests(unittest.TestCase):
    def test_the_viewer_uses_the_main_programs_folders_and_its_own_cache(self):
        """With default settings, shared commands write where the desktop
        viewer's do, and the command history goes to Cache_Files_VR."""
        root = _bootstrap_vr.PROJECT_ROOT
        norm = lambda path: os.path.normcase(os.path.normpath(path))  # noqa: E731
        self.assertEqual(norm(cfg.resolve_directory_path("$analysis_result$/Sequence_Logos")),
                         norm(os.path.join(root, "Analysis_Results", "Sequence_Logos")))
        self.assertEqual(norm(cfg.resolve_directory_path("$input_file$/Meta_Data")),
                         norm(os.path.join(root, "Input_Files", "Meta_Data")))
        # The history folder the default settings name; the viewers these
        # tests build use the neutral settings, which keep it out of the project.
        with tempfile.TemporaryDirectory() as empty:
            settings = os.path.join(empty, "viewer_settings.json")
            with open(settings, "w", encoding="utf-8") as handle:
                json.dump({}, handle)
            with mock.patch.dict(os.environ, {"SSN_VIEWER_SETTINGS_PATH": settings}):
                defaults = cfg.load_settings()
        self.assertEqual(norm(defaults["HISTORY_DIR"]),
                         norm(os.path.join(root, "Cache_Files_VR", "History")))
        # The client build alone stays in opt_vr.
        self.assertEqual(norm(vr_viewer.vr_app_search_dirs()[0]),
                         norm(os.path.join(_bootstrap_vr.OPT_VR_DIR, "player")))
        # An input path that climbs out of a folder starts at the project root too.
        self.assertEqual(norm(vr_viewer._input_path(os.path.join("..", "set.fasta"))),
                         norm(os.path.join(root, "..", "set.fasta")))

    def test_viewer_exposes_positions_for_commands(self):
        """viewer.pos used to be missing, so `save` raised AttributeError."""
        viewer = build_viewer()
        self.assertTrue(hasattr(viewer, "pos"))
        self.assertEqual(viewer.pos.shape[1], 3)

    def test_non_windows_terminal_fallback_exists(self):
        self.assertTrue(callable(getattr(vr_viewer, "_simple_terminal_loop", None)))


if __name__ == "__main__":
    unittest.main()
