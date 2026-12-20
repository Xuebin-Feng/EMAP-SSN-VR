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

"""Protocol v2 framing, negotiation, latest-wins coalescing, and rigid math.

Qt-free and headless. Implements the binary-framed v2 wire contract shared with
the Godot EMAP-SSN-VR client (``net/protocol_stream.gd`` & ``net/wire_format.gd``)
while supporting seamless negotiation and byte-for-byte fallback to Protocol v1.

Wire summary (server -> client, little-endian):
  - 4-byte stream preamble sent once after v2 ``hello``: ``b"EMV2"``
  - 8-byte frame header ``<BBHI``: ``(version=2, msg_type, flags, payload_len)``
    - ``0x01 LAYOUT_FULL``    binary layout (positions + render/full edges + optional scores)
    - ``0x02 STATE_JSON``     UTF-8 JSON state (colors, sizes, visible, globalSettings,
                              transformState, optional selectedIndices)
    - ``0x03 POSITIONS_F32``  ``[seq:u32][n_nodes:u32][float32 xyz or xyzw...]``
    - ``0x04 EDGES_UPDATE``   ``[n_render][render_edges][scores?][n_full][full_edges][scores?]``
    - ``0x05 STATUS_JSON``    UTF-8 JSON live simulation / cutoff HUD telemetry
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import select
import socket
import struct
import threading
import time
from typing import Callable, Optional

import numpy as np

#: 4-byte ASCII preamble sent once at the start of a Protocol v2 server stream.
V2_MAGIC = b"EMV2"
V2_VERSION = 2
V2_HEADER_STRUCT = struct.Struct("<BBHI")
V2_HEADER_SIZE = V2_HEADER_STRUCT.size  # 8 bytes

#: Server -> client v2 message types.
MSG_LAYOUT_FULL = 0x01
MSG_STATE_JSON = 0x02
MSG_POSITIONS_F32 = 0x03
MSG_EDGES_UPDATE = 0x04
MSG_STATUS_JSON = 0x05

#: Flags for MSG_LAYOUT_FULL (0x01) and MSG_EDGES_UPDATE (0x04).
FLAG_HAS_RENDER_SCORES = 1 << 0
FLAG_HAS_FULL_SCORES = 1 << 1

#: Flags for MSG_POSITIONS_F32 (0x03).
FLAG_POS_XYZW = 1 << 0

#: Default negotiation window after accept() before falling back to v1.
DEFAULT_NEGOTIATION_TIMEOUT = 0.20

#: Maximum header line size inspected during negotiation before falling back.
MAX_HELLO_LINE_BYTES = 16384

#: Upper safety bounds matching Godot's ProtocolStream.
MAX_NODES = 50_000_000
MAX_EDGES = 250_000_000
MAX_FRAME_BYTES = 512 * 1024 * 1024

#: Default capability list advertised by Protocol v2 clients.
DEFAULT_CAPABILITIES = (
    "binary_frames",
    "live_pos",
    "edge_scores",
    "node_drag",
    "commands",
)


@dataclass(frozen=True)
class NegotiationResult:
    """Outcome of post-accept protocol negotiation."""

    protocol: int
    hello: Optional[dict]
    buffered: bytes


@dataclass
class LayoutFull:
    """Decoded ``0x01 LAYOUT_FULL`` frame."""

    n_nodes: int
    positions: np.ndarray           # (N, 3) float32
    render_edges: np.ndarray        # (E, 2) int32
    full_edges: np.ndarray          # (F, 2) int32
    render_scores: Optional[np.ndarray] = None  # (E,) float32 or None
    full_scores: Optional[np.ndarray] = None    # (F,) float32 or None


@dataclass
class PositionsFrame:
    """Decoded ``0x03 POSITIONS_F32`` frame."""

    seq: int
    n_nodes: int
    is_xyzw: bool
    positions: np.ndarray           # (N, 3) float32
    raw_coords: np.ndarray          # (N, 4) or (N, 3) float32


@dataclass
class EdgesFrame:
    """Decoded ``0x04 EDGES_UPDATE`` frame."""

    render_edges: np.ndarray        # (E, 2) int32
    full_edges: np.ndarray          # (F, 2) int32
    render_scores: Optional[np.ndarray] = None  # (E,) float32 or None
    full_scores: Optional[np.ndarray] = None    # (F,) float32 or None


# ---------------------------------------------------------------------------
# Encoding helpers (server -> client)
# ---------------------------------------------------------------------------

def encode_frame(msg_type: int, flags: int, payload: bytes | bytearray | memoryview) -> bytes:
    """Wrap ``payload`` in an 8-byte Protocol v2 header (``<BBHI``)."""
    body = bytes(payload) if not isinstance(payload, bytes) else payload
    header = V2_HEADER_STRUCT.pack(
        V2_VERSION,
        int(msg_type) & 0xFF,
        int(flags) & 0xFFFF,
        len(body),
    )
    return header + body


def _normalize_edges(edges) -> np.ndarray:
    if edges is None:
        return np.zeros((0, 2), dtype="<i4")
    arr = np.asarray(edges, dtype="<i4")
    if arr.size == 0:
        return np.zeros((0, 2), dtype="<i4")
    return np.ascontiguousarray(arr.reshape(-1, 2), dtype="<i4")


def _normalize_scores(scores, expected_count: int) -> Optional[np.ndarray]:
    if scores is None or expected_count <= 0:
        return None
    arr = np.asarray(scores, dtype="<f4").reshape(-1)
    if len(arr) != expected_count:
        return None
    return np.ascontiguousarray(arr, dtype="<f4")


def encode_edge_blocks(
    render_edges,
    full_edges,
    render_scores=None,
    full_scores=None,
) -> tuple[int, bytes]:
    """Pack render + full edge blocks and optional float32 score arrays."""
    r_edges = _normalize_edges(render_edges)
    f_edges = _normalize_edges(full_edges)
    r_scores = _normalize_scores(render_scores, len(r_edges))
    f_scores = _normalize_scores(full_scores, len(f_edges))

    flags = 0
    parts = [struct.pack("<I", len(r_edges)), r_edges.tobytes()]
    if r_scores is not None:
        flags |= FLAG_HAS_RENDER_SCORES
        parts.append(r_scores.tobytes())

    parts.append(struct.pack("<I", len(f_edges)))
    parts.append(f_edges.tobytes())
    if f_scores is not None:
        flags |= FLAG_HAS_FULL_SCORES
        parts.append(f_scores.tobytes())

    return flags, b"".join(parts)


def encode_layout_full(
    positions,
    render_edges,
    full_edges,
    render_scores=None,
    full_scores=None,
) -> bytes:
    """Build a complete ``0x01 LAYOUT_FULL`` v2 frame."""
    pos_arr = np.asarray(positions, dtype="<f4")
    if pos_arr.size == 0:
        pos_arr = np.zeros((0, 3), dtype="<f4")
    else:
        pos_arr = np.ascontiguousarray(pos_arr.reshape(-1, 3), dtype="<f4")
    flags, edge_payload = encode_edge_blocks(
        render_edges, full_edges, render_scores=render_scores, full_scores=full_scores
    )
    payload = struct.pack("<I", len(pos_arr)) + pos_arr.tobytes() + edge_payload
    return encode_frame(MSG_LAYOUT_FULL, flags, payload)


def encode_state_json(packet: dict) -> bytes:
    """Build a complete ``0x02 STATE_JSON`` v2 frame."""
    payload = json.dumps(packet, separators=(",", ":")).encode("utf-8")
    return encode_frame(MSG_STATE_JSON, 0, payload)


def encode_positions_f32(
    seq: int,
    positions,
    *,
    xyzw: bool = True,
) -> bytes:
    """Build a complete ``0x03 POSITIONS_F32`` v2 frame.

    When ``xyzw=True`` (default, ``flags=FLAG_POS_XYZW``), coordinates are
    pre-padded to 16 bytes/node ``(x, y, z, 0.0)`` for zero-conversion GPU
    texture upload in the Godot client.
    """
    arr = np.asarray(positions, dtype="<f4")
    if arr.size == 0:
        n_nodes = 0
        coord_bytes = b""
        flags = FLAG_POS_XYZW if xyzw else 0
    elif xyzw:
        if arr.ndim == 2 and arr.shape[1] == 4:
            coords = np.ascontiguousarray(arr, dtype="<f4")
        else:
            pos3 = np.ascontiguousarray(arr.reshape(-1, 3), dtype="<f4")
            coords = np.empty((len(pos3), 4), dtype="<f4")
            coords[:, :3] = pos3
            coords[:, 3] = 0.0
        n_nodes = len(coords)
        coord_bytes = coords.tobytes()
        flags = FLAG_POS_XYZW
    else:
        pos3 = np.ascontiguousarray(arr.reshape(-1, 3), dtype="<f4")
        n_nodes = len(pos3)
        coord_bytes = pos3.tobytes()
        flags = 0

    payload = struct.pack("<II", int(seq) & 0xFFFFFFFF, n_nodes) + coord_bytes
    return encode_frame(MSG_POSITIONS_F32, flags, payload)


def encode_edges_update(
    render_edges,
    full_edges,
    render_scores=None,
    full_scores=None,
) -> bytes:
    """Build a complete ``0x04 EDGES_UPDATE`` v2 frame."""
    flags, edge_payload = encode_edge_blocks(
        render_edges, full_edges, render_scores=render_scores, full_scores=full_scores
    )
    return encode_frame(MSG_EDGES_UPDATE, flags, edge_payload)


def build_status_payload(
    *,
    playing: bool = False,
    step: int = 0,
    rmsd=None,
    effective_cutoff: bool = False,
    cutoff_bounds=(None, None),
    current_threshold=None,
    status_text=None,
) -> dict:
    """Build a JSON-safe Protocol v2 ``0x05 STATUS_JSON`` telemetry dictionary."""
    payload: dict = {
        "playing": bool(playing),
        "step": int(step),
        "effectiveCutoff": bool(effective_cutoff),
    }
    if rmsd is not None:
        try:
            rmsd_f = float(rmsd)
            if math.isfinite(rmsd_f):
                payload["rmsd"] = rmsd_f
        except (TypeError, ValueError):
            pass

    lo, hi = cutoff_bounds if cutoff_bounds is not None else (None, None)
    if lo is not None and hi is not None and math.isfinite(lo) and math.isfinite(hi):
        payload["cutoffMin"] = float(lo)
        payload["cutoffMax"] = float(hi)
        try:
            thr_f = float(current_threshold) if current_threshold is not None else float("nan")
        except (TypeError, ValueError):
            thr_f = float("nan")
        payload["cutoff"] = thr_f if math.isfinite(thr_f) else float(lo)

    if status_text is not None and str(status_text) != "":
        payload["statusText"] = str(status_text)
    return payload


def encode_status_json(status: dict) -> bytes:
    """Build a complete ``0x05 STATUS_JSON`` v2 frame."""
    payload = json.dumps(status, separators=(",", ":")).encode("utf-8")
    return encode_frame(MSG_STATUS_JSON, 0, payload)


def hello_message_v2(
    client: str = "reference",
    version: str = "1.1.0",
    capabilities=DEFAULT_CAPABILITIES,
) -> bytes:
    """Build a newline-terminated Protocol v2 client ``hello`` line."""
    body = {
        "type": "hello",
        "client": str(client),
        "version": str(version),
        "protocol": V2_VERSION,
        "capabilities": list(capabilities),
    }
    return (json.dumps(body, separators=(",", ":")) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# Decoding helpers (client/test reference)
# ---------------------------------------------------------------------------

def read_exact(sock: socket.socket, count: int) -> bytes:
    """Read exactly ``count`` bytes from ``sock``."""
    if count <= 0:
        return b""
    chunks = bytearray()
    while len(chunks) < count:
        chunk = sock.recv(min(count - len(chunks), 1 << 20))
        if not chunk:
            raise ConnectionError(
                f"peer closed after {len(chunks)} of {count} expected bytes"
            )
        chunks += chunk
    return bytes(chunks)


def decode_frame_header(header_bytes: bytes) -> tuple[int, int, int, int]:
    """Decode an 8-byte v2 frame header into ``(version, msg_type, flags, payload_len)``."""
    if len(header_bytes) != V2_HEADER_SIZE:
        raise ValueError(f"expected {V2_HEADER_SIZE}-byte frame header, got {len(header_bytes)}")
    version, msg_type, flags, payload_len = V2_HEADER_STRUCT.unpack(header_bytes)
    if version != V2_VERSION:
        raise ValueError(f"unsupported protocol frame version {version}; expected {V2_VERSION}")
    if payload_len > MAX_FRAME_BYTES:
        raise ValueError(f"implausible frame length {payload_len}")
    return version, msg_type, flags, payload_len


def read_frame(source: socket.socket | Callable[[int], bytes]) -> tuple[int, int, bytes]:
    """Read one Protocol v2 frame, returning ``(msg_type, flags, payload)``."""
    reader = (lambda n: read_exact(source, n)) if isinstance(source, socket.socket) else source
    _version, msg_type, flags, payload_len = decode_frame_header(reader(V2_HEADER_SIZE))
    payload = reader(payload_len) if payload_len > 0 else b""
    return msg_type, flags, payload


def _decode_edge_blocks(payload: bytes, offset: int, flags: int) -> tuple[EdgesFrame, int]:
    total = len(payload)
    if offset + 4 > total:
        raise ValueError("truncated render edge count")
    (n_render,) = struct.unpack_from("<I", payload, offset)
    offset += 4
    if n_render > MAX_EDGES:
        raise ValueError(f"implausible render edge count {n_render}")
    r_bytes = 8 * n_render
    if offset + r_bytes > total:
        raise ValueError("truncated render edges")
    render_edges = np.frombuffer(payload, dtype="<i4", count=2 * n_render, offset=offset).reshape(n_render, 2).copy()
    offset += r_bytes

    render_scores = None
    if flags & FLAG_HAS_RENDER_SCORES:
        rs_bytes = 4 * n_render
        if offset + rs_bytes > total:
            raise ValueError("truncated render scores")
        render_scores = np.frombuffer(payload, dtype="<f4", count=n_render, offset=offset).copy()
        offset += rs_bytes

    if offset + 4 > total:
        raise ValueError("truncated full edge count")
    (n_full,) = struct.unpack_from("<I", payload, offset)
    offset += 4
    if n_full > MAX_EDGES:
        raise ValueError(f"implausible full edge count {n_full}")
    f_bytes = 8 * n_full
    if offset + f_bytes > total:
        raise ValueError("truncated full edges")
    full_edges = np.frombuffer(payload, dtype="<i4", count=2 * n_full, offset=offset).reshape(n_full, 2).copy()
    offset += f_bytes

    full_scores = None
    if flags & FLAG_HAS_FULL_SCORES:
        fs_bytes = 4 * n_full
        if offset + fs_bytes > total:
            raise ValueError("truncated full scores")
        full_scores = np.frombuffer(payload, dtype="<f4", count=n_full, offset=offset).copy()
        offset += fs_bytes

    return EdgesFrame(render_edges, full_edges, render_scores, full_scores), offset


def decode_layout_full(payload: bytes, flags: int) -> LayoutFull:
    """Decode the payload of a ``0x01 LAYOUT_FULL`` frame."""
    total = len(payload)
    if total < 4:
        raise ValueError("truncated LAYOUT_FULL node count")
    (n_nodes,) = struct.unpack_from("<I", payload, 0)
    if n_nodes > MAX_NODES:
        raise ValueError(f"implausible node count {n_nodes}")
    offset = 4
    pos_bytes = 12 * n_nodes
    if offset + pos_bytes > total:
        raise ValueError("truncated LAYOUT_FULL positions")
    positions = np.frombuffer(payload, dtype="<f4", count=3 * n_nodes, offset=offset).reshape(n_nodes, 3).copy()
    offset += pos_bytes
    edges_frame, end = _decode_edge_blocks(payload, offset, flags)
    if end != total:
        raise ValueError(f"trailing bytes in LAYOUT_FULL ({total - end} unused)")
    return LayoutFull(
        n_nodes=int(n_nodes),
        positions=positions,
        render_edges=edges_frame.render_edges,
        full_edges=edges_frame.full_edges,
        render_scores=edges_frame.render_scores,
        full_scores=edges_frame.full_scores,
    )


def decode_positions_f32(payload: bytes, flags: int) -> PositionsFrame:
    """Decode the payload of a ``0x03 POSITIONS_F32`` frame."""
    if len(payload) < 8:
        raise ValueError("truncated POSITIONS_F32 header")
    seq, n_nodes = struct.unpack_from("<II", payload, 0)
    if n_nodes > MAX_NODES:
        raise ValueError(f"implausible node count {n_nodes}")
    is_xyzw = bool(flags & FLAG_POS_XYZW)
    width = 4 if is_xyzw else 3
    expected = 8 + n_nodes * width * 4
    if len(payload) != expected:
        raise ValueError(f"POSITIONS_F32 size mismatch: got {len(payload)}, expected {expected}")
    raw_coords = np.frombuffer(payload, dtype="<f4", count=n_nodes * width, offset=8).reshape(n_nodes, width).copy()
    positions = raw_coords[:, :3].copy() if is_xyzw else raw_coords.copy()
    return PositionsFrame(
        seq=int(seq),
        n_nodes=int(n_nodes),
        is_xyzw=is_xyzw,
        positions=positions,
        raw_coords=raw_coords,
    )


def decode_edges_update(payload: bytes, flags: int) -> EdgesFrame:
    """Decode the payload of a ``0x04 EDGES_UPDATE`` frame."""
    edges_frame, end = _decode_edge_blocks(payload, 0, flags)
    if end != len(payload):
        raise ValueError(f"trailing bytes in EDGES_UPDATE ({len(payload) - end} unused)")
    return edges_frame


def decode_state_json(payload: bytes) -> dict:
    """Decode the payload of a ``0x02 STATE_JSON`` frame."""
    return json.loads(payload.decode("utf-8"))


def decode_status_json(payload: bytes) -> dict:
    """Decode the payload of a ``0x05 STATUS_JSON`` frame."""
    return json.loads(payload.decode("utf-8"))


# ---------------------------------------------------------------------------
# Protocol negotiation (post-accept)
# ---------------------------------------------------------------------------

def negotiate_protocol(
    sock: socket.socket,
    timeout: float = DEFAULT_NEGOTIATION_TIMEOUT,
) -> NegotiationResult:
    """Wait up to ``timeout`` seconds for a client ``hello`` line.

    - If a newline-terminated JSON object with ``type == "hello"`` and integer
      ``protocol >= 2`` arrives within the window, returns protocol ``2`` along
      with the parsed ``hello`` dict and any trailing bytes that arrived after
      the first newline.
    - If a ``hello`` with ``protocol < 2`` arrives (e.g. Godot v1.0.0), returns
      immediately with protocol ``1`` and any trailing bytes.
    - If a non-hello line, malformed data, or timeout occurs, preserves every
      received byte in ``buffered`` and falls back cleanly to protocol ``1``.
    """
    timeout = max(0.0, float(timeout))
    if timeout <= 0.0:
        return NegotiationResult(protocol=1, hello=None, buffered=b"")

    buf = bytearray()
    deadline = time.monotonic() + timeout
    while True:
        nl_idx = buf.find(b"\n")
        if nl_idx >= 0:
            line_bytes = bytes(buf[:nl_idx])
            rest = bytes(buf[nl_idx + 1:])
            try:
                msg = json.loads(line_bytes.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))
            if isinstance(msg, dict) and msg.get("type") == "hello":
                raw_proto = msg.get("protocol", 1)
                proto = (
                    2
                    if isinstance(raw_proto, int) and not isinstance(raw_proto, bool) and raw_proto >= 2
                    else 1
                )
                return NegotiationResult(protocol=proto, hello=msg, buffered=rest)
            # Non-hello line sent eagerly by a v1 client: keep all bytes intact.
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))

        if len(buf) >= MAX_HELLO_LINE_BYTES:
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))

        remaining = deadline - time.monotonic()
        if remaining <= 0.0:
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))

        try:
            readable, _, _ = select.select([sock], [], [], remaining)
        except (OSError, ValueError):
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))

        if not readable:
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))

        try:
            chunk = sock.recv(min(4096, MAX_HELLO_LINE_BYTES - len(buf)))
        except BlockingIOError:
            continue
        except OSError:
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))

        if not chunk:
            # Peer closed or half-closed (SHUT_WR) before sending a v2 hello.
            # Fall back to v1 so half-closed test/legacy clients still receive the
            # handshake and client_reader_loop handles EOF cleanly.
            return NegotiationResult(protocol=1, hello=None, buffered=bytes(buf))
        buf += chunk


# ---------------------------------------------------------------------------
# Event-driven latest-wins outbound frame coalescer
# ---------------------------------------------------------------------------

class OutboundFrameQueue:
    """Thread-safe, event-driven latest-wins outbound queue for Protocol v2.

    ``STATE_JSON``, ``POSITIONS_F32``, ``EDGES_UPDATE``, and ``STATUS_JSON``
    each keep only the newest pending update so a slower headset never builds
    up multi-frame latency during 60 Hz 3D live simulation.

    Also exposes a wake signal for v1 senders so legacy clients avoid polling
    sleeps.
    """

    def __init__(self):
        self._cond = threading.Condition()
        self._state_packet: Optional[dict] = None
        self._edges_frame: Optional[bytes] = None
        self._positions_item: Optional[tuple[int, np.ndarray, bool]] = None
        self._status_dict: Optional[dict] = None
        self._v1_notified = False
        self._closed = False

    def notify_v1(self) -> None:
        """Wake a waiting v1 sender immediately."""
        with self._cond:
            self._v1_notified = True
            self._cond.notify_all()

    def wait_v1(self, predicate: Callable[[], bool], timeout: float = 0.2) -> bool:
        """Wait until ``predicate()`` is true, woken by ``notify_v1`` or ``close``."""
        with self._cond:
            self._v1_notified = False
            if predicate() or self._closed:
                return True
            self._cond.wait(timeout=timeout)
            return predicate()

    def set_state(self, packet: dict) -> None:
        with self._cond:
            self._state_packet = packet
            self._cond.notify_all()

    def set_positions(self, seq: int, positions, *, xyzw: bool = True) -> None:
        arr = np.array(positions, dtype="<f4", copy=True)
        with self._cond:
            self._positions_item = (int(seq), arr, bool(xyzw))
            self._cond.notify_all()

    def set_edges(
        self,
        render_edges,
        full_edges,
        render_scores=None,
        full_scores=None,
    ) -> None:
        frame = encode_edges_update(
            render_edges,
            full_edges,
            render_scores=render_scores,
            full_scores=full_scores,
        )
        with self._cond:
            self._edges_frame = frame
            self._cond.notify_all()

    def set_status(self, status: dict) -> None:
        payload = dict(status)
        with self._cond:
            self._status_dict = payload
            self._cond.notify_all()

    def clear(self) -> None:
        with self._cond:
            self._state_packet = None
            self._edges_frame = None
            self._positions_item = None
            self._status_dict = None
            self._v1_notified = False
            self._closed = False

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def reopen(self) -> None:
        with self._cond:
            self._closed = False

    def _has_pending_locked(self) -> bool:
        return (
            self._edges_frame is not None
            or self._state_packet is not None
            or self._positions_item is not None
            or self._status_dict is not None
        )

    def has_pending(self) -> bool:
        with self._cond:
            return self._has_pending_locked()

    def pop_encoded_frames(self, timeout: float = 0.2) -> list[bytes]:
        """Block until at least one v2 frame is queued, returning encoded bytes in priority order.

        Priority order: ``EDGES_UPDATE`` -> ``STATE_JSON`` -> ``POSITIONS_F32`` -> ``STATUS_JSON``.
        Serialization happens outside the lock so producers never stall behind encoding.
        """
        with self._cond:
            if not self._has_pending_locked() and not self._closed:
                self._cond.wait(timeout=timeout)
            edges_frame = self._edges_frame
            state_packet = self._state_packet
            pos_item = self._positions_item
            status_dict = self._status_dict
            self._edges_frame = None
            self._state_packet = None
            self._positions_item = None
            self._status_dict = None

        frames: list[bytes] = []
        if edges_frame is not None:
            frames.append(edges_frame)
        if state_packet is not None:
            frames.append(encode_state_json(state_packet))
        if pos_item is not None:
            seq, arr, xyzw = pos_item
            frames.append(encode_positions_f32(seq, arr, xyzw=xyzw))
        if status_dict is not None:
            frames.append(encode_status_json(status_dict))
        return frames


# ---------------------------------------------------------------------------
# Wire-frame rigid quaternion transform (for interactive 3D node grabbing)
# ---------------------------------------------------------------------------

def quaternion_to_rotation_matrix(rotation) -> np.ndarray:
    """Convert wire-frame quaternion ``[x, y, z, w]`` to a 3x3 rotation matrix.

    Matches Godot's ``Quaternion(x, y, z, w) * Vector3`` convention used in
    ``NodeGrabber`` and ``test_node_grabber.gd``.
    """
    q = np.asarray(rotation, dtype=np.float64).reshape(4)
    if not np.isfinite(q).all():
        return np.eye(3, dtype=np.float64)
    norm = float(np.linalg.norm(q))
    if norm < 1e-12:
        return np.eye(3, dtype=np.float64)
    x, y, z, w = q / norm
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        [
            [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)],
            [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)],
            [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)],
        ],
        dtype=np.float64,
    )


def apply_rigid_transform(
    start_positions,
    pivot,
    rotation,
    delta,
) -> np.ndarray:
    """Apply ``pos[i] = R(rotation) @ (start_positions[i] - pivot) + pivot + delta``."""
    pts = np.asarray(start_positions, dtype=np.float64).reshape(-1, 3)
    if len(pts) == 0:
        return np.zeros((0, 3), dtype=np.float32)
    piv = np.asarray(pivot, dtype=np.float64).reshape(3)
    d = np.asarray(delta, dtype=np.float64).reshape(3)
    rot_mat = quaternion_to_rotation_matrix(rotation)
    transformed = (pts - piv) @ rot_mat.T + piv + d
    return transformed.astype(np.float32)


__all__ = [
    "DEFAULT_CAPABILITIES",
    "DEFAULT_NEGOTIATION_TIMEOUT",
    "EdgesFrame",
    "FLAG_HAS_FULL_SCORES",
    "FLAG_HAS_RENDER_SCORES",
    "FLAG_POS_XYZW",
    "LayoutFull",
    "MAX_EDGES",
    "MAX_FRAME_BYTES",
    "MAX_HELLO_LINE_BYTES",
    "MAX_NODES",
    "MSG_EDGES_UPDATE",
    "MSG_LAYOUT_FULL",
    "MSG_POSITIONS_F32",
    "MSG_STATE_JSON",
    "MSG_STATUS_JSON",
    "NegotiationResult",
    "OutboundFrameQueue",
    "PositionsFrame",
    "V2_HEADER_SIZE",
    "V2_HEADER_STRUCT",
    "V2_MAGIC",
    "V2_VERSION",
    "apply_rigid_transform",
    "build_status_payload",
    "decode_edges_update",
    "decode_frame_header",
    "decode_layout_full",
    "decode_positions_f32",
    "decode_state_json",
    "decode_status_json",
    "encode_edge_blocks",
    "encode_edges_update",
    "encode_frame",
    "encode_layout_full",
    "encode_positions_f32",
    "encode_state_json",
    "encode_status_json",
    "hello_message_v2",
    "negotiate_protocol",
    "quaternion_to_rotation_matrix",
    "read_exact",
    "read_frame",
]
