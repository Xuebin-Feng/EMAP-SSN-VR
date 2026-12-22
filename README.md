# EMAP-SSN-VR (`opt_vr`)

The VR front end for [EMAP-SSN](https://github.com/Xuebin-Feng/EMAP-SSN):
an alternative viewer that plots a Sequence Similarity Network in 3D and
renders it in a headset through a Godot 4 / OpenXR client.

This repository is consumed as the `opt_vr` submodule of EMAP-SSN and is not
designed to run standalone. EMAP-SSN itself does not need it.

It needs Windows, a supported NVIDIA or AMD GPU (see [Hardware](#hardware)),
and a VR headset with an OpenXR runtime such as SteamVR.

Get it together with a new clone of EMAP-SSN:

```bash
git clone --recurse-submodules https://github.com/Xuebin-Feng/EMAP-SSN.git
```

or add it to an existing clone:

```bash
cd EMAP-SSN
git submodule update --init opt_vr
```

GitHub's source archives of EMAP-SSN, from **Download ZIP** or a release
page, contain an empty `opt_vr/` folder, because GitHub leaves submodules out
of them. Use git as above instead.

> [!IMPORTANT]
> **Windows only.** The VR client is a Windows build, and the viewer
> launches it directly, so every VR entry point refuses to start anywhere else
> rather than failing later on a missing `.exe`. The main program stays
> cross-platform, and its desktop viewer shows the same networks in 2D, from
> their 2D layout caches; it does not open the 3D caches this viewer uses.
> This is why `opt_vr` ships `.bat` launchers and no `.sh` or `.app`
> counterparts.

> [!NOTE]
> **Linux and macOS: leave this submodule out.** Clone EMAP-SSN with a plain
> `git clone`, without `--recurse-submodules`, and do not run
> `git submodule update --init opt_vr`. The main program needs nothing from it.
> Work done for those systems, such as ports, test rounds, bug reports and fixes,
> treats `opt_vr` as out of scope: the main program's test runner skips the
> `opt_vr_core` and `opt_vr_config` sections off Windows, and VR behaviour there
> is not a fault to report or fix.

Then install the VR client and the launcher shortcut:

```bat
opt_vr\install_vr.bat
```

This is the VR counterpart of the main program's `install.bat`, suffixed
like every other mirrored file here. It does two things:

- **Installs the VR client** into `player/`. The client is not in git: it is
  one asset of a GitHub release of this repository, and `player_release.json`
  pins which one, with its SHA-256. The installer downloads it, refuses it
  unless the checksum matches, and only then unpacks it. A client that is
  already the pinned version is left alone. Any other client in `player/`,
  older or newer, is replaced, and `install_vr.bat --reinstall` replaces even
  the pinned one.
- **Writes `EMAP-SSN VR.lnk`** beside this README and offers to copy it to
  your Desktop. The shortcut starts `EMAP-SSN.exe vr`, the main program's
  launcher, which opens no console window. The installer builds that launcher
  with the main program's `src\bin\Build_Launcher.bat` when it is missing or
  older than its source (one built before `vr` was a window would open the
  Configuration window instead), and where it cannot, the shortcut runs
  `src\bin\EMAPSSN_Desktop_Launcher_VR.bat` in a console, as before. The
  shortcut carries no taskbar identity (AppUserModelID) and has VR's large
  icon: VR Config and its start-up screen set an identity of their own, with
  the small icon, for their taskbar button, and a shortcut that carried it
  would give that button the large one. It sets the Python environment up on
  its first run, exactly as the `EMAP-SSN` and `EMAP-SSN Tools` shortcuts do,
  so that first launch takes noticeably longer than later ones.

Without network access, download the asset named in `player_release.json`
from the repository's releases page yourself, then:

```bat
set EMAPSSN_VR_CLIENT_ZIP=C:\path\to\EMAP-SSN-VR-Client-<version>-win64.zip
opt_vr\install_vr.bat
```

To update, pull EMAP-SSN together with its submodule:

```bash
git pull --recurse-submodules
```

A plain `git pull` updates EMAP-SSN but leaves `opt_vr` on its old commit,
which may not work with the updated main program; `git submodule status` then
marks it with a `+`. Run `git submodule update --init opt_vr` to catch up.
Don't run `git pull` inside `opt_vr`: EMAP-SSN checks it out at the exact
commit it records, not on a branch, so a pull there fails.

When `player/` holds no client, one without `vr_client.json`, or an older
version than the pin names, including on a first run, **Save & Run** installs
the pinned release before starting it, with the same download and checksum
check. It never moves `player/` backwards: a newer client there, such as a
test build, is kept and started as it is, and `install_vr.bat` installs the
pinned one over it. A client folder chosen in **VR Client Build** is left
alone. Offline, Save & Run starts whichever client is installed and says which
version the checkout expects.

## Repository layout

The tree mirrors the main program's, so a file has the same role in both.
Anything with a counterpart upstream carries a `_VR` suffix — or `_vr` where the
upstream name is lowercase — and the three names that are *not* suffixed are
load-bearing: upstream command modules import `Command_Engine`,
`Viewer_Command_Portal` and `commands.<name>` by those exact names, and
`_bootstrap_vr` puts `opt_vr/src` ahead of the parent's `src` so they resolve to
the VR versions. Renaming them would route shared commands back into the desktop
Qt/VisPy stack.

```
opt_vr/
├── install_vr.bat                       # installs the VR client, writes the shortcut
├── player_release.json                  # the client release to install, with its SHA-256
├── player/                              # the installed VR client (ignored)
├── viewer_settings_vr.json              # per-user settings (ignored)
├── docs/PROTOCOL.md                     # Python/VR client wire protocol
├── tools/                               # protocol reference client, fixtures, test servers
├── tests/
└── src/
    ├── _bootstrap_vr.py                 # sys.path and the Windows-only guard
    ├── EMAPSSN_Config_VR.py             # VR Configuration GUI
    ├── EMAPSSN_Viewer_VR.py             # VR viewer and VR client bridge
    ├── Protocol_V2_VR.py                # Protocol v2 binary framing, negotiation & coalescer
    ├── Live_Sim_3D_VR.py                # Qt-free 3D live SSN simulation & voxel repacking
    ├── Layout_Launcher_VR.py            # generates a new 3D cache, then opens the VR viewer
    ├── Settings_VR.py                   # Qt-free settings layer
    ├── Viewer_Utils_VR.py               # sequence and colour helpers
    ├── Player_Build_VR.py                # reads the installed client and the pin
    ├── Single_Instance_VR.py             # one VR viewer at a time
    ├── Detect_GPU_VR.py                  # can this machine drive a headset
    ├── Command_Compatibility_VR.py      # shared vs overridden command audit
    ├── Background_Job_Scheduler_VR.py   # Qt-free file-job queue for shared commands
    ├── Command_Engine.py                # name pinned: upstream imports it
    ├── Viewer_Command_Portal.py         # name pinned: upstream imports it
    ├── commands/                        # name pinned: upstream imports it
    ├── resources/languages/             # VR Config's own translation catalog, emapssn_vr
    └── bin/                             # launchers, startup handshake, client installer
        └── logos/                       # the VR logo: window and shortcut icons, headset SVG
```

## What lives here, and what does not

`opt_vr` contains **no part of the calculation pipeline.** Sequence
sanitization, embedding generation, alignment, network construction and layout
generation are all the main program's responsibility. This package:

- reads a v2 workspace layout cache published by `src/Layout_Cache_Generator.py`
  (or saved by `save`),
- checks that cache against the FASTA and network it was built from, loads its
  self-describing Tab 1 + Tab 2 `session_config_json` (including edge filter and
  physics settings), and applies any explicit Tab 1 / Tab 2 launch overrides
  configured in VR Config while keeping the cache's saved positions and styles,
  as the desktop viewer does,
- rebuilds the edge list with the main program's own `prepare_network`, so VR
  edge filtering is identical to the desktop viewer's,
- loads the optional MSA and embedding with the main program's own
  `Alignment_Manager` and `Embedding_Manager`, so shared commands find them as
  they do on the desktop,
- streams that state to the VR client over a local socket, and
- exposes a terminal command console for analysis.

Everything scientific is imported from `../src`. Nothing is vendored, so the
two programs cannot drift apart the way they did before.

## Opening it

Double-click **EMAP-SSN VR**. That opens `src/EMAPSSN_Config_VR.py`, the
**VR Configuration GUI**. Choose the sequence set, network, threshold and layout cache, then press
**Save & Run**. The main program's Config GUI is a separate window for the
desktop viewer and is never involved.

The shortcut behaves exactly like the main program's: no console window opens.
The main program's start-up screen, named **VR Configuration** and drawn with the
VR logo, shows the dependency check, **Checking VR hardware…** and the window
being built, and closes once the window is on screen. A machine that cannot
drive a headset (an unsupported GPU such as Intel Arc or integrated graphics, no
OpenXR runtime, or a GPU the check cannot tell) gets a warning, not a refusal,
because the Configuration window is useful without a headset: the start-up
screen opens its details by itself with what the check printed, in the warning
colour, the start goes on, and the screen stays at **Ready** until you press
**Close**. That replaces the pause of the console launch. The first start, which
creates the environment, `EMAP-SSN.exe vr --console`, and a launcher that fails
before it shows anything use that console launch,
`src\bin\EMAPSSN_Desktop_Launcher_VR.bat`, which does the same things in a
visible terminal that closes itself once the window is up. Launching again
raises the window that is already open instead of starting a second one, and
because the VR window and the desktop Config window register different
single-instance keys, both can be open at the same time.

`opt_vr` owns no virtual environment. It imports the main program's `src` tree
for everything scientific, so it runs in the parent's managed `.venv` — and
creating, repairing and validating that environment (the uv bootstrap,
`uv venv --python 3.13`, `Install_Dependencies.py` and the cross-process setup
lock) is delegated to `src/bin/EMAPSSN.bat`. One implementation and one lock,
rather than two that can drift apart.

| Script | Role | Upstream counterpart |
|---|---|---|
| `install_vr.bat` | installs the VR client, writes `EMAP-SSN VR.lnk` | `install.bat` |
| `src/bin/Install_Client_VR.ps1` | downloads, checks and unpacks the pinned client | — |
| `src/bin/Desktop_Launcher_VR.py` | what `EMAP-SSN.exe vr` starts: the start-up screen, the checks, the hardware step | `src/desktop/Desktop_Launcher.py` |
| `src/bin/EMAPSSN_Desktop_Launcher_VR.bat` | the console launch: startup terminal that closes once the GUI is ready | `src/bin/EMAPSSN_Desktop_Launcher.bat` |
| `src/bin/EMAPSSN_VR.bat` | environment validation and repair, then the GUI | `src/bin/EMAPSSN.bat` |
| `src/bin/Desktop_Launcher_Monitor_VR.py` | registers the VR window with upstream's supervisor and startup handshake | `src/desktop/Desktop_Launcher_Monitor.py` |
| `src/bin/Single_Instance_Probe_VR.py` | raises an already-open VR window | `src/desktop/Single_Instance_Probe.py` |

The two Python modules use the upstream launcher and monitor instead of copying
their policy — environment sanitizing, the splash, the atomic ready and exit
files, the dismissal handshake, the error report. They only declare what is VR's:
the window's script and folder, its single-instance key and taskbar identity, its
name and art on the splash (and its small icon and taskbar identity there, which put
the splash's taskbar button in the window's group), its texts (`resources/languages/emapssn_vr`), the
hardware check as a step of the start, and the batch file for the console launch.
Upstream owns no reference to any of it, which is why it owns none to
`opt_vr/src/EMAPSSN_Config_VR.py`: that path is absent whenever the submodule is
not checked out. The one place the main program names `vr` is the small table in
`src/bin/Launcher.cs` that says which script starts which window.

Like the main program, the root holds no launcher of its own — the shortcut
and `install_vr.bat` are the way in. To start the GUI without the shortcut,
run `src\bin\EMAPSSN_VR.bat`, which validates the environment first.

There is no 2D/3D control. The VR viewer is three dimensional by definition, so
dimensionality follows from which viewer you opened — exactly as the desktop
GUI has no such control. Every cache this GUI resolves or generates is 3D.

Settings are written to **`opt_vr/viewer_settings_vr.json`**, so a VR
configuration never disturbs the desktop program's `viewer_settings.json`. The
file is git-ignored, like its desktop counterpart, because it holds local paths.

The two programs share their folders. Every relative directory resolves
against the project root, the parent EMAP-SSN checkout, exactly as the main
program resolves its own, and every default folder is the main program's:
`Input_Files` and its subfolders, `Embeddings` and `Analysis_Results`. The one
exception is the cache folder, whose default is **`Cache_Files_VR`** beside
`Cache_Files`; the saved configs, 3D layouts, exported settings,
`Database_Metadata` (`DATABASE_METADATA_DIR`) and command history under
`$cache_file$` follow it, so VR's stay apart from the desktop program's. Only
the VR client build (`player/`, or a relative **VR Client Build** folder)
resolves inside `opt_vr`.

`src/EMAPSSN_Config_VR.py` is a **copy of the main program's
`src/EMAPSSN_Config.py`**, rebased onto the
submodule. That is deliberate: reimplementing it by hand produced a window that
merely resembled the original and kept turning out to be missing things. A copy
is identical by construction, so every feature — the 4-tab layout (**Inputs &
Layout**, **Simulation & Physics**, **Visual Effects**, **Directories**), saved-config
profiles (omitted on Tab 1; including `(cache saved)` on Tab 2), **Default Node Color**
(`INITIAL_NODE_COLOR`), live in-place Theme Color / Dark Mode / High Contrast crossfade
with palette pickers, the embedded **Live Layout Generation Log** inside the bottom
Tip Panel (`src/desktop/Layout_Run_Panel.py`, with `src/Layout_Launcher_VR.py` kept as
the terminal fallback), network statistics, live field gating, the unified **`Use Top %` /
`Use Score`** SSN edge-filter switch, physics defaults such as
`RMSD_THRESHOLD = 0.0001`, live amber `!` override badges, and input consistency
checks — behaves consistently with the main program (VR Config retains the
`Selected Cache File` dropdown + **Cache Preview** card on Tab 1 where desktop
Config uses visual thumbnail cards).

Most of the differences are the VR client block on the Visual Effects tab, and
every difference is deliberate:

| Change | Why |
|---|---|
| `_bootstrap_vr` import and Windows-only guard | puts the parent's `src` on `sys.path`; like every VR entry point, the GUI refuses to start off Windows |
| `PROJECT_ROOT` from `_bootstrap_vr`; `CACHE_FILE_DIR` defaults to `Cache_Files_VR` | every folder resolves as in the desktop program, against the parent checkout, with its defaults, except the cache folder, so VR's saved configs, 3D layouts and history stay apart; `SRC_DIR` reaches the shared pipeline scripts |
| starts in the project root (`os.chdir`); launches from there | the window lists folders by relative path, as the desktop one does from the root its launcher starts it in; the VR launcher starts in `opt_vr` |
| `viewer_settings_vr.json` in `opt_vr` (`OPT_VR_DIR`) | the desktop program's settings are never touched |
| launches `src/EMAPSSN_Viewer_VR.py` | the VR viewer, not the desktop one |
| embedded `Layout_Run_Panel` hands off to `EMAPSSN_Viewer_VR.py` (`src/Layout_Launcher_VR.py` as terminal fallback) | generates the 3D cache live inside the Tip Panel with zero terminal popup, refreshes the cache list, and opens the VR viewer (the shared generator's `--launch-viewer` would open the desktop one) |
| flat settings snapshot | `Settings_VR` reads flat keys, and the desktop document encoder would drop every VR-only one |
| `layout_dimensions=3` forced | into cache identity and layout generation |
| `Selected Cache File` dropdown + **Cache Preview** card on Tab 1 | VR 3D layouts have no 2D thumbnail cards, so VR Config keeps the compact dropdown and preview panel |
| 3D wording in four tooltips | `TARGET_CACHE_FILE`, `LAYOUT_METHOD`, `SAVED_LAYOUT_DIR` and `PACKING_GEOMETRY` describe the 3D caches and the cube or ball VR packs components into, where the source's describe 2D layouts and a flat outline |
| VR client block on **Visual Effects** | host, port, distance scale, edge budget, client folder, **Quit with VR Client**; a client folder saved for the Unity client is migrated |
| removed controls | see below |
| window, terminal and error titles; icon | name the VR window, and give it the VR logo from `src/bin/logos`, falling back to the parent's Config logo |
| distinct single-instance key | both windows can be open at once |
| `VR_CONFIG_THEME_SETTING` for the theme colour | VR Config keeps its own colour (`VR_CONFIG_THEME_COLOR`), so choosing one there leaves the desktop Config's and Tools' as they were |
| `extra_catalogs=VR_TRANSLATION_CATALOGS` | `install_translations` and `redraw_in_language` also load opt_vr's catalog, `emapssn_vr`, which holds the texts VR Config does not share with the desktop Config |

Some settings the desktop GUI offers are deliberately absent, because nothing
in the VR runtime reads them and no shared command does either:

| Removed | Why |
|---|---|
| `TEXT_SIZE`, `TEXT_COLOR` | no HUD text is drawn in the headset |
| `FEWER_EDGES_WHILE_MOVING`, `LOW_RESOURCE_ANIMATIONS`, `LOW_RESOURCE_DRAWING`, `LOW_RESOURCE_WEBSERVER`, `SHOW_FPS` | Low Resource Mode and the frame rate: optimisations of the desktop Viewer's canvas, zoom, slider and web pages; the VR client does the drawing |
| `AUTO_EDGE_ALPHA` | Edge Opacity's Auto switch: the desktop Viewer's edge layer draws each edge's opacity by its score, and the VR client draws every edge at the one Edge Opacity |

`NEIGHBOR_COLOR` has no control of its own either: `Settings` republishes
`INITIAL_NODE_COLOR` under that name and it wins, so a second control would
silently discard whatever was picked in it.

Keeping it in sync with upstream is a `diff` against `src/EMAPSSN_Config.py`:
every hunk should fall under a row of the first table. Anything else is drift.

The viewer never computes a layout. If you need a cache without the GUI:

```bash
python src/Layout_Cache_Generator.py <layout_settings.json>
```

3D caches are published to their own v2 workspace folder (`schema_version: 2`),
named `<fasta>_[<network_label>]_<SSN|UMAP|PaCMAP>_3D`, keyed strictly by
`(sequence_sha256, network_sha256, layout_mode)` so they never collide with the
2D cache built from the same inputs while keeping all scoring, cutoff, k-NN, and
physics variants for the same `(sequence, network, method)` together. A 2D cache
still opens; its coordinates are lifted onto the `z = 0` plane and a warning is
printed. `save` is unavailable in that case, because it would write 3D
coordinates into a 2D layout folder. In a 3D session, `save` writes a new version
beside the cache the session opened, recording portable relative/alias paths in
its self-describing `session_config_json`. Opening a version `save` wrote restores
its session as the desktop viewer does: colours, sizes, shapes, visibility, render
order, clusters, groups, the last clustering parameters and custom attributes.

Before a cache opens, the viewer checks it the way the desktop viewer does. Selecting
an existing `.h5` cache in VR Configuration inspects its embedded `session_config_json`
in the **Cache Preview** card and auto-fills Tab 1 (**Inputs & Layout**) and Tab 2
(**Simulation & Physics**, showing `(cache saved)`). Editing any cache-bound Tab 1 or
Tab 2 field (scoring, normalization, the **`Use Top %` / `Use Score`** edge filter,
k-NN parameters, MSA/embedding bindings, or physics/packing settings) displays a live
amber `!` override badge showing the saved cache value; clicking **Save & Run** opens
that cache's saved positions, styles, visibility, render order, clusters, and groups
with your overrides applied (ready for live 3D `play`, `repack`, and `save`). To
generate a fresh 3D layout from scratch, select **New Layout** and click **Save & Run**
(new physics simulations use the same defaults as desktop Config, including
`RMSD_THRESHOLD = 0.0001`). The viewer then hashes the
files `NODE_FASTA_FILE` and `INPUT_HDF5` name, which must be the files the cache
was built from, byte for byte, and requires the cache's nodes to match that
network filtered by the FASTA. If a check fails, the viewer exits and names the cause,
such as an edited FASTA, a regenerated network or a missing file. A cache folder
copied on its own therefore does not open: copy its FASTA and network with it
and point the settings at them. As on the desktop, hashing both inputs takes a
moment at each launch for a large network.

To skip the GUI and open the viewer directly against the saved settings, run
`src/EMAPSSN_Viewer_VR.py`. With nothing pinned it resolves the cache through the main
program's own `resolve_selected_cache`, so it honours whatever the GUI last
saved; `TARGET_CACHE_PATH`, or the `SSN_TARGET_CACHE` environment variable,
overrides that.

## Configuration

The VR viewer is configured separately from the desktop program: it never
reads or writes the main program's `viewer_settings.json`. The VR
Configuration GUI writes **`opt_vr/viewer_settings_vr.json`**, and
**Save & Run** hands the viewer a snapshot of the window's current values, so
the viewer runs with exactly what the window shows.

`src/Settings_VR.py` builds the viewer's settings from three layers: the
shared defaults in the main program's `src/desktop/Viewer_State.py`, the
VR-only keys (VR client host and port, client folder, edge-render budget,
**Quit with VR Client**), and then one settings file: the Save & Run snapshot
when there is one, otherwise `viewer_settings_vr.json`. It imports no Qt, so
the headless VR process stays headless. It resolves every relative directory
against the project root, as the GUI does, with `Cache_Files_VR` as the cache
folder's default; only the VR client build resolves inside `opt_vr`.

The VR Configuration GUI shows the language its <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/icons/globe-dark.svg"><img src="docs/assets/icons/globe-light.svg" width="15" height="15" alt=""></picture> dropdown names, the one
setting every EMAP-SSN window shares. The texts it shares with the desktop
Configuration come from the main program's catalog; its own, such as the VR
client's fields and notes, from `src/resources/languages/emapssn_vr.ts`.
After changing one, run
`python opt_vr/src/resources/languages/Update_Translations_VR.py`; the main
program's `src/resources/languages/README.md` explains the catalogs.

## Which commands are shared

`src/commands/` overrides the desktop commands that cannot run headless, and
otherwise falls through to the main program's built-in `src/Core_Commands.py`
and plugin `src/commands/` modules, so every command is either shared from
upstream or overridden here.
`src/Command_Compatibility_VR.py` decides which, instead of leaving it to
memory — that is how the previous fork drifted.

```bash
../.venv/Scripts/python.exe src/Command_Compatibility_VR.py
```

Each command is probed twice: once by executing it behind an import hook that
refuses Qt and VisPy, and once by comparing the `viewer.<attr>` reads in its AST
against the surface `src/EMAPSSN_Viewer_VR.py` actually provides. A command marked `redundant`
has a local override that upstream could serve; one marked `broken` cannot be
loaded at all, and `--check` exits non-zero so the test suite catches it.
An override that is deliberate although upstream's module loads here, because what it says or does
differs in this viewer, gives its reason in a module-level `OVERRIDE_REASON`, which the checker reads
from the source: it is then reported as a deliberate override and not as redundant.

Both probes are load-time only. A clean verdict means "imports, and only touches
API this viewer has" — not that the behaviour is what you want. Deleting a
redundant override is still a judgement call.

That gap is worth stating plainly, because it is where the last round of drift
hid: `color`, `spectrum` and `export` each probed clean for months while
answering a different syntax from the desktop viewer's — `x2` against `2x`,
`prop:Length` against `{Length}`, `group:NAME` against `#NAME#`. Each accepted
exactly what upstream rejects by name. The probes cannot see that, so an
override needs a reason that survives being said out loud:

| Override | Why it cannot be shared |
| --- | --- |
| `agent`, `dca` (`msa`), `esmfold`, `tree` | Driven end-to-end through the Viewer web server, which is out of scope for this port (`dca`, `esmfold`, and `tree` open browser pages, and upstream's modules cannot even be loaded without PySide6). Stubs that explain, instead of an AttributeError inside a web backend. |
| `zoom` | Drives a VisPy camera on a canvas this process has no equivalent of; the headset owns the viewpoint. |
| `play`, `repack`, `cutoff` (`threshold`) | Qt-free 3D VR implementations (`src/Live_Sim_3D_VR.py`, `src/Protocol_V2_VR.py`): `play` runs live 3D SSN physics and streams `POSITIONS_F32` + `STATUS_JSON` to Protocol v2 clients (supporting `play`, `play stop`, `play until <rmsd>`, `play <steps>`, `play status`, and live pinned-node dragging); `repack` packs active 3D components into compact voxel geometry; `cutoff` (`threshold`) adjusts the interactive edge cutoff (`cutoff <value>`, `cutoff <pct>%`, `cutoff effective on|off`, `cutoff reset`, `cutoff status`) and updates the headset's GPU edge filter in real time. Deliberate (`OVERRIDE_REASON`). |
| `print` | Upstream screen-grabs the canvas. A VR figure has to be rebuilt from the state arrays and projected onto a chosen plane, which is a different command. Disabled until that is designed. |
| `alignment`, `embedding`, `run` | Upstream opens a Qt file dialog. Identical once the file is chosen, except that a Python script `run` names runs in the foreground here, where the desktop viewer runs it in the background to keep its window responsive; the path is an argument here. |
| `export` | Upstream pops the system file manager through `desktop.Desktop_App`, which reaches PySide6. Otherwise a verbatim copy — keep it diffable. |
| `jobs` | The listing and the cancelling are upstream's built-in `Core_Commands` `jobs` command, run on this viewer's scheduler. What differs is its help, which upstream writes for a command queue, the Session card and windows this viewer has not. Deliberate (`OVERRIDE_REASON`). |
| `help` | Upstream lists the desktop Viewer's commands and shows one by running that command's own `help`. This viewer's `help` describes its own commands (saying which ones VR replaces) and the terminal's `exit` and `quit`, without running any command. Deliberate (`OVERRIDE_REASON`). |
| `meta` | The web spreadsheet UI. Upload, download and column deletion are the main program's `Metadata_Core` functions, called directly; desktop's `meta fetch` database-enrichment subcommand is absent in VR's `src/commands/meta.py`. One addition: `meta download <file> <expression>` takes a trailing selection expression, which `Metadata_Core.download_metadata` has always accepted and the desktop command does not expose. The expression runs to the end of the line, so it may contain spaces (`meta download long.csv {Length > 500} & #cluster_1#`). |

Anything not on that list is served from `src/Core_Commands.py` (`undo`, `redo`, `reset`, `save`, `hide`, `unhide` (`show`), `order` (`layer`)) or `src/commands/`, so it cannot drift. In particular, shared `reset` supports `reset style` (`styles`), `reset color` (`colors`), `reset alpha` (`opacities`), `reset size` (`sizes`), `reset shape` (`shapes`), `reset hide` (`hidden`), `reset order` (`layer`), `reset cluster` (`clusters`), `reset group` (`groups`), `reset selection`, `reset network`, and `reset cutoff` (`threshold`, in SSN mode) in VR, along with modular `<command> reset` shortcuts (`style reset`, `cutoff reset`/`threshold reset`, `order reset`/`layer reset`, `cluster reset`, `group reset`, `hide reset`, `select reset`); desktop-only `reset zoom` / `zoom reset` fail atomically, and unsupported `label reset` points to `reset cluster` / `cluster reset`.

Where a command is overridden only because upstream's module reaches a toolkit,
the fix is to move the toolkit-free part somewhere both front ends can import
rather than to copy it. `src/Metadata_Core.py` in the parent checkout is that:
the metadata data model used to sit in `src/web_ui/meta/meta_backend.py` behind a
module-level PySide6 import, so `meta` here could not upload, download or delete
without duplicating some four hundred lines. `meta_backend` re-exports every
name, so the desktop viewer is unchanged.

## Background jobs

`logo`, `label` and `identity` hand their slow work to `viewer.background_job_scheduler`, which is
`src/Background_Job_Scheduler_VR.py`: the main program's scheduler loads Qt, so this is a Qt-free
counterpart that gives a job the same things by the main program's own
`utilities/Job_Cancellation`.

- Jobs run one at a time, in order, on one daemon thread, in the lane the main scheduler names for
  file jobs (`files`); an output is reserved from queueing until its job ends.
- Each runs with a `JobHandle` bound to its thread, so the check points, partial-file notes and
  `CancellableFile` of the shared commands work. `snapshot()`, `listing()` and `cancel_many()` are what
  the shared `jobs` command reads: a waiting job is dropped, and a running one is told to stop and ends
  at its next step, deleting what it had written.
- Leaving the viewer calls `shutdown()`: it drops the waiting jobs, stops the running one, waits up to
  2.5 seconds (the main scheduler's wait) and deletes the partial files a job that did not stop had
  named, so no half-written file is left behind.

## Tests

```bash
cd opt_vr
../.venv/Scripts/python.exe -m unittest discover -s tests -t .
```

From the parent EMAP-SSN checkout, the main test runner exposes the suite as two
Windows-only sections — `opt_vr_core` (viewer, commands, protocol, launchers)
and `opt_vr_config` (in-process offscreen Qt VR Configuration GUI tests):

```bash
.venv/Scripts/python.exe tests/run_sections.py opt_vr_core opt_vr_config
```

These cover the settings layer (alias resolution, type coercion), `sys.path`
precedence between `opt_vr` and `src`, the command package's override and
fall-through behaviour, the shared `Command_Engine` API upstream commands call,
the load-only cache consumer, the split VR Configuration GUI topic modules
(`test_vr_config_cache_stats.py`, `test_vr_config_controls.py`,
`test_vr_config_i18n_theme.py`, `test_vr_config_persistence.py`,
`test_vr_config_window.py`), and the launcher surface — that setup is
delegated rather than duplicated, that the startup handshake uses upstream's
file names and exit codes, and that every entry point is guarded as
Windows-only.

The VR client is covered from this side too. `test_protocol_v1.py` drives the
real server loop with a client written from `docs/PROTOCOL.md`;
`test_player_release.py` runs the client installer against fabricated
archives; and `test_player_integration.py` starts the installed player, the
way the viewer does, against the real server loop, and skips when `player/`
is empty. The client's own unit tests ship with its source.

## The VR client

The headset is driven by a separate program, the VR client, written with
[Godot Engine](https://godotengine.org) 4.7.2 and licensed Apache-2.0 like the
rest of the project. It speaks OpenXR, so it uses whichever runtime is active
(SteamVR, for example), and it has controller bindings for Windows Mixed Reality
and HP Reverb G2, Oculus and Meta Touch, Valve Index, HTC Vive and Cosmos, and
generic controllers, and the runtime supplies the model of whichever controller
is connected. Windows Mixed Reality controllers are the ones the client is
developed with; the other bindings follow each vendor's published controller
profile but have not been verified on hardware.

Its source is not in this repository. Every release carries the exact source
it was built from, so an installed client has its own under
`player/source/`, with instructions for building and testing it.

**How the two ends meet.** The viewer listens on **VR Client Host** and
**VR Client Port** (`127.0.0.1:5005` by default) and starts the client with that
endpoint on its command line:

```
player\EMAP-SSN-VR.exe -- --host 127.0.0.1 --port 5005 --restartable
```

so the two always agree, and any free port works. `--restartable` lets the
client ask to be started once more, which it does when SteamVR bound the
controllers before it knew them (see [docs/PROTOCOL.md](docs/PROTOCOL.md)). Once the client connects,
the server negotiates **Protocol v2** when the client sends a v2 `hello` line
(falling back byte for byte to **Protocol v1** for older clients). Over Protocol
v2 (`EMV2` + `<BBHI` binary framing), Python sends the initial 3D layout with
per-edge scores, streams live 3D node positions (`POSITIONS_F32`) during
`play`, `repack`, `undo`/`redo`, and `reset network`, syncs selection and
live cutoff telemetry (`STATUS_JSON`), and handles in-VR panel commands and
interactive 3D node grabbing directly from the headset. [docs/PROTOCOL.md](docs/PROTOCOL.md) is the
full contract.

Over Protocol v2, node positions and selection sync live in both directions
(older v1 clients still cannot show position updates after the handshake or
selection). Node shapes (`style` with a shape, `reset shapes`) are still not
carried on the wire, and the reference client still draws every node opaque so
alpha changes (`style` with `50%`, `cluster`'s translucent noise, `reset alpha`)
are not shown visually.
The terminal notes any unshown change after a command succeeds, for example
`(Not shown in the headset: node shapes.)` or
`(Not shown in the headset: transparency.)` (plus positions/selection when a v1
client or no v2 client is connected), via `HEADSET_LIMITS` in
`src/Command_Engine.py`.

The client also records a default endpoint in `player/vr_client.json`, used
only when it is started by hand. The Config GUI shows it in the tooltip of
the client fields, next to the endpoint **Save & Run** will pass.

**Developing without the viewer.** `tools/` holds what the client is tested
against: a reference client written from the protocol document
(`Protocol_V1_VR.py`), a generator for the byte-stream fixtures the client's own
tests read (`Protocol_Fixtures_VR.py`), a server that feeds random networks
through the real server loop (`Synthetic_Server_VR.py`), and a proxy that logs a
live session (`Protocol_Proxy_VR.py`).

## Hardware

Not every GPU that runs the main program can run this one. `src/Detect_GPU_VR.py`
answers that separately, because the main program's `Detect_GPU` is deciding
which PyTorch backend to install - a compute question whose answer does not
carry over. The VR client, not Python, is what renders to the headset.

| Vendor | VR | Notes |
|---|---|---|
| NVIDIA | yes | |
| AMD | yes | SteamVR's stated floor is roughly an RX 480. Expected to work with the Godot client (Vulkan and OpenXR are vendor-neutral), but not yet verified on AMD hardware |
| Intel Arc (A- and B-series) | **no** | SteamVR refuses to start when it detects an Arc GPU, and Intel has published no timeline. Streaming apps such as Virtual Desktop are the only route, and they bypass this viewer's client |
| Intel integrated (UHD, Iris) | no | not a VR part |

Arc is the trap worth naming: it is a perfectly good XPU compute target, so the
main program will happily pick it, embed on it and build layouts with it, and
the headset will still never light up.

The check reads display adapter names and the registered OpenXR runtime -
about 0.7s, against roughly four seconds for the full `detect_hardware()`,
which is what makes it cheap enough to run on every launch. It reports and
never enforces: the Config GUI is useful on a machine with no headset attached,
so an unsupported verdict is printed and launched past rather than refused.

```bash
../.venv/Scripts/python.exe src/Detect_GPU_VR.py
```

Exit codes are 0 ready, 10 no supported GPU, 11 no OpenXR runtime, 12 unknown,
so a script can branch on it. The desktop launcher runs it after validating the
Python environment, and the viewer runs it again just before handing over to
the VR client, which is the moment an unsupported GPU actually bites.

What it deliberately does not do is judge whether the hardware is *fast
enough*. That depends on the headset, the scene and the network size, and a
checker that guessed would be wrong more often than useful.

## One viewer at a time

Two VR viewers cannot usefully coexist. They drive the same headset, and the
OpenXR runtime gives it to one application at a time; with the default
settings they also listen on the same endpoint. A second viewer does not give
a second view; it gives two processes fighting over one headset.

So `src/Single_Instance_VR.py` takes a Windows named mutex before anything
else, and a second viewer exits with an explanation rather than racing for the
port. The mutex is used in preference to a lock file because the kernel
releases it however the holding process died - a stale lock that refuses to
start the viewer is a worse failure than the one being prevented - and it is
session-local, so two desktop sessions on one machine do not fight over a
headset neither of them shares. The listening socket asks for
`SO_EXCLUSIVEADDRUSE` rather than `SO_REUSEADDR` for the same reason: on
Windows the latter lets an unrelated process bind a port this one is already
serving and take the connections with it.

This is the one place opt_vr deliberately differs from the main program, whose
viewer may legitimately be opened more than once because each instance owns its
own window. Nothing here owns a window.

**Quit with VR Client**, at the bottom of the Visual Effects tab, decides what
happens when the headset app closes. On - the default - the viewer follows it
out rather than leaving an orphan holding the port. Off keeps the viewer and
its command console running, which is what you want while debugging the
client. The setting is stored as `EXIT_WITH_UNITY`, the name it had with the
Unity client, so saved settings and profiles keep working.

## Licence

Apache License 2.0 — see [LICENSE](LICENSE). This covers everything in this
repository and the VR client's own code. The client that `install_vr.bat`
downloads also contains Godot Engine (MIT) and the components compiled into
it, all under permissive licences apart from Mozilla's CA certificate bundle
(MPL-2.0): see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), which ships
inside every client release as well.

Revisions before the Godot client shipped a Unity-built player under
different terms. Its notices are in those revisions.
