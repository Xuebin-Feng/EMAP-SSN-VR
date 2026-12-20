<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" sourcelanguage="en">
<context>
    <name>Config</name>
    <message>
        <source>EMAP-SSN VR Configuration</source>
        <extracomment>This window configures the VR front end, so it names itself accordingly rather than borrowing the desktop program&apos;s display names.</extracomment>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>(Ref: {reference}{offset})</source>
        <extracomment>Layout dimensionality is fixed: the VR viewer has no 2D mode, exactly as the desktop viewer has no 3D one. Settings that belong to the Python/VR client bridge. The desktop program has no equivalent, so they are declared here rather than in the shared schema. Settings the desktop viewer draws but the VR client does not. Keeping a control for them would invite tuning something with no effect: nothing in the VR runtime reads any of these, and no shared command does either. The bridge settings sit on the Visual Effects tab, so they share its profile group rather than forming one of their own.</extracomment>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Embedding:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>EFI alignment score</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Log10(E-Value)</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Scoring:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Layout: {method} ({dims}D)</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Min Occupancy {value}%</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Min Distance {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Top {value}%</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Score ≥ {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Filter:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Spring {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Repulsion {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Damping {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Auto Step Size</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Step {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Seed {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Physics:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>{count} nodes</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>{count} edges</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Clusters</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Groups</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Saved:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Cache:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>No embedded session metadata.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Target folder: {folder} (not created yet)</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>A new 3D workspace folder will be created when generating a layout.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Folder containing the VR client (`EMAP-SSN-VR.exe`). Relative paths start in opt_vr.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>`install_vr.bat` installs the client in `player/`.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Local address where the Python viewer listens for the VR client.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Save &amp; Run passes it to the client it starts.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>TCP port where the Python viewer listens for the VR client (`1–65535`).</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Limits how many edges are sent to the VR client.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Reducing the rendered edges can improve VR performance.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Caps the edges sent to the VR client at Max Edges.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Sends all retained edges.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Maximum number of edges sent to the VR client when Limit Rendered Edges is ON.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Above this limit, the viewer samples edges with a preference for weaker connections. Zero sends no edges.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Spacing between the nodes in the headset; `1.0` keeps the layout&apos;s own spacing.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>The VR viewer starts at this value, and the two-hand gesture in the headset changes it during a session.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Whether the Python viewer quits with the VR client.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Closes the Python viewer when the VR client closes.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Keeps the viewer and its command console running for debugging.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>3D workspace cache folder for the selected sequence set, network, and layout method.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Highlighted in the theme color when the workspace folder exists; click to open it. Greyed out until a layout is generated.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Selects a pre-computed 3D layout coordinate cache file (`.h5`) from the workspace cache folder.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Choosing an existing cache auto-fills the parameters below and on Simulation &amp; Physics; editing any parameter marks it with an override indicator.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Only editable when Selected Cache File is set to `{entry}`.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Can be specified as a standard color name or hex code (e.g. `grey`, `#333333`).</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Serves as the default background color before custom cluster or metadata coloring is applied.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Provides high-contrast interactive visual feedback in the viewer.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Lighter or neutral colors reduce edge dominance in dense network clusters.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Provides visual contrast to cleanly separate adjacent and overlapping nodes.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Shape of the volume that disconnected components are packed into around the largest one: a cube for Square, a ball for Circle.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Components never land inside another one&apos;s enclosed space or in its narrow gaps.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>How the 3D coordinates are computed: SSN simulates physics, while UMAP and PaCMAP compute them directly from each node&apos;s strongest edges.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Directory where calculated 3D layout coordinate files and network metadata (`.h5`) are saved and loaded.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Overridden from cache (saved: {value})</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Top Edge %: {value}%</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Similarity Threshold: {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Step Size: {value}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Open 3D Workspace Cache Folder
Folder: {folder}
Path: {path}
Cached layouts: {count}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>3D Workspace Cache Folder (not created yet)
Folder: {folder}
Path: {path}
A new 3D workspace folder will be created when generating a layout.</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Open 3D Workspace Cache Folder</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Compatible Folder: {folder}</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Open Saved Layouts Folder</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Selected Cache File:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Quit with VR Client:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Browse</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>VR Client Build Directory</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>VR Client Build:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>VR Client Host:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>VR Client Port:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Limit Rendered Edges:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Max Edges:</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Distance Scale:</source>
        <translation type="unfinished"></translation>
    </message>
</context>
<context>
    <name>Message</name>
    <message>
        <source>No VR client is installed in this folder (vr_client.json is missing or unreadable). Save &amp; Run downloads the pinned release into player/, as install_vr.bat does; or choose the folder that holds EMAP-SSN-VR.exe.</source>
        <extracomment>The taskbar identity of this window and its process, which is not the ID of any shortcut, as the main program&apos;s (desktop.Desktop_App.APP_USER_MODEL_IDS says why), and not Config&apos;s, so the two windows group apart. The launcher sets the same ID for its process (Desktop_Launcher_VR.VR_CONFIG_APP_USER_MODEL_ID); tests keep them in step. What EMAP-SSN.exe is asked for to start this window, and the batch file it falls back to (which takes no word). VR Config&apos;s own texts are in opt_vr&apos;s catalog, emapssn_vr; the texts it shares with the desktop Config come from the main catalog. The window and taskbar icon is opt_vr&apos;s own logo, the parent&apos;s Config logo with a VR headset. The parent&apos;s Config logo stands in if it is missing. The VR client connection tooltip. The viewer passes VR Client Host and Port to the client it launches, so the two ends always agree; the endpoint recorded in the build is only where a client started by hand dials. The notes are Messages: str() is English, and the window shows display_text().</extracomment>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>This folder holds an executable but no vr_client.json, so it is not an EMAP-SSN-VR client release (a Unity-era build, for example). Save &amp; Run starts it as it is and installs nothing. Choose player to use the pinned client, which install_vr.bat and Save &amp; Run install there.</source>
        <extracomment>The chosen folder holds an executable but no vr_client.json, so it is no EMAP-SSN-VR client release - typically a Unity-era build a saved profile still names. Save &amp; Run starts it as it is and installs nothing, so the download promise of BRIDGE_NOTE_MISSING would be wrong here.</extracomment>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Save &amp; Run starts this VR client dialling {host}:{port}.</source>
        <extracomment>The settings of VR&apos;s own tips (ConfigGUI._vr_control_tips).</extracomment>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Started by hand, it dials its default {host}:{port} instead.</source>
        <translation type="unfinished"></translation>
    </message>
</context>
<context>
    <name>Splash</name>
    <message>
        <source>VR Configuration</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>Checking VR hardware…</source>
        <translation type="unfinished"></translation>
    </message>
    <message>
        <source>EMAP-SSN VR Configuration will still open, but a headset may not work on this machine.</source>
        <translation type="unfinished"></translation>
    </message>
</context>
</TS>
