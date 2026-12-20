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

"""Qt-free 3D live SSN simulation (`play`), 3D voxel `repack`, and `cutoff` tests."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
import subprocess
import sys
import time
import unittest

import numpy as np

OPT_VR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VR_SRC = os.path.join(OPT_VR, "src")
if VR_SRC not in sys.path:
    sys.path.insert(0, VR_SRC)

from tests.neutral_settings import install as _install_neutral_settings  # noqa: E402

_NEUTRAL = _install_neutral_settings()

import _bootstrap_vr  # noqa: E402
import Settings_VR as cfg  # noqa: E402

_bootstrap_vr.install_settings_alias(cfg)

with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
    import EMAPSSN_Viewer_VR as vr_viewer  # noqa: E402
    import Live_Sim_3D_VR as live_sim_3d  # noqa: E402
    import Protocol_V2_VR as proto2  # noqa: E402


def _make_ssn_viewer(positions, edges, scores=None, *, v2=True):
    pos = np.asarray(positions, dtype=np.float32).reshape(-1, 3)
    n_nodes = len(pos)
    headers = [f"prot_{i}" for i in range(n_nodes)]
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        viewer = vr_viewer.HeadlessViewer(
            n_nodes, headers, headers, source_records=[(h, "MKTAA") for h in headers]
        )
    viewer.pos = pos.copy()
    viewer.original_pos = pos.copy()
    edge_arr = np.asarray(edges, dtype=np.int32).reshape(-1, 2)
    if scores is None and len(edge_arr) > 0:
        score_arr = np.linspace(0.40, 0.90, len(edge_arr), dtype=np.float32)
    elif scores is not None:
        score_arr = np.asarray(scores, dtype=np.float32).reshape(-1)
    else:
        score_arr = None
    viewer.edges = edge_arr
    viewer.edge_scores = score_arr
    viewer.render_edges = edge_arr
    viewer.render_edge_scores = score_arr
    viewer.current_slider_threshold = (
        float(np.min(score_arr)) if (score_arr is not None and len(score_arr) > 0) else float("-inf")
    )
    if v2:
        viewer.client_protocol_version = 2
    viewer.get_live_sim()._force_cpu = True
    return viewer


def _run_cmd(viewer, cmd):
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        viewer.process_command(cmd, record_history=False)
    return buf.getvalue()


def _wait_until(predicate, timeout=5.0, interval=0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


def _drain_v2_frames(viewer):
    raw_frames = viewer.v2_outbound.pop_encoded_frames(timeout=0.0)
    out = []
    for raw in raw_frames:
        _, msg_type, flags, _ = proto2.decode_frame_header(raw[:8])
        payload = raw[8:]
        if msg_type == proto2.MSG_POSITIONS_F32:
            out.append((msg_type, flags, proto2.decode_positions_f32(payload, flags)))
        elif msg_type == proto2.MSG_STATUS_JSON:
            out.append((msg_type, flags, proto2.decode_status_json(payload)))
        elif msg_type == proto2.MSG_STATE_JSON:
            out.append((msg_type, flags, proto2.decode_state_json(payload)))
        elif msg_type == proto2.MSG_EDGES_UPDATE:
            out.append((msg_type, flags, proto2.decode_edges_update(payload, flags)))
        else:
            out.append((msg_type, flags, payload))
    return out


class ZeroQtImportsTests(unittest.TestCase):
    """VR runtime, Protocol v2, Live_Sim_3D_VR, and commands must stay 100% Qt/VisPy-free."""

    def test_runtime_modules_import_without_pyside6_or_vispy(self):
        probe = (
            "import sys; "
            f"sys.path.insert(0, {VR_SRC!r}); "
            "import _bootstrap_vr, Settings_VR as cfg; "
            "_bootstrap_vr.install_settings_alias(cfg); "
            "import Protocol_V2_VR, Live_Sim_3D_VR, Command_Engine, EMAPSSN_Viewer_VR; "
            "import commands.play, commands.repack, commands.cutoff; "
            "bad = [m for m in sys.modules if m.startswith(('PySide', 'PyQt', 'vispy'))]; "
            "assert not bad, f'Forbidden GUI imports: {bad}'; "
            "print('QT_FREE_OK')"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            cwd=OPT_VR,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("QT_FREE_OK", result.stdout)


class LiveSim3DPlayTests(unittest.TestCase):
    """Qt-free 3D `play`, `play stop`, `play until`, `play <steps>`, pinning, and undo sync."""

    def setUp(self):
        self._saved_umap = getattr(cfg, "UMAP_MODE", False)
        self._saved_method = getattr(cfg, "LAYOUT_METHOD", "SSN")
        self.addCleanup(setattr, cfg, "UMAP_MODE", self._saved_umap)
        self.addCleanup(setattr, cfg, "LAYOUT_METHOD", self._saved_method)
        cfg.UMAP_MODE = False
        cfg.LAYOUT_METHOD = "SSN"

    def test_play_steps_and_undo_redo_sync_positions_f32_on_v2(self):
        pos = [
            [0.0, 0.0, 0.0],
            [25.0, 0.0, 0.0],
            [0.0, 25.0, 0.0],
            [0.0, 0.0, 25.0],
        ]
        edges = [[0, 1], [1, 2], [2, 3], [3, 0], [0, 2]]
        viewer = _make_ssn_viewer(pos, edges, v2=True)
        before = viewer.pos.copy()
        viewer.v2_outbound.clear()

        out = _run_cmd(viewer, "play 30")
        self.assertIn("completed 30 steps", out)
        self.assertNotIn("Not shown in the headset", out)
        self.assertFalse(np.allclose(viewer.pos, before), "3D physics must move stretched nodes")
        self.assertEqual(len(viewer.undo_stack), 1)
        after_play = viewer.pos.copy()

        frames = _drain_v2_frames(viewer)
        pos_frames = [f for f in frames if f[0] == proto2.MSG_POSITIONS_F32]
        status_frames = [f for f in frames if f[0] == proto2.MSG_STATUS_JSON]
        self.assertTrue(pos_frames, "play must push POSITIONS_F32 to v2 clients")
        self.assertTrue(pos_frames[-1][2].is_xyzw)
        np.testing.assert_allclose(pos_frames[-1][2].positions, after_play, atol=1e-5)
        self.assertTrue(status_frames)
        self.assertFalse(status_frames[-1][2]["playing"])

        # Undo restores exact pre-play positions and pushes POSITIONS_F32 on v2.
        viewer.v2_outbound.clear()
        out_undo = _run_cmd(viewer, "undo")
        self.assertIn("Undo successful", out_undo)
        self.assertNotIn("Not shown in the headset", out_undo)
        np.testing.assert_allclose(viewer.pos, before, atol=1e-5)
        undo_frames = _drain_v2_frames(viewer)
        undo_pos = [f for f in undo_frames if f[0] == proto2.MSG_POSITIONS_F32]
        self.assertTrue(undo_pos)
        np.testing.assert_allclose(undo_pos[-1][2].positions, before, atol=1e-5)

        # Redo reapplies post-play positions and pushes POSITIONS_F32 on v2.
        viewer.v2_outbound.clear()
        out_redo = _run_cmd(viewer, "redo")
        self.assertIn("Redo successful", out_redo)
        np.testing.assert_allclose(viewer.pos, after_play, atol=1e-5)
        redo_frames = _drain_v2_frames(viewer)
        redo_pos = [f for f in redo_frames if f[0] == proto2.MSG_POSITIONS_F32]
        self.assertTrue(redo_pos)
        np.testing.assert_allclose(redo_pos[-1][2].positions, after_play, atol=1e-5)

    def test_play_until_converges_and_respects_max_steps(self):
        pos = [[0.0, 0.0, 0.0], [10.0, 2.0, -3.0], [-4.0, 8.0, 5.0]]
        edges = [[0, 1], [1, 2], [2, 0]]
        viewer = _make_ssn_viewer(pos, edges, v2=True)

        # Loose target RMSD should converge quickly.
        out_conv = _run_cmd(viewer, "play until 10.0 2000")
        self.assertIn("converged", out_conv)
        self.assertEqual(len(viewer.undo_stack), 1)

        # Impossibly tight RMSD with small max_steps stops cleanly at max_steps.
        out_cap = _run_cmd(viewer, "play until 1e-12 15")
        self.assertIn("completed 15 steps", out_cap)
        self.assertEqual(len(viewer.undo_stack), 2)

    def test_continuous_play_status_stop_and_pinned_node_dragging(self):
        # 3-node chain 0-1-2; dragging node 0 far to +X while play runs pulls node 1 toward +X.
        pos = [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [4.0, 0.0, 0.0]]
        edges = [[0, 1], [1, 2]]
        viewer = _make_ssn_viewer(pos, edges, scores=[0.9, 0.9], v2=True)
        self.addCleanup(viewer.shutdown_live_sim)

        out_start = _run_cmd(viewer, "play")
        self.assertIn("Started live 3D SSN simulation", out_start)
        self.assertTrue(viewer.live_sim.running)

        out_status = _run_cmd(viewer, "play status")
        self.assertIn("running (continuous)", out_status)

        # Pin node 0 at [50, 0, 0] while 3D physics runs continuously.
        drag_target = np.array([50.0, 0.0, 0.0], dtype=np.float32)
        viewer.handle_node_drag_start({
            "indices": [0],
            "mode": "direct",
            "positions": [drag_target.tolist()],
        })
        viewer.handle_node_drag_move({
            "indices": [0],
            "positions": [drag_target.tolist()],
        })
        moved = _wait_until(
            lambda: viewer.live_sim.step_count >= 15 and float(viewer.pos[1, 0]) > 5.0,
            timeout=5.0,
        )
        self.assertTrue(
            moved,
            f"neighbor node 1 should follow pinned node 0 toward +X; pos={viewer.pos.tolist()}",
        )
        np.testing.assert_allclose(viewer.pos[0], drag_target, atol=1e-4)

        viewer.handle_node_drag_end({
            "indices": [0],
            "mode": "direct",
            "positions": [drag_target.tolist()],
        })

        out_stop = _run_cmd(viewer, "play stop")
        self.assertIn("stopped after", out_stop)
        self.assertFalse(viewer.live_sim.running)
        self.assertGreaterEqual(len(viewer.undo_stack), 1)

        # Calling play stop again while idle is harmless.
        self.assertIn("No live SSN simulation is running", _run_cmd(viewer, "play stop"))

    def test_mid_play_effective_cutoff_change_and_reset_network_stop_sim(self):
        # Two triangles joined by a weak bridge (0.45).
        pos = [
            [-20.0, 0.0, 0.0], [-18.0, 4.0, 1.0], [-19.0, -4.0, -1.0],
            [20.0, 0.0, 0.0], [22.0, 4.0, -1.0], [21.0, -4.0, 1.0],
        ]
        edges = [[0, 1], [1, 2], [2, 0], [3, 4], [4, 5], [5, 3], [2, 3]]
        scores = [0.90, 0.85, 0.80, 0.90, 0.85, 0.80, 0.45]
        viewer = _make_ssn_viewer(pos, edges, scores=scores, v2=True)
        self.addCleanup(viewer.shutdown_live_sim)

        _run_cmd(viewer, "play")
        self.assertTrue(_wait_until(lambda: viewer.live_sim.step_count >= 3, timeout=4.0))

        # Raise cutoff above bridge score and enable Effective Cutoff mid-simulation!
        _run_cmd(viewer, "cutoff 0.65")
        _run_cmd(viewer, "cutoff effective on")
        step_before = viewer.live_sim.step_count
        self.assertTrue(_wait_until(lambda: viewer.live_sim.step_count >= step_before + 3, timeout=4.0))
        self.assertTrue(viewer.live_sim.running)

        # `reset network` stops running live sim cleanly before restoring original_pos.
        out_reset = _run_cmd(viewer, "reset network")
        self.assertFalse(viewer.live_sim.running)
        self.assertIn("Reset successful: network", out_reset)
        np.testing.assert_allclose(viewer.pos, viewer.original_pos, atol=1e-5)

    def test_play_rejects_umap_pacmap_and_invalid_arguments(self):
        pos = [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0]]
        edges = [[0, 1]]
        viewer = _make_ssn_viewer(pos, edges, v2=True)

        self.assertIn("Usage:", _run_cmd(viewer, "play help"))
        for bad_cmd in ("play -5", "play until 0", "play until -1", "play until abc", "play bogus"):
            with self.subTest(cmd=bad_cmd):
                self.assertIn("Error:", _run_cmd(viewer, bad_cmd))

        for mode_patch in (
            {"UMAP_MODE": True, "LAYOUT_METHOD": "umap"},
            {"UMAP_MODE": True, "LAYOUT_METHOD": "pacmap"},
        ):
            with self.subTest(mode_patch=mode_patch):
                cfg.UMAP_MODE = mode_patch["UMAP_MODE"]
                cfg.LAYOUT_METHOD = mode_patch["LAYOUT_METHOD"]
                before = viewer.pos.copy()
                for cmd in ("play", "play 10", "play until 1e-3"):
                    out = _run_cmd(viewer, cmd)
                    self.assertIn("SSN mode only", out)
                np.testing.assert_array_equal(viewer.pos, before)


class LiveSim3DRepackTests(unittest.TestCase):
    """Qt-free 3D voxel `repack` tests."""

    def setUp(self):
        self._saved_umap = getattr(cfg, "UMAP_MODE", False)
        self._saved_method = getattr(cfg, "LAYOUT_METHOD", "SSN")
        self.addCleanup(setattr, cfg, "UMAP_MODE", self._saved_umap)
        self.addCleanup(setattr, cfg, "LAYOUT_METHOD", self._saved_method)
        cfg.UMAP_MODE = False
        cfg.LAYOUT_METHOD = "SSN"

    def test_repack_compacts_separated_3d_components_and_pushes_single_undo(self):
        # Two triangles placed 200 units apart in 3D.
        pos = [
            [-100.0, 0.0, 0.0], [-98.0, 2.0, 1.0], [-99.0, -2.0, -1.0],
            [100.0, 0.0, 0.0], [102.0, 2.0, -1.0], [101.0, -2.0, 1.0],
        ]
        edges = [[0, 1], [1, 2], [2, 0], [3, 4], [4, 5], [5, 3]]
        viewer = _make_ssn_viewer(pos, edges, v2=True)
        before_span = float(np.ptp(viewer.pos[:, 0]))
        self.assertGreater(before_span, 180.0)

        out = _run_cmd(viewer, "repack square")
        self.assertIn("Repacked 3D layout (Square)", out)
        self.assertEqual(len(viewer.undo_stack), 1)
        after_span = float(np.ptp(viewer.pos[:, 0]))
        self.assertLess(after_span, before_span * 0.5, "repack must bring distant 3D components together")

        frames = _drain_v2_frames(viewer)
        self.assertTrue(any(f[0] == proto2.MSG_POSITIONS_F32 for f in frames))
        self.assertTrue(any(f[0] == proto2.MSG_STATUS_JSON for f in frames))

        # Running repack again with the same geometry is a no-op (no duplicate undo).
        out2 = _run_cmd(viewer, "repack square")
        self.assertIn("already packed", out2)
        self.assertEqual(len(viewer.undo_stack), 1)

        # Circle (spherical) packing also succeeds cleanly.
        out_circle = _run_cmd(viewer, "repack circle")
        self.assertNotIn("Error:", out_circle)

    def test_repack_respects_effective_cutoff_and_stops_running_play(self):
        # Two triangles 200 units apart connected by a single weak bridge (0.45).
        pos = [
            [-100.0, 0.0, 0.0], [-98.0, 2.0, 1.0], [-99.0, -2.0, -1.0],
            [100.0, 0.0, 0.0], [102.0, 2.0, -1.0], [101.0, -2.0, 1.0],
        ]
        edges = [[0, 1], [1, 2], [2, 0], [3, 4], [4, 5], [5, 3], [2, 3]]
        scores = [0.90, 0.85, 0.80, 0.90, 0.85, 0.80, 0.45]
        viewer = _make_ssn_viewer(pos, edges, scores=scores, v2=True)
        self.addCleanup(viewer.shutdown_live_sim)

        # With Effective Cutoff OFF, all 6 nodes form 1 component -> span stays ~200.
        _run_cmd(viewer, "repack")
        span_one_comp = float(np.ptp(viewer.pos[:, 0]))
        self.assertGreater(span_one_comp, 180.0)

        # Start live sim, turn Effective Cutoff ON above bridge -> repack stops play & splits into 2 components!
        _run_cmd(viewer, "play")
        self.assertTrue(_wait_until(lambda: viewer.live_sim.step_count >= 2, timeout=4.0))
        _run_cmd(viewer, "cutoff 0.65")
        _run_cmd(viewer, "cutoff effective on")
        out = _run_cmd(viewer, "repack")
        self.assertFalse(viewer.live_sim.running)
        self.assertIn("Repacked 3D layout", out)
        self.assertLess(float(np.ptp(viewer.pos[:, 0])), 100.0)

    def test_repack_refuses_umap_pacmap_and_invalid_geometry(self):
        viewer = _make_ssn_viewer([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]], [[0, 1]], v2=True)
        self.assertIn("Usage:", _run_cmd(viewer, "repack help"))
        self.assertIn("Unknown packing geometry", _run_cmd(viewer, "repack triangle"))

        cfg.UMAP_MODE = True
        cfg.LAYOUT_METHOD = "pacmap"
        before = viewer.pos.copy()
        self.assertIn("SSN mode only", _run_cmd(viewer, "repack"))
        np.testing.assert_array_equal(viewer.pos, before)


class CutoffVRCommandTests(unittest.TestCase):
    """VR `cutoff` / `threshold` command, STATUS_JSON push, and downstream topology sync."""

    def setUp(self):
        self._saved_umap = getattr(cfg, "UMAP_MODE", False)
        self._saved_method = getattr(cfg, "LAYOUT_METHOD", "SSN")
        self.addCleanup(setattr, cfg, "UMAP_MODE", self._saved_umap)
        self.addCleanup(setattr, cfg, "LAYOUT_METHOD", self._saved_method)
        cfg.UMAP_MODE = False
        cfg.LAYOUT_METHOD = "SSN"

    def test_cutoff_value_percent_effective_toggle_and_reset(self):
        pos = [[float(i), 0.0, 0.0] for i in range(6)]
        edges = [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [0, 5]]
        scores = [0.40, 0.50, 0.60, 0.70, 0.80, 0.90]
        viewer = _make_ssn_viewer(pos, edges, scores=scores, v2=True)
        viewer.v2_outbound.clear()

        # Status & help
        self.assertIn("Cutoff:", _run_cmd(viewer, "cutoff"))
        self.assertIn("Cutoff:", _run_cmd(viewer, "cutoff status"))
        self.assertIn("Usage:", _run_cmd(viewer, "cutoff help"))

        # Numeric score updates threshold, keeps Effective Cutoff OFF, pushes STATUS_JSON immediately.
        out = _run_cmd(viewer, "cutoff 0.70")
        self.assertIn("3 / 6 edges", out)
        self.assertAlmostEqual(viewer.active_threshold, 0.70, places=5)
        self.assertFalse(viewer.effective_cutoff)
        frames = _drain_v2_frames(viewer)
        st = [f[2] for f in frames if f[0] == proto2.MSG_STATUS_JSON]
        self.assertTrue(st)
        self.assertAlmostEqual(st[-1]["cutoff"], 0.70, places=5)
        self.assertFalse(st[-1]["effectiveCutoff"])

        # Effective Cutoff OFF -> effective_edges_and_scores returns all 6 edges.
        eff_off, _ = viewer.effective_edges_and_scores()
        self.assertEqual(len(eff_off), 6)

        # Toggle Effective Cutoff ON -> effective_edges_and_scores returns 3 edges (>= 0.70).
        out_on = _run_cmd(viewer, "cutoff effective on")
        self.assertIn("Effective Cutoff: ON", out_on)
        self.assertTrue(viewer.effective_cutoff)
        eff_on, _ = viewer.effective_edges_and_scores()
        self.assertEqual(len(eff_on), 3)

        # `hide single` respects Effective Cutoff (nodes 0, 1, 2 have no edges >= 0.70 except node 0 via [0,5]).
        # Specifically edges >= 0.70 are [3,4] (0.70), [4,5] (0.80), [0,5] (0.90) -> nodes 1 & 2 are singletons!
        _run_cmd(viewer, "hide single")
        self.assertFalse(viewer.visible_mask[1])
        self.assertFalse(viewer.visible_mask[2])
        self.assertTrue(viewer.visible_mask[0])
        self.assertTrue(viewer.visible_mask[5])

        # Percentage syntax via `threshold` alias (6 of 15 possible pairs = 40%; 20% -> 3 edges).
        out_pct = _run_cmd(viewer, "threshold 20%")
        self.assertIn("Cutoff set to", out_pct)

        # Out-of-range values fail cleanly.
        self.assertIn("below this layout's baseline", _run_cmd(viewer, "cutoff 0.10"))
        self.assertIn("exceeds the maximum", _run_cmd(viewer, "cutoff 1.50"))
        self.assertIn("greater than 0%", _run_cmd(viewer, "cutoff 0%"))

        # `cutoff reset` restores baseline & turns Effective Cutoff OFF.
        viewer.v2_outbound.clear()
        out_reset = _run_cmd(viewer, "cutoff reset")
        self.assertIn("Reset successful: cutoff", out_reset)
        self.assertFalse(viewer.effective_cutoff)
        frames_reset = _drain_v2_frames(viewer)
        st_reset = [f[2] for f in frames_reset if f[0] == proto2.MSG_STATUS_JSON]
        self.assertTrue(st_reset)
        self.assertFalse(st_reset[-1]["effectiveCutoff"])

    def test_cutoff_refuses_umap_mode(self):
        viewer = _make_ssn_viewer([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0, 1]], scores=[0.5], v2=True)
        cfg.UMAP_MODE = True
        for cmd in ("cutoff", "cutoff 0.5", "cutoff effective on", "cutoff reset"):
            with self.subTest(cmd=cmd):
                self.assertIn("SSN mode only", _run_cmd(viewer, cmd))


if __name__ == "__main__":
    unittest.main()
