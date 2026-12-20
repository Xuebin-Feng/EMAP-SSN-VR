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

"""What shared commands actually do in the headless viewer.

The compatibility probe reads source: a guarded ``getattr`` counts as
optional and a method that does nothing counts as present, so it passed while
`hide` never reached the headset, `label` and `logo` stopped at a missing
scheduler and `undo` left a deleted metadata column deleted. These run the
commands through the terminal's own dispatcher and check the effect: the
packets queued for the client, the files written and the state restored.
"""

import ast
import inspect
import io
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

OPT_VR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VR_SRC = os.path.join(OPT_VR, "src")
if VR_SRC not in sys.path:
    sys.path.insert(0, VR_SRC)

from tests.neutral_settings import install as _install_neutral_settings  # noqa: E402

_NEUTRAL = _install_neutral_settings(only_if_unset=True)  # removed when this process exits

import numpy as np  # noqa: E402

import _bootstrap_vr  # noqa: E402
import Settings_VR as cfg  # noqa: E402

with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
    import Background_Job_Scheduler_VR  # noqa: E402
    import Command_Engine  # noqa: E402
    import EMAPSSN_Viewer_VR as vr_viewer  # noqa: E402
    import Viewer_Command_Portal  # noqa: E402

_bootstrap_vr.install_settings_alias(cfg)

from utilities.Job_Cancellation import (  # noqa: E402
    CancellableFile,
    JobHandle,
    cancel_requested,
    current_job,
    forget_partial_path,
    note_partial_path,
    raise_if_cancelled,
)

from tests.cache_fixtures import publish_cache, use_inputs  # noqa: E402
from tests.test_opt_vr import build_viewer, run_command  # noqa: E402

#: A small alignment; its first row is the reference.
ALIGNED_ROWS = ("MKT-AYIAKQ", "MKTLAYIAKQ", "MRT-AYLAKQ", "MKT-GYIAKE", "MKS-AYIARQ", "MKT-AYIVKQ")
#: The network's canonical headers for ALIGNED_ROWS.
ALIGNED_HEADERS = tuple(f"sp|P{index:05d}|PROT{index}_TEST" for index in range(len(ALIGNED_ROWS)))


def write_msa(folder):
    """An MSA of ALIGNED_ROWS under ALIGNED_HEADERS."""
    path = os.path.join(folder, "msa.fasta")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for header, row in zip(ALIGNED_HEADERS, ALIGNED_ROWS):
            handle.write(f">{header}\n{row}\n")
    return path


def aligned_viewer():
    """A viewer whose network is ALIGNED_HEADERS, loading the configured MSA."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        viewer = vr_viewer.HeadlessViewer(
            len(ALIGNED_HEADERS), list(ALIGNED_HEADERS), list(ALIGNED_HEADERS), {}
        )
    viewer.pos = np.zeros((len(ALIGNED_HEADERS), 3), dtype=np.float32)
    viewer.original_pos = viewer.pos.copy()
    return viewer


def patch_settings(test, **values):
    for name, value in values.items():
        patcher = mock.patch.object(cfg, name, value, create=True)
        patcher.start()
        test.addCleanup(patcher.stop)


def drain(viewer):
    """Return every packet queued for the client, emptying the queue."""
    packets = []
    while not viewer.update_queue.empty():
        packets.append(viewer.update_queue.get_nowait())
    return packets


def wait_for(predicate, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


class RecordingContext:
    """A bound command context, as the portal binds one, that keeps the reports."""

    portal = None

    def __init__(self):
        self.reports = []

    def report(self, status, message, artifact):
        self.reports.append((status, None if message is None else str(message)))


class HidePacketTests(unittest.TestCase):
    """`hide` changes the visibility the client draws, so it must send it."""

    def setUp(self):
        self.viewer = build_viewer()
        # As while a client is connected, every packet stays queued to be sent.
        self.viewer.is_connected = True

    def test_hide_queues_the_new_visibility(self):
        run_command(self.viewer, 'hide "P00001"')
        packets = drain(self.viewer)
        self.assertEqual(len(packets), 1, "one packet, not none and not two")
        self.assertIs(packets[0]["visible"][1], False)
        self.assertEqual(packets[0]["visible"].count(False), 1)

    def test_hiding_the_selection_queues_it_too(self):
        run_command(self.viewer, 'select "P00002"')
        self.assertEqual(drain(self.viewer), [], "selecting changes nothing the client draws")
        run_command(self.viewer, "hide")
        packets = drain(self.viewer)
        self.assertEqual(len(packets), 1)
        self.assertIs(packets[0]["visible"][2], False)

    def test_a_hide_that_matches_nothing_sends_nothing(self):
        run_command(self.viewer, 'hide "P00001"')
        drain(self.viewer)
        run_command(self.viewer, 'hide "P00001"')
        self.assertEqual(drain(self.viewer), [])

    def test_commands_that_send_the_nodes_themselves_send_once(self):
        run_command(self.viewer, 'hide "P00001"')
        drain(self.viewer)
        for command in ("reset hide", "undo", "redo"):
            with self.subTest(command=command):
                run_command(self.viewer, command)
                self.assertEqual(len(drain(self.viewer)), 1)

    def test_unhide_and_show_queue_visibility_and_noop_sends_nothing(self):
        run_command(self.viewer, 'hide "P00001"|"P00002"')
        drain(self.viewer)
        self.assertIs(bool(self.viewer.visible_mask[1]), False)
        self.assertIs(bool(self.viewer.visible_mask[2]), False)

        # Partial unhide via `show <EXPR>` queues one packet restoring node 1 only.
        output = run_command(self.viewer, 'show "P00001"')
        self.assertIn("Unhidden 1 node", output)
        packets = drain(self.viewer)
        self.assertEqual(len(packets), 1)
        self.assertIs(packets[0]["visible"][1], True)
        self.assertIs(packets[0]["visible"][2], False)

        # Already-visible expression sends nothing and pushes no undo step.
        undo_before = len(self.viewer.undo_stack)
        run_command(self.viewer, 'unhide "P00001"')
        self.assertEqual(drain(self.viewer), [])
        self.assertEqual(len(self.viewer.undo_stack), undo_before)

        # `unhide` restores remaining hidden node in one packet; undo/redo work.
        run_command(self.viewer, "unhide")
        packets = drain(self.viewer)
        self.assertEqual(len(packets), 1)
        self.assertTrue(all(packets[0]["visible"]))

        run_command(self.viewer, "undo")
        packets = drain(self.viewer)
        self.assertEqual(len(packets), 1)
        self.assertIs(packets[0]["visible"][2], False)

    def test_order_and_layer_update_render_order_and_undo_in_vr(self):
        run_command(self.viewer, 'order "P00001" front "P00002" back')
        self.assertEqual(int(self.viewer.node_render_order[0]), 2)
        self.assertEqual(int(self.viewer.node_render_order[-1]), 1)

        # `layer reset` restores internal index order and is undoable.
        output = run_command(self.viewer, "layer reset")
        self.assertIn("Reset successful: node order.", output)
        self.assertEqual(self.viewer.node_render_order.tolist(), list(range(self.viewer.n_nodes)))

        run_command(self.viewer, "undo")
        self.assertEqual(int(self.viewer.node_render_order[0]), 2)
        self.assertEqual(int(self.viewer.node_render_order[-1]), 1)


class HideSingleTests(unittest.TestCase):
    """`hide single` on a cache without a similarity threshold."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_a_umap_cache_counts_every_edge(self):
        cache = publish_cache(self.root, umap_neighbors=2)
        use_inputs(self, cache)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            viewer = vr_viewer.open_layout_session()
        self.assertIsNone(cfg.SIMILARITY_THRESHOLD)
        self.assertEqual(viewer.current_slider_threshold, float("-inf"))

        output = run_command(viewer, "hide single")
        self.assertNotIn("Traceback", output)
        self.assertIn("No single/free nodes found", output)

        # Hide node 0's neighbours; with no threshold node 0 is then free.
        neighbours = {int(b) for a, b in viewer.edges if a == 0} | {
            int(a) for a, b in viewer.edges if b == 0
        }
        viewer.visible_mask[sorted(neighbours)] = False
        output = run_command(viewer, "hide single")
        self.assertNotIn("Traceback", output)
        self.assertFalse(viewer.visible_mask[0])

    def test_a_threshold_cache_keeps_its_threshold(self):
        cache = publish_cache(self.root, similarity_threshold=0.45)
        use_inputs(self, cache)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            viewer = vr_viewer.open_layout_session()
        self.assertEqual(viewer.current_slider_threshold, 0.45)


class ResetTests(unittest.TestCase):
    """`reset` is the main program's, render order and colour names included."""

    def test_reset_order_restores_the_render_order(self):
        viewer = build_viewer()
        viewer.promote_nodes([3, 4])
        self.assertNotEqual(viewer.node_render_order.tolist(), list(range(viewer.n_nodes)))
        output = run_command(viewer, "reset order")
        self.assertIn("Reset successful: node order.", output)
        self.assertEqual(viewer.node_render_order.tolist(), list(range(viewer.n_nodes)))

        run_command(viewer, "undo")
        self.assertEqual(viewer.node_render_order[-2:].tolist(), [3, 4])

    def test_reset_colours_takes_any_colour_the_settings_name(self):
        for value in ("red", "#f00", "#ff0000"):
            with self.subTest(value=value):
                patch_settings(self, INITIAL_NODE_COLOR=value)
                viewer = build_viewer()
                viewer.current_colors[:] = [0.0, 1.0, 0.0, 1.0]
                run_command(viewer, "reset colors")
                np.testing.assert_allclose(viewer.current_colors[0], [1.0, 0.0, 0.0, 1.0])

    def test_reset_returns_its_message(self):
        viewer = build_viewer()
        with redirect_stdout(io.StringIO()):
            message = Command_Engine.execute_reset(viewer, ["hidden"])
        self.assertEqual(message, "Reset successful: hidden.")

    def test_an_unknown_target_resets_nothing(self):
        viewer = build_viewer()
        viewer.visible_mask[0] = False
        output = run_command(viewer, "reset hide bogus")
        self.assertIn("Unknown reset target(s): bogus", output)
        self.assertFalse(viewer.visible_mask[0])
        self.assertEqual(viewer.undo_stack, [])

    def test_reset_alpha_restores_opacity_keeps_rgb_and_is_undoable(self):
        viewer = build_viewer()
        viewer.current_colors[:] = [0.2, 0.6, 0.8, 0.3]
        rgb_before = viewer.current_colors[:, :3].copy()

        output = run_command(viewer, "reset opacities")
        self.assertIn("Reset successful: alpha.", output)
        self.assertIn("transparency", output)
        np.testing.assert_allclose(viewer.current_colors[:, :3], rgb_before)
        np.testing.assert_allclose(viewer.current_colors[:, 3], np.ones(viewer.n_nodes))
        self.assertEqual(len(viewer.undo_stack), 1)

        # Already opaque: no extra undo entry.
        run_command(viewer, "reset alpha")
        self.assertEqual(len(viewer.undo_stack), 1)

        run_command(viewer, "undo")
        np.testing.assert_allclose(viewer.current_colors[:, 3], np.full(viewer.n_nodes, 0.3, dtype=np.float32))

    def test_reset_selection_clears_selection_without_pushing_undo(self):
        viewer = build_viewer()
        viewer.selected_indices = [0, 2, 4]
        output = run_command(viewer, "reset selection")
        self.assertIn("Reset successful: selection.", output)
        self.assertIn("the selection", output)
        self.assertEqual(viewer.selected_indices, [])
        self.assertEqual(viewer.undo_stack, [])

    def test_reset_zoom_refuses_atomically_and_reset_cutoff_works_in_ssn(self):
        for target in ("zoom", "view"):
            with self.subTest(target=target):
                viewer = build_viewer()
                viewer.current_colors[:] = [0.9, 0.1, 0.2, 1.0]
                before = viewer.current_colors.copy()
                output = run_command(viewer, f"reset colors {target}")
                self.assertIn("not available", output)
                np.testing.assert_array_equal(viewer.current_colors, before)
                self.assertEqual(viewer.undo_stack, [])

        for target in ("cutoff", "threshold"):
            with self.subTest(target=target, mode="ssn"):
                patch_settings(self, UMAP_MODE=False)
                viewer = build_viewer()
                viewer.current_colors[:] = [0.9, 0.1, 0.2, 1.0]
                viewer.current_slider_threshold = 0.75
                viewer.slider_cutoff_active = True
                output = run_command(viewer, f"reset colors {target}")
                self.assertIn("Reset successful: colors, cutoff.", output)
                self.assertFalse(viewer.slider_cutoff_active)

            with self.subTest(target=target, mode="umap"):
                patch_settings(self, UMAP_MODE=True)
                viewer = build_viewer()
                viewer.current_colors[:] = [0.9, 0.1, 0.2, 1.0]
                before = viewer.current_colors.copy()
                output = run_command(viewer, f"reset colors {target}")
                self.assertIn("SSN mode only", output)
                np.testing.assert_array_equal(viewer.current_colors, before)
                self.assertEqual(viewer.undo_stack, [])

    def test_command_reset_shortcuts_restore_state_in_vr(self):
        viewer = build_viewer()
        viewer.current_colors[:] = [0.9, 0.1, 0.2, 0.4]
        viewer.current_sizes[:] = 25.0
        viewer.current_shapes[:] = "star"
        output = run_command(viewer, "style reset color")
        self.assertIn("Reset successful: colors.", output)
        self.assertEqual(viewer.current_shapes[0], "star")
        self.assertEqual(viewer.current_sizes[0], 25.0)

        output = run_command(viewer, "style reset")
        self.assertIn("Reset successful: styles.", output)
        self.assertEqual(viewer.current_shapes[0], "disc")
        self.assertEqual(viewer.current_sizes[0], cfg.NODE_SIZE)
        np.testing.assert_allclose(viewer.current_colors[:, 3], np.ones(viewer.n_nodes))

        viewer.visible_mask[0] = False
        self.assertIn("Reset successful: hidden.", run_command(viewer, "hide reset"))
        self.assertTrue(viewer.visible_mask[0])

        viewer.group_labels[0].add("kinases")
        self.assertIn("Reset successful: groups.", run_command(viewer, "group reset"))
        self.assertEqual(viewer.group_labels[0], set())

        viewer.cluster_labels = np.ones(viewer.n_nodes, dtype=int)
        self.assertIn("Reset successful: clusters.", run_command(viewer, "cluster reset"))
        self.assertIsNone(viewer.cluster_labels)

        viewer.selected_indices = [0, 1]
        self.assertIn("Reset successful: selection.", run_command(viewer, "select reset"))
        self.assertEqual(viewer.selected_indices, [])

    def test_unsupported_command_reset_shortcuts_fail_without_changing_state(self):
        for cmd, expected in (
            ("label reset", "reset cluster"),
            ("zoom reset", "not available in the VR viewer"),
        ):
            with self.subTest(cmd=cmd):
                viewer = build_viewer()
                viewer.current_colors[:] = [0.9, 0.1, 0.2, 1.0]
                viewer.visible_mask[0] = False
                viewer.group_labels[0].add("kinases")
                viewer.cluster_labels = np.ones(viewer.n_nodes, dtype=int)
                before_colors = viewer.current_colors.copy()
                before_clusters = viewer.cluster_labels.copy()

                output = run_command(viewer, cmd)
                self.assertIn(expected, output)
                np.testing.assert_array_equal(viewer.current_colors, before_colors)
                self.assertFalse(viewer.visible_mask[0])
                self.assertIn("kinases", viewer.group_labels[0])
                np.testing.assert_array_equal(viewer.cluster_labels, before_clusters)
                self.assertEqual(viewer.undo_stack, [])

        # `cutoff reset` is supported in SSN mode and restores baseline without touching other state.
        viewer = build_viewer()
        viewer.current_colors[:] = [0.9, 0.1, 0.2, 1.0]
        viewer.slider_cutoff_active = True
        before_colors = viewer.current_colors.copy()
        output = run_command(viewer, "cutoff reset")
        self.assertIn("Reset successful: cutoff.", output)
        self.assertFalse(viewer.slider_cutoff_active)
        np.testing.assert_array_equal(viewer.current_colors, before_colors)


class UndoTests(unittest.TestCase):
    """Undo restores everything a command changed, and says whether it did."""

    def setUp(self):
        # `meta` reads the metadata folder setting; the default is a folder in
        # the project root, which no test may touch.
        metadata_folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, metadata_folder, True)
        patch_settings(self, METADATA_DIR=metadata_folder)
        self.viewer = build_viewer()
        self.viewer.metadata["Organism"] = {
            "type": "text",
            "values": np.array([f"org{index}" for index in range(self.viewer.n_nodes)], dtype=object),
        }

    def test_undo_brings_a_deleted_metadata_column_back(self):
        output = run_command(self.viewer, "meta delete Organism")
        self.assertIn("Deleted metadata columns: Organism.", output)
        self.assertNotIn("Organism", self.viewer.metadata)

        self.assertIn("Undo successful.", run_command(self.viewer, "undo"))
        self.assertEqual(list(self.viewer.metadata), ["Length", "Organism"])
        self.assertEqual(self.viewer.metadata["Organism"]["values"][3], "org3")

        run_command(self.viewer, "redo")
        self.assertNotIn("Organism", self.viewer.metadata)

    def test_undo_restores_the_clustering_parameters(self):
        viewer = self.viewer
        viewer.cluster_labels = np.zeros(viewer.n_nodes, dtype=int)
        viewer.last_cluster_params = ("LEIDEN_1.0", 2)
        viewer._save_state()
        viewer.cluster_labels = np.ones(viewer.n_nodes, dtype=int)
        viewer.last_cluster_params = ("LEIDEN_2.0", 5)

        run_command(viewer, "undo")
        self.assertEqual(viewer.last_cluster_params, ("LEIDEN_1.0", 2))
        self.assertEqual(viewer.cluster_labels.tolist(), [0] * viewer.n_nodes)
        run_command(viewer, "redo")
        self.assertEqual(viewer.last_cluster_params, ("LEIDEN_2.0", 5))

    def test_undo_restores_the_positions_and_custom_datasets(self):
        viewer = self.viewer
        viewer.custom_scores = np.arange(viewer.n_nodes, dtype=float)
        viewer._cacheable_attrs.add("custom_scores")
        original = viewer.pos.copy()
        viewer._save_state()
        viewer.pos = viewer.pos + 1.0
        viewer.custom_scores = viewer.custom_scores * 0

        run_command(viewer, "undo")
        np.testing.assert_array_equal(viewer.pos, original)
        self.assertEqual(viewer.custom_scores.tolist(), list(range(viewer.n_nodes)))

    def test_undo_and_redo_say_whether_anything_changed(self):
        viewer = self.viewer
        with redirect_stdout(io.StringIO()):
            self.assertFalse(viewer._do_undo())
            self.assertFalse(viewer._do_redo())
            viewer._save_state()
            self.assertTrue(viewer._do_undo())
            self.assertTrue(viewer._do_redo())

    def test_the_command_report_matches_what_happened(self):
        viewer = self.viewer
        run_command(viewer, 'hide "P00001"')
        for command, expected in (
            ("undo", "Undo successful."),
            ("undo", "Nothing to undo."),
            ("redo", "Redo successful."),
            ("redo", "Nothing to redo."),
        ):
            context = RecordingContext()
            with Viewer_Command_Portal.bind(context):
                output = run_command(viewer, command)
            with self.subTest(command=command, expected=expected):
                self.assertIn(expected, output)
                self.assertIn(("succeeded", expected), context.reports)


class UndoStepTests(unittest.TestCase):
    """`undo N` and `redo N` report once, and send the headset the result once."""

    def setUp(self):
        self.viewer = build_viewer()
        for step in range(3):
            self.viewer._save_state()
            self.viewer.pos = self.viewer.pos + 1.0

    def test_a_count_reports_once_and_updates_the_headset_once(self):
        viewer = self.viewer
        for command, text in (("undo 3", "Undid 3 steps."), ("redo 2", "Redid 2 steps.")):
            with self.subTest(command=command), \
                    mock.patch.object(viewer, "update_nodes") as nodes, \
                    mock.patch.object(viewer, "update_edges") as edges:
                output = run_command(viewer, command)

                self.assertIn(text, output)
                self.assertNotIn("successful", output)
                self.assertEqual(viewer.console_text.text, text)
                self.assertEqual((nodes.call_count, edges.call_count), (1, 1))

    def test_a_single_undo_still_reports_itself(self):
        self.assertIn("Undo successful.", run_command(self.viewer, "undo"))


class HeadsetNoteTests(unittest.TestCase):
    """A command that succeeds but changes what the headset does not show says so.

    That is what the protocol cannot carry and the alpha of a colour, which the
    reference client ignores. The note is added where the viewer dispatches a
    command, from HEADSET_LIMITS, a table of viewer attributes that names no
    command: every command is watched alike, so none of them knows about it.
    """

    SELECTION = "(Not shown in the headset: the selection.)"
    SHAPES = "(Not shown in the headset: node shapes.)"
    POSITIONS = "(Not shown in the headset: node position changes after the headset connects.)"
    TRANSPARENCY = "(Not shown in the headset: transparency.)"

    def setUp(self):
        self.viewer = build_viewer()
        self.viewer.cluster_labels = np.array([0] * 5 + [1] * 5 + [-1] * 2)
        self.viewer.group_labels = [set() for _ in range(self.viewer.n_nodes)]

    def test_select_says_the_headset_does_not_show_the_selection(self):
        output = run_command(self.viewer, "select #cluster_0#")
        self.assertIn("Selected 5 nodes", output)
        # The note ends the output, after the command's own report.
        self.assertTrue(output.rstrip().endswith(self.SELECTION), output)

    def test_a_select_that_changes_nothing_says_nothing(self):
        run_command(self.viewer, "select #cluster_0#")
        self.assertNotIn("Not shown in the headset", run_command(self.viewer, "select #cluster_0#"))

    def test_a_failed_command_gets_no_note(self):
        output = run_command(self.viewer, "select #nope#")
        self.assertIn("Selection failed", output)
        self.assertNotIn("Not shown in the headset", output)

    def test_a_shape_the_headset_cannot_draw_is_noted_and_a_colour_is_not(self):
        output = run_command(self.viewer, "style red #cluster_0#")
        self.assertIn("Applied: 5 nodes (red)", output)
        self.assertNotIn("Not shown in the headset", output)

        output = run_command(self.viewer, "style #cluster_0# triangle")
        self.assertIn("Applied: 5 nodes (triangle_up)", output)
        self.assertTrue(output.rstrip().endswith(self.SHAPES), output)

        # The same shape again changes nothing.
        self.assertNotIn(
            "Not shown in the headset", run_command(self.viewer, "style #cluster_0# triangle")
        )

    def test_reset_notes_only_the_targets_the_headset_cannot_show(self):
        viewer = self.viewer
        viewer.current_shapes[:] = "star"
        viewer.current_colors[:] = [0.0, 1.0, 0.0, 1.0]
        viewer.pos = viewer.pos + 1.0

        self.assertNotIn("Not shown in the headset", run_command(viewer, "reset colors"))
        self.assertTrue(run_command(viewer, "reset shapes").rstrip().endswith(self.SHAPES))
        self.assertTrue(run_command(viewer, "reset network").rstrip().endswith(self.POSITIONS))
        # Nothing left to reset: the command succeeds, and there is nothing to note.
        self.assertNotIn("Not shown in the headset", run_command(viewer, "reset shapes network"))

    def test_reset_naming_both_says_both_in_one_note(self):
        viewer = self.viewer
        viewer.current_shapes[:] = "star"
        viewer.pos = viewer.pos + 1.0
        output = run_command(viewer, "reset shapes network")
        self.assertEqual(output.count("Not shown in the headset"), 1)
        self.assertTrue(
            output.rstrip().endswith(
                "(Not shown in the headset: node shapes "
                "and node position changes after the headset connects.)"
            ),
            output,
        )

    def test_undo_and_redo_note_a_restored_layout(self):
        viewer = self.viewer
        original = viewer.pos.copy()
        viewer._save_state()
        viewer.pos = viewer.pos + 1.0

        output = run_command(viewer, "undo")
        np.testing.assert_array_equal(viewer.pos, original)
        self.assertTrue(output.rstrip().endswith(self.POSITIONS), output)
        self.assertTrue(run_command(viewer, "redo").rstrip().endswith(self.POSITIONS))

    def test_undo_and_redo_note_a_restored_shape(self):
        viewer = self.viewer
        run_command(viewer, "style #cluster_0# star")
        self.assertTrue(run_command(viewer, "undo").rstrip().endswith(self.SHAPES))
        self.assertTrue(run_command(viewer, "redo").rstrip().endswith(self.SHAPES))

    def test_undoing_a_colour_change_restores_nothing_the_headset_lacks(self):
        run_command(self.viewer, "style red #cluster_0#")
        self.assertNotIn("Not shown in the headset", run_command(self.viewer, "undo"))
        self.assertNotIn("Not shown in the headset", run_command(self.viewer, "redo"))

    def test_the_rows_are_viewer_attributes_in_print_order_and_name_no_command(self):
        self.assertEqual(
            [(row[0], row[1]) for row in Command_Engine.HEADSET_LIMITS],
            [
                ("current_shapes", "node shapes"),
                ("pos", "node position changes after the headset connects"),
                ("selected_indices", "the selection"),
                ("current_colors", "transparency"),
            ],
        )
        self.assertIsInstance(Command_Engine.HEADSET_LIMITS, tuple)

    def test_a_row_may_watch_only_part_of_an_attribute(self):
        # The third item of a row picks the part of the attribute that is watched.
        self.viewer.current_colors[:, 2] = 1.0
        patched = (("current_colors", "the blue channel", lambda colors: colors[:, 2]),)
        with mock.patch.object(Command_Engine, "HEADSET_LIMITS", patched):
            # The nodes have a blue channel of 1, which this color keeps.
            self.assertNotIn(
                "Not shown in the headset", run_command(self.viewer, "style #00ffff #cluster_0#")
            )
            output = run_command(self.viewer, "style #ff0000 #cluster_0#")
        self.assertTrue(output.rstrip().endswith("(Not shown in the headset: the blue channel.)"), output)

    def test_headset_notes_takes_only_the_viewer(self):
        with redirect_stdout(io.StringIO()) as output:
            with Command_Engine.headset_notes(self.viewer):
                Command_Engine.command_succeeded(self.viewer, "done")
                self.viewer.current_colors[0, 3] = 0.4
        self.assertTrue(output.getvalue().rstrip().endswith(self.TRANSPARENCY), output.getvalue())

    def test_an_alpha_the_headset_does_not_show_is_noted_and_a_colour_is_not(self):
        output = run_command(self.viewer, "style #cluster_0# <red,50%>")
        self.assertIn("Applied: 5 nodes (red, 50%)", output)
        self.assertTrue(output.rstrip().endswith(self.TRANSPARENCY), output)

        # A colour alone leaves the alpha, translucent nodes included, where it was.
        for command in ("style #cluster_0# blue", "style #cluster_0# <green>", "style #cluster_0# #112233"):
            with self.subTest(command=command):
                output = run_command(self.viewer, command)
                self.assertIn("Applied: 5 nodes", output)
                self.assertNotIn("Not shown in the headset", output)
        np.testing.assert_allclose(self.viewer.current_colors[:5, 3], 0.5)

        # The same alpha again changes nothing, and a node outside the target is untouched.
        self.assertNotIn("Not shown in the headset", run_command(self.viewer, "style #cluster_0# 50%"))
        self.assertNotIn("Not shown in the headset", run_command(self.viewer, "style #cluster_1# 100%"))

        output = run_command(self.viewer, "style #cluster_0# 100%")
        self.assertTrue(output.rstrip().endswith(self.TRANSPARENCY), output)

    def test_an_alpha_and_a_shape_are_noted_together(self):
        output = run_command(self.viewer, "style #cluster_0# <40%,star>")
        self.assertEqual(output.count("Not shown in the headset"), 1)
        self.assertTrue(
            output.rstrip().endswith("(Not shown in the headset: node shapes and transparency.)"), output
        )

    def test_an_alpha_in_an_eight_digit_hex_is_noted(self):
        self.assertTrue(
            run_command(self.viewer, "style #cluster_0# #ff000080").rstrip().endswith(self.TRANSPARENCY)
        )

    def test_a_refused_alpha_gets_no_note(self):
        output = run_command(self.viewer, "style #cluster_0# <50%,20%>")
        self.assertIn("two items of one kind", output)
        self.assertNotIn("Not shown in the headset", output)

    def test_reset_notes_a_restored_alpha(self):
        viewer = self.viewer
        run_command(viewer, "style #cluster_0# 30%")
        self.assertTrue(run_command(viewer, "reset colors").rstrip().endswith(self.TRANSPARENCY))
        np.testing.assert_array_equal(viewer.current_colors[:, 3], np.ones(viewer.n_nodes))
        self.assertNotIn("Not shown in the headset", run_command(viewer, "reset colors"))

    def test_undo_and_redo_note_a_restored_alpha(self):
        viewer = self.viewer
        run_command(viewer, "style #cluster_0# 30%")
        self.assertTrue(run_command(viewer, "undo").rstrip().endswith(self.TRANSPARENCY))
        self.assertTrue(run_command(viewer, "redo").rstrip().endswith(self.TRANSPARENCY))

    def test_cluster_and_spectrum_note_the_alpha_they_change(self):
        viewer = self.viewer
        # cluster gives the nodes of noise a 40 % alpha.
        self.assertTrue(run_command(viewer, "cluster").rstrip().endswith(self.TRANSPARENCY))
        viewer.current_colors[:, 3] = 0.5
        output = run_command(viewer, "spectrum {Length}")
        self.assertIn("Spectrum coloring applied", output)
        self.assertTrue(output.rstrip().endswith(self.TRANSPARENCY), output)

    def test_any_command_that_lowers_an_alpha_is_noted(self):
        # The watch is the dispatcher's, so a command needs nothing of its own for it
        # (distribution, which needs an alignment, recolors the same way).
        viewer = self.viewer
        with redirect_stdout(io.StringIO()) as output:
            with Command_Engine.headset_notes(viewer):
                viewer.current_colors[:3, 3] = 0.2
                Command_Engine.command_succeeded(viewer, "recolored")
        self.assertTrue(output.getvalue().rstrip().endswith(self.TRANSPARENCY), output.getvalue())

    def test_a_command_that_changes_the_selection_as_a_side_effect_is_noted(self):
        viewer = self.viewer
        run_command(viewer, "select #cluster_0#")
        # hide drops the hidden nodes from the selection.
        output = run_command(viewer, "hide #cluster_0#")
        self.assertIn("Hidden 5 nodes", output)
        self.assertEqual(list(viewer.selected_indices), [])
        self.assertTrue(output.rstrip().endswith(self.SELECTION), output)

    def test_a_command_that_changes_nothing_watched_gets_no_note(self):
        for command in ("style #cluster_0# red", "hide #cluster_1#", "reset hide"):
            with self.subTest(command=command):
                self.assertNotIn("Not shown in the headset", run_command(self.viewer, command))

    def test_a_cancelled_command_gets_no_note(self):
        viewer = self.viewer
        with redirect_stdout(io.StringIO()) as output:
            with Command_Engine.headset_notes(viewer):
                Command_Engine.command_cancelled(viewer, "stopped")
                viewer.selected_indices = [1]
        self.assertEqual(output.getvalue(), "")

    def test_each_line_of_a_script_is_noted_as_typed(self):
        with tempfile.TemporaryDirectory() as folder:
            script = os.path.join(folder, "steps.txt")
            with open(script, "w", encoding="utf-8") as handle:
                handle.write("select #cluster_0#\nstyle red #cluster_0#\nselect #cluster_1#\n")
            output = run_command(self.viewer, f"run {script}")
        self.assertIn("Batch execution completed: 3 commands run.", output)
        # style leaves nothing selected, so it changes the selection too.
        self.assertEqual(output.count(self.SELECTION), 3)

    def test_a_command_run_outside_the_dispatcher_prints_no_note(self):
        from commands import select

        output = io.StringIO()
        with redirect_stdout(output):
            select.run(self.viewer, ["#cluster_0#"])
        self.assertNotIn("Not shown in the headset", output.getvalue())

    def test_a_command_that_raises_gets_no_note(self):
        viewer = self.viewer
        with redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(RuntimeError):
                with Command_Engine.headset_notes(viewer):
                    Command_Engine.command_succeeded(viewer, "done")
                    viewer.selected_indices = [1]
                    raise RuntimeError("boom")
        self.assertEqual(output.getvalue(), "")

    def test_a_failure_after_a_success_keeps_the_command_failed(self):
        viewer = self.viewer
        with redirect_stdout(io.StringIO()) as output:
            with Command_Engine.headset_notes(viewer):
                Command_Engine.command_succeeded(viewer, "part")
                Command_Engine.command_failed(viewer, "rest")
                Command_Engine.command_succeeded(viewer, "again")
                viewer.selected_indices = [1]
        self.assertEqual(output.getvalue(), "")


class HelpReadsDeclarationsTests(unittest.TestCase):
    """`help` describes VR's own commands from what their modules declare."""

    def test_each_vr_command_declares_the_summary_help_prints(self):
        from commands import help as help_command
        from desktop.Command_Metadata import declarations

        self.assertFalse(hasattr(help_command, "LOCAL_SUMMARIES"))
        viewer = build_viewer()
        output = run_command(viewer, "help")
        for name in ("export", "help", "jobs", "meta", "run"):
            with self.subTest(command=name):
                summary = declarations(name).catalog_entry["summary"]
                self.assertIn(summary, output)

    def test_the_terminals_own_words_come_from_the_engine(self):
        from commands import help as help_command

        self.assertIs(help_command.TERMINAL_COMMANDS, Command_Engine.TERMINAL_COMMANDS)
        output = run_command(build_viewer(), "help exit")
        self.assertIn(Command_Engine.TERMINAL_COMMANDS["exit"], output)


class ArtifactTests(unittest.TestCase):
    """`logo` and `label` queue their work and write their files."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        msa = write_msa(self.root)
        self.results = os.path.join(self.root, "results")
        patch_settings(
            self,
            MSA_FILE=msa,
            ALIGNMENT_REFERENCE=ALIGNED_HEADERS[0],
            ALIGNMENT_OFFSET=0,
            ANALYSIS_RESULT_DIR=self.results,
        )
        self.viewer = aligned_viewer()
        self.assertTrue(self.viewer.alignment.has_reference)
        self.viewer.cluster_labels = np.array([0, 0, 0, 1, 1, 1])
        self.viewer.last_cluster_params = ("LEIDEN_1.0", 2)

        self.addCleanup(self.viewer.background_job_scheduler.shutdown)

        console = mock.patch.object(vr_viewer.CONSOLE, "message")
        self.reports = console.start()
        self.addCleanup(console.stop)

    def finish(self):
        scheduler = self.viewer.background_job_scheduler
        # The workers print their progress; keep it out of the test output.
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            finished = wait_for(lambda: scheduler.queue_depth == 0)
        self.assertTrue(finished, "the job did not finish")
        return "\n".join(str(call.args[0]) for call in self.reports.call_args_list)

    def written(self, folder):
        directory = os.path.join(self.results, folder)
        return sorted(os.listdir(directory)) if os.path.isdir(directory) else []

    def test_logo_writes_its_image(self):
        output = run_command(self.viewer, "logo [2-5] vr_logo.svg")
        self.assertIn("Queued background job", output)
        self.assertNotIn("unavailable", output)
        reports = self.finish()
        self.assertEqual(self.written("Sequence_Logos"), ["vr_logo.svg"])
        self.assertIn("completed", reports)
        self.assertIn(os.path.join(self.results, "Sequence_Logos", "vr_logo.svg"), reports)

    def test_label_writes_its_workbook(self):
        output = run_command(self.viewer, "label")
        self.assertIn("Queued background job", output)
        self.assertNotIn("unavailable", output)
        reports = self.finish()
        workbooks = self.written("Cluster_Label")
        self.assertEqual(len(workbooks), 1, workbooks)
        self.assertTrue(workbooks[0].endswith(".xlsx"))
        self.assertIn("completed", reports)
        self.assertIn(os.path.join(self.results, "Cluster_Label", workbooks[0]), reports)

    def test_a_reserved_output_is_refused(self):
        release = threading.Event()
        scheduler = self.viewer.background_job_scheduler
        blocker = os.path.join(self.results, "blocker.txt")
        with redirect_stdout(io.StringIO()):
            scheduler.enqueue("test", "blocker", None, lambda _: release.wait(30) and {}, blocker)
        run_command(self.viewer, "logo [2-5] vr_logo.svg")
        output = run_command(self.viewer, "logo [2-5] vr_logo.svg")
        release.set()
        self.assertIn("already reserved by a background job", output)
        self.finish()
        self.assertEqual(self.written("Sequence_Logos"), ["vr_logo.svg"])

    def test_a_waiting_logo_job_is_listed_and_cancelled_and_frees_its_file(self):
        release = threading.Event()
        self.addCleanup(release.set)
        scheduler = self.viewer.background_job_scheduler
        with redirect_stdout(io.StringIO()):
            scheduler.enqueue("test", "blocker", None, lambda _: release.wait(30) and {}, os.path.join(self.results, "blocker.txt"))
        run_command(self.viewer, "logo [2-5] vr_logo.svg")
        listing = run_command(self.viewer, "jobs")
        self.assertRegex(listing, r"#2\s+waiting\s+logo -> vr_logo\.svg\s+\(files\)")
        self.assertIn("2 jobs waiting or running", listing)
        self.assertIn("Cancelled 1 job: #2 logo -> vr_logo.svg.", run_command(self.viewer, "jobs cancel 2"))
        release.set()
        self.finish()
        self.assertEqual(self.written("Sequence_Logos"), [], "a cancelled job writes nothing")
        self.assertIn("No background job waits or runs", run_command(self.viewer, "jobs"))
        run_command(self.viewer, "logo [2-5] vr_logo.svg")
        self.finish()
        self.assertEqual(self.written("Sequence_Logos"), ["vr_logo.svg"], "its file was free to use again")

    def test_a_running_logo_job_stops_at_its_next_check_point_and_leaves_nothing(self):
        """The shared worker's own check points reach the handle the scheduler bound to its thread."""
        from utilities import Alignment_Profiles

        real = Alignment_Profiles.calculate_logo_matrix
        reached = threading.Event()

        def waits_for_the_stop(*args, **kwargs):
            reached.set()
            wait_for(cancel_requested, 30)
            return real(*args, **kwargs)

        patcher = mock.patch.object(Alignment_Profiles, "calculate_logo_matrix", waits_for_the_stop)
        patcher.start()
        self.addCleanup(patcher.stop)
        run_command(self.viewer, "logo [2-5] vr_logo.svg")
        self.assertTrue(reached.wait(30), "the job did not start")
        self.assertRegex(run_command(self.viewer, "jobs"), r"#1\s+running\s+logo -> vr_logo\.svg\s+\(files\)")
        self.assertIn("Told 1 running job to stop: #1 logo -> vr_logo.svg.", run_command(self.viewer, "jobs cancel all"))
        reports = self.finish()
        self.assertIn("Background job #1 was stopped before it finished: logo -> vr_logo.svg", reports)
        self.assertNotIn("completed", reports)
        self.assertEqual(self.written("Sequence_Logos"), [], "no image and no partial file")
        self.assertFalse(self.viewer.background_job_scheduler.is_output_path_reserved(
            os.path.join(self.results, "Sequence_Logos", "vr_logo.svg")))


class SchedulerTests(unittest.TestCase):
    """The scheduler's own contract, which `label` and `logo` rely on."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.reports = []
        self.scheduler = Background_Job_Scheduler_VR.BackgroundJobScheduler(say=self.reports.append)
        self.addCleanup(self.scheduler.shutdown)

    def enqueue(self, worker, name="out.txt", **kwargs):
        with redirect_stdout(io.StringIO()):
            return self.scheduler.enqueue(
                "test", f"test -> {name}", None, worker, os.path.join(self.root, name), **kwargs
            )

    def test_jobs_run_in_order_and_release_their_outputs(self):
        order = []
        self.enqueue(lambda _: order.append(1) or {}, "a.txt")
        self.enqueue(lambda _: order.append(2) or {}, "b.txt")
        self.assertTrue(wait_for(lambda: self.scheduler.queue_depth == 0))
        self.assertEqual(order, [1, 2])
        self.assertFalse(self.scheduler.is_output_path_reserved(os.path.join(self.root, "a.txt")))

    def test_an_existing_file_needs_overwrite(self):
        path = os.path.join(self.root, "out.txt")
        open(path, "w").close()
        with self.assertRaises(FileExistsError):
            self.enqueue(lambda _: {})
        self.enqueue(lambda _: {}, allow_overwrite=True)

    def test_a_failure_is_reported_and_the_queue_continues(self):
        def fail(_):
            raise ValueError("no luck")

        self.enqueue(fail, "a.txt")
        self.enqueue(lambda _: {"message": "fine"}, "b.txt")
        self.assertTrue(wait_for(lambda: self.scheduler.queue_depth == 0))
        text = "\n".join(self.reports)
        self.assertIn("Background job #1 failed", text)
        self.assertIn("no luck", text)
        self.assertIn("Background job #2 completed", text)

    def test_shutdown_refuses_new_jobs(self):
        self.scheduler.shutdown()
        with self.assertRaises(RuntimeError):
            self.enqueue(lambda _: {})

    def test_a_viewer_that_queues_nothing_starts_no_thread(self):
        self.assertIsNone(build_viewer().background_job_scheduler._thread)


class JobControlFixture(unittest.TestCase):
    """A scheduler, a folder for its outputs, and workers that run until the test lets them go."""

    #: How long a test waits for a job to start.
    STARTUP_SECONDS = 30.0

    def make_scheduler(self):
        """The scheduler under test; ``self.reports`` is what it said."""
        self.reports = []
        return Background_Job_Scheduler_VR.BackgroundJobScheduler(say=self.reports.append)

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.release = threading.Event()
        self.ran = []
        self.scheduler = self.make_scheduler()
        # Cleanups run last in first out: the jobs are let go before the scheduler closes.
        self.addCleanup(self.scheduler.shutdown, 0.2)
        self.addCleanup(self.release.set)

    def path(self, name):
        return os.path.join(self.root, name)

    def text(self):
        return "\n".join(self.reports)

    def enqueue(self, worker, name="out.txt", scheduler=None):
        with redirect_stdout(io.StringIO()):
            return (scheduler or self.scheduler).enqueue("test", f"test -> {name}", name, worker, self.path(name))

    def recording(self, name):
        return lambda payload: self.ran.append(name) or {}

    def running_job(self, name, *, checks):
        """Queue a job that runs until the test releases it, and wait for it to start; return its number.

        With ``checks`` it reaches a check point between its steps and ends there when told to stop;
        without, it goes on until released, as a job stuck in one long call does.
        """
        started = threading.Event()

        def worker(payload):
            started.set()
            while not self.release.wait(0.005):
                if checks:
                    raise_if_cancelled()
            return {"message": "done"}

        job = self.enqueue(worker, name)
        self.assertTrue(started.wait(self.STARTUP_SECONDS), "the job did not start")
        return job

    def wait_idle(self):
        self.assertTrue(wait_for(lambda: self.scheduler.queue_depth == 0), "the jobs did not finish")


class SchedulerJobControlTests(JobControlFixture):
    """The scheduler gives a job what the main scheduler gives one: a handle, a line to cancel from, a clean close."""

    def test_the_worker_runs_with_its_handle_bound_to_its_thread(self):
        seen = []

        def plain(payload):
            seen.append(("plain", type(current_job()).__name__))
            return {}

        def with_handle(payload, job):
            seen.append(("handle", job is current_job(), isinstance(job, JobHandle)))
            return {}

        self.enqueue(plain, "a.txt")
        self.enqueue(with_handle, "b.txt")
        self.wait_idle()
        self.assertEqual(seen, [("plain", "JobHandle"), ("handle", True, True)])
        self.assertIsNone(current_job(), "nothing stays bound to the thread that asked")

    def test_snapshot_and_listing_tell_a_running_job_from_a_waiting_one(self):
        running = self.running_job("run.txt", checks=False)
        waiting = self.enqueue(self.recording("wait"), "wait.txt")
        first, second = self.scheduler.snapshot()
        self.assertEqual((first.job.job_id, first.running, first.position, first.stopping, first.lane),
                         (running, True, 1, False, "files"))
        self.assertIsNotNone(first.started_at)
        self.assertEqual((second.job.job_id, second.running, second.position, second.started_at, second.lane),
                         (waiting, False, 2, None, "files"))
        self.assertEqual([(job.job_id, state) for job, state in self.scheduler.listing()],
                         [(running, True), (waiting, False)])
        self.assertEqual(self.scheduler.queue_depth, 2)
        self.assertEqual([name for name, _title in self.scheduler.lanes()], ["files"])

    def test_the_lane_and_the_wait_are_the_main_schedulers(self):
        """The shared jobs command lists a job under its lane's name, and closing waits as long as the desktop's."""
        with open(os.path.join(_bootstrap_vr.SRC_DIR, "Background_Job_Scheduler.py"), encoding="utf-8") as handle:
            source = handle.read()
        main = {}
        for node in ast.parse(source).body:
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id in ("DEFAULT_LANE", "SHUTDOWN_WAIT_SECONDS"):
                    main[node.targets[0].id] = ast.literal_eval(node.value)
        self.assertEqual(main, {
            "DEFAULT_LANE": Background_Job_Scheduler_VR.DEFAULT_LANE,
            "SHUTDOWN_WAIT_SECONDS": Background_Job_Scheduler_VR.SHUTDOWN_WAIT_SECONDS,
        })
        self.assertEqual(inspect.signature(self.scheduler.shutdown).parameters["wait"].default,
                         Background_Job_Scheduler_VR.SHUTDOWN_WAIT_SECONDS)
        self.assertIn('self._lane(DEFAULT_LANE, Message("Files"))', source)
        self.assertEqual(str(Background_Job_Scheduler_VR.LANE_TITLE), "Files")

    def test_a_waiting_job_is_removed_at_once_and_never_runs(self):
        running = self.running_job("run.txt", checks=False)
        waiting = self.enqueue(self.recording("wait"), "wait.txt")
        self.assertTrue(self.scheduler.is_output_path_reserved(self.path("wait.txt")))
        self.assertEqual(self.scheduler.cancel_many([waiting]), [waiting])
        self.assertEqual([job.job_id for job, _ in self.scheduler.listing()], [running])
        self.assertFalse(self.scheduler.is_output_path_reserved(self.path("wait.txt")))
        self.assertIn("Background job #2 was cancelled before it started: test -> wait.txt", self.text())
        self.release.set()
        self.wait_idle()
        self.assertEqual(self.ran, [])

    def test_a_running_job_is_told_to_stop_and_ends_at_its_next_check_point(self):
        job = self.running_job("run.txt", checks=True)
        self.assertEqual(self.scheduler.cancel_many([job]), [job])
        self.wait_idle()
        self.assertIn(f"Background job #{job} was stopped before it finished: test -> run.txt", self.text())
        self.assertNotIn("completed", self.text())
        self.assertFalse(self.scheduler.is_output_path_reserved(self.path("run.txt")))

    def test_a_running_job_is_listed_as_stopping_until_it_ends_and_is_told_only_once(self):
        job = self.running_job("run.txt", checks=False)
        self.assertTrue(self.scheduler.cancel(job))
        self.assertTrue(self.scheduler.snapshot()[0].stopping)
        self.assertEqual(self.scheduler.cancel_many([job]), [], "a job already told to stop is not told again")
        self.assertFalse(self.scheduler.cancel(job))

    def test_a_job_with_no_check_point_left_completes_and_says_so(self):
        job = self.running_job("run.txt", checks=False)
        self.scheduler.cancel_many([job])
        self.release.set()
        self.wait_idle()
        self.assertIn(f"Background job #{job} was told to stop but had no step left to stop at, and completed in", self.text())
        self.assertNotIn("stopped before it finished", self.text())

    def test_a_number_that_names_no_job_cancels_nothing(self):
        job = self.running_job("run.txt", checks=True)
        self.assertEqual(self.scheduler.cancel_many([job + 7]), [])
        self.assertFalse(self.scheduler.cancel(job + 7))
        self.assertFalse(self.scheduler.snapshot()[0].stopping)

    def test_the_waiting_jobs_leave_before_the_running_one_is_told_to_stop(self):
        """The running job may end at once; the job behind it must not start in between."""
        running = self.running_job("run.txt", checks=True)
        first = self.enqueue(self.recording("first"), "first.txt")
        second = self.enqueue(self.recording("second"), "second.txt")
        self.assertEqual(self.scheduler.cancel_many([running, first, second]), [running, first, second])
        self.wait_idle()
        self.assertEqual(self.ran, [])
        self.assertEqual(self.scheduler.listing(), [])

    def test_a_job_that_ends_stops_being_listed_and_frees_its_file(self):
        self.enqueue(self.recording("a"), "a.txt")
        self.wait_idle()
        self.assertEqual(self.scheduler.snapshot(), [])
        self.assertFalse(self.scheduler.is_output_path_reserved(self.path("a.txt")))


class SchedulerCloseTests(JobControlFixture):
    """Closing the viewer while a job writes: the job stops and no half-written file is left, within a bound."""

    def writing_job(self, name, *, checks):
        """A job that writes a partial file, names it to the scheduler, and renames it into place if it ever finishes.

        With ``checks`` it writes through CancellableFile, as `logo` and `label` do, so every write is a
        check point and its ``finally`` deletes the file; without, it ignores the stop and holds nothing open.
        """
        partial, target = self.path(f".{name}.partial"), self.path(name)
        reached = threading.Event()

        def worker(payload):
            note_partial_path(partial)
            try:
                if checks:
                    with CancellableFile.at(partial, "wb") as handle:
                        handle.write(b"half")
                        reached.set()
                        while not self.release.wait(0.005):
                            handle.write(b".")
                else:
                    with open(partial, "wb") as handle:
                        handle.write(b"half")
                    reached.set()
                    self.release.wait(30)
                os.replace(partial, target)
                forget_partial_path(partial)
            finally:
                if checks and os.path.exists(partial):
                    os.remove(partial)
            return {"message": "done"}

        self.enqueue(worker, name)
        self.assertTrue(reached.wait(self.STARTUP_SECONDS), "the job did not start")
        return partial, target

    def test_a_job_that_checks_stops_at_once_and_its_partial_file_is_gone(self):
        partial, target = self.writing_job("report.xlsx", checks=True)
        self.assertTrue(os.path.exists(partial))
        started = time.monotonic()
        self.scheduler.shutdown()
        self.assertLess(time.monotonic() - started, 1.5, "a job that checks stops long before the bound")
        self.assertEqual(os.listdir(self.root), [])
        self.assertEqual(self.scheduler.queue_depth, 0)

    def test_a_job_that_ignores_the_stop_costs_the_wait_and_its_partial_file_is_deleted(self):
        partial, target = self.writing_job("stuck.png", checks=False)
        queued = self.enqueue(self.recording("queued"), "queued.png")
        self.assertTrue(os.path.exists(partial))
        started = time.monotonic()
        self.scheduler.shutdown(wait=0.3)
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, 0.25, "it waited for the job to stop")
        self.assertLess(elapsed, 2.0, "and no longer than the bound")
        self.assertFalse(os.path.exists(partial), "the scheduler deleted the partial file the job named")
        self.assertFalse(self.scheduler.is_output_path_reserved(self.path("queued.png")), "the queued job's file is free")
        # What the job does when it finally gets on cannot put a file in place: its partial file is gone.
        self.release.set()
        self.assertTrue(wait_for(lambda: self.scheduler.queue_depth == 0))
        self.assertFalse(os.path.exists(target))
        self.assertEqual(self.ran, [], "the queued job never ran")
        self.assertEqual(queued, 2)

    def test_a_file_renamed_into_place_before_the_close_is_left_alone(self):
        finished = self.path("finished.png")
        renamed = threading.Event()

        def worker(payload):
            partial = self.path(".finished.partial")
            note_partial_path(partial)
            with open(partial, "wb") as handle:
                handle.write(b"whole")
            os.replace(partial, finished)
            forget_partial_path(partial)
            renamed.set()
            self.release.wait(30)   # a later step that ignores the stop
            return {}

        self.enqueue(worker, "finished.png")
        self.assertTrue(renamed.wait(self.STARTUP_SECONDS))
        self.scheduler.shutdown(wait=0.2)
        self.release.set()
        with open(finished, "rb") as handle:
            self.assertEqual(handle.read(), b"whole")
        self.assertEqual(os.listdir(self.root), ["finished.png"])

    def test_closing_drops_the_waiting_jobs_refuses_new_ones_and_twice_is_harmless(self):
        self.running_job("run.txt", checks=True)
        self.enqueue(self.recording("a"), "a.txt")
        self.enqueue(self.recording("b"), "b.txt")
        self.scheduler.shutdown()
        self.assertEqual(self.ran, [])
        self.assertEqual(self.scheduler.listing(), [])
        for name in ("a.txt", "b.txt", "run.txt"):
            self.assertFalse(self.scheduler.is_output_path_reserved(self.path(name)))
        with self.assertRaises(RuntimeError):
            self.enqueue(self.recording("late"), "late.txt")
        self.scheduler.shutdown()

    def test_closing_with_no_job_returns_at_once(self):
        started = time.monotonic()
        self.scheduler.shutdown()
        self.assertLess(time.monotonic() - started, 0.5)

    def test_a_job_stopped_by_the_close_reports_nothing_more(self):
        self.running_job("run.txt", checks=True)
        self.reports.clear()
        self.scheduler.shutdown()
        self.assertEqual(self.reports, [], "the viewer is closing: nobody is left to tell")


class JobsCommandTests(JobControlFixture):
    """`jobs` in the headless viewer lists and cancels the background file jobs, as it does on the desktop."""

    def make_scheduler(self):
        console = mock.patch.object(vr_viewer.CONSOLE, "message")
        self.console = console.start()
        self.addCleanup(console.stop)
        self.viewer = build_viewer()
        self.reports = []
        return self.viewer.background_job_scheduler

    def jobs(self, command="jobs"):
        return run_command(self.viewer, command)

    def reports_text(self):
        return "\n".join(str(call.args[0]) for call in self.console.call_args_list)

    def test_jobs_lists_a_running_and_a_waiting_job(self):
        self.assertIn("No background job waits or runs.", self.jobs())
        self.running_job("run.txt", checks=True)
        self.enqueue(self.recording("wait"), "wait.txt")
        output = self.jobs()
        self.assertRegex(output, r"#1\s+running\s+test -> run\.txt\s+\(files\)")
        self.assertRegex(output, r"#2\s+waiting\s+test -> wait\.txt\s+\(files\)")
        self.assertIn("2 jobs waiting or running", output)
        self.assertNotIn("No background job waits or runs", output)

    def test_jobs_cancel_removes_a_waiting_job(self):
        self.running_job("run.txt", checks=False)
        self.enqueue(self.recording("wait"), "wait.txt")
        output = self.jobs("jobs cancel 2")
        self.assertIn("Cancelled 1 job: #2 test -> wait.txt.", output)
        self.assertNotIn("Told", output)
        self.assertEqual([job.job_id for job, _ in self.scheduler.listing()], [1])
        self.assertFalse(self.scheduler.is_output_path_reserved(self.path("wait.txt")))
        self.release.set()
        self.wait_idle()
        self.assertEqual(self.ran, [])

    def test_jobs_cancel_stops_a_running_job(self):
        self.running_job("run.txt", checks=True)
        output = self.jobs("jobs cancel #1")
        self.assertIn("Told 1 running job to stop: #1 test -> run.txt.", output)
        self.assertNotIn("Cancelled 1 job", output, "a running job is told to stop, not yet cancelled")
        self.wait_idle()
        self.assertIn("Background job #1 was stopped before it finished: test -> run.txt", self.reports_text())
        self.assertIn("No background job waits or runs", self.jobs())

    def test_a_job_told_to_stop_is_listed_as_stopping_and_is_not_told_again(self):
        self.running_job("run.txt", checks=False)
        self.jobs("jobs cancel 1")
        self.assertRegex(self.jobs(), r"#1\s+stopping\s+test -> run\.txt")
        self.assertIn("Already stopping: #1 test -> run.txt.", self.jobs("jobs cancel 1"))

    def test_jobs_cancel_all_cancels_the_waiting_jobs_and_stops_the_running_one(self):
        self.running_job("run.txt", checks=True)
        self.enqueue(self.recording("a"), "a.txt")
        self.enqueue(self.recording("b"), "b.txt")
        output = self.jobs("jobs cancel all")
        self.assertIn("Cancelled 2 jobs: #2 test -> a.txt, #3 test -> b.txt.", output)
        self.assertIn("Told 1 running job to stop: #1 test -> run.txt.", output)
        self.wait_idle()
        self.assertEqual(self.ran, [])
        self.assertIn("No background job waits or runs", self.jobs())

    def test_a_bare_cancel_cancels_the_newest_job(self):
        self.running_job("run.txt", checks=False)
        self.enqueue(self.recording("a"), "a.txt")
        self.assertIn("Cancelled 1 job: #2 test -> a.txt.", self.jobs("jobs cancel"))
        self.assertIn("Told 1 running job to stop: #1 test -> run.txt.", self.jobs("jobs cancel"))
        self.assertIn("Already stopping: #1", self.jobs("jobs cancel"))

    def test_a_bare_cancel_with_no_job_cancels_nothing(self):
        self.assertIn("Nothing to cancel", self.jobs("jobs cancel"))
        self.assertIn("Nothing to cancel", self.jobs("jobs cancel all"))

    def test_a_number_that_names_no_job_cancels_nothing(self):
        self.running_job("run.txt", checks=True)
        output = self.jobs("jobs cancel 9")
        self.assertIn("No background job #9 waits or runs; nothing was cancelled.", output)
        self.assertFalse(self.scheduler.snapshot()[0].stopping)

    def test_a_cancelled_command_reports_the_outcome_as_a_command_does(self):
        self.running_job("run.txt", checks=True)
        context = RecordingContext()
        with Viewer_Command_Portal.bind(context):
            self.jobs("jobs cancel 1")
        self.assertEqual([status for status, _ in context.reports if status], ["succeeded"])

    def test_its_help_describes_this_viewer_not_the_desktop(self):
        for command in ("jobs help", "jobs --help"):
            with self.subTest(command=command):
                output = self.jobs(command)
                self.assertIn("This viewer runs every command at once", output)
                self.assertIn("in this terminal", output)
                for desktop in ("Session card", "Console window", "esmfold stop", "run stop", "subcluster", "Ctrl+Z"):
                    self.assertNotIn(desktop, output)
        context = RecordingContext()
        with Viewer_Command_Portal.bind(context):
            self.jobs("jobs help")
        self.assertEqual([status for status, _ in context.reports if status], ["succeeded"])

    def test_help_jobs_gives_the_vr_text(self):
        output = self.jobs("help jobs")
        self.assertIn("List the background file jobs (logo, label, identity)", output)
        self.assertIn("(VR-specific implementation)", output)
        self.assertIn("Run 'jobs help' for its usage in this viewer.", output)
        self.assertNotIn("is not a background job", output)

    def test_the_command_list_shows_it_as_vr_text(self):
        listing = run_command(self.viewer, "help")
        self.assertRegex(listing, r"(?m)^    jobs +List the background file jobs")
        self.assertNotRegex(listing, r"(?m)^  \* jobs ", "jobs is not listed as the main program's")


class PacketQueueTests(unittest.TestCase):
    """With no client connected, only the newest state packet is kept."""

    def test_only_the_newest_packet_waits_for_a_client(self):
        viewer = build_viewer()
        for index in range(5):
            viewer.current_sizes[0] = 20.0 + index
            viewer.update_nodes()
        packets = drain(viewer)
        self.assertEqual(len(packets), 1)
        self.assertEqual(packets[0]["sizes"][0], 24.0)

    def test_a_connected_client_still_gets_every_packet(self):
        viewer = build_viewer()
        viewer.is_connected = True
        for _ in range(3):
            viewer.update_nodes()
        self.assertEqual(len(drain(viewer)), 3)

    def test_a_new_client_starts_from_the_current_state(self):
        """A packet queued before the connection is older than the initial one."""
        viewer = build_viewer(n_nodes=3)
        viewer.update_nodes()  # all visible
        viewer.visible_mask[1] = False  # e.g. a change no packet carried yet

        client, peer = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(peer.close)
        peer.shutdown(socket.SHUT_WR)  # the client hangs up after the handshake
        listener = mock.Mock()
        listener.accept.side_effect = [(client, ("local", 1)), OSError("listener stopped")]
        patch_settings(self, EXIT_WITH_UNITY=False)
        with mock.patch.object(vr_viewer._thread, "interrupt_main"), \
                mock.patch.object(vr_viewer.CONSOLE, "message"):
            empty = np.empty((0, 2), dtype=np.int32)
            vr_viewer.unity_server_loop(
                listener, viewer, np.zeros((3, 3), dtype=np.float32), empty, 3, 0, empty
            )

        received = b""
        while True:
            chunk = peer.recv(1 << 16)
            if not chunk:
                break
            received += chunk
        handshake = 4 + 3 * 12 + 4 + 4
        lines = [json.loads(line) for line in received[handshake:].splitlines() if line]
        self.assertEqual(len(lines), 1, "only the initial packet")
        self.assertIs(lines[0]["visible"][1], False)
        self.assertTrue(viewer.update_queue.empty())


class CacheChoiceTests(unittest.TestCase):
    """The relaunch opens the cache written last, whatever its name."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def write(self, name, age):
        path = os.path.join(self.folder, name)
        open(path, "w").close()
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def test_save_save_named_save_opens_the_last_save(self):
        self.write("version_00.h5", 30)
        self.write("zzz.h5", 20)
        newest = self.write("version_01.h5", 10)
        self.assertEqual(vr_viewer._newest_cache_in(self.folder), newest)

    def test_version_100_is_newer_than_version_99(self):
        self.write("version_99.h5", 20)
        newest = self.write("version_100.h5", 10)
        self.assertEqual(vr_viewer._newest_cache_in(self.folder), newest)

    def test_an_empty_folder_has_no_cache(self):
        self.assertIsNone(vr_viewer._newest_cache_in(self.folder))


class CommandNameTests(unittest.TestCase):
    def test_names_that_are_not_commands_are_unknown(self):
        viewer = build_viewer()
        for name in ("a.b", ".", "..", "__init__", "_private", "vr___init__"):
            with self.subTest(name=name):
                output = run_command(viewer, name)
                self.assertIn("Unknown command:", output)
                self.assertNotIn("Traceback", output)
                self.assertNotIn("missing dependency", output)

    def test_real_commands_still_run(self):
        viewer = build_viewer()
        self.assertIn("Reset successful", run_command(viewer, "vr_reset hide"))


class AlignmentLoadMessageTests(unittest.TestCase):
    def test_success_is_claimed_only_with_an_alignment(self):
        patch_settings(self, MSA_FILE=None)
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            viewer = build_viewer()
            viewer.load_global_alignment()
        self.assertIsNone(viewer.alignment.aln)
        self.assertNotIn("successfully loaded", buffer.getvalue())

    def test_a_failed_load_reports_the_loaders_reason(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        good = write_msa(root)
        cases = (
            ("unequal.fasta", ">{0}\nMKT-A\n>{1}\nMKT\n".format(*ALIGNED_HEADERS[:2]),
             "MSA rejected: MSA sequences must have equal aligned lengths; expected 5, found "
             f"'{ALIGNED_HEADERS[1]}' (3)."),
            ("empty.fasta", "", "MSA rejected: MSA FASTA contains no records."),
        )
        for name, content, reason in cases:
            with self.subTest(file=name):
                path = os.path.join(root, name)
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(content)
                patch_settings(self, MSA_FILE=good)
                viewer = aligned_viewer()
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    viewer.load_global_alignment()
                previous = viewer.alignment
                self.assertIsNotNone(previous.aln)

                context = RecordingContext()
                with Viewer_Command_Portal.bind(context), redirect_stdout(io.StringIO()) as output, \
                        redirect_stderr(io.StringIO()):
                    viewer.process_command(f"alignment {path}", record_history=False)

                failures = [text for status, text in context.reports if status == "failed"]
                self.assertTrue(
                    failures[0].startswith(f"\nFailed to load alignment '{name}': {reason}"), failures
                )
                self.assertFalse(any("failed to return an alignment" in text for _, text in context.reports))
                self.assertFalse(any(status == "succeeded" for status, _ in context.reports))
                # The terminal shows it too, and the previous alignment is back.
                self.assertIn(f"Failed to load alignment '{name}': {reason}", output.getvalue())
                self.assertIs(viewer.alignment, previous)
                self.assertEqual(cfg.MSA_FILE, good)

    def test_a_loaded_alignment_is_announced(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        patch_settings(self, MSA_FILE=write_msa(root))
        viewer = aligned_viewer()
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            viewer.load_global_alignment()
        self.assertIn("Alignment Manager successfully loaded.", buffer.getvalue())


def write_embeddings(folder, headers, sequence="MKTA", *, name="set_[test_model]_embeddings.h5",
                     model_name="test_model", complete=True):
    """An embedding file in the Tools' format holding HEADERS, all of SEQUENCE."""
    import h5py
    from utilities import HDF5_Storage

    path = os.path.join(folder, name)
    with h5py.File(path, "w") as handle:
        group = HDF5_Storage.create_metadata_first_file(
            handle, list(headers), [sequence] * len(headers), model_name, "float16"
        )
        for index, header in enumerate(headers):
            group.create_dataset(
                header, data=np.full((len(sequence), 2), index + 1, dtype=np.float16)
            )
        if complete:
            HDF5_Storage.mark_generation_complete(handle)
    return path


class EmbeddingLoadTests(unittest.TestCase):
    """The VR viewer loads the optional embedding through the main program's manager."""

    def test_no_embedding_leaves_a_manager_without_a_source(self):
        patch_settings(self, EMBED_FILE="")
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            viewer = vr_viewer.HeadlessViewer(
                len(ALIGNED_HEADERS), list(ALIGNED_HEADERS), list(ALIGNED_HEADERS), {}
            )
        self.assertIsNone(viewer.embedding.source)
        self.assertIsNone(viewer.embedding.load_failure)
        self.assertIn("An embedding file is not selected", buffer.getvalue())

    def test_the_configured_embedding_is_matched_to_the_nodes(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        patch_settings(self, EMBED_FILE=write_embeddings(root, ALIGNED_HEADERS[:2]))
        viewer = aligned_viewer()
        expected = [0, 1] + [-1] * (len(ALIGNED_HEADERS) - 2)
        self.assertEqual(viewer.embedding.viewer_to_emb.tolist(), expected)
        self.assertEqual(viewer.embedding.model_name, "test_model")
        np.testing.assert_array_equal(viewer.embedding.residues(1), np.full((4, 2), 2.0))
        # The manifest read at launch is kept when the file is unchanged.
        first = viewer.embedding
        with redirect_stdout(io.StringIO()) as output:
            viewer.load_embedding(reuse_loaded=True)
        self.assertIn("Reusing the loaded embedding manifest", output.getvalue())
        self.assertIs(viewer.embedding._manifest, first._manifest)


class EmbeddingCommandTests(unittest.TestCase):
    """`embedding` switches the active embedding as the desktop viewer's command does."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        patch_settings(self, EMBED_FILE="", EMBED_DIR=self.root, INPUT_HDF5="")
        self.viewer = aligned_viewer()
        self.previous = self.viewer.embedding

    def embedding_command(self, line):
        """Run LINE through the terminal's dispatcher: (printed text, the reports as (status, text))."""
        context = RecordingContext()
        buffer = io.StringIO()
        with Viewer_Command_Portal.bind(context), redirect_stdout(buffer), redirect_stderr(buffer):
            self.viewer.process_command(line, record_history=False)
        return buffer.getvalue(), context.reports

    def statuses(self, reports):
        return [status for status, _ in reports if status is not None]

    def test_a_file_is_required_and_a_missing_one_changes_nothing(self):
        output, reports = self.embedding_command("embedding")
        self.assertIn("Please name the embedding file", output)
        self.assertEqual(self.statuses(reports), ["failed"])
        output, reports = self.embedding_command("embedding no_such_file.h5")
        self.assertIn("Error: Embedding file 'no_such_file.h5' not found (checked absolute, relative, and", output)
        self.assertEqual(self.statuses(reports), ["failed"])
        self.assertIs(self.viewer.embedding, self.previous)
        self.assertEqual(cfg.EMBED_FILE, "")

    def test_help_is_printed_and_listed(self):
        for word in ("help", "-h", "--help", "HELP"):
            with self.subTest(word=word):
                output, reports = self.embedding_command(f"embedding {word}")
                self.assertIn("Embedding Switcher Tool", output)
                self.assertIn(self.root, output)
                self.assertEqual(self.statuses(reports), ["succeeded"])
                self.assertEqual(reports[-1][1], "Help information printed to the terminal.")
        self.assertRegex(self.embedding_command("help")[0], r"(?m)^\s*embedding\s")
        self.assertIn("Switch the active embedding", self.embedding_command("help embedding")[0])

    def test_the_file_is_found_as_given_in_the_folder_and_without_its_extension(self):
        absolute = write_embeddings(self.root, ALIGNED_HEADERS[:2])
        write_embeddings(self.root, ALIGNED_HEADERS[:3], name="other.h5")
        folder = os.path.join(self.root, "My Files")
        os.mkdir(folder)
        spaced = write_embeddings(folder, ALIGNED_HEADERS[:4], name="x.h5")
        cases = (
            (f"embedding {absolute}", absolute, 2),
            ("embedding other.h5", os.path.join(self.root, "other.h5"), 3),
            ("embedding other", os.path.join(self.root, "other.h5"), 3),
            (f"embedding {absolute[:-3]}", absolute, 2),
            (f'embedding "{spaced}"', spaced, 4),
            (f"embedding '{spaced}'", spaced, 4),
        )
        for line, expected, covered in cases:
            with self.subTest(line=line):
                output, reports = self.embedding_command(line)
                self.assertEqual(self.statuses(reports), ["succeeded"], reports)
                self.assertEqual(cfg.EMBED_FILE, os.path.abspath(expected).replace("\\", "/"))
                self.assertEqual(self.viewer.embedding.embed_file, cfg.EMBED_FILE)
                self.assertIn(f"({covered}/{len(ALIGNED_HEADERS)} network nodes embedded)", output)
        # As given wins over the folder, then the relative path of the working directory.
        previous_directory = os.getcwd()
        os.chdir(folder)
        self.addCleanup(os.chdir, previous_directory)
        output, reports = self.embedding_command("embedding x")
        self.assertEqual(cfg.EMBED_FILE, os.path.abspath(spaced).replace("\\", "/"))

    def test_the_new_embedding_is_reported_and_replaces_the_old_one(self):
        first = write_embeddings(self.root, ALIGNED_HEADERS[:2], name="first.h5")
        second = write_embeddings(self.root, ALIGNED_HEADERS[:5], name="second.h5", model_name="other_model")
        output, reports = self.embedding_command("embedding first")
        self.assertIn(
            f"Success: Loaded embedding 'first.h5' (2/{len(ALIGNED_HEADERS)} network nodes embedded).", output
        )
        self.assertIn("Embedding model: test_model (width 2, float16).", output)
        self.assertEqual(self.statuses(reports), ["succeeded"])
        self.assertEqual(
            reports[-1][1],
            f"Success: Loaded embedding 'first.h5' (2/{len(ALIGNED_HEADERS)} network nodes embedded). "
            "Embedding model: test_model (width 2, float16).",
        )
        self.assertEqual(
            self.viewer.console_text.text,
            f"Loaded first.h5: 2/{len(ALIGNED_HEADERS)} embedded. Embedding model: test_model (width 2, float16).",
        )
        before = self.viewer.embedding
        self.embedding_command("embedding second")
        self.assertIsNot(self.viewer.embedding, before)
        self.assertEqual(self.viewer.embedding.model_name, "other_model")
        mapping, valid = Command_Engine.get_embedding_mapping(self.viewer)
        self.assertEqual(mapping.tolist(), [0, 1, 2, 3, 4, -1])
        self.assertEqual(valid.tolist(), [0, 1, 2, 3, 4])
        self.assertIs(Command_Engine.require_embedding(self.viewer), self.viewer.embedding)
        self.assertEqual(cfg.EMBED_FILE, os.path.abspath(second).replace("\\", "/"))
        self.assertNotEqual(cfg.EMBED_FILE, first.replace("\\", "/"))

    def test_nodes_whose_sequence_differs_are_counted(self):
        path = write_embeddings(self.root, ALIGNED_HEADERS[:3], name="mixed.h5")
        self.viewer.sequences_map = {header: "MKTA" for header in ALIGNED_HEADERS}
        self.viewer.sequences_map[ALIGNED_HEADERS[1]] = "MKTW"
        output, reports = self.embedding_command(f"embedding {path}")
        self.assertIn(f"(2/{len(ALIGNED_HEADERS)} network nodes embedded)", output)
        self.assertIn("1 node not embedded: the file holds a different sequence.", output)
        self.assertEqual(self.viewer.embedding.mismatched_headers, [ALIGNED_HEADERS[1]])
        self.assertIn("1 node not embedded", reports[-1][1])

    def test_a_network_built_with_another_model_is_noted_and_accepted(self):
        import h5py

        network = os.path.join(self.root, "network.h5")
        with h5py.File(network, "w") as handle:
            handle.attrs["model_name"] = "esm2_t12_35M_UR50D"
        patch_settings(self, INPUT_HDF5=network)
        path = write_embeddings(self.root, ALIGNED_HEADERS[:2], name="same.h5", model_name="test_model")
        note = ("NOTE: The network was built with esm2_t12_35M_UR50D, not test_model. The Viewer "
                "accepts this; embedding commands use the embedding's model.")
        output, reports = self.embedding_command(f"embedding {path}")
        self.assertIn(note, output)
        self.assertTrue(reports[-1][1].endswith(note), reports)
        self.assertEqual(self.statuses(reports), ["succeeded"])
        # The same model, and a BLAST network, which has no model, get no note.
        matching = write_embeddings(self.root, ALIGNED_HEADERS[:2], name="match.h5", model_name="esm2_t12_35M_UR50D")
        self.assertNotIn("NOTE:", self.embedding_command(f"embedding {matching}")[0])
        with h5py.File(network, "w") as handle:
            handle.attrs["model_name"] = "BLAST"
        self.assertNotIn("NOTE:", self.embedding_command(f"embedding {path}")[0])

    def test_a_file_the_loader_refuses_restores_the_previous_embedding(self):
        good = write_embeddings(self.root, ALIGNED_HEADERS[:2], name="good.h5")
        self.embedding_command("embedding good")
        previous = self.viewer.embedding
        incomplete = write_embeddings(self.root, ALIGNED_HEADERS[:2], name="incomplete.h5", complete=False)
        broken = os.path.join(self.root, "broken.h5")
        with open(broken, "wb") as handle:
            handle.write(b"not an HDF5 file")
        notes = os.path.join(self.root, "notes.txt")
        with open(notes, "w", encoding="utf-8") as handle:
            handle.write("not an embedding")
        for name in ("incomplete.h5", "broken.h5", "notes.txt"):
            with self.subTest(file=name):
                output, reports = self.embedding_command(f"embedding {os.path.join(self.root, name)}")
                self.assertEqual(self.statuses(reports), ["failed"], reports)
                self.assertTrue(reports[-1][1].startswith(f"Failed to load embedding '{name}': Embedding file rejected:"))
                self.assertTrue(reports[-1][1].endswith("Reverted to previous embedding."))
                self.assertIn("Reverting to previous embedding state...", output)
                self.assertIs(self.viewer.embedding, previous)
                self.assertEqual(cfg.EMBED_FILE, os.path.abspath(good).replace("\\", "/"))
                self.assertEqual(self.viewer.console_text.text, "Load failed. Reverted to previous embedding.")

    def test_a_refused_file_leaves_no_embedding_when_there_was_none(self):
        broken = os.path.join(self.root, "broken.h5")
        with open(broken, "wb") as handle:
            handle.write(b"not an HDF5 file")
        output, reports = self.embedding_command(f"embedding {broken}")
        self.assertEqual(self.statuses(reports), ["failed"])
        self.assertIs(self.viewer.embedding, self.previous)
        self.assertIsNone(self.viewer.embedding.source)
        self.assertEqual(cfg.EMBED_FILE, "")

    def test_a_viewer_that_could_not_build_a_manager_is_rolled_back_too(self):
        path = write_embeddings(self.root, ALIGNED_HEADERS[:2], name="ok.h5")

        def fails():
            self.viewer.embedding = None  # What load_embedding leaves when the manager raised.

        self.viewer.load_embedding = fails
        output, reports = self.embedding_command(f"embedding {path}")
        self.assertEqual(self.statuses(reports), ["failed"])
        self.assertIn("Embedding loader failed to return an embedding.", reports[-1][1])
        self.assertIs(self.viewer.embedding, self.previous)
        self.assertEqual(cfg.EMBED_FILE, "")


if __name__ == "__main__":
    unittest.main()
