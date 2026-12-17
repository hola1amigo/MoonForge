# 工作台手册

[按症状诊断](diagnosis.md) · [按部位查知识库](knowledge.md) · [直接查筛查命令](quick.md) · [边用边改进工作台](../skills/moonforge/SKILL.md#边用边改进工作台)

[返回快速开始](../README.md) · [命令入口](trial.py) · [控制工程解析](project.py) · [取点与曲率](desk/inspect_head.py) · [旋转检查](desk/orbit.py)

## 快速预检与候选排行

[筛查命令、保护区与设备选择](quick.md) · [诊断手册](diagnosis.md) · [部位知识库](knowledge.md)

只检查基准用 `diagnose`，需要三视图用 `preview`，多组参数用 `sweep`。完整角色的快速筛查需要匹配的标定和网格。

## 分区检查

在对照页的「仰视 20° · 下颌曲面」切换颏底深度、两侧转折和局部曲率。数据来自两版同机位网格，需同时保留两份 `orbit.bin`。每侧取 25 条纵截面，统计仰视投影折返。这个数只描述选定截面，不能替代对饱满度、面部轮廓或网格自交的判断。灰模的 `light` 可选 `rake` 和 `rake_left`，转动光源后再核对真实起伏。

在项目根目录运行 `& $env:MOONFORGE_BLENDER -b --factory-startup --disable-autoexec --python-exit-code 1 -P scripts/check_strain.py --`。先将环境变量指向 Blender 可执行文件。脚本需要同拓扑父版和当前版、姿态检查记录与完整角色控制器。它对比各姿态的边长与本版静止边长之比，在 `workbench/trials` 另存报告。独立练习不含这些数据。

完整角色工程可以在 host Python 环境使用 NumPy 和 Pillow 运行 `workbench/start.ps1 --screen`，默认比较最新版本和父版。保留各版本 orbit.bin、校验清单和标定后的正侧图。工具依赖特定参考坐标和头部拓扑，独立练习不带这些资源。换资产时先调整 [regions.py](regions.py) 的空间范围和 [screen.py](screen.py) 的网格、机位与阈值。

在同一会话用 `{"action":"screen","focus":["nose_base"]}` 筛查当前 Head 的快照。review 标出局部轮廓差和多方向浅凹，regressions 标出相较基准加重的项目，motion.outside 统计指定区域外移动超过 0.05 mm 的点。分区重叠，不能相加。笔刷命令使用单个 `"focus":"nose_base"` 时在执行前检查折线路径和镜像范围。命名修形脚本需要另做事后复核。筛查仅用于选稿，保留换光、转面和完整工程检查。

## 一轮怎么做

每稿在固定角度之外加一组仰俯检查。`render` 支持 `pitch` 从 −80° 到 80°，默认 0°，负值仰视，正值俯视，和 `yaw` 共用取景中心。下面的命令从斜下方检查灰模。没有标定过的角度只看形体与遮挡。

```json
{"action":"render","area":"face","yaw":42,"pitch":-20,"clay":true,"width":632,"samples":9}
```

对齐过三视图的项目在完整 study 和发布首页可用「动态叠图与差异热力图」。每轮在整脸和局部播放模型到参考再返回，拖动滑块看中间帧，查看透明通道排查穿透背景的缝隙。色差包含光照、遮挡和妆色，结构还需灰模和截面核对。配图需符合 project.py 的参考路径和正交标定，换资产时先重标。无配套参考的独立示例不显示该面板。

完整 study 对带 BrowBlinkFit 的示例拓扑生成 jaw.scan，配套对照页会提示下颌宽度、嘴角外侧、颊部至颌缘的凹陷和正面唇色高度。前面三项来自实际网格，唇色只供目测。换模型先重标 desk/sections.py 的投影、区域、尺度、参考宽度及 comparison.html 中的阈值。复看时用同机位灰模换光，确认凹陷是否也出现在网格上。点「圈出问题」可在叠图与参考上同步圈注并导出双图。

以「下缘不顺」为例。把问题限定在眼睛下方到下缘之间，先留住眼距和头顶轮廓。正视检查左右节奏，斜视看体积，侧视看前后衔接。若暗部随光移动，先复核法线与材质。若同一处反射条纹折断，轮廓或剖面也有转折，再试局部修形。

| 目的 | 操作 | 看什么 |
| --- | --- | --- |
| 建立基准 | `--status` 后进入默认会话 | 版本、verified、文件摘要、无效驱动 |
| 隔离光影 | 固定 yaw，分别用 studio 和 rake | 阴影边界是否跟随光源 |
| 确认落点 | preview、pick、orbit | 先命中头部，避免打在眼球上 |
| 试一笔 | 默认预检，再显式执行 | 影响顶点、最大位移、翻面、塌陷、自交 |
| 选择力度 | set 试 0、0.5、1 | 改动是否影响邻区，旋转时是否顺滑 |
| 收尾 | checkpoint 或 discard，最后 quit | 回退结果和原工程文件摘要 |

## 跑通可回退的笔刷

完成首页练习并安装本地桥接依赖。用 `& .\workbench\start.ps1` 进入会话。工作台会校验来源、复制到独立的 `workbench/trials/` 子目录，再启动一个后台 Blender 进程。每行命令共用同一个进程。可以用 `--live` 打开独立窗口，仍操作临时副本。

```jsonl
{"action":"status"}
{"action":"preview"}
{"action":"pick","region":"cheek.L"}
{"action":"inflate","region":"cheek.L","radius_mm":9,"height_mm":0.35,"layer":"MF_test"}
```

此时只完成预检。确认 `affected` 大于 0，`quality` 中 `flipped_faces`、`collapsed_faces`、`self_intersections` 都为 0，再用相同参数执行。检查异常就缩小改动或换位置。

```jsonl
{"action":"inflate","region":"cheek.L","radius_mm":9,"height_mm":0.35,"layer":"MF_test","dry_run":false}
{"action":"set","layer":"MF_test","value":0.5}
{"action":"quick","area":"face","yaw":22.5}
{"action":"checkpoint"}
{"action":"discard","layer":"MF_test"}
{"action":"reset"}
```

输入 `quit`。检查该目录中的编号工程和 `result.json`。撤回全部改动后应看到 `restored_to_initial` 为 true，它核对头部形态键与求值坐标。仅设置 pose 后想保留姿态，退出前要单独 checkpoint。reset 仅恢复控制值。已有笔刷层需用 discard 撤销。保留了建模改动时，退出可能生成 working.blend。

## 从练习到人物

- **灰模与局部视图**　preview 输出三个固定正交视图、曲率和取点页。quick 用法线快速着色。render 使用场景相机与 Cycles，可传 `clay:true`、`light:"rake"` 和 `yaw:90`。局部区域见 [FRAMES](project.py)。笔刷半径和位移以毫米计，数值小步试。
- **连续旋转**　练习用 `{"action":"orbit","basic":true}`，仅导出头和眼球。完整模式用 `{"action":"orbit"}`。完整工程支持眉背间隙、毛发分层和曲面检查。位移使用相同三角索引和当前法线，缺基准时不作比较。曲率和法线夹角受网格疏密影响。
- **参考叠图**　先统一焦距或正交比例，再对齐眼睛高度、鼻尖和下巴。保留独立地标检验误差。实际参考、辅助推测和模型分开展示。缺角度时标出缺口。只有完整工程才使用 study 的 24 组对照和 section 的预设剖面。
- **眼睛与眉睫**　完整工程先用 `{"action":"anchors","parts":["brow","upper","lower"]}` 测量。按控制器实际范围检查眨眼与视线，保持睫毛根随眼睑。看静止、半闭、全闭和左右单眼。[检查脚本](../scripts) 供适配后的工程使用，依赖具体控制器和拓扑。

## 检查上眼睑

当接合或闭眼改变了眼皮体积，在已标定的完整工程中按需运行 `{"action":"lid_curve"}`。用三处截面跟踪九档闭合，结合原模型、候选和间距变化定位原因。[读数与适用范围](quick.md#上眼睑连续性) · [形体与变形判断](diagnosis.md#分清支撑与变形)

## 检查眼窝后壁

在已标定的人物工程中输入 `{"action":"socket_gap"}`。它读取当前姿态，不移动眼球。先看睁眼，再用 pose 切换到半闭、闭眼和单眼，分别运行同一命令。练习模型只有外壳和两颗装饰眼，缺少真实眼窝，不适合这项检查。

每侧以眼球包围盒中心为起点，沿后方中心线、赤道 128 个方向和后半球 1,024 个方向投射相同的射线。输出 L、R 两组数据。

| 字段 | 如何判断 |
| --- | --- |
| axis_mm | 沿中心线从眼球后端到内壁的余量，负数代表穿出 |
| min_mm、negative | 最小径向余量和负值方向数。中心线有空间时仍需查这两项 |
| weakest_direction | 最小余量对应的方向，坐标沿注册图的横向、深度和向下方向 |
| posterior_pair_upper_bound | 相交的头部三角形中触及后半空间的配对数上界。正数时再做局部剖切 |
| all_pairs | 包括前方睑缘在内的相交三角面对数，受布线影响，不能换算成穿入深度 |

后壁完全陷在眼球里时，后半球相交对也可能是零。要同时核对距离与相交结果。最小采样值不等于曲面间三维最短距离。读取失败时先核对眼球中心、+Y 深度方向及头部截取范围。参见[测量代码](desk/socket_gap.py)与[眼窝形态键示例](edits/socket_room.py)。形态键仅适用示例脚本指定的面组和布线。

### 检查眼球前方

`socket_gap` 同时返回每侧眼球前半部的 `front`，以及头部与独立虹膜曲面的相交三角面对数 `iris_pairs`。前方估计要求 Eye.L 与 Eye.R 为已标定的轴对齐椭球，头部与眼球使用同一坐标系。球面改形后须重新检查标定。

| 字段 | 含义 |
| --- | --- |
| `area_mm2` | 重心落在前半椭球内的头部三角形面积总和，单位 mm² |
| `over_half_mm2` | 其中沿球心方向穿入超过 0.5 mm 的面积。阈值用于观察较深区域 |
| `peak_mm` | 这些三角形重心到椭球面的最大径向穿入深度，单位 mm |
| `bands` | 注册坐标的水平绝对值小于 35 为鼻侧，大于 68 为颞侧，中段按球心水平线分上下。分区固定，不能据此认定某个三角形属于哪侧眼皮 |

重心法是离散估计，眼角局部仍需看剖面。相交对数受三角形密度和交线位置影响。用同一模型、相同姿态切换控制量，对照穿入深度、角膜外形和眼裂可见范围。[内面修形示例](edits/lid_lining.py)需要中性姿态、原始面组和已调整的后壁。它分别采样睁眼、半闭和闭眼，以单眼或双眼眨眼量驱动修形。换角色要重新标定球心、半径、虹膜范围和内外表面距离。

## 接入自己的模型

1. 在另一份干净工作目录中准备模型副本，头部为带相对形态键的网格 `Head`。控制属性用对象上的浮点数和明确的上下限，通过驱动器连接形态键。基础取点和精简旋转需要独立的网格 `Eye.L`、`Eye.R`。
2. 使用米制尺寸、Z 轴向上、正面朝 −Y。准备无偏移正交相机 `front`、`angle`、`left` 和 Cycles 灯光。示例坐标与相机见 [quickstart.py](../examples/quickstart.py)。按自己的比例校准 FRAMES、REGIONS、剖面窗和旋转页预设。注册坐标为 `(1430x, 1430y+303.5, 394.5−1430z)`。
3. 将初始副本保存为 `versions/v01/MoonForge_v01.blend`。仅首次为已检查的干净来源创建 `review/v01_sha256.json`，内容为以项目相对路径为键、文件 SHA-256 小写十六进制为值的 JSON 对象，示意见练习脚本末尾。用 `--status` 核对。此后不要覆盖初始版本或重写旧校验值。
4. [edits](edits) 中是针对特定人脸拓扑的实现示例。先读脚本开头的条件和引用的对象。完整旋转要求牙齿、口腔、虹膜、眉带、睫毛和眼线。发型显隐使用集合编号。参考文件名和机位登记见 [study.html](study.html)。这些资源均须自行提供。

## 本地版本与依赖

正式工程用 `--publish vNN` 接收连续编号的已验证候选。它要求候选目录有工程、checks.json、曲面、旋转、眉背数据和各机位图，另有 review 下的对照页。应先重开副本并实际检查驱动、穿插、回退和原工程摘要。查看 [publish](project.py) 的输入约定。这个命令只切换本地版本。练习不需要它。

Windows 启动器先看 MOONFORGE_PYTHON，再尝试本机 Codex Python 和 PATH。安装依赖时务必选同一解释器。Blender 路径依次查 MOONFORGE_BLENDER、workbench/blender.local 的单行路径、PATH。首次使用先跑独立练习，再测试常驻会话。后台桥使用上游 0.4.1 的队列接口，升级后需要重测。请勿将本地桥暴露到公网。
