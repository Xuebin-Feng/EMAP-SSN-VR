# Python ↔ VR client protocol (versions 1 and 2)

The VR viewer runs as two processes: the Python backend
(`src/EMAPSSN_Viewer_VR.py`) and a VR client that renders to the headset. They
talk over a plain TCP socket, on `127.0.0.1:5005` by default.

This document is the contract. The Python server (`src/EMAPSSN_Viewer_VR.py` and
`src/Protocol_V2_VR.py`) is its reference implementation:

- **Version 1** is the legacy unframed protocol the original Unity client and
  first Godot client spoke, byte for byte. `tests/test_protocol_v1.py` verifies
  v1 compatibility against `tools/Protocol_V1_VR.py`.
- **Version 2** adds version negotiation, typed binary framing (`EMV2` +
  `<BBHI`), live 3D node position streaming (`POSITIONS_F32`), per-edge scores
  for GPU-side live cutoff filtering, status telemetry (`STATUS_JSON`),
  bidirectional selection sync, in-VR panel command execution, and interactive
  3D node grabbing. `tests/test_protocol_v2_vr.py` verifies v2 framing,
  negotiation, fallback, and commands.

## Connection

`start_server()` binds `VR_HOST:VR_PORT` (defaults `127.0.0.1:5005`) with
`SO_EXCLUSIVEADDRUSE` and calls `listen(1)`, so there is **one client at a
time**. After a disconnect the accept loop waits for a new connection, unless
"Quit with VR Client" (`EXIT_WITH_UNITY`) makes the viewer exit instead.

The client dials the server and retries every 2 seconds until it connects.

## Starting the client

The viewer starts the installed client itself (`launch_vr_app()`), from the
client's own folder, and passes the endpoint it listens on:

```
player\EMAP-SSN-VR.exe -- --host <VR_HOST> --port <VR_PORT> --restartable
```

- Everything after `--` belongs to the client. Engine options, such as
  `--xr-mode off` to keep a headset runtime from starting, go before it.
- A wildcard listen address (`0.0.0.0`) is passed as `127.0.0.1`.
- `--restartable` lets the client exit with code **75** to be started again.
  It does that when SteamVR bound its controllers with a catch-all profile
  (`khr/generic_controller` or `khr/simple_controller`). SteamVR binds an
  app's controllers once, when the app starts, and only for controller
  types it has seen by then, so WMR controllers that connect after the
  client started SteamVR get a binding without their grip pose or
  thumbstick. The viewer starts the client once more, without the flag, and
  a restart does not count as the client closing for "Quit with VR
  Client".
- The client takes its host and its port, each on its own, from the first of:
  `--host` / `--port`; `vr_client.json` beside its executable; its built-in
  `127.0.0.1:5005`. The last two only matter for a client started by hand.

`vr_client.json` describes the build:

```json
{"client": "EMAP-SSN-VR Godot client", "version": "1.0.0", "protocol": 1,
 "host": "127.0.0.1", "port": 5005, "godot": "4.7.2.stable", "commit": "..."}
```

The viewer compares `version` with the release that `player_release.json`
pins, and names both when they differ. An older client is flagged for update;
a newer one, such as a test build, is started as it is.

## Negotiation & version selection

Immediately after `accept()`, the server sets `TCP_NODELAY` and waits up to
**200 ms** (`Protocol_V2_VR.DEFAULT_NEGOTIATION_TIMEOUT`) for a newline-terminated
JSON `hello` line from the client:

```json
{"type":"hello","client":"godot","version":"1.0.0","protocol":2,"capabilities":["binary_frames","live_pos","edge_scores","node_drag","commands"]}
```

- **Protocol v2**: if the client sends a `hello` JSON object with
  `"protocol" >= 2` before the timeout, the server negotiates **version 2** and
  immediately writes the 4-byte ASCII magic `EMV2` (`0x45 0x4D 0x56 0x32`)
  followed by framed v2 packets.
- **Protocol v1 fallback**: if the timeout expires with no line, if `hello`
  declares `protocol < 2`, or if the first line is not a v2 `hello` (for
  example a legacy client sending an immediate `transform` message), the server
  falls back **byte for byte to version 1** and preserves any buffered bytes for
  the normal client reader loop.

---

## Protocol v2 (framed binary + live telemetry)

### Server → client binary framing

After the one-time 4-byte magic `EMV2`, every server → client message begins
with an 8-byte little-endian header:

```
struct.pack('<BBHI', version=2, msg_type, flags, payload_len)
```

followed by exactly `payload_len` bytes of little-endian payload.

| `msg_type` | Name | `flags` | Payload (all little-endian) |
|---|---|---|---|
| `0x01` | `LAYOUT_FULL` | bit 0 (`0x01`): `render_scores` present<br>bit 1 (`0x02`): `full_scores` present | `[n_nodes: u32][pos: f32 * 3 * N]`<br>`[n_render: u32][render_edges: i32 * 2 * E]` (+ `[render_scores: f32 * E]` if bit 0)<br>`[n_full: u32][full_edges: i32 * 2 * F]` (+ `[full_scores: f32 * F]` if bit 1) |
| `0x02` | `STATE_JSON` | `0` | UTF-8 JSON object (`colors`, `sizes`, `visible`, `globalSettings`, `transformState`, plus optional `"selectedIndices": [int, ...]`). |
| `0x03` | `POSITIONS_F32` | bit 0 (`0x01`): `0` = packed `xyz` (12 B/node), `1` = pre-padded `xyzw` (16 B/node, `w=0.0` for zero-conversion GPU upload) | `[seq: u32][n_nodes: u32][float32 coords...]` (`12*N` or `16*N` bytes, wire left-handed frame). The server prefers `flags=1` (`xyzw`). |
| `0x04` | `EDGES_UPDATE` | bit 0 (`0x01`): `render_scores` present<br>bit 1 (`0x02`): `full_scores` present | `[n_render: u32][render_edges: i32 * 2 * E]` (+ `[render_scores: f32 * E]` if bit 0)<br>`[n_full: u32][full_edges: i32 * 2 * F]` (+ `[full_scores: f32 * F]` if bit 1) |
| `0x05` | `STATUS_JSON` | `0` | UTF-8 JSON telemetry object (all fields optional): `{"playing": bool, "rmsd": float, "step": int, "cutoff": float, "cutoffMin": float, "cutoffMax": float, "effectiveCutoff": bool, "statusText": str}` |

Immediately after `EMV2`, the server sends:
1. `LAYOUT_FULL` (with `render_scores` and `full_scores` flags set whenever
   finite per-edge scores are available),
2. `STATE_JSON` (current colours, sizes, visibility, settings, transform, and
   `selectedIndices`),
3. `STATUS_JSON` (initial live-sim and cutoff state).

**Outbound latest-wins coalescing.** `Protocol_V2_VR.OutboundFrameQueue` keeps at
most one pending slot per stream channel (`EDGES_UPDATE`, `STATE_JSON`,
`POSITIONS_F32`, `STATUS_JSON`) and wakes the sender thread immediately via a
condition variable. If a slow client falls behind during a 30–60 Hz 3D `play`
stream, intermediate position or status frames are overwritten in place so the
headset always receives the newest state with zero queue build-up.

### Client → server messages (newline-delimited UTF-8 JSON, wire coordinate frame)

1. **Transform (same as v1):**
   ```json
   {"type":"transform","position":[x,y,z],"rotation":[x,y,z,w],"scale":[x,y,z],"distanceScale":d}
   ```
2. **In-VR panel command execution:**
   ```json
   {"type":"command","cmd":"play"}
   ```
   Examples: `"play"`, `"play stop"`, `"repack"`, `"undo"`, `"cutoff 0.4500"`,
   `"cutoff effective on"`, `"cutoff effective off"`, or any valid VR CLI
   command. Commands are serialized on a dedicated worker thread (`play stop`
   short-circuits immediately to stop a running simulation without waiting) and
   push updated `STATE_JSON`, `POSITIONS_F32`, and `STATUS_JSON` back to the
   headset.
3. **Selection sync:**
   ```json
   {"type":"selection","indices":[0,4,12]}
   ```
   Updates `viewer.selected_indices` (de-duplicated, ignoring out-of-range or
   hidden nodes). Conversely, when a CLI command (`select`, `reset selection`,
   etc.) changes the selection, the server sends `STATE_JSON` including
   `"selectedIndices"` to v2 clients.
4. **Interactive 3D node grabbing (wire coordinate frame):**
   - `node_drag_start` (direct mode):
     `{"type":"node_drag_start","indices":[i0,...],"mode":"direct","positions":[[x,y,z],...]}`
     Snapshots pre-drag `viewer.pos` for a single undo entry, pins `indices` in
     any running 3D live simulation, and applies the initial positions.
   - `node_drag_start` (rigid mode):
     `{"type":"node_drag_start","indices":[i0,...],"mode":"rigid","pivot":[px,py,pz]}`
     Snapshots `start_pos[indices]` and `pivot`, and pins `indices` in any
     running 3D live simulation.
   - `node_drag_move`:
     `{"type":"node_drag_move","indices":[i0,...],"positions":[[x,y,z],...]}`
     Updates `viewer.pos[indices]` and live-sim pinned positions without
     pushing undo yet.
   - `node_drag_rigid`:
     `{"type":"node_drag_rigid","delta":[dx,dy,dz],"rotation":[rx,ry,rz,rw],"pivot":[px,py,pz]}`
     Applies the wire-frame unit quaternion rotation `[rx, ry, rz, rw]` around
     `pivot` plus `delta`:
     `pos[i] = R(rotation) @ (start_pos[i] - pivot) + pivot + delta`
     and updates live-sim pinned positions.
   - `node_drag_end`:
     Applies any final direct or rigid payload, unpins the indices in the live
     simulation, pushes **one undo step** of the pre-drag positions if any node
     moved, and broadcasts a final authoritative `POSITIONS_F32` frame. If the
     client disconnects mid-drag, the server unpins any dragged nodes cleanly.

---

## Protocol v1 (legacy fallback)

### Phase 1: binary handshake (server → client, once per connection)

The server sends this as soon as it accepts. Everything is little-endian, and
there is **no length prefix, no delimiter, no acknowledgement and no version
field**. The client must consume exactly the implied byte counts, in this
order:

| # | Bytes | Content |
|---|---|---|
| 1 | 4 | `uint32` node count *N* |
| 2 | 12 × *N* | `float32` positions, row-major `x, y, z` |
| 3 | 4 | `uint32` rendered edge count *E* |
| 4 | 8 × *E* | `int32` node-index pairs: the downsampled set that is drawn |
| 5 | 4 | `uint32` full edge count *F* |
| 6 | 8 × *F* | `int32` node-index pairs: the complete list, for connectivity queries |

When edge downsampling does not trigger, blocks 3–4 and 5–6 are identical and
the same array is sent twice. *E* and *F* may be zero. A 13,000-node network
with 500,000 rendered and 4.16 million full edges is a 37.5 MB handshake.

## Phase 2: newline-delimited JSON (both directions)

The server sends the initial state packet immediately after block 6, with no
separator. From then on, every message in either direction is one JSON object
terminated by a single `\n`. The server writes ASCII (`json.dumps` defaults).

### Server → client: node state

Arrays are flat, a legacy of the original client's JSON parser; they stay
flat for compatibility. Every packet carries the **whole** state.

```jsonc
{
  "colors":  [r, g, b, a, ...],   // 4 × N floats, 0..1, sRGB-encoded
  "sizes":   [s, ...],            // N floats
  "visible": [true, ...],         // N booleans
  "globalSettings": {
    "nodeScale": 10.0, "edgeThickness": 1.0,
    "edgeAlpha": 0.1,  "nodeBoundaryWidth": 0.5,
    "neighborColor": "#4488ff", "hoverColor": "#ffaa00",
    "connectedNodeColor": "#ff0000", "edgeColor": "#000000",
    "nodeBoundaryColor": "#000000"
  },
  "transformState": {
    "position": [x, y, z],
    "rotation": [x, y, z, w],     // quaternion, xyzw
    "scale":    [x, y, z],
    "distanceScale": 1.0
  }
}
```

The packet has no message-type field; it is identified by position. Colours
are the same sRGB values the desktop viewer draws, so a client must convert
them to linear before shading in a linear-light renderer. If several packets
arrive between two frames, a client applies only the newest.

### Client → server

The server recognises one message type:

```json
{"type":"transform","position":[x,y,z],"rotation":[x,y,z,w],"scale":[x,y,z],"distanceScale":d }
```

Clients write each number with four decimals in invariant formatting; the
Unity client also left a space before the closing brace, and the reference
client keeps that spelling. The server accepts any valid JSON. A client sends
at most 10 transforms per second while the user is manipulating the network,
then one more when the gesture ends. While a gesture is in progress, it
ignores the `transformState` in server packets, so the server's echo of an
older transform cannot fight the user's hands.

The server silently drops any other `type`. A client may therefore send a
hello as its first line, which version 1 servers ignore:

```json
{"type":"hello","client":"godot","version":"1.0.0","protocol":1}
```

## Coordinate frame

Positions, the transform's position and its rotation all use the frame of the
original Unity client: **left-handed, Y up, +x right, +z forward.** Python
never interprets them. It stores the last transform a client sent and echoes
it back in later packets, so every client must use the same frame on the wire.

A client with a right-handed convention, such as Godot's, converts at the
boundary. It negates z for positions and for the transform's position, and it
maps a rotation `(x, y, z, w)` to `(−x, −y, z, w)`. Scale and `distanceScale`
are unchanged.

The client places the network as follows:

- local position = `raw × 0.1 + (0, 1.5, 0)`
- world position = `T × (local × distanceScale)`, where `T` is the transform's
  position, rotation and scale
- node diameter = `size × 0.005 × scale.x`
- edge width = `edgeThickness × 0.005 × scale.x`

`distanceScale` spreads the nodes apart without changing their size.

## Threading

The Python side runs four background roles alongside the main terminal thread:

- The main thread runs the interactive terminal.
- One daemon thread owns `accept()`, negotiation, the initial handshake, and
  **every** socket send (`unity_server_loop`). Both v2 (`OutboundFrameQueue`)
  and v1 wake this sender immediately via condition-variable notifications
  instead of polling.
- A daemon thread per connection owns the receive side (`client_reader_loop`),
  preserving any bytes buffered during negotiation.
- When a v2 client sends `{"type":"command", ...}`, commands run on a single
  serialized daemon worker (`VR-Panel-Commands`), synchronized with terminal
  commands via `viewer._command_lock`, while `play` runs its Qt-free 3D physics
  loop on a dedicated `LiveSim3D` daemon thread.

`label`, `logo` and `identity` write their files on one more daemon thread,
started by the first such job; it never touches the socket.

## Known limitations

Protocol v2 lifts four of the original v1 limitations: **live 3D node positions**
(`play`, `repack`, `undo`/`redo`, `reset network`, and interactive 3D node
grabbing), **bidirectional selection sync**, **typed length-prefixed framing**,
and **per-edge scores with live GPU cutoff filtering**.

Limitations that remain (or still apply when a **v1** client connects):

1. **Positions and selection on v1 clients.** A v1 client cannot receive
   position updates after the handshake or sync selection; when a v1 client is
   connected (or before any client connects), the VR terminal still reports
   `(Not shown in the headset: ...)` for those attributes. On v2 clients,
   `pos` and `selected_indices` are live-synced and no longer trigger those
   notes.
2. **There is no shape channel.** `viewer.current_shapes` is maintained and
   saved to the cache but never sent.
3. **Nodes have no identity on the wire.** Headers are never sent, so nothing
   in the headset can be labelled or reported back by name.
4. **State updates resend colours, sizes, and visibility as JSON.** `STATE_JSON`
   still sends flat arrays for colours, sizes, and visibility (no delta
   encoding), whereas live node positions use compact binary `POSITIONS_F32`.
5. **The reference client ignores the alpha channel.** The protocol carries
   it (the fourth float of each colour), but the node shader
   (`player/source/shaders/node_impostor.gdshader`) uses only the RGB, so
   every node is drawn opaque. A translucent node, such as noise after
   `cluster` (alpha 0.4) or anything given an alpha by `color`, looks like an
   opaque one in the headset, and restoring opacity with `reset alpha` produces
   no visual change there either. Sizes are shown.

The terminal's headset-note check (`HEADSET_LIMITS` in `src/Command_Engine.py`)
watches node shapes, positions, selection, and colour alpha around every
command, suppressing the `pos` and `selected_indices` notes whenever a Protocol
v2 client is connected.

## Tools and tests

| File | Purpose |
|---|---|
| `src/Protocol_V2_VR.py` | Protocol v2 framing, negotiation, latest-wins coalescing queue, and rigid-grab quaternion math |
| `src/Live_Sim_3D_VR.py` | Qt-free 3D live SSN physics simulation (`play`), pinned node dragging, and 3D voxel repacking (`repack`) |
| `tools/Protocol_V1_VR.py` | Reference v1 client and a loopback runner for the production server loop |
| `tests/test_protocol_v1.py` | v1 conformance tests: block order and layout, edge cases, packet schema, transforms, unknown types, reconnects |
| `tests/test_protocol_v2_vr.py` | v2 conformance tests: negotiation, v1 fallback, all 5 frame types, coalescing, in-VR commands, selection sync, 3D node grabbing |
| `tests/test_live_sim_3d_vr.py` | Qt-free 3D `play`, `repack`, `cutoff`, pinned-node dragging, and undo/redo sync tests |
| `tools/Protocol_Fixtures_VR.py` | Records the real server's byte streams, with their expected decoding, for client tests |
| `tools/Synthetic_Server_VR.py` | Serves a random clustered network through the production loop, with a prompt that pushes packets |
| `tools/Protocol_Proxy_VR.py` | A logging proxy that writes a JSON-lines transcript of a session |

## Changing the protocol

Any change is coordinated: this document, the reference clients and their
tests, the fixtures, the server, and the Godot client all move together. With
Protocol v2's `EMV2` + `<BBHI` framing, new server messages can be added as new
`msg_type` codes and advertised through the `hello` `capabilities` list without
breaking older v1 or v2 clients.
