# Code2Games

Code2Games 提供游戏场景生成后端，负责场景理解、资产生成与复用、空间放置、装配和导出。下游可选择 Blender 渲染或游戏引擎适配器。角色控制、任务和计分属于可选的运行时示例。

[场景评测、失败案例与改进日志](docs/scene_improvement_log.zh-CN.md)

## 导出通用静态场景

已有 Blender 场景时，只需 Python 标准库和能打开该文件的 Blender。独立导出不需要任务规则、出生点、NPC、模型接口或游戏引擎。每次指定一个新输出目录。

```bash
python3 scripts/export_scene.py --scene /path/to/world.blend \
  --blender /path/to/blender --output output/world_package
```

已有第 9 阶段的装配结果时，可同时保留实例与网格的映射。输入目录需要包含 `staged_scene.blend` 和 `asset_placement/asset_placement_report.json`。

```bash
python3 scripts/export_scene.py --stage output/game_staging/my_demo \
  --blender /path/to/blender --output output/assembled_package
```

从原有生成流程开始时，在 `scripts/run_codex_pipeline.py run` 命令中加入 `--scene-output output/assembled_package`。该模式沿用前九阶段的规划、生成和放置逻辑，装配后结束。省略此参数仍默认执行十二阶段。

- `world.glb` 为静态网格和内嵌材质，可由支持 glTF 2.0 的工具读取。只导出可渲染的几何，不包含相机、灯光、蒙皮或动画。部分 Blender 程序化材质使用视口颜色近似。
- `scene.json` 使用 `code2games.scene/1`，坐标为右手系、米、Y 向上。Blender 的 `[x, y, z]` 对应 `[x, z, -y]`。实例的 `position_m` 是放置锚点，GLB 已包含世界变换，无需再次平移。
- `instances[].nodes` 指向该 GLB 内的网格节点索引。逻辑锚点可没有网格。独立 `--scene` 模式没有放置记录，所以实例列表为空。重排 GLB 节点后需要同步更新索引。

## 功能概览

输入以下内容后，系统可以自动完成：

- 分析 Blender 场景和默认相机视角；
- 根据自然语言描述生成游戏规则和玩法目标；
- 在场景中提取可用位置并规划资产摆放；
- 生成或复用游戏资产，并将资产导入 Blender；
- 导入带动画的人形 NPC；
- 生成游戏路径、角色运动和跟随相机；
- 输出最终的 Blender 游戏世界文件和 gameplay 视频。

## 可选示例：Godot 4 运行时

已有第 9 阶段的装配场景后，可直接生成第一人称项目。需要同一演示目录下的 `staged_scene.blend`、资产计划、GLB、放置报告与规则。以下示例使用本地赵沟桥数据，场景文件未随 Git 发布。使用能读取该场景的 Blender 版本，实测 Blender 4.5.3 和 Godot 4.1。

```bash
.venv/bin/python scripts/run_codex_pipeline.py ir \
  --demo zhaogouqiao_consistency_v2 --blender /path/to/blender \
  --engine godot --game-output output/my_discovery
godot --path output/my_discovery
```

也可以在原有 `run` 命令中加 `--to-stage 9 --engine godot --game-output 新目录`。无需 NPC、预制路线或视频。输出目录必须是新目录。省略引擎选项时保留原有流程。

按 Enter 或移动开始计时，WASD 行走，鼠标转向，看到提示时按 E，R 重开，Esc 释放鼠标，点击重新捕获。角色需落地，交互目标中心须在视野内且相机到中心的射线先命中目标。交互距离取角色到目标世界包围盒的水平距离，到达事件使用三维距离。

### 更换任务

可以直接给已有场景换玩法。下面的指令使用本地规则编译，无需重新生成模型。

```bash
.venv/bin/python scripts/run_codex_pipeline.py ir \
  --demo zhaogouqiao_consistency_v2 --blender /path/to/blender \
  --engine godot --game-output output/my_return \
  --mission-prompt '30秒内先检查宝箱，然后拾取它，返回起点'
godot --path output/my_return
```

[任务规划器](scripts/engines/planning.py) 的选择顺序如下。

1. `--mission` 读取明确的任务 JSON，与 `--mission-prompt` 互斥。
2. `--mission-prompt` 覆盖旧规则。只有一个可见物体、一个出生点且整句符合受支持的中英文句式时，在本地编译检查、拾取和返回。未指定时限则沿用规则时限，默认在最后一步奖励 100 分。其他句式会调用已配置的 rules Agent，向其发送任务文字、规则及实体能力目录，可能产生外部调用费用。
3. 未指定上述参数时，优先读取规则中的 `mission`，其次适配旧版单目标探索规则。旧版适配仅提取部分英文规则，默认距离 0.75 米，未识别分数时为 0。没有匹配的旧规则时，`run --engine godot` 调用 rules Agent，单独的 `ir` 命令则提示显式提供任务。

[组件注册表](scripts/engines/components.py) 当前提供 `Destination`、`Interactable`、`Pickup`。可在规则的放置需求内设置 `"components": ["Destination", "Interactable"]` 禁用拾取。不指定时按是否有实体网格推断可用能力。编译器会拒绝越权动作、未知实体、缺失前置物品和重复拾取。生成的 `mission.json` v2 只包含当前任务用到的组件，请与同版本运行时一起使用。

[Godot 事件总线](scripts/engines/godot/events.gd) 由每个世界独立持有。可用 `world.events.finished.connect(callback)` 订阅结算，回调收到结果和总分。还可订阅重置、开始、物体移除、物品获得、分数变化和步骤完成。订阅者应在世界初始化前连接以接收首次重置。

在上面的构建命令中加 `--mission scripts/engines/return.example.json` 并改用新的输出目录，可将同一场景改为检查、拾取、返回起点的任务。参见 [完整配置](scripts/engines/return.example.json)。

- `time_limit_seconds` 控制整局时间，`steps` 顺序执行。每步 `target` 来自 Game IR 的实例 ID，换场景时需对照实际 ID。
- `action` 支持 `interact`、`pickup` 和 `reach`。前两项需要已装配的实体网格。拾取会隐藏物体并关闭碰撞，到达自动触发。
- `requires` 和 `gives` 分别检查和写入持久到本局结束的物品标记。每步可设置 `label`、`range_m`、`points`。最后一步完成即胜利。重开重置状态。
- [引擎注册入口](scripts/engines/__init__.py) 目前提供 Godot，使用静态场景快照和运行时读取的 GLB。部分程序化材质取视口色，碰撞默认使用三角网格，草叶等装饰按英文名称过滤。尚未实现水域禁行、可动关节、NPC 行为、骑乘控制或 UE5 玩法绑定。

可对两份赵沟桥示例运行真实 Godot 物理和按键测试。第一条针对 100 分的单目标探索，第二条针对上述返回任务。

```bash
godot --headless --fixed-fps 60 --path output/my_discovery --script "$PWD/scripts/engines/check_discovery.gd"
godot --headless --fixed-fps 60 --path output/my_return --script "$PWD/scripts/engines/check_return.gd"
```

## 环境要求

建议使用 Linux 或 macOS，并准备以下软件和服务：

- Python 3.11；
- Blender 4.2 或兼容版本，并确保命令行可以执行 `blender`；
- Hunyuan3D 2.1，用于生成 GLB 资产；
- DashScope 兼容接口，用于当前版本的视觉理解和资产参考图生成；
- 一个已经生成好的 Blender 场景文件（`.blend`），场景中应包含可用的默认相机；
- 一个带骨骼和动画的人形 FBX 文件，用作游戏 NPC。

Blender 自带 `bpy` 和 `mathutils`，不需要也不应使用 pip 单独安装这两个包。

## 安装

```bash
git clone https://github.com/XiaoHeng999/code2game.git
cd code2game

conda create -n code2games python=3.11
conda activate code2games
pip install -r requirements.txt
```

如果不使用 Conda，也可以使用 Python 3.11 的虚拟环境：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Hunyuan3D

Hunyuan3D 支持两种接入方式。

使用 Gradio 服务时：

```bash
export HUNYUAN_BACKEND="gradio"
export HUNYUAN_SERVER="http://127.0.0.1:8080"
```

使用本地 Hunyuan3D 安装时：

```bash
export HUNYUAN_BACKEND="local"
export HUNYUAN3D_REPO="/path/to/Hunyuan3D-2.1"
export HUNYUAN3D_MODEL_PATH="tencent/Hunyuan3D-2.1"
```

Hunyuan3D 本身的 PyTorch、CUDA 和模型依赖需要按照其安装方式单独配置。

## 配置 API 和运行环境

运行前配置 DashScope 和模型信息：

```bash
export DASHSCOPE_API_KEY="your_api_key"
export DASHSCOPE_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"
export CODE2GAMES_VLM_MODEL="qwen3-vl-plus"
```

可选的可执行文件配置：

```bash
export PYTHON_BIN="python"
export BLENDER_BIN="blender"
```

不要把 API Key 直接写入代码或提交到 Git 仓库。

## 准备输入文件

完整流程需要两个输入文件：

```text
scene.blend                    # 已有的 3D 场景，必须存在默认相机
assets/mixamo/mixamo_run.fbx   # 带骨骼和动画的人形 NPC
```

NPC 可以使用 Mixamo 等工具准备。建议下载带皮肤、带动画的 FBX；如果只有静态模型，需要先完成自动绑定和行走/奔跑动画制作。

## 一键运行

完整流程由 `scripts/generate_gaming_world.sh` 驱动：

```bash
bash scripts/generate_gaming_world.sh \
  "/path/to/scene.blend" \
  "Create a third-person monster hunt in a dark forest. Track the creature, defeat it, and claim the trophy." \
  "assets/mixamo/mixamo_run.fbx" \
  "monster_hunt"
```

参数格式：

```text
generate_gaming_world.sh <scene.blend> <game-intent-prompt> <animated-npc.fbx> [game-name]
```

`game-name` 是可选参数，用于隔离不同游戏的输出目录。脚本会自动检查 Blender、Python、输入文件、API Key、模型名称以及 Hunyuan3D 后端配置。

## 按任务难度选择后端

使用 [Python 流水线](scripts/run_codex_pipeline.py) 可以分别切换规划 Agent、参考图和 3D 生成。上面的 Shell 入口仍使用原有 DashScope 流程。Python 入口不指定配置时使用 Codex CLI、Codex 原生图像工具和本地 Hunyuan3D，所有难度都沿用原参数。原生图像工具无法指定或核实底层图像模型。

### 先看路由结果

```bash
python scripts/run_codex_pipeline.py routes \
  --backend-config scripts/backends.example.json \
  --prompt "收集宝箱并解锁出口" \
  --asset-plan output/game_staging/monster_hunt/asset_realization/asset_plan.json
```

将路径换成已有的资产计划。没有计划时省略 `--asset-plan`，命令会尝试读取当前 `--demo` 的计划，找不到时只显示四个规划阶段。预览只读本地文件，无需密钥、GPU 或模型服务。

[示例配置](scripts/backends.example.json) 只启用混元分档，其余候选模型保持未选中。以下推理步数是试验起点，实际速度和质量需要按模型实测。

| 难度 | 资产判断示例 | 示例配置下的 3D 参数 |
|---|---|---|
| simple | 木箱、球体、石块 | hunyuan_fast，15 步 |
| standard | 没有明显特征的道具 | hunyuan3d，30 步 |
| complex | 战马、骑手、精密机械 | hunyuan_detail，40 步 |

[路由器](scripts/backend_router.py) 使用本地规则。规划任务按阶段和用户意图的长度、分支及多阶段关键词分类。每个资产按几何、纹理、运动和精度分别评估。图像难度取几何和纹理的最高档，3D 难度取几何、运动和精度的最高档。判断依据包括角色类型、名称和英文设计提示，复杂特征优先。描述歧义可能导致误判。可在配置的 `assets.<asset_id>.difficulty` 指定难度，其次读取资产计划里的 `difficulty`，最后使用自动分类。指定阶段或资产的后端优先于分档映射，未填写的档位沿用内置默认值。

### 离线生成三个道具

[自适应配置](scripts/backends.adaptive.json) 允许简单资产优先使用本地程序化建模。运行下面的示例只需安装 Python 依赖。示例使用 [资产计划](scripts/props.example.json) 中指定的输出路径，重复运行会更新这些文件。

```bash
python scripts/run_codex_pipeline.py backends --backend-config scripts/backends.adaptive.json
python scripts/run_codex_pipeline.py routes --backend-config scripts/backends.adaptive.json \
  --asset-plan scripts/props.example.json
python scripts/run_codex_pipeline.py run --demo adaptive_props --from-stage 7 --to-stage 8 \
  --python "$(command -v python)" --asset-plan scripts/props.example.json \
  --backend-config scripts/backends.adaptive.json
```

查看 `assets/generated_glb/adaptive_props/` 中的宝箱、金币、石块，以及 `output/game_staging/adaptive_props/pipeline_report/index.html`。仅运行第 7、8 阶段时支持外部计划，无需场景、提示或 NPC。其他资产可能选中 Codex 和 Hunyuan，请先检查 `routes`。只允许本地建模时将 `routes.mesh` 三档都设为 `"procedural"` 或本地库，不匹配时会报错。

**程序化建模** 支持宝箱、木箱、金币、球、石块、圆柱和方盒。模板按资产名称匹配，要求几何、运动、精度均为简单且纹理没有复杂要求。圆柱和方盒需要 `flat_base_policy: "allow"`。输出使用顶点色，按 `expected_size_meters` 指定的 XYZ 尺寸生成静态 GLB，不包含骨骼或贴图。程序化建模和资产库都不需要参考图，预览中的 `image` 为 `null`，图像清单中记为 `not_required`。指定 `--style-reference` 会排除不支持风格迁移的后端。

**候选排序** 可以在各档中配置单个后端名或有序数组。数组中缺少必要网关环境变量的候选会被排除。可用候选按 `质量权重 × 质量评分 − 成本权重 × 成本评分 − 延迟权重 × 延迟评分` 排序，同分按原顺序。权重与评分取 0 至 1，省略的权重为 0，省略的评分为 0.5。默认评分是人工估计值，启用历史统计后会进行调整。可在 `candidates` 中查看得分和排除原因。

### 使用资产库与质量检查

以下是完整的可选配置。将其保存为 JSON 文件，并在同一目录创建 `library.json`。省略 `policy` 时，按数组顺序优先尝试可用的本地库。

```json
{
  "providers": {
    "stock": {"kind": "library", "catalog": "library.json"}
  },
  "routes": {
    "mesh": {
      "simple": ["stock", "procedural", "hunyuan3d"],
      "standard": ["stock", "hunyuan3d"],
      "complex": "hunyuan3d"
    }
  },
  "quality": {
    "min_faces": 12,
    "max_faces": 80000,
    "max_degenerate_fraction": 0.01,
    "require_watertight": false,
    "max_attempts": 2
  }
}
```

`library.json` 只列出允许复用的 GLB，文件路径相对于清单目录。请为输出另选路径，避免覆盖库内素材。

```json
[
  {"name": "Wooden Chest", "aliases": ["宝箱", "treasure chest"], "path": "models/chest.glb"},
  {"name": "Gold Coin", "role": "collectible", "style": "Song", "path": "models/coin.glb"}
]
```

检索使用名称和别名精确匹配，忽略大小写并归一化空格、连字符和下划线。库条目指定的 `role` 需匹配计划的 `asset_role`，计划指定的 `style` 需匹配库条目的风格。按清单顺序选择首个通过检查的文件，未命中再从其他候选中选择。手动指定的资产后端优先且仅尝试该后端。

检索、缓存和新生成网格共用几何检查，包括连续底座检测、三角面数、退化面比例和网格封闭性。新阈值默认不强制。封闭性按导入的索引拓扑判断，UV 接缝等位置的重复顶点可能影响结果。几何检查无法确认语义、美术风格或动画适用性。

`quality.max_attempts` 包含首次执行，默认 1。可读网格未通过质量阈值时，系统按评分尝试剩余的同类输入候选，每个后端最多一次。无图路径只尝试其他无图后端，不会额外调用生图服务。使用参考图的候选可能触发再次推理或付费调用。服务异常、文件损坏和命令失败会报错。查看建模清单的 `attempts`、`quality` 和 `glb_base_check` 了解结果。

### 历史路由、材质、网格与 Game IR

[扩展示例](scripts/backends.extended.json) 在三个道具上启用 SQLite 统计和 Blender 后处理。不指定配置时维持原流程。以下命令假设已激活 Python 环境，并能从 PATH 调用 Blender 4.2。

```bash
python scripts/run_codex_pipeline.py run --demo adaptive_props --from-stage 7 --to-stage 8 \
  --python "$(command -v python)" --blender blender --export-ir \
  --asset-plan scripts/props.example.json --backend-config scripts/backends.extended.json

python scripts/run_codex_pipeline.py routes --asset-plan scripts/props.example.json \
  --backend-config scripts/backends.extended.json
```

**历史统计** 由 `policy.history` 启用，数据库路径相对于配置文件。每次建模尝试记录后端名、难度、耗时与是否通过网格检查。缓存命中不计入样本，后处理和渲染时间也不计入。每次初始化路由器读取一次统计，样本数为 n 时，观测值占 n/(n+4)，其余沿用配置评分。质量采用通过率，延迟采用平均秒数 t/(60+t)，成本仍由配置提供。运行预览中的 `observed` 会显示统计数据。后端名与难度相同的记录会合并，切换模型版本或硬件时可换用新的数据库。

**语义检索** 可将上文的 `stock` 配置改为下方内容。先尝试精确匹配，失败后才调用 [E5 工作程序](scripts/embed_e5.py)。工作程序运行于项目根目录，需在对应 Python 环境中安装 PyTorch 和 Transformers，提前准备本地模型文件或缓存。默认只读本地模型，可在命令数组最后附加模型目录。预览也会执行配置的嵌入命令，请只加载可信配置。

```json
{
  "kind": "library",
  "catalog": "library.json",
  "embedding_command": ["/path/to/python", "scripts/embed_e5.py"],
  "min_similarity": 0.8
}
```

查询使用资产名，候选文本由名称、别名和可选的 `description` 组成。对符合角色和风格约束的条目按余弦相似度降序检查。阈值需根据资产库校准。自定义命令从标准输入读取 JSON 字符串数组，向标准输出返回同顺序的二维向量数组。

**静态道具处理** 也可以在已有 GLB 上单独运行，不调用原建模后端。

```bash
python scripts/run_codex_pipeline.py finish --demo adaptive_props --blender blender \
  --asset-plan scripts/props.example.json --backend-config scripts/finish.example.json
python scripts/run_codex_pipeline.py ir --demo adaptive_props --assets-only \
  --backend-config scripts/finish.example.json
```

- [材质和网格配置](scripts/finish.example.json) 中，`assignments` 和 `mesh` 都按资产 ID 匹配，可用 `*` 指定默认项。每个资产的配置整体覆盖默认项。没有材质分配时保留导入材质，指定材质时替换整个道具的材质和顶点色。
- 材质可指定线性 RGB `color`、`roughness`、`metallic`、`normal_map` 和 `base_color_map`。贴图相对于配置文件，缺少 UV 时自动展开。基础色贴图还可换成已注册的 `texture_provider` 配合 `texture_prompt`，或用 `texture_command` 命令数组。命令读取包含 `asset` 和 PNG 输出路径 `output` 的 JSON。三种贴图来源互斥。生成纹理可能额外计费，`--skip-existing` 只复用原网格，仍会执行配置的后处理。检查 `routes` 中的 `finishing` 可预览这些调用。
- `quad_faces` 对每个网格执行 QuadriFlow，旧 UV 会丢失，需指定替换材质。导出 GLB 时会三角化。`ratio` 控制 LOD0 的减面比例，`lod_ratios` 按相对 LOD0 的比例独立生成简化版本。`collision` 支持 `box` 和 `convex`。仅处理静态网格，含骨架、动画或形态键的资产会报错。
- 批次文件保存在 `output/game_staging/<demo>/asset_generation/finished/`，全部通过检查后才更新该目录的 `asset_plan.json`。原始 GLB 保留。启用 `finishing` 的完整流程会自动使用处理后的 LOD0 装配场景。额外 LOD 和碰撞网格供下游引擎使用，当前没有自动切换或物理绑定。

**Game IR** 可用 `python scripts/run_codex_pipeline.py ir --demo <demo>` 从已有场景生成，也可给 `run` 增加 `--export-ir`。使用处理后的计划时提供相同的后处理配置或显式指定 `--asset-plan`。仅导出道具时加 `--assets-only`。输出为 `output/game_staging/<demo>/game_ir.json`，版本为 `code2games/1`。JSON 使用相对于自身的文件路径，移动到其他机器时需同时迁移引用的外部文件。

[Game IR 定义与校验](shared_representation/game_ir.py) 覆盖场景相机、资产、实例、角色、规则、事件和镜头时间线。世界坐标采用右手系、Z 向上、米制，GLB 使用 Y 向上。新装配记录以行优先矩阵保存根变换，应用到已转换至 Z 向上且减去局部枢轴的坐标。历史场景可能缺少矩阵、枢轴和角色朝向，缺失项保留为空。导出器检查引用和文件，场景源文件与角色 FBX 仅保留引用。引擎专用的导入和玩法执行需要单独的适配器。

### 从 Game IR 生成动态场景

[动态场景入口](scripts/run_dynamic.py) 用独立 Blender 进程读取 Game IR 的资产和实例，生成新场景。以下示例使用本地骑马项目的两个静态 GLB 和资产计划。生成资产未纳入 Git。替换输入时，请确保 [骑马配置](scripts/dynamics/riding.json) 里的资产 ID 在 IR 中存在。这里验证过 Blender 4.2.11，使用其他版本时需检查 FBX 导入导出 API。

```bash
export BLENDER_BIN="$HOME/.local/opt/blender-4.2.11-linux-x64/blender"
.venv/bin/python scripts/run_codex_pipeline.py ir --demo dynamic_riding \
  --asset-plan output/game_staging/song_riding_20261124/asset_realization/asset_plan.json \
  --assets-only

.venv/bin/python scripts/run_dynamic.py \
  --ir output/game_staging/dynamic_riding/game_ir.json \
  --profile scripts/dynamics/riding.json \
  --output output/mounted_courier --preview --video --ue5
```

`--output` 指向新目录。主产物是 `world.blend`、`report.json` 和 `build.log`。三个选项分别增加预览图、H.264 视频和 UE5 导入包。运行 `.venv/bin/python -m unittest discover -s scripts` 验证流程。缺少 Blender 或骑马 GLB 时会跳过对应的集成测试。

| 配置项 | 行为 |
|---|---|
| `actors` | 每个角色包含唯一 `id`。可指定 `human`、`quadruped`，或组合为骑乘角色。各部分以 `asset` 引用 GLB，`height` 单位为米，`yaw` 单位为度。旋转后应面向 +X。 |
| `position` | 初始 XYZ，Z 为程序化步态相对地表的高度。行进方向沿 +X。 |
| `gait` | `idle`、`walk`、`trot` 或 `gallop`。用二段 IK 和躯干高度补偿拟合地形。报告中的误差衡量骨骼目标，不衡量网格穿插或打滑。 |
| `retarget` | 与 `gait` 二选一。示例如 `{"file":"walk.fbx","mapping":{"fore_L_upper":"fore_L_upper","human_spine":"rider_spine"}}`。文件相对配置目录，映射方向为目标骨骼到源骨骼。源 FBX 需有单个骨架和动作。只迁移旋转，未映射的骨骼保持静止。 |
| `effects` | 骑乘角色可用 `["reins","cape"]`。缰绳与披风通过位置约束、地面与躯干近似碰撞计算，再烘焙成 Blender 形态键。 |
| `terrain` | 指定 `size`、`cells`、`seed` 和可选 `vegetation`，生成带道路、河流和山脊的方形地形。确保完整路线和马蹄落点都在地形内。 |
| `fps`、`frames` | 控制采样频率与总帧数。长序列的形态键会增加文件体积。 |

自动绑定针对站立、四蹄分离的马形四足动物，以及 A 姿态或坐姿的人形网格。源网格需要未绑定骨架。不同体型可能需要调整 [骨架模板](scripts/dynamics/rigging.py) 和蒙皮权重。该入口按配置驱动动作，读取 IR 静态实例的根矩阵与局部枢轴，旧记录缺少矩阵时采用包围盒近似放置。它不会打开原始 .blend 或执行 IR 中的游戏规则、事件、NPC 和镜头轨道。

**UE5 导入** 使用 `UE5/manifest.json` 和配套 FBX。导出后自动用新 Blender 进程回读网格、骨架、绑定、帧数和根骨位移，结果写入 `UE5/blender_readback.json`。在 UE5 中启用 Python Editor Script Plugin 和 Editor Scripting Utilities，打开新空关卡并执行包内的 `ue5_import.py`。脚本通过 FBX 工厂向未使用的 `/Game/Code2GamesDynamic` 目录写入资产，在当前关卡原点创建对象，关卡需手动保存。重新导入前可修改脚本中的 `DEST`。

UE5 编辑器内的导入和播放尚未验证。FBX 包省略形态键二级运动、相机、灯光和游戏逻辑。材质可能需要在引擎中接回顶点色和单独导出的粗糙度、金属度贴图。根骨保留世界位移，循环播放会回到起点。

### 配置其他模型

复制示例配置，保留 `providers`，按需修改下列三个字段。模型名需改为网关实际部署 ID，密钥仅通过环境变量提供。指定 `--backend-config` 优先于环境变量 `CODE2GAMES_BACKEND_CONFIG`。

```json
{
  "routes": {
    "agent": {"simple": "kimi", "standard": "codex", "complex": "claude"},
    "image": {"simple": "z-image", "standard": "flux", "complex": "gpt-image-2"},
    "mesh": {"simple": "hunyuan_fast", "standard": "hunyuan3d", "complex": "hunyuan_detail"}
  },
  "stages": {"scene_understanding": "codex", "rules": "codex"},
  "assets": {
    "song_horse": {"difficulty": "complex", "image": "codex_native_image"},
    "smoke_chest": {"mesh": "hunyuan3d"}
  }
}
```

- Agent 支持 `codex` 和 `chat_completions`。前者可用不同的 `model` 注册多个 Codex 配置。后者向网关的 `/chat/completions` 发送非流式请求，要求回复内容是 JSON 对象。Kimi 和 Claude 示例需要兼容网关。四个阶段为 `scene_understanding`、`rules`、`placements`、`asset_plan`，接收图片的阶段需选择支持视觉输入的模型。
- 图像支持 `codex_native_image` 和 `images_generations`。FLUX、GPT Image 2 和 Z-Image 示例需要网关接受 `POST /images/generations` 的 `model`、`prompt`、`n` 并返回 `data[0].b64_json`。仅返回 URL 的接口需自行转换。使用 `--style-reference` 时选原生工具，纯文本图像后端会明确报错。
- 两类网关的 `base_url_env` 填环境变量名，其值为接口根地址，包含需要的版本前缀。配置 `api_key_env` 后使用 Bearer 鉴权。请求可能包含场景图片和游戏设计数据，请使用可信网关。
- 3D 支持 `hunyuan3d` 的 `steps` 和 `octree_resolution` 参数，以及外部 `mesh_command`。Meshy 和 Tripo 是占位项，直接选中会报错。接入时可将对应项替换为 `{"kind":"mesh_command","command":["/path/to/python","/path/to/worker.py"],"timeout":1800}`。程序从标准输入读取一个 JSON 对象，其中 `asset` 为资产记录，`image` 和 `output` 为绝对路径。程序负责提交任务、轮询、下载 GLB 到 `output` 并以 0 退出。流水线随后检查文件和底座几何。仅加载可信配置，命令会以当前用户身份执行。

### 运行与排查

```bash
export CODE2GAMES_BACKEND_CONFIG="$PWD/scripts/backends.example.json"
python scripts/run_codex_pipeline.py doctor
python scripts/run_codex_pipeline.py run --demo routed_demo \
  --scene /path/to/scene.blend --prompt "收集宝箱并解锁出口" \
  --npc assets/mixamo/mixamo_run.fbx --blender blender \
  --hunyuan-python /path/to/hunyuan/bin/python \
  --hunyuan-repo /path/to/Hunyuan3D-2.1 --weights /path/to/weights
```

可加 `--dry-run` 查看命令，或用 `--hunyuan-backend gradio --hunyuan-server http://127.0.0.1:7860` 连接已运行的服务。单独执行 `images`、`meshes` 或 `scripts/song_riding/run_pre_ue.py` 同样支持这份配置。切换模型后建议换一个 demo，`--reuse-images` 和 `--skip-existing` 会复用已有结果，骑马示例默认复用。

在 `output/game_staging/<demo>/` 下查看 `codex/run-*.json`、`asset_generation/codex_image_manifest.json` 和 `asset_generation/asset_generation_manifest.json` 的 `route` 字段。默认单次执行，错误会写入清单或失败记录。运行 `python -m unittest discover -s scripts` 可离线验证路由和适配器。

## 输出文件

当游戏名为 `monster_hunt` 时，主要输出位于：

```text
output/game_staging/monster_hunt/
├── default_camera_packet/       # 场景分析、规则、候选点和摆放方案
├── asset_realization/           # 游戏资产规划结果
├── asset_generation/            # 参考图、生成日志和资产清单
├── asset_placement/             # 资产摆放报告
├── npc_staging/                 # NPC 导入和摆放报告
├── staged_scene.blend           # 完成资产和 NPC 导入的中间场景
├── gameplay_path/               # 游戏路径和动作规划
└── gameplay_output/
    ├── gaming_world.blend       # 最终游戏世界
    └── gameplay.mp4             # 玩法视频
```

生成的 GLB 资产默认保存在：

```text
assets/generated_glb/<game-name>/
```

## 整体框架与执行流程

项目按照“场景理解 → 玩法规划 → 资产实现 → Blender 执行 → 动作与渲染”的顺序运行。GitHub 会自动渲染下面的 Mermaid 流程图：

```mermaid
flowchart TD
    IN["输入<br/>场景 .blend<br/>游戏意图<br/>NPC FBX"]

    subgraph PLAN["一、场景与玩法规划"]
        S1["1. 提取默认相机和场景信息"]
        S2["2. VLM 场景理解"]
        S3["3. 生成游戏规则和玩法目标"]
        S4["4. 提取场景中的候选位置"]
        S5["5. 生成受场景约束的摆放方案"]
        S1 --> S2 --> S3 --> S4 --> S5
    end

    subgraph ASSET["二、资产规划与场景组装"]
        A1["6. 规划游戏资产"]
        A2["7. 生成或复用 GLB 资产"]
        A3["8. 将资产导入 Blender"]
        A4["9. 导入并摆放动画 NPC"]
        A1 --> A2 --> A3 --> A4
    end

    subgraph GAMEPLAY["三、玩法执行与渲染"]
        G1["10. 生成游戏路径"]
        G2["11. 生成角色动作和跟随相机"]
        G3["渲染 gameplay 视频"]
        G1 --> G2 --> G3
    end

    OUT["输出<br/>gaming_world.blend<br/>gameplay.mp4"]

    IN --> S1
    S5 --> A1
    A4 --> G1
    G3 --> OUT

    classDef input fill:#e8f1ff,stroke:#4f83cc,color:#17365d
    classDef planning fill:#fff4df,stroke:#d99a2b,color:#5a3b00
    classDef asset fill:#e8f7ed,stroke:#4b9b68,color:#1e4d2b
    classDef gameplay fill:#f2eaff,stroke:#8b61c2,color:#39205f
    classDef output fill:#ffe8e8,stroke:#c95757,color:#651f1f

    class IN input
    class S1,S2,S3,S4,S5 planning
    class A1,A2,A3,A4 asset
    class G1,G2,G3 gameplay
    class OUT output
```

各阶段之间通过 JSON、图像、GLB、Blender 场景和视频等中间产物衔接：

```text
场景分析与玩法规划
    └── default_camera_packet/
        ├── default_camera_metadata.json
        ├── scene_understanding_default_camera.json
        ├── game_rule_plan.json
        ├── placement_candidates.json
        └── gameplay_placement_plan.json

资产规划与生成
    └── asset_realization/ + asset_generation/ + assets/generated_glb/

Blender 场景组装
    └── staged_scene.blend

玩法路径与最终渲染
    └── gameplay_path/ + gameplay_output/
        ├── gaming_world.blend
        └── gameplay.mp4
```

对应的代码模块如下：

```text
scene_and_gameplay_planning/  # 场景理解、相机数据和玩法规则规划
game_realization/             # 位置选择、资产生成和 Blender 场景组装
gameplay_logic/               # 游戏路径、角色动作、相机和视频渲染
shared_representation/        # 各阶段共享的数据结构、路径和约束
scripts/                      # 一键流水线、兼容适配和检查工具
```

## 常用运行选项

```bash
# 复用已经存在且有效的 GLB 资产
export CODE2GAMES_SKIP_EXISTING_ASSETS=1

# 设定规划时长，默认 30 秒
export CODE2GAMES_DURATION_SECONDS=30

# 选择玩法类型：generic、fps、tps、racing、wingsuit
export CODE2GAMES_GENRE="tps"

# 生成预览帧，并添加玩法事件特效
export CODE2GAMES_RENDER_PREVIEWS=1
export CODE2GAMES_ADD_EVENTS=1

# 调整 NPC 高度和模型朝向
export CODE2GAMES_NPC_HEIGHT_M=1.7
export CODE2GAMES_NPC_YAW_OFFSET_DEGREES=90
```

查看脚本参数说明：

```bash
bash scripts/generate_gaming_world.sh
```

## 常见问题

### 找不到 Blender

确认 Blender 已安装，并检查：

```bash
which blender
blender --version
```

如果 Blender 不在 PATH 中，设置完整路径：

```bash
export BLENDER_BIN="/path/to/blender"
```

### 找不到输入场景或 NPC

建议使用绝对路径，或者确认相对路径是相对于执行命令时所在目录解析的：

```bash
ls -lh /path/to/scene.blend
ls -lh assets/mixamo/mixamo_run.fbx
```

### 资产生成失败

优先检查 `DASHSCOPE_API_KEY`、`CODE2GAMES_VLM_MODEL` 和 Hunyuan3D 服务是否可访问。若资产已经生成过，可以设置 `CODE2GAMES_SKIP_EXISTING_ASSETS=1` 复用已有 GLB，减少重复生成。

## 参考

本项目的整体思路和部分基础实现参考了原本的 Code2Games 仓库。
