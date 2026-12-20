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

"""Protocol v2 framing, negotiation, v1 fallback, and bidirectional VR bridge tests.

Exercises ``src/Protocol_V2_VR.py`` and the live ``unity_server_loop`` in
``src/EMAPSSN_Viewer_VR.py`` over real loopback TCP sockets without PySide6.
"""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import math
import os
import socket
import struct
import sys
import threading
import time
import unittest
from unittest import mock

import numpy as np

OPT_VR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VR_SRC = os.path.join(OPT_VR, "src")
VR_TOOLS = os.path.join(OPT_VR, "tools")
for _path in (VR_SRC, VR_TOOLS):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tests.neutral_settings import install as _install_neutral_settings  # noqa: E402

_NEUTRAL = _install_neutral_settings()

import _bootstrap_vr  # noqa: E402
import Settings_VR as cfg  # noqa: E402

_bootstrap_vr.install_settings_alias(cfg)

with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
    import Command_Engine  # noqa: E402
    import EMAPSSN_Viewer_VR as vr_viewer  # noqa: E402
    import Protocol_V2_VR as proto2  # noqa: E402
    import Protocol_V1_VR as proto1  # noqa: E402


def _make_v2_viewer(n_nodes=6, edges=None, scores=None, positions=None):
    """Build a real Qt-free HeadlessViewer with 3D positions and scored edges."""
    headers = [f"seq_{i}" for i in range(n_nodes)]
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        viewer = vr_viewer.HeadlessViewer(
            n_nodes, headers, headers, source_records=[(h, "MKTAA") for h in headers]
        )
    if positions is None:
        rng = np.random.default_rng(7)
        positions = rng.uniform(-15.0, 15.0, size=(n_nodes, 3)).astype(np.float32)
    else:
        positions = np.asarray(positions, dtype=np.float32).reshape(n_nodes, 3)
    viewer.pos = positions.copy()
    viewer.original_pos = positions.copy()
    if edges is None:
        edges = np.array(
            [[0, 1], [1, 2], [2, 0], [3, 4], [4, 5], [2, 3]],
            dtype=np.int32,
        )
    else:
        edges = np.asarray(edges, dtype=np.int32).reshape(-1, 2)
    if scores is None and len(edges) > 0:
        scores = np.linspace(0.40, 0.90, len(edges), dtype=np.float32)
    elif scores is not None:
        scores = np.asarray(scores, dtype=np.float32).reshape(-1)
    viewer.edges = edges
    viewer.edge_scores = scores
    viewer.render_edges = edges
    viewer.render_edge_scores = scores
    viewer.current_slider_threshold = float(np.min(scores)) if (scores is not None and len(scores) > 0) else float("-inf")
    return viewer


def _wait_until(predicate, timeout=5.0, interval=0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return bool(predicate())


class _V2LoopbackServer:
    """Run the production ``unity_server_loop`` on an ephemeral loopback port."""

    def __init__(self, viewer, *, render_edges=None, negotiation_timeout=0.15):
        self.viewer = viewer
        self.render_edges = (
            viewer.edges if render_edges is None else np.asarray(render_edges, dtype=np.int32).reshape(-1, 2)
        )
        self.negotiation_timeout = negotiation_timeout
        self._saved_exit = getattr(cfg, "EXIT_WITH_UNITY", True)
        self._saved_timeout = vr_viewer.NEGOTIATION_TIMEOUT
        self._sock = None
        self._thread = None
        self._console_patch = None
        self.port = 0

    def __enter__(self):
        cfg.EXIT_WITH_UNITY = False
        vr_viewer.NEGOTIATION_TIMEOUT = self.negotiation_timeout
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(4)
        self.port = self._sock.getsockname()[1]
        self._console_patch = mock.patch.object(vr_viewer.CONSOLE, "message")
        self._console_patch.start()
        self._thread = threading.Thread(
            target=vr_viewer.unity_server_loop,
            args=(
                self._sock,
                self.viewer,
                self.viewer.pos.copy(),
                self.render_edges,
                self.viewer.n_nodes,
                len(self.render_edges),
                self.viewer.edges,
            ),
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self.viewer.shutdown_live_sim()
        self.viewer.running = False
        self.viewer.is_connected = False
        self.viewer.v2_outbound.close()
        try:
            self._sock.close()
        except OSError:
            pass
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        if self._console_patch is not None:
            self._console_patch.stop()
        cfg.EXIT_WITH_UNITY = self._saved_exit
        vr_viewer.NEGOTIATION_TIMEOUT = self._saved_timeout


class _V2TestClient:
    """Minimal reference Protocol v2 client for loopback verification."""

    def __init__(self, port, *, timeout=5.0, send_hello=True, extra_hello_bytes=b""):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.layout = None
        self.initial_state = None
        self.initial_status = None
        if send_hello:
            self.sock.sendall(proto2.hello_message_v2(client="godot", version="1.1.0") + extra_hello_bytes)
            magic = proto2.read_exact(self.sock, 4)
            if magic != proto2.V2_MAGIC:
                raise AssertionError(f"Expected EMV2 magic, got {magic!r}")
            t1, f1, p1 = proto2.read_frame(self.sock)
            assert t1 == proto2.MSG_LAYOUT_FULL, f"Expected LAYOUT_FULL, got {t1:#x}"
            self.layout = proto2.decode_layout_full(p1, f1)
            self.layout_flags = f1
            t2, f2, p2 = proto2.read_frame(self.sock)
            assert t2 == proto2.MSG_STATE_JSON and f2 == 0
            self.initial_state = proto2.decode_state_json(p2)
            t3, f3, p3 = proto2.read_frame(self.sock)
            assert t3 == proto2.MSG_STATUS_JSON and f3 == 0
            self.initial_status = proto2.decode_status_json(p3)

    def send_json(self, obj):
        self.sock.sendall((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))

    def read_next_frame(self, timeout=3.0):
        self.sock.settimeout(timeout)
        return proto2.read_frame(self.sock)

    def wait_for_frame(self, wanted_type, predicate=None, timeout=4.0):
        deadline = time.monotonic() + timeout
        seen = []
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            self.sock.settimeout(remaining)
            msg_type, flags, payload = proto2.read_frame(self.sock)
            if msg_type == proto2.MSG_STATE_JSON:
                decoded = proto2.decode_state_json(payload)
            elif msg_type == proto2.MSG_POSITIONS_F32:
                decoded = proto2.decode_positions_f32(payload, flags)
            elif msg_type == proto2.MSG_EDGES_UPDATE:
                decoded = proto2.decode_edges_update(payload, flags)
            elif msg_type == proto2.MSG_STATUS_JSON:
                decoded = proto2.decode_status_json(payload)
            elif msg_type == proto2.MSG_LAYOUT_FULL:
                decoded = proto2.decode_layout_full(payload, flags)
            else:
                decoded = payload
            seen.append((msg_type, flags, decoded))
            if msg_type == wanted_type and (predicate is None or predicate(decoded, flags)):
                return decoded, flags, seen
        raise TimeoutError(f"Timed out waiting for frame {wanted_type:#x}; saw {[s[0] for s in seen]}")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ProtocolV2CodecTests(unittest.TestCase):
    """Unit tests for all 5 Protocol v2 binary frame types and rigid math."""

    def test_layout_full_round_trip_with_and_without_scores(self):
        pos = np.array([[1.5, -2.25, 3.0], [4.0, 5.5, -6.75], [0.0, 1.0, 2.0]], dtype=np.float32)
        render_edges = np.array([[0, 1], [1, 2]], dtype=np.int32)
        full_edges = np.array([[0, 1], [1, 2], [0, 2]], dtype=np.int32)
        render_scores = np.array([0.85, 0.72], dtype=np.float32)
        full_scores = np.array([0.85, 0.72, 0.45], dtype=np.float32)

        # Both score arrays present -> flags == 0x03.
        frame = proto2.encode_layout_full(
            pos, render_edges, full_edges, render_scores=render_scores, full_scores=full_scores
        )
        ver, msg_type, flags, length = proto2.decode_frame_header(frame[:8])
        self.assertEqual((ver, msg_type, flags, length), (2, proto2.MSG_LAYOUT_FULL, 0x03, len(frame) - 8))
        decoded = proto2.decode_layout_full(frame[8:], flags)
        self.assertEqual(decoded.n_nodes, 3)
        np.testing.assert_array_equal(decoded.positions, pos)
        np.testing.assert_array_equal(decoded.render_edges, render_edges)
        np.testing.assert_array_equal(decoded.full_edges, full_edges)
        np.testing.assert_array_equal(decoded.render_scores, render_scores)
        np.testing.assert_array_equal(decoded.full_scores, full_scores)

        # No scores -> flags == 0x00.
        frame_plain = proto2.encode_layout_full(pos, render_edges, full_edges)
        _, _, flags_plain, _ = proto2.decode_frame_header(frame_plain[:8])
        self.assertEqual(flags_plain, 0)
        decoded_plain = proto2.decode_layout_full(frame_plain[8:], flags_plain)
        self.assertIsNone(decoded_plain.render_scores)
        self.assertIsNone(decoded_plain.full_scores)

        # Empty graph -> 0 nodes, 0 edges, flags == 0.
        frame_empty = proto2.encode_layout_full(
            np.zeros((0, 3), dtype=np.float32),
            np.zeros((0, 2), dtype=np.int32),
            np.zeros((0, 2), dtype=np.int32),
        )
        _, _, f_empty, _ = proto2.decode_frame_header(frame_empty[:8])
        dec_empty = proto2.decode_layout_full(frame_empty[8:], f_empty)
        self.assertEqual(dec_empty.n_nodes, 0)
        self.assertEqual(len(dec_empty.render_edges), 0)
        self.assertEqual(len(dec_empty.full_edges), 0)

    def test_positions_f32_xyzw_and_xyz_round_trip(self):
        pos = np.array([[1.0, 2.0, 3.0], [-4.5, 0.25, 9.75]], dtype=np.float32)

        # Pre-padded xyzw (flags=1, 16 bytes/node, w=0.0).
        frame_xyzw = proto2.encode_positions_f32(42, pos, xyzw=True)
        ver, msg_type, flags, length = proto2.decode_frame_header(frame_xyzw[:8])
        self.assertEqual((ver, msg_type, flags), (2, proto2.MSG_POSITIONS_F32, proto2.FLAG_POS_XYZW))
        self.assertEqual(length, 8 + 2 * 16)
        dec = proto2.decode_positions_f32(frame_xyzw[8:], flags)
        self.assertEqual((dec.seq, dec.n_nodes, dec.is_xyzw), (42, 2, True))
        self.assertEqual(dec.raw_coords.shape, (2, 4))
        np.testing.assert_array_equal(dec.raw_coords[:, 3], np.zeros(2, dtype=np.float32))
        np.testing.assert_array_equal(dec.positions, pos)

        # Packed xyz (flags=0, 12 bytes/node).
        frame_xyz = proto2.encode_positions_f32(7, pos, xyzw=False)
        _, _, flags_xyz, length_xyz = proto2.decode_frame_header(frame_xyz[:8])
        self.assertEqual(flags_xyz, 0)
        self.assertEqual(length_xyz, 8 + 2 * 12)
        dec_xyz = proto2.decode_positions_f32(frame_xyz[8:], flags_xyz)
        self.assertFalse(dec_xyz.is_xyzw)
        self.assertEqual(dec_xyz.raw_coords.shape, (2, 3))
        np.testing.assert_array_equal(dec_xyz.positions, pos)

    def test_edges_update_state_and_status_frames_round_trip(self):
        r_e = np.array([[0, 1]], dtype=np.int32)
        f_e = np.array([[0, 1], [1, 2]], dtype=np.int32)
        f_s = np.array([0.9, 0.5], dtype=np.float32)
        ef = proto2.encode_edges_update(r_e, f_e, render_scores=None, full_scores=f_s)
        _, msg_type, flags, _ = proto2.decode_frame_header(ef[:8])
        self.assertEqual((msg_type, flags), (proto2.MSG_EDGES_UPDATE, proto2.FLAG_HAS_FULL_SCORES))
        dec_e = proto2.decode_edges_update(ef[8:], flags)
        self.assertIsNone(dec_e.render_scores)
        np.testing.assert_array_equal(dec_e.full_scores, f_s)

        state = {"colors": [1.0, 0.0, 0.0, 1.0], "sizes": [10.0], "visible": [True], "selectedIndices": [0]}
        sf = proto2.encode_state_json(state)
        _, s_type, s_flags, _ = proto2.decode_frame_header(sf[:8])
        self.assertEqual((s_type, s_flags), (proto2.MSG_STATE_JSON, 0))
        self.assertEqual(proto2.decode_state_json(sf[8:]), state)

        # STATUS_JSON must stay strictly JSON-safe (no -inf/NaN).
        status = proto2.build_status_payload(
            playing=True,
            step=120,
            rmsd=float("nan"),
            effective_cutoff=True,
            cutoff_bounds=(0.4, 0.9),
            current_threshold=float("-inf"),
            status_text="Simulating",
        )
        self.assertNotIn("rmsd", status)
        self.assertEqual(status["cutoff"], 0.4)
        self.assertEqual(status["cutoffMin"], 0.4)
        self.assertEqual(status["cutoffMax"], 0.9)
        stf = proto2.encode_status_json(status)
        _, st_type, st_flags, _ = proto2.decode_frame_header(stf[:8])
        self.assertEqual((st_type, st_flags), (proto2.MSG_STATUS_JSON, 0))
        self.assertEqual(proto2.decode_status_json(stf[8:]), status)

    def test_rigid_quaternion_math_matches_godot_wire_convention(self):
        # 90 degrees about +Y: q = [0, sin(pi/4), 0, cos(pi/4)] rotates (1,0,0) -> (0,0,-1).
        s = math.sin(math.pi / 4.0)
        c = math.cos(math.pi / 4.0)
        pts = np.array([[2.0, 1.0, 0.0], [1.0, 3.0, 0.0]], dtype=np.float32)
        pivot = np.array([1.0, 1.0, 0.0], dtype=np.float64)
        delta = np.array([5.0, -2.0, 3.0], dtype=np.float64)

        out = proto2.apply_rigid_transform(pts, pivot, [0.0, s, 0.0, c], delta)
        # Point 0: rel=(1,0,0) -> rot=(0,0,-1) + pivot(1,1,0) + delta(5,-2,3) = (6,-1,2)
        # Point 1: rel=(0,2,0) -> rot=(0,2,0) + pivot(1,1,0) + delta(5,-2,3) = (6,1,3)
        expected = np.array([[6.0, -1.0, 2.0], [6.0, 1.0, 3.0]], dtype=np.float32)
        np.testing.assert_allclose(out, expected, atol=1e-5)

        # Non-unit quaternion is normalized; non-finite falls back to identity.
        out_scaled = proto2.apply_rigid_transform(pts, pivot, [0.0, 3.0 * s, 0.0, 3.0 * c], delta)
        np.testing.assert_allclose(out_scaled, expected, atol=1e-5)
        out_nan = proto2.apply_rigid_transform(pts, pivot, [float("nan"), 0.0, 0.0, 1.0], delta)
        np.testing.assert_allclose(out_nan, pts + delta.astype(np.float32), atol=1e-5)

    def test_outbound_frame_queue_coalesces_latest_wins_in_priority_order(self):
        q = proto2.OutboundFrameQueue()
        edges = np.array([[0, 1]], dtype=np.int32)
        for seq in range(1, 26):
            q.set_positions(seq, np.full((2, 3), float(seq), dtype=np.float32), xyzw=True)
        for step in range(1, 11):
            q.set_status({"playing": True, "step": step})
        for i in range(5):
            q.set_state({"sizes": [float(i)]})
        q.set_edges(edges, edges)

        frames = q.pop_encoded_frames(timeout=0.01)
        self.assertEqual(len(frames), 4)
        types = [proto2.decode_frame_header(f[:8])[1] for f in frames]
        self.assertEqual(
            types,
            [
                proto2.MSG_EDGES_UPDATE,
                proto2.MSG_STATE_JSON,
                proto2.MSG_POSITIONS_F32,
                proto2.MSG_STATUS_JSON,
            ],
        )
        state = proto2.decode_state_json(frames[1][8:])
        self.assertEqual(state["sizes"], [4.0])
        pos_frame = proto2.decode_positions_f32(frames[2][8:], proto2.decode_frame_header(frames[2][:8])[2])
        self.assertEqual(pos_frame.seq, 25)
        np.testing.assert_allclose(pos_frame.positions, np.full((2, 3), 25.0, dtype=np.float32))
        status = proto2.decode_status_json(frames[3][8:])
        self.assertEqual(status["step"], 10)


class ProtocolV2NegotiationTests(unittest.TestCase):
    """End-to-end negotiation, v2 initial stream, and byte-for-byte v1 fallback."""

    def test_v2_hello_sends_magic_layout_with_scores_state_and_status(self):
        viewer = _make_v2_viewer(n_nodes=6)
        viewer.selected_indices = [1, 4]
        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port) as client:
                self.assertEqual(client.layout.n_nodes, 6)
                self.assertEqual(client.layout_flags, proto2.FLAG_HAS_RENDER_SCORES | proto2.FLAG_HAS_FULL_SCORES)
                np.testing.assert_allclose(client.layout.positions, viewer.pos)
                np.testing.assert_array_equal(client.layout.render_edges, viewer.edges)
                np.testing.assert_array_equal(client.layout.full_edges, viewer.edges)
                np.testing.assert_allclose(client.layout.render_scores, viewer.edge_scores)
                np.testing.assert_allclose(client.layout.full_scores, viewer.edge_scores)
                self.assertEqual(client.initial_state["selectedIndices"], [1, 4])
                self.assertFalse(client.initial_status["playing"])
                self.assertFalse(client.initial_status["effectiveCutoff"])
                self.assertAlmostEqual(client.initial_status["cutoffMin"], 0.40, places=5)
                self.assertAlmostEqual(client.initial_status["cutoffMax"], 0.90, places=5)
                self.assertTrue(_wait_until(lambda: viewer.client_protocol_version == 2))
                self.assertIn("node_drag", viewer.client_capabilities)

    def test_silent_client_falls_back_byte_for_byte_to_protocol_v1(self):
        viewer = _make_v2_viewer(n_nodes=4, edges=[[0, 1], [1, 2]], scores=[0.5, 0.8])
        with _V2LoopbackServer(viewer, negotiation_timeout=0.06) as srv:
            with socket.create_connection(("127.0.0.1", srv.port), timeout=5.0) as sock:
                sock.settimeout(5.0)
                layout = proto1.read_handshake(sock)
                state = proto1.LineReader(sock).read_packet()
                self.assertEqual(layout.n_nodes, 4)
                np.testing.assert_allclose(layout.positions, viewer.pos)
                self.assertEqual(len(layout.render_edges), 2)
                self.assertEqual(proto1.packet_problems(state, 4), [])
                self.assertEqual(
                    sorted(state.keys()),
                    ["colors", "globalSettings", "sizes", "transformState", "visible"],
                )
                self.assertEqual(viewer.client_protocol_version, 1)

    def test_v1_hello_falls_back_immediately_without_waiting_for_timeout(self):
        viewer = _make_v2_viewer(n_nodes=3, edges=[[0, 1]], scores=[0.7])
        with _V2LoopbackServer(viewer, negotiation_timeout=2.0) as srv:
            t0 = time.monotonic()
            with socket.create_connection(("127.0.0.1", srv.port), timeout=5.0) as sock:
                sock.settimeout(5.0)
                sock.sendall(proto1.hello_message(client="godot", version="1.0.0"))
                layout = proto1.read_handshake(sock)
                state = proto1.LineReader(sock).read_packet()
            elapsed = time.monotonic() - t0
            self.assertEqual(layout.n_nodes, 3)
            self.assertNotIn("selectedIndices", state)
            self.assertLess(elapsed, 0.8, "explicit v1 hello must not stall for the full negotiation timeout")

    def test_eager_non_hello_v1_transform_is_preserved_during_fallback(self):
        viewer = _make_v2_viewer(n_nodes=3, edges=[[0, 1]], scores=[0.7])
        with _V2LoopbackServer(viewer, negotiation_timeout=1.0) as srv:
            with socket.create_connection(("127.0.0.1", srv.port), timeout=5.0) as sock:
                sock.settimeout(5.0)
                # Legacy client sends a transform immediately instead of hello.
                sock.sendall(
                    proto1.transform_message(
                        position=[1.25, 2.5, -3.75],
                        rotation=[0.0, 0.0, 0.0, 1.0],
                        scale=[2.0, 2.0, 2.0],
                        distance_scale=1.5,
                    )
                )
                layout = proto1.read_handshake(sock)
                _ = proto1.LineReader(sock).read_packet()
                self.assertEqual(layout.n_nodes, 3)
                self.assertTrue(
                    _wait_until(lambda: viewer.transform_position == [1.25, 2.5, -3.75]),
                    f"expected eager transform to survive negotiation fallback; got {viewer.transform_position}",
                )
                self.assertAlmostEqual(viewer.distance_scale, 1.5, places=4)

    def test_pipelined_message_after_v2_hello_is_preserved(self):
        viewer = _make_v2_viewer(n_nodes=5)
        pipelined = (json.dumps({"type": "selection", "indices": [0, 3]}) + "\n").encode("utf-8")
        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port, extra_hello_bytes=pipelined) as client:
                self.assertEqual(client.layout.n_nodes, 5)
                self.assertTrue(_wait_until(lambda: viewer.selected_nodes == [0, 3]))


class ProtocolV2InteractiveTests(unittest.TestCase):
    """Selection sync, in-VR panel commands, 3D node grabbing, and live EDGES_UPDATE."""

    def test_bidirectional_selection_sync_and_v2_headset_notes(self):
        viewer = _make_v2_viewer(n_nodes=6)
        viewer.visible_mask[2] = False  # Hidden node must be ignored in headset selection.
        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port) as client:
                # 1. Headset -> Python selection (filters out invalid/hidden/duplicates).
                client.send_json({"type": "selection", "indices": [4, 2, -1, 99, 1, 4]})
                self.assertTrue(_wait_until(lambda: viewer.selected_nodes == [1, 4]))

                # 2. Python CLI `select` -> Headset receives STATE_JSON with selectedIndices
                #    and NO "(Not shown in the headset: the selection.)" note on v2!
                buf = io.StringIO()
                with redirect_stdout(buf), redirect_stderr(buf):
                    viewer.process_command('select "seq_0"|"seq_5"', record_history=False)
                self.assertNotIn("Not shown in the headset", buf.getvalue())
                state, _, _ = client.wait_for_frame(
                    proto2.MSG_STATE_JSON,
                    predicate=lambda d, _f: d.get("selectedIndices") == [0, 5],
                )
                self.assertEqual(state["selectedIndices"], [0, 5])

    def test_in_vr_panel_commands_cutoff_play_repack_and_undo(self):
        # Two separated triangles so play & repack visibly move nodes.
        pos = np.array(
            [
                [-40.0, 0.0, 0.0],
                [-35.0, 5.0, 2.0],
                [-38.0, -4.0, -2.0],
                [40.0, 0.0, 0.0],
                [45.0, 5.0, -2.0],
                [42.0, -4.0, 2.0],
            ],
            dtype=np.float32,
        )
        edges = np.array([[0, 1], [1, 2], [2, 0], [3, 4], [4, 5], [5, 3]], dtype=np.int32)
        scores = np.array([0.90, 0.80, 0.70, 0.60, 0.50, 0.40], dtype=np.float32)
        viewer = _make_v2_viewer(n_nodes=6, edges=edges, scores=scores, positions=pos)
        viewer.get_live_sim()._force_cpu = True

        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port) as client:
                # Cutoff value command -> updates threshold & pushes STATUS_JSON immediately.
                client.send_json({"type": "command", "cmd": "cutoff 0.6500"})
                status, _, _ = client.wait_for_frame(
                    proto2.MSG_STATUS_JSON,
                    predicate=lambda d, _f: abs(d.get("cutoff", 0.0) - 0.65) < 1e-3,
                )
                self.assertFalse(status["effectiveCutoff"])

                # Effective cutoff toggle -> STATUS_JSON reflects effectiveCutoff=True/False.
                client.send_json({"type": "command", "cmd": "cutoff effective on"})
                status_on, _, _ = client.wait_for_frame(
                    proto2.MSG_STATUS_JSON,
                    predicate=lambda d, _f: d.get("effectiveCutoff") is True,
                )
                self.assertTrue(status_on["effectiveCutoff"])
                client.send_json({"type": "command", "cmd": "cutoff effective off"})
                client.wait_for_frame(
                    proto2.MSG_STATUS_JSON,
                    predicate=lambda d, _f: d.get("effectiveCutoff") is False,
                )

                # Play -> receives POSITIONS_F32 (pre-padded xyzw) and STATUS_JSON(playing=True).
                pre_play_pos = viewer.pos.copy()
                client.send_json({"type": "command", "cmd": "play"})
                pos_frame, pos_flags, _ = client.wait_for_frame(
                    proto2.MSG_POSITIONS_F32,
                    predicate=lambda p, _f: not np.allclose(p.positions, pre_play_pos),
                    timeout=6.0,
                )
                self.assertEqual(pos_flags, proto2.FLAG_POS_XYZW)
                self.assertTrue(pos_frame.is_xyzw)

                # Play stop -> stops sim, commits 1 undo step, sends playing=False.
                client.send_json({"type": "command", "cmd": "play stop"})
                stopped, _, _ = client.wait_for_frame(
                    proto2.MSG_STATUS_JSON,
                    predicate=lambda d, _f: d.get("playing") is False and d.get("step", 0) > 0,
                    timeout=5.0,
                )
                self.assertFalse(stopped["playing"])
                self.assertEqual(len(viewer.undo_stack), 1)

                # Undo from VR panel -> restores pre-play positions and streams POSITIONS_F32!
                client.send_json({"type": "command", "cmd": "undo"})
                restored, _, _ = client.wait_for_frame(
                    proto2.MSG_POSITIONS_F32,
                    predicate=lambda p, _f: np.allclose(p.positions, pre_play_pos, atol=1e-4),
                    timeout=5.0,
                )
                np.testing.assert_allclose(restored.positions, pre_play_pos, atol=1e-4)

                # Repack from VR panel -> moves separated triangles closer and streams POSITIONS_F32!
                client.send_json({"type": "command", "cmd": "repack"})
                repacked_status, _, _ = client.wait_for_frame(
                    proto2.MSG_STATUS_JSON,
                    predicate=lambda d, _f: "Repacked" in str(d.get("statusText", "")),
                    timeout=6.0,
                )
                self.assertIn("Repacked", repacked_status["statusText"])

    def test_direct_node_drag_updates_positions_commits_single_undo_and_broadcasts(self):
        pos = np.array(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0], [3.0, 0.0, 0.0]],
            dtype=np.float32,
        )
        viewer = _make_v2_viewer(n_nodes=4, edges=[[0, 1], [1, 2]], scores=[0.7, 0.8], positions=pos)

        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port) as client:
                client.send_json({
                    "type": "node_drag_start",
                    "indices": [0, 2],
                    "mode": "direct",
                    "positions": [[0.5, 0.0, 0.0], [2.5, 0.0, 0.0]],
                })
                self.assertTrue(_wait_until(lambda: abs(float(viewer.pos[0, 0]) - 0.5) < 1e-4))
                self.assertEqual(len(viewer.undo_stack), 0, "must not push undo during drag")

                client.send_json({
                    "type": "node_drag_move",
                    "indices": [0, 2],
                    "positions": [[5.0, 2.0, -1.0], [7.0, 2.0, -1.0]],
                })
                self.assertTrue(_wait_until(lambda: abs(float(viewer.pos[0, 0]) - 5.0) < 1e-4))
                self.assertEqual(len(viewer.undo_stack), 0, "still zero undo entries before drag_end")

                client.send_json({
                    "type": "node_drag_end",
                    "indices": [0, 2],
                    "mode": "direct",
                    "positions": [[10.0, 3.0, -2.0], [12.0, 3.0, -2.0]],
                })
                final_frame, _, _ = client.wait_for_frame(
                    proto2.MSG_POSITIONS_F32,
                    predicate=lambda p, _f: np.allclose(p.positions[0], [10.0, 3.0, -2.0], atol=1e-4),
                )
                np.testing.assert_allclose(final_frame.positions[2], [12.0, 3.0, -2.0], atol=1e-4)
                np.testing.assert_allclose(final_frame.positions[1], [1.0, 0.0, 0.0], atol=1e-4)
                self.assertEqual(len(viewer.undo_stack), 1, "entire drag collapses to 1 undo step")

                # Single undo restores exact pre-drag positions.
                viewer._do_undo(announce=False)
                np.testing.assert_allclose(viewer.pos, pos, atol=1e-5)

    def test_rigid_node_drag_applies_wire_quaternion_and_single_undo(self):
        pos = np.array(
            [
                [2.0, 1.0, 0.0],
                [1.0, 3.0, 0.0],
                [10.0, 10.0, 10.0],
            ],
            dtype=np.float32,
        )
        viewer = _make_v2_viewer(n_nodes=3, edges=[[0, 1]], scores=[0.8], positions=pos)
        s = math.sin(math.pi / 4.0)
        c = math.cos(math.pi / 4.0)

        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port) as client:
                client.send_json({
                    "type": "node_drag_start",
                    "indices": [0, 1],
                    "mode": "rigid",
                    "pivot": [1.0, 1.0, 0.0],
                })
                self.assertTrue(_wait_until(lambda: viewer._active_drag is not None))

                client.send_json({
                    "type": "node_drag_rigid",
                    "delta": [5.0, -2.0, 3.0],
                    "rotation": [0.0, s, 0.0, c],
                    "pivot": [1.0, 1.0, 0.0],
                })
                expected_0 = np.array([6.0, -1.0, 2.0], dtype=np.float32)
                expected_1 = np.array([6.0, 1.0, 3.0], dtype=np.float32)
                self.assertTrue(_wait_until(lambda: np.allclose(viewer.pos[0], expected_0, atol=1e-4)))
                np.testing.assert_allclose(viewer.pos[1], expected_1, atol=1e-4)
                np.testing.assert_allclose(viewer.pos[2], [10.0, 10.0, 10.0], atol=1e-4)
                self.assertEqual(len(viewer.undo_stack), 0)

                client.send_json({"type": "node_drag_end", "mode": "rigid"})
                frame, _, _ = client.wait_for_frame(
                    proto2.MSG_POSITIONS_F32,
                    predicate=lambda p, _f: np.allclose(p.positions[0], expected_0, atol=1e-4),
                )
                np.testing.assert_allclose(frame.positions[1], expected_1, atol=1e-4)
                self.assertEqual(len(viewer.undo_stack), 1)

                viewer._do_undo(announce=False)
                np.testing.assert_allclose(viewer.pos, pos, atol=1e-5)

    def test_push_edges_delivers_edges_update_frame_and_disconnect_clears_drag(self):
        viewer = _make_v2_viewer(n_nodes=4, edges=[[0, 1], [1, 2]], scores=[0.5, 0.9])
        with _V2LoopbackServer(viewer) as srv:
            with _V2TestClient(srv.port) as client:
                new_edges = np.array([[0, 1], [2, 3]], dtype=np.int32)
                new_scores = np.array([0.85, 0.95], dtype=np.float32)
                viewer.push_edges(new_edges, new_edges, render_scores=new_scores, full_scores=new_scores)
                ef, flags, _ = client.wait_for_frame(proto2.MSG_EDGES_UPDATE)
                self.assertEqual(flags, proto2.FLAG_HAS_RENDER_SCORES | proto2.FLAG_HAS_FULL_SCORES)
                np.testing.assert_array_equal(ef.render_edges, new_edges)
                np.testing.assert_allclose(ef.render_scores, new_scores)

                # Start a drag and disconnect abruptly without node_drag_end.
                client.send_json({
                    "type": "node_drag_start",
                    "indices": [0],
                    "mode": "direct",
                    "positions": [[1.0, 2.0, 3.0]],
                })
                self.assertTrue(_wait_until(lambda: viewer._active_drag is not None))

            # After client closes, server finalizes & clears active drag cleanly.
            self.assertTrue(_wait_until(lambda: viewer._active_drag is None and not viewer.is_connected))


if __name__ == "__main__":
    unittest.main()
