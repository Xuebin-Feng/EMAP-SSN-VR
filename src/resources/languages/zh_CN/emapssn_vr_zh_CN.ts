<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="zh_CN" sourcelanguage="en">
<context>
    <name>Config</name>
    <message>
        <location filename="../../../EMAPSSN_Config_VR.py" line="+88"/>
        <source>EMAP-SSN VR Configuration</source>
        <extracomment>This window configures the VR front end, so it names itself accordingly rather than borrowing the desktop program&apos;s display names.</extracomment>
        <translation type="unfinished">EMAP-SSN VR 配置</translation>
    </message>
    <message>
        <source>VR Client Build: Folder containing the VR client (EMAP-SSN-VR.exe). Relative paths start in opt_vr.
install_vr.bat installs the client in player/.</source>
        <extracomment>VR&apos;s own tips; the window translates them (translate(&quot;Config&quot;, tip)).</extracomment>
        <translation type="obsolete">VR 客户端构建：存放 VR 客户端（EMAP-SSN-VR.exe）的文件夹。相对路径从 opt_vr 开始。
install_vr.bat 会把客户端安装到 player/ 中。</translation>
    </message>
    <message>
        <source>VR Client Host: Local address where the Python viewer listens for the VR client.
Save &amp; Run passes it to the client it starts.</source>
        <translation type="obsolete">VR 客户端主机：Python 查看器监听 VR 客户端连接的本地地址。
“保存并运行”会把它传给所启动的客户端。</translation>
    </message>
    <message>
        <source>VR Client Port: TCP port where the Python viewer listens for the VR client (1–65535).
Save &amp; Run passes it to the client it starts.</source>
        <translation type="obsolete">VR 客户端端口：Python 查看器监听 VR 客户端连接的 TCP 端口（1–65535）。
“保存并运行”会把它传给所启动的客户端。</translation>
    </message>
    <message>
        <source>Limit Rendered Edges: ON caps the edges sent to the VR client at Max Edges; OFF sends all retained edges.
Reducing the rendered edges can improve VR performance.</source>
        <translation type="obsolete">限制绘制的边：开启时，发送给 VR 客户端的边（edge）不超过“最大边数”；关闭时发送所有保留的边。
减少绘制的边可以提高 VR 性能。</translation>
    </message>
    <message>
        <source>Max Edges: Maximum number of edges sent to the VR client when Limit Rendered Edges is ON.
Above this limit, the viewer samples edges with a preference for weaker connections. Zero sends no edges.</source>
        <translation type="obsolete">最大边数：开启“限制绘制的边”时，发送给 VR 客户端的最大边数。
超过此上限时，查看器会抽样选取边，并优先选择较弱的连接。设为 0 则不发送任何边。</translation>
    </message>
    <message>
        <source>Distance Scale: Spacing between the nodes in the headset; 1.0 keeps the layout&apos;s own spacing.
The VR viewer starts at this value, and the two-hand gesture in the headset changes it during a session.</source>
        <translation type="obsolete">距离缩放：头显中节点（node）之间的间距；1.0 保持布局本身的间距。
VR 查看器从此值开始，在会话中可用头显里的双手手势调整。</translation>
    </message>
    <message>
        <source>Quit with VR Client: ON closes the Python viewer when the VR client closes.
OFF keeps the viewer and its command console running for debugging.</source>
        <translation type="obsolete">随 VR 客户端退出：开启时，VR 客户端关闭后也关闭 Python 查看器。
关闭时，查看器及其命令控制台会继续运行，便于调试。</translation>
    </message>
    <message>
        <source>Saved Config: Selects the settings profile used for this tab.
(custom) uses the current viewer_settings_vr.json values; (default) uses read-only built-in defaults; (new) creates a named profile; named entries load profiles from the Saved Config Directory.</source>
        <extracomment>Layout dimensionality is fixed: the VR viewer has no 2D mode, exactly as the desktop viewer has no 3D one. Settings that belong to the Python/VR client bridge. The desktop program has no equivalent, so they are declared here rather than in the shared schema. Settings the desktop viewer draws but the VR client does not. Keeping a control for them would invite tuning something with no effect: nothing in the VR runtime reads any of these, and no shared command does either. The bridge settings sit on the Visual Effects tab, so they share its profile group rather than forming one of their own.</extracomment>
        <translation type="obsolete">已保存配置：选择此选项卡使用的配置方案。
（自定义）使用当前 viewer_settings_vr.json 中的值；（默认）使用只读的内置默认值；（新建）创建一个命名的配置方案；其他命名条目从已保存配置目录加载配置方案。</translation>
    </message>
    <message>
        <source>Selects a pre-computed 3D layout coordinate cache file (.h5) from the cache directory.
Instantly restores previously computed node positions to bypass physics simulation.</source>
        <extracomment>Layout dimensionality is fixed: the VR viewer has no 2D mode, exactly as the desktop viewer has no 3D one. Settings that belong to the Python/VR client bridge. The desktop program has no equivalent, so they are declared here rather than in the shared schema. Settings the desktop viewer draws but the VR client does not. Keeping a control for them would invite tuning something with no effect: nothing in the VR runtime reads any of these, and no shared command does either. The bridge settings sit on the Visual Effects tab, so they share its profile group rather than forming one of their own.</extracomment>
        <translation type="obsolete">从缓存目录中选择预先计算的三维布局坐标缓存文件（.h5）。
可立即恢复先前计算的节点位置，从而跳过物理模拟。</translation>
    </message>
    <message>
        <source>Minimum gap kept between independent clusters as they are packed onto concentric spherical shells around the largest one.
Larger values spread the packed clusters further apart in the final 3D layout.</source>
        <translation type="obsolete">将独立的簇（cluster）排布到围绕最大簇的同心球壳上时，簇之间保留的最小间隙。
数值越大，最终三维布局中排布的簇相距越远。</translation>
    </message>
    <message>
        <source>Shape of the volume that disconnected components are packed into around the largest one: a cube for Square, a ball for Circle.
Components never land inside another one&apos;s enclosed space or in its narrow gaps.</source>
        <translation type="obsolete">围绕最大分量排布其他互不相连的分量时所用空间的形状：“正方形”为立方体，“圆形”为球体。
任何分量都不会被放入另一分量围成的空间或其狭窄缝隙中。</translation>
    </message>
    <message>
        <source>Uses UMAP manifold learning to compute 3D coordinates directly from sequence distances.
Provides fast non-linear dimensionality reduction as an alternative to iterative physics simulations.</source>
        <translation type="obsolete">使用 UMAP 流形学习直接根据序列距离计算三维坐标。
提供快速的非线性降维，可替代迭代式物理模拟。</translation>
    </message>
    <message>
        <source>Directory where calculated 3D layout coordinate files and network metadata (.h5) are saved and loaded.
Serves as the layout cache to avoid recalculating layouts when reopening networks.</source>
        <translation type="obsolete">保存和加载计算得到的三维布局坐标文件及网络元数据（.h5）的目录。
作为布局缓存，重新打开网络时无需重新计算布局。</translation>
    </message>
    <message>
        <source>Inputs &amp; Layout</source>
        <extracomment>Layout dimensionality is fixed: the VR viewer has no 2D mode, exactly as the desktop viewer has no 3D one. Settings that belong to the Python/VR client bridge. The desktop program has no equivalent, so they are declared here rather than in the shared schema. Settings the desktop viewer draws but the VR client does not. Keeping a control for them would invite tuning something with no effect: nothing in the VR runtime reads any of these, and no shared command does either. The bridge settings sit on the Visual Effects tab, so they share its profile group rather than forming one of their own.</extracomment>
        <translation type="obsolete">输入与布局</translation>
    </message>
    <message>
        <source>missing</source>
        <translation type="obsolete">缺失</translation>
    </message>
    <message>
        <location line="+1567"/>
        <source>(Ref: {reference}{offset})</source>
        <extracomment>Layout dimensionality is fixed: the VR viewer has no 2D mode, exactly as the desktop viewer has no 3D one. Settings that belong to the Python/VR client bridge. The desktop program has no equivalent, so they are declared here rather than in the shared schema. Settings the desktop viewer draws but the VR client does not. Keeping a control for them would invite tuning something with no effect: nothing in the VR runtime reads any of these, and no shared command does either. The bridge settings sit on the Visual Effects tab, so they share its profile group rather than forming one of their own.</extracomment>
        <translation type="unfinished">（参考：{reference}{offset}）</translation>
    </message>
    <message>
        <source>MSA:</source>
        <translation type="obsolete">MSA：</translation>
    </message>
    <message>
        <source>Embedding:</source>
        <translation type="obsolete">嵌入：</translation>
    </message>
    <message>
        <location line="+36"/>
        <source>EFI alignment score</source>
        <translation type="unfinished">EFI 比对得分</translation>
    </message>
    <message>
        <location line="+2"/>
        <source>Log10(E-Value)</source>
        <translation type="unfinished">Log10(E-Value)</translation>
    </message>
    <message>
        <source>(none)</source>
        <translation type="obsolete">（无）</translation>
    </message>
    <message>
        <location line="+20"/>
        <source>Scoring:</source>
        <translation type="unfinished">打分：</translation>
    </message>
    <message>
        <location line="+10"/>
        <source>Layout: {method} ({dims}D)</source>
        <translation type="unfinished">布局：{method}（{dims}D）</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>Min Occupancy {value}%</source>
        <translation type="unfinished">最小占用率 {value}%</translation>
    </message>
    <message>
        <location line="+9"/>
        <source>Min Distance {value}</source>
        <translation type="unfinished">最小距离 {value}</translation>
    </message>
    <message>
        <location line="+14"/>
        <source>Top {value}%</source>
        <translation type="unfinished">前 {value}%</translation>
    </message>
    <message>
        <location line="+2"/>
        <source>Score ≥ {value}</source>
        <translation type="unfinished">得分 ≥ {value}</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>Filter:</source>
        <translation type="unfinished">筛选：</translation>
    </message>
    <message>
        <location line="+8"/>
        <source>Spring {value}</source>
        <translation type="unfinished">弹簧 {value}</translation>
    </message>
    <message>
        <location line="+6"/>
        <source>Repulsion {value}</source>
        <translation type="unfinished">排斥 {value}</translation>
    </message>
    <message>
        <location line="+6"/>
        <source>Damping {value}</source>
        <translation type="unfinished">阻尼 {value}</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>Auto Step Size</source>
        <translation type="unfinished">自动步长</translation>
    </message>
    <message>
        <location line="+3"/>
        <source>Step {value}</source>
        <translation type="unfinished">步长 {value}</translation>
    </message>
    <message>
        <location line="+19"/>
        <source>Seed {value}</source>
        <translation type="unfinished">种子 {value}</translation>
    </message>
    <message>
        <location line="+7"/>
        <source>Physics:</source>
        <translation type="unfinished">物理：</translation>
    </message>
    <message>
        <source>{count} nodes</source>
        <translation type="obsolete">{count} 个节点</translation>
    </message>
    <message>
        <source>{count} edges</source>
        <translation type="obsolete">{count} 条边</translation>
    </message>
    <message>
        <location line="+20"/>
        <source>Clusters</source>
        <translation type="unfinished">簇</translation>
    </message>
    <message>
        <location line="+2"/>
        <source>Groups</source>
        <translation type="unfinished">分组</translation>
    </message>
    <message>
        <location line="+9"/>
        <location line="+29"/>
        <source>Saved:</source>
        <translation type="unfinished">已保存：</translation>
    </message>
    <message>
        <location line="-22"/>
        <location line="+3313"/>
        <source>Cache:</source>
        <translation type="unfinished">缓存：</translation>
    </message>
    <message>
        <location line="-3294"/>
        <source>No embedded session metadata.</source>
        <translation type="unfinished">无内嵌会话元数据。</translation>
    </message>
    <message>
        <source>Workspace folder: {folder}</source>
        <translation type="obsolete">工作区文件夹：{folder}</translation>
    </message>
    <message>
        <source>Path: {path}</source>
        <translation type="obsolete">路径：{path}</translation>
    </message>
    <message>
        <source>Cached layouts: {count}</source>
        <translation type="obsolete">已缓存布局：{count}</translation>
    </message>
    <message>
        <location line="+1607"/>
        <source>Target folder: {folder} (not created yet)</source>
        <translation type="unfinished">目标文件夹：{folder}（尚未创建）</translation>
    </message>
    <message>
        <location line="+8"/>
        <source>A new 3D workspace folder will be created when generating a layout.</source>
        <translation type="unfinished">生成布局时将创建新的三维工作区文件夹。</translation>
    </message>
    <message>
        <location line="+31"/>
        <source>Folder containing the VR client (`EMAP-SSN-VR.exe`). Relative paths start in opt_vr.</source>
        <translation type="unfinished">存放 VR 客户端（`EMAP-SSN-VR.exe`）的文件夹。相对路径从 opt_vr 开始。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>`install_vr.bat` installs the client in `player/`.</source>
        <translation type="unfinished">`install_vr.bat` 会把客户端安装到 `player/` 中。</translation>
    </message>
    <message>
        <location line="+3"/>
        <source>Local address where the Python viewer listens for the VR client.</source>
        <translation type="unfinished">Python 查看器监听 VR 客户端连接的本地地址。</translation>
    </message>
    <message>
        <location line="+1"/>
        <location line="+4"/>
        <source>Save &amp; Run passes it to the client it starts.</source>
        <translation type="unfinished">“保存并运行”会把它传给所启动的客户端。</translation>
    </message>
    <message>
        <location line="-1"/>
        <source>TCP port where the Python viewer listens for the VR client (`1–65535`).</source>
        <translation type="unfinished">Python 查看器监听 VR 客户端连接的 TCP 端口（`1–65535`）。</translation>
    </message>
    <message>
        <location line="+4"/>
        <source>Limits how many edges are sent to the VR client.</source>
        <translation type="unfinished">限制发送给 VR 客户端的边（edge）数量。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Reducing the rendered edges can improve VR performance.</source>
        <translation type="unfinished">减少绘制的边可以提高 VR 性能。</translation>
    </message>
    <message>
        <location line="+2"/>
        <source>Caps the edges sent to the VR client at Max Edges.</source>
        <translation type="unfinished">发送给 VR 客户端的边不超过“最大边数”。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Sends all retained edges.</source>
        <translation type="unfinished">发送所有保留的边。</translation>
    </message>
    <message>
        <location line="+4"/>
        <source>Maximum number of edges sent to the VR client when Limit Rendered Edges is ON.</source>
        <translation type="unfinished">开启“限制绘制的边”时，发送给 VR 客户端的最大边数。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Above this limit, the viewer samples edges with a preference for weaker connections. Zero sends no edges.</source>
        <translation type="unfinished">超过此上限时，查看器会抽样选取边，并优先选择较弱的连接。设为 0 则不发送任何边。</translation>
    </message>
    <message>
        <location line="+3"/>
        <source>Spacing between the nodes in the headset; `1.0` keeps the layout&apos;s own spacing.</source>
        <translation type="unfinished">头显中节点（node）之间的间距；`1.0` 保持布局本身的间距。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>The VR viewer starts at this value, and the two-hand gesture in the headset changes it during a session.</source>
        <translation type="unfinished">VR 查看器从此值开始，在会话中可用头显里的双手手势调整。</translation>
    </message>
    <message>
        <location line="+3"/>
        <source>Whether the Python viewer quits with the VR client.</source>
        <translation type="unfinished">Python 查看器是否随 VR 客户端一起退出。</translation>
    </message>
    <message>
        <location line="+2"/>
        <source>Closes the Python viewer when the VR client closes.</source>
        <translation type="unfinished">VR 客户端关闭后也关闭 Python 查看器。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Keeps the viewer and its command console running for debugging.</source>
        <translation type="unfinished">查看器及其命令控制台会继续运行，便于调试。</translation>
    </message>
    <message>
        <location line="+142"/>
        <source>3D workspace cache folder for the selected sequence set, network, and layout method.</source>
        <translation type="unfinished">所选序列集、网络和布局方法对应的三维工作区缓存文件夹。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Highlighted in the theme color when the workspace folder exists; click to open it. Greyed out until a layout is generated.</source>
        <translation type="unfinished">工作区文件夹存在时以主题色高亮显示，点击即可打开；在生成布局前呈灰显不可用状态。</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>Selects a pre-computed 3D layout coordinate cache file (`.h5`) from the workspace cache folder.</source>
        <translation type="unfinished">从工作区缓存文件夹中选择预先计算的三维布局坐标缓存文件（`.h5`）。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Choosing an existing cache auto-fills the parameters below and on Simulation &amp; Physics; editing any parameter marks it with an override indicator.</source>
        <translation type="unfinished">选择已有缓存会自动填充下方及“模拟与物理”选项卡中的参数；修改任意参数时，其旁会显示覆盖提示图标。</translation>
    </message>
    <message>
        <location line="+4"/>
        <source>Only editable when Selected Cache File is set to `{entry}`.</source>
        <translation type="unfinished">仅当“所选缓存文件”设为 `{entry}` 时可编辑。</translation>
    </message>
    <message>
        <location line="+32"/>
        <source>Applies to unmodified and default-reset nodes before custom cluster or metadata coloring is applied.</source>
        <translation type="unfinished">在应用按簇或元数据的自定义着色之前，应用于未修改及重置为默认的节点。</translation>
    </message>
    <message>
        <location line="+1159"/>
        <source>Compatible Folder: {folder}</source>
        <translation type="unfinished">兼容文件夹：{folder}</translation>
    </message>
    <message>
        <location line="+371"/>
        <source>Selected Cache File:</source>
        <translation type="unfinished">所选缓存文件：</translation>
    </message>
    <message>
        <source>New Layout</source>
        <translation type="obsolete">新建布局</translation>
    </message>
    <message>
        <source>ON</source>
        <translation type="obsolete">开启</translation>
    </message>
    <message>
        <source>OFF</source>
        <translation type="obsolete">关闭</translation>
    </message>
    <message>
        <location line="-1092"/>
        <location line="+23"/>
        <location line="+22"/>
        <source>Overridden from cache (saved: {value})</source>
        <translation type="unfinished">已覆盖缓存设置（已保存：{value}）</translation>
    </message>
    <message>
        <location line="-31"/>
        <source>Top Edge %: {value}%</source>
        <translation type="unfinished">保留高分边 %：{value}%</translation>
    </message>
    <message>
        <location line="+4"/>
        <source>Similarity Threshold: {value}</source>
        <translation type="unfinished">相似性阈值：{value}</translation>
    </message>
    <message>
        <location line="+22"/>
        <source>Step Size: {value}</source>
        <translation type="unfinished">步长：{value}</translation>
    </message>
    <message>
        <location line="+146"/>
        <source>Open 3D Workspace Cache Folder
Folder: {folder}
Path: {path}
Cached layouts: {count}</source>
        <translation type="unfinished">打开三维工作区缓存文件夹
文件夹：{folder}
路径：{path}
已缓存布局：{count}</translation>
    </message>
    <message>
        <location line="+10"/>
        <source>3D Workspace Cache Folder (not created yet)
Folder: {folder}
Path: {path}
A new 3D workspace folder will be created when generating a layout.</source>
        <translation type="unfinished">三维工作区缓存文件夹（尚未创建）
文件夹：{folder}
路径：{path}
生成布局时将创建新的三维工作区文件夹。</translation>
    </message>
    <message>
        <location line="+8"/>
        <location line="+792"/>
        <source>Open 3D Workspace Cache Folder</source>
        <translation type="unfinished">打开三维工作区缓存文件夹</translation>
    </message>
    <message>
        <source>Method:</source>
        <translation type="obsolete">方法：</translation>
    </message>
    <message>
        <location line="+79"/>
        <source>Open Saved Layouts Folder</source>
        <translation type="unfinished">打开已保存布局文件夹</translation>
    </message>
    <message>
        <source>Inputs &amp;&amp; Layout</source>
        <translation type="obsolete">输入与布局</translation>
    </message>
    <message>
        <source>Layout settings can only be exported for New Layout.</source>
        <translation type="obsolete">仅在选择“新建布局”时才能导出布局设置。</translation>
    </message>
    <message>
        <source>Selects a pre-computed 3D layout coordinate cache file (`.h5`) from the cache directory.</source>
        <translation type="obsolete">从缓存目录中选择预先计算的三维布局坐标缓存文件（`.h5`）。</translation>
    </message>
    <message>
        <location line="-1519"/>
        <source>Can be specified as a standard color name or hex code (e.g. `grey`, `#333333`).</source>
        <translation type="unfinished">可指定为标准颜色名称或十六进制代码（如 `grey`、`#333333`）。</translation>
    </message>
    <message>
        <source>Serves as the default background color before custom cluster or metadata coloring is applied.</source>
        <translation type="obsolete">在应用按簇或元数据的自定义着色之前作为默认颜色。</translation>
    </message>
    <message>
        <location line="+11"/>
        <source>Provides high-contrast interactive visual feedback in the viewer.</source>
        <translation type="unfinished">在查看器中提供高对比度的交互视觉反馈。</translation>
    </message>
    <message>
        <location line="+12"/>
        <source>Lighter or neutral colors reduce edge dominance in dense network clusters.</source>
        <translation type="unfinished">较浅或中性的颜色可减弱边在密集簇中的视觉主导。</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>Provides visual contrast to cleanly separate adjacent and overlapping nodes.</source>
        <translation type="unfinished">提供视觉对比，清晰地区分相邻和重叠的节点。</translation>
    </message>
    <message>
        <location line="+113"/>
        <source>Directory where calculated 3D layout coordinate files and network metadata (`.h5`) are saved and loaded.</source>
        <translation type="unfinished">保存和加载计算得到的三维布局坐标文件及网络元数据（`.h5`）的目录。</translation>
    </message>
    <message>
        <source>Maintains consistent network connectivity and density without manually tuning raw score cutoffs (overrides threshold).</source>
        <translation type="obsolete">无需手动调整原始得分阈值即可保持一致的网络连通性和密度（优先于阈值）。</translation>
    </message>
    <message>
        <location line="-53"/>
        <source>Shape of the volume that disconnected components are packed into around the largest one: a cube for Square, a ball for Circle.</source>
        <translation type="unfinished">围绕最大分量排布其他互不相连的分量时所用空间的形状：“正方形”为立方体，“圆形”为球体。</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Components never land inside another one&apos;s enclosed space or in its narrow gaps.</source>
        <translation type="unfinished">任何分量都不会被放入另一分量围成的空间或其狭窄缝隙中。</translation>
    </message>
    <message>
        <location line="+7"/>
        <source>How the 3D coordinates are computed: SSN simulates physics, while UMAP and PaCMAP compute them directly from each node&apos;s strongest edges.</source>
        <translation type="unfinished">三维坐标的计算方式：SSN 模拟物理过程，而 UMAP 和 PaCMAP 直接根据每个节点最强的边计算坐标。</translation>
    </message>
    <message>
        <source>UMAP Min Distance:</source>
        <translation type="obsolete">UMAP 最小距离：</translation>
    </message>
    <message>
        <source>Clear</source>
        <translation type="obsolete">清除</translation>
    </message>
    <message>
        <source>Unset Top Edge % to use Similarity Threshold when Layout Method is SSN.</source>
        <translation type="obsolete">布局方法为 SSN 时，清空“保留高分边 %”即可使用“相似性阈值”。</translation>
    </message>
    <message>
        <source>Uses a manifold method (UMAP or PaCMAP, chosen by Layout Method) to compute the 3D coordinates directly from each node&apos;s strongest edges, instead of simulating physics.</source>
        <translation type="obsolete">使用流形方法（UMAP 或 PaCMAP，由“布局方法”选择），直接根据每个节点最强的边计算三维坐标，而不是模拟物理过程。</translation>
    </message>
    <message>
        <source>Uses UMAP manifold learning to compute 3D coordinates directly from sequence distances.</source>
        <translation type="obsolete">使用 UMAP 流形学习直接根据序列距离计算三维坐标。</translation>
    </message>
    <message>
        <location line="+2732"/>
        <source>Quit with VR Client:</source>
        <translation type="unfinished">随 VR 客户端退出：</translation>
    </message>
    <message>
        <location line="+53"/>
        <source>Browse</source>
        <translation type="unfinished">浏览</translation>
    </message>
    <message>
        <location line="+8"/>
        <source>VR Client Build Directory</source>
        <translation type="unfinished">VR 客户端构建目录</translation>
    </message>
    <message>
        <location line="+20"/>
        <source>VR Client Build:</source>
        <translation type="unfinished">VR 客户端构建：</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>VR Client Host:</source>
        <translation type="unfinished">VR 客户端主机：</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>VR Client Port:</source>
        <translation type="unfinished">VR 客户端端口：</translation>
    </message>
    <message>
        <location line="+20"/>
        <source>Limit Rendered Edges:</source>
        <translation type="unfinished">限制绘制的边：</translation>
    </message>
    <message>
        <location line="+5"/>
        <source>Max Edges:</source>
        <translation type="unfinished">最大边数：</translation>
    </message>
    <message>
        <location line="+4"/>
        <source>Distance Scale:</source>
        <translation type="unfinished">距离缩放：</translation>
    </message>
</context>
<context>
    <name>Message</name>
    <message>
        <location line="-6543"/>
        <source>No VR client is installed in this folder (vr_client.json is missing or unreadable). Save &amp; Run downloads the pinned release into player/, as install_vr.bat does; or choose the folder that holds EMAP-SSN-VR.exe.</source>
        <extracomment>The taskbar identity of this window and its process, which is not the ID of any shortcut, as the main program&apos;s (desktop.Desktop_App.APP_USER_MODEL_IDS says why), and not Config&apos;s, so the two windows group apart. The launcher sets the same ID for its process (Desktop_Launcher_VR.VR_CONFIG_APP_USER_MODEL_ID); tests keep them in step. What EMAP-SSN.exe is asked for to start this window, and the batch file it falls back to (which takes no word). VR Config&apos;s own texts are in opt_vr&apos;s catalog, emapssn_vr; the texts it shares with the desktop Config come from the main catalog. The window and taskbar icon is opt_vr&apos;s own logo, the parent&apos;s Config logo with a VR headset. The parent&apos;s Config logo stands in if it is missing. The VR client connection tooltip. The viewer passes VR Client Host and Port to the client it launches, so the two ends always agree; the endpoint recorded in the build is only where a client started by hand dials. The notes are Messages: str() is English, and the window shows display_text().</extracomment>
        <translation type="unfinished">此文件夹中没有安装 VR 客户端（vr_client.json 不存在或无法读取）。“保存并运行”会像 install_vr.bat 一样把指定版本下载到 player/ 中；也可以选择存放 EMAP-SSN-VR.exe 的文件夹。</translation>
    </message>
    <message>
        <location line="+10"/>
        <source>This folder holds an executable but no vr_client.json, so it is not an EMAP-SSN-VR client release (a Unity-era build, for example). Save &amp; Run starts it as it is and installs nothing. Choose player to use the pinned client, which install_vr.bat and Save &amp; Run install there.</source>
        <extracomment>The chosen folder holds an executable but no vr_client.json, so it is no EMAP-SSN-VR client release - typically a Unity-era build a saved profile still names. Save &amp; Run starts it as it is and installs nothing, so the download promise of BRIDGE_NOTE_MISSING would be wrong here.</extracomment>
        <translation type="unfinished">此文件夹中有可执行文件，但没有 vr_client.json，因此不是 EMAP-SSN-VR 客户端的发布版本（例如 Unity 时期的构建）。“保存并运行”会原样启动它，不安装任何内容。请选择 player 以使用指定版本的客户端，install_vr.bat 和“保存并运行”都会把它安装在那里。</translation>
    </message>
    <message>
        <location line="+33"/>
        <source>Save &amp; Run starts this VR client dialling {host}:{port}.</source>
        <extracomment>The settings of VR&apos;s own tips (ConfigGUI._vr_control_tips).</extracomment>
        <translation type="unfinished">“保存并运行”会启动此 VR 客户端，连接 {host}:{port}。</translation>
    </message>
    <message>
        <location line="+2"/>
        <source>Started by hand, it dials its default {host}:{port} instead.</source>
        <translation type="unfinished">如果手动启动，它会改为连接默认的 {host}:{port}。</translation>
    </message>
    <message>
        <source>The VR viewer has no Console window: everything it prints is in this terminal, and the log file {path} keeps every line of the session.</source>
        <translation type="obsolete">VR 查看器没有控制台窗口：它打印的所有内容都在此终端中，日志文件 {path} 保存了会话的每一行。</translation>
    </message>
    <message>
        <source>The VR viewer has no Console window: everything it prints is in this terminal.</source>
        <translation type="obsolete">VR 查看器没有控制台窗口：它打印的所有内容都在此终端中。</translation>
    </message>
</context>
<context>
    <name>Splash</name>
    <message>
        <location filename="../../../bin/Desktop_Launcher_VR.py" line="+89"/>
        <source>VR Configuration</source>
        <translation type="unfinished">VR 配置</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>Checking VR hardware…</source>
        <translation type="unfinished">正在检查 VR 硬件…</translation>
    </message>
    <message>
        <location line="+1"/>
        <source>EMAP-SSN VR Configuration will still open, but a headset may not work on this machine.</source>
        <translation type="unfinished">EMAP-SSN VR 配置仍会打开，但头显在这台电脑上可能无法使用。</translation>
    </message>
</context>
</TS>
