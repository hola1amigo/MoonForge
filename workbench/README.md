# 工作台手册

[返回快速开始](../README.md) · [命令入口](trial.py) · [控制工程解析](project.py) · [取点与曲率](desk/inspect_head.py) · [旋转检查](desk/orbit.py)

## 一轮怎么做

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

后壁完全陷在眼球里时，后半球相交对也可能是零。要同时核对距离与相交结果。最小采样值不等于曲面间三维最短距离，前方睑缘与虹膜需另测。读取失败时先核对眼球中心、+Y 深度方向及头部截取范围。参见[测量代码](desk/socket_gap.py)与[眼窝形态键示例](edits/socket_room.py)。形态键仅适用示例脚本指定的面组和布线。

## 接入自己的模型

1. 在另一份干净工作目录中准备模型副本，头部为带相对形态键的网格 `Head`。控制属性用对象上的浮点数和明确的上下限，通过驱动器连接形态键。基础取点和精简旋转需要独立的网格 `Eye.L`、`Eye.R`。
2. 使用米制尺寸、Z 轴向上、正面朝 −Y。准备无偏移正交相机 `front`、`angle`、`left` 和 Cycles 灯光。示例坐标与相机见 [quickstart.py](../examples/quickstart.py)。按自己的比例校准 FRAMES、REGIONS、剖面窗和旋转页预设。注册坐标为 `(1430x, 1430y+303.5, 394.5−1430z)`。
3. 将初始副本保存为 `versions/v01/MoonForge_v01.blend`。仅首次为已检查的干净来源创建 `review/v01_sha256.json`，内容为以项目相对路径为键、文件 SHA-256 小写十六进制为值的 JSON 对象，示意见练习脚本末尾。用 `--status` 核对。此后不要覆盖初始版本或重写旧校验值。
4. [edits](edits) 中是针对特定人脸拓扑的实现示例。先读脚本开头的条件和引用的对象。完整旋转要求牙齿、口腔、虹膜、眉带、睫毛和眼线。发型显隐使用集合编号。参考文件名和机位登记见 [study.html](study.html)。这些资源均须自行提供。

## 本地版本与依赖

正式工程用 `--publish vNN` 接收连续编号的已验证候选。它要求候选目录有工程、checks.json、曲面、旋转、眉背数据和各机位图，另有 review 下的对照页。应先重开副本并实际检查驱动、穿插、回退和原工程摘要。查看 [publish](project.py) 的输入约定。这个命令只切换本地版本。练习不需要它。

Windows 启动器先看 MOONFORGE_PYTHON，再尝试本机 Codex Python 和 PATH。安装依赖时务必选同一解释器。Blender 路径依次查 MOONFORGE_BLENDER、workbench/blender.local 的单行路径、PATH。首次使用先跑独立练习，再测试常驻会话。后台桥使用上游 0.4.1 的队列接口，升级后需要重测。请勿将本地桥暴露到公网。
