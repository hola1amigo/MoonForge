# MoonForge 🌙

**用 Blender 验证一次小改动。** 从一处看起来不自然的阴影开始，换光、旋转，找出曲面上的问题，再用一个能归零的形态键试改。最后用同一组镜头重拍，确认哪些地方真的变了。

仓库包含本地工作台、[部位知识库](workbench/knowledge.md)、[诊断手册](workbench/diagnosis.md)、[筛查命令](workbench/quick.md)、可选的 Codex Skill 和一个从零生成的练习。无需下载角色工程，也无需模型 API 密钥。

## 第一次用，先试这个

在 Windows 上用 Blender 5.2.2 和 Python 3.12 验证。下载 [ZIP](https://github.com/hola1amigo/MoonForge/archive/refs/heads/main.zip) 并解压，或运行 `git clone https://github.com/hola1amigo/MoonForge.git`。在包含本文件的目录打开 PowerShell。

只做练习时只需 Blender。已将 Blender 加入 PATH 时直接运行下面的命令。否则把第一行等号右侧改成自己的 blender.exe 路径。

```powershell
$env:MOONFORGE_BLENDER = (Get-Command blender.exe).Source
& $env:MOONFORGE_BLENDER -b --factory-startup --disable-autoexec --python-exit-code 1 -P .\examples\quickstart.py
Invoke-Item .\review\v01.html
```

有 Python 时，第二行也可以简写成 `& .\workbench\start.ps1 --demo`。练习只在新目录初始化一次，遇到已有的 `versions/` 或 `review/` 就停止。下次直接打开生成的页面。

### 在页面里看什么

1. **看原始凹痕。** 先看上排正面，再看 55°。两边的阴影深浅不同，不能据此认定一侧凹得更深。
2. **看改动影响。** 下排使用同样的光和镜头，只把 `Head.Soften` 从 0 调至 1。对比眼睛、头顶和下缘。这个练习预先建好了目标曲面，便于检验回退。
3. **自己转一下。** 在下方展开三维视图，切到「反射条纹」观察过渡，切到「版本位移」定位改过的范围。支持 WebGL 2 的浏览器可直接离线查看，四张对照图和网格都嵌在同一页。

脚本会保存并重开练习工程，检测头部自交，再把控制值归零，比较所有网格的坐标与变换摘要。终端出现 `MOONFORGE DEMO OK` 代表这些检查通过。练习场景留在 `versions/v01/MoonForge_v01.blend`。

## 亲手试一笔

要用连续会话，先安装本地桥接依赖。以下命令使用同一个 Python 安装依赖和启动工作台。请用 64 位 Python 3.12，在项目根目录执行。

```powershell
$env:MOONFORGE_PYTHON = (Get-Command python.exe).Source
& $env:MOONFORGE_PYTHON -m pip install --target .\workbench\packages -r .\requirements.txt
& .\workbench\start.ps1 --status
& .\workbench\start.ps1
```

看到 `READY` 后，每次输入一行，等下一次 `READY` 再继续。先调至一半，换光观察，再归零。

```jsonl
{"action":"pose","values":{"Head.Soften":0.5}}
{"action":"render","yaw":55,"light":"rake","width":512,"samples":8}
{"action":"orbit","basic":true}
{"action":"reset"}
```

终端会输出图片和交互页面路径。输入 `quit` 退出。下一步可以按[工作台手册](workbench/README.md)试取点、预检、落笔、撤销和另存。

## 和 Codex 一起做

将 [skills/moonforge](skills/moonforge/SKILL.md) 整个目录复制到个人的 `~/.agents/skills/` 下。若已有一份已启用的同名 Skill，更新原位置即可。进入仓库后可以直接说「用 MoonForge 检查这个头模」，或在新会话明确指定 Skill。

> $moonforge 先核对当前版本。在相同机位与侧光下对比 Head.Soften 的 0、0.5 和 1。给我看正面与斜面，指出改动范围，再回到 0 验证。保留原始工程。

Skill 负责组织观察、操作和复验。工作台启动独立 Blender 副本，不接管已打开的窗口。工程文件、参考素材和试验记录保存在本机。公开仓库只分发工具、说明和练习代码。

## 换成自己的模型

先读[接入条件和限制](workbench/README.md#接入自己的模型)。练习支持控制值、笔刷、灰模、精简旋转和检查点。眉睫跟随、眨眼、参考套准和正式发布依赖特定布线、对象命名与相机标定，不能直接套在任意人物上。

连续会话使用 [blender-mcp-server 0.4.1](https://github.com/djeada/blender-mcp-server/tree/8fbb898420d010917632934f7ea3d6b216e8a4d5) 的桥接和雕刻工具，以及 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。依赖单独安装，保留各自许可。只运行可信的本地工程和脚本。
