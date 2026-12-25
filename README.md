# Assistant 桌宠 V1.0.0

一个基于 PySide6 的 Windows 桌面助手：透明桌宠、待机动画、系统托盘、聊天工具和本地记忆。

![桌宠预览](data/sprites/pet_idle_boc4/frame_000.png)

## 功能

- 透明、无边框、可拖动的桌宠窗口
- 81 帧透明待机动画（浊心斯卡蒂 `boc#4` 皮肤，30 FPS）
- 系统托盘：显示/隐藏、设置、退出
- 桌宠随机走动
- 聊天输入框（悬停显示）
- 漫画式椭圆回复气泡，指向人物，回复后可自动隐藏
- 设置窗口无边框半透明，支持独立的大窗口布局编辑器
- OpenAI 兼容接口；默认使用本机 Ollama
- 本地模型可配合云端模型，需要时向云端求助
- 工具注册与调用（时间、文件读写、查找文件、询问用户等）
- 用户/Agent 长期记忆（SQLite + Ollama embedding），带记忆管理窗口（查看/删除）
- 皮肤系统：自动扫描 `data/sprites/pet_idle[_键]` 目录，设置中可视化切换；支持从已安装的游戏目录扫描 `skinpack`，一键提取 Spine 骨骼并离屏渲染成帧序列导入
- 细致的设置项：窗口模式与宽度范围、走动行为、气泡停留与外观、历史压缩、工具轮数、Ollama 模型驻留时间
- 设置窗口左侧快捷导航（滚动跟随高亮）、控件防滚轮误触、关闭即自动保存

## 环境

推荐使用 Conda：

```powershell
conda env create -f environment.yml
conda activate assistant
```

也可以直接使用现有 Python 环境：

```powershell
python -m pip install -r requirements.txt
```

### Ollama

聊天功能需要本机安装并启动 [Ollama](https://ollama.com/)：

```powershell
ollama serve
ollama pull qwen4-35b-a3b:q4km
ollama pull qwen3-embedding:0.6b
```

默认配置：

- Agent 模型：`qwen4-35b-a3b:q4km`
- RAG/Embedding 模型：`qwen3-embedding:0.6b`
- 本地地址：`http://localhost:11434/v1`

也可以在“设置”中切换为远程 OpenAI 兼容接口。

## 运行

在项目根目录执行：

```powershell
python run.py
```

不想弹出命令行窗口时，双击运行（或用 `env\pythonw.exe run.py`）：

```powershell
wscript scripts\run_hidden.vbs
```

首次运行会自动创建 `data/config.json`。如果 Ollama 未启动，界面仍可正常显示和拖动，但发送聊天消息会提示连接失败。

自检（不打开窗口）：

```powershell
python run.py --smoke-test
```

## 打包 exe

确保当前环境已安装 PyInstaller，然后执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build_exe.ps1
```

输出目录：

```text
dist\Assistant\Assistant.exe
dist\Assistant\data\
```

**请保留整个 `dist\Assistant` 文件夹**。exe 依赖同目录下的 `data`、Qt 运行库和 PySide6 资源，不能只拷贝 exe。

打包脚本会自动复制：

- `data/config.json`
- `data/tools_instruction.txt`
- `data/ICO.png`
- `data/sprites/pet_idle_boc4/`
- `data/sprites/pet_walk_boc4/`

## 创建桌面快捷方式

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\create_shortcut.ps1
```

快捷方式名称：`Assistant V0.5.lnk`，通过 `scripts\run_hidden.vbs` 以源码版启动（无控制台窗口）。

## 开机自启动

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\add_startup.ps1
```

脚本会在当前用户的启动目录创建 `Assistant V0.5.lnk`（源码版），登录 Windows 后自动启动。删除该快捷方式即可取消自启动。

## 目录结构

```text
Assistant/
├─ run.py                     # 启动入口（源码/打包通用）
├─ requirements.txt           # pip 依赖
├─ environment.yml            # Conda 环境
├─ assets/
│  └─ assistant.ico           # exe / 快捷方式图标
├─ scripts/
│  ├─ run_hidden.vbs          # 无控制台启动源码版
│  ├─ build_exe.ps1           # PyInstaller 打包
│  ├─ create_shortcut.ps1     # 创建桌面快捷方式
│  └─ add_startup.ps1         # 加入开机自启动
├─ src/python/
│  ├─ Assistant.py            # 主程序
│  ├─ Modules/                # 配置、错误、标准输出
│  ├─ Services/               # Agent、上下文、RAG、桌宠状态
│  ├─ Tools/                  # 可注册工具
│  ├─ UI/                     # 桌宠、设置、托盘、样式
│  └─ skin_tools/             # 皮肤流水线(对齐/去重/导出序列帧)
├─ data/
│  ├─ config.json             # 用户配置
│  ├─ tools_instruction.txt
│  └─ sprites/
│     └─ pet_idle_boc4/       # 当前桌宠动画
└─ models/                    # 本地模型文件（不参与打包）
```

## 配置说明

`data/config.json` 主要字段：

- `elf_name`：助手名称
- `agent_model`：对话模型配置（`local`/`url`/`api_key`/`name`）
- `rag_model`：Embedding 模型配置
- `enable_user_memory`：是否启用用户长期记忆
- `stream`：是否流式输出
- `window`：窗口位置比例、大小和模式（`small`/`medium`/`large`）
- `window_layer`：`top` / `bottom` / `normal`
- `reasoning_effort`：思考强度
- `pet`：走动开关/速度、状态切换间隔与权重、无操作入睡秒数（拖动/对话唤醒，悬停不算）
- `bubble`：气泡停留秒数、背景/边框颜色、透明度、字号
- `chat`：历史压缩触发与保留条数、工具调用轮数上限、Ollama `keep_alive` 驻留时间

设置窗口会自动保存配置。

## 日志

应用模块和工具模块统一使用 `Modules.Stream.Module`，日志追加写入：

```text
data/log.txt
```

格式为：

```text
[模块名] [时间] 内容
```

## 数据与版本

- 当前版本：`V1.0.0`
- 桌宠素材来源：明日方舟 `char_1012_skadi2` 的 `boc#4` 皮肤 Spine 模型
- 原始模型和渲染结果位于 `data/game_assets/char_1012_skadi2/`
- `data/recordings/`、`data/screenshots/`、`models/` 属于本地运行数据，不参与 exe 打包，也不提交到 git

## 已知限制

- 聊天和记忆需要本机 Ollama 或可用的 OpenAI 兼容服务
- 当前只内置 `boc#4` 皮肤待机/行走动画
- 支持当前用户开机自启动（V0.3.1）
- 游戏模型/美术资源版权归原权利人所有，请仅用于个人学习与本地使用

## 版本记录

### V1.0.0（首个正式版）

功能与稳定性达到发布标准,自 0.4.0 以来全部能力汇总:

- **桌宠系统**:Spine 游戏皮肤导入(明日方舟 .ab 解析 + spine-webgl 离屏渲染)、多动作(idle/walk/sleep/default)、左右换向视觉质心锚点对齐、逐动作画布裁剪、横构图自适应、三档窗口、所见即所得布局编辑器、闲置入睡与唤醒、系统托盘、开机自启
- **AI 对话**:流式回复、"思考中"占位、工具调用(run_command 等)、长期记忆(向量 RAG + 历史摘要)、思考泡/漫画气泡
- **推理引擎**:主对话/摘要/嵌入三环节独立选引擎——Ollama 服务 / 内置 llama.cpp(Vulkan,随程序分发 bge-base-zh 嵌入模型) / 远程 OpenAI 兼容 API;GGUF 自助导入与模型管理面板(导入/删除/占用保护)
- **健壮性**:全链路超时、异常钩子(崩溃痕迹入日志)、单实例锁、引擎防孤儿(Job Object)、日志轮转、配置非法值兜底
- **分发**:一键出包 `scripts/make_installer.ps1` → Inno Setup 安装包(用户级免管理员、中文界面、卸载数据询问)

### V0.6.4

- **Windows 安装包**:`scripts/make_installer.ps1`(打包+Inno Setup 一键出安装包)
  - 用户级安装(`%LocalAppData%\Programs\Assistant`),无需管理员权限,数据随目录可写
  - 简体中文安装界面;可选桌面快捷方式与开机自启(HKCU Run)
  - 卸载时询问是否删除个人数据,静默卸载默认保留
  - 产物:`dist\Assistant-Setup-0.6.3.exe`(~408MB,LZMA2;含全部皮肤/llama 引擎/bge 模型)
  - 实测:安装 24s、单实例锁跨构建生效、卸载清理注册表与快捷方式

### V0.6.3(上线加固)

- **全局异常钩子**:主线程/Qt 槽/工作线程的未捕获异常统一写入 log.txt(pythonw 无控制台不再静默假死)
- **单实例锁**:QLockFile 防止重复启动;二次启动静默退出,不弹框不抢托盘
- **llama-server 防孤儿**:子进程挂入 Windows Job Object(KILL_ON_JOB_CLOSE),桌宠被强杀/崩溃时引擎进程随退,不残留占显存
- **日志轮转**:log.txt 超 2MB 自动归档为 log.txt.1
- **打包脚本更新**:携带全部 pet_* 皮肤、bin/llama 引擎、data/models GGUF、char_names;打包版实测可运行、皮肤加载、二次启动拦截,产物约 938MB

### V0.6.2

- **修复设置窗口样式丢失与尺寸归零**:V0.6.1 误把 `_refresh_gguf_sections` 插进 `__init__` 中间,吞掉了滑块初始化与 `load_style` 调用;另加双重防御(保存时滑块值非法保留原尺寸,Config 加载时 size≤0 兜底重置)
- sleep 等横构图改为**与站立同比例缩放**(显示宽 = 站立显示宽 × 画布像素宽之比):角色躺下大小不变,取代此前"1.5 倍格子宽"的经验值
- 记忆嵌入区块去掉"导入 GGUF…"按钮,导入统一走模型管理面板

### V0.6.1

- **内置引擎模型管理面板**：设置→模型设置新增独立区块，列出 data/models 全部 GGUF（含体积、被哪个环节使用、外部引用标记），支持导入/删除
- 删除保护：被主对话/摘要/嵌入引用的模型禁止删除；删除运行中的模型会先停止其 llama-server 实例
- 选内置 llama.cpp 引擎时，模型为下拉框（列出已导入 GGUF）；面板增删后各区块下拉实时同步

### V0.6.0

- **内置 llama.cpp 引擎**：`bin/llama/llama-server.exe`（Vulkan 版 b13368，~40MB，兼容各代 N/A 卡）随程序分发；主对话/历史摘要/记忆嵌入三个环节可**独立选择引擎**（Ollama 服务 / 内置 llama.cpp / 远程 API）
- 内置 `bge-base-zh-v1.5-q8_0.gguf`（105MB）作为默认嵌入模型：热嵌入 0.06s、显存占用比 ollama qwen3-embedding 低一个量级；向量检索按 dim 过滤，换嵌入模型不炸库
- 用户可自助**导入任意 GGUF**（设置→导入 GGUF…；>500MB 按原路径引用不复制）
- 嵌入/摘要统一走 OpenAI 兼容接口，不再依赖 ollama python 库
- 模型加载在工作线程首次请求时惰性触发，不阻塞 UI；程序退出自动清理子进程
- 修复设置保存丢失 `request_timeout`/气泡停留时间/自定义驻留值的问题

### V0.5.8

- 发送消息后气泡立即显示"思考中…"占位,首 token 到达无缝替换;失败/完成路径都会清除占位
- **sleep 等横构图动作按自身比例适配**:人物框 fit 改用当前动作的画布比例,横构图允许横向扩展到整个窗口宽度(202×77 → 420×160),躺姿不再被竖格子挤小;切换动作自动重排

### V0.5.7

- **修复对话卡死**:V0.5.6 误删 `import threading` 导致 ChatWorker 创建即抛 NameError,pythonw 无控制台静默失败——请求不发、输入框永久禁用。已恢复并给 worker 启动路径加异常保护(失败必恢复输入框+写日志)
- 模型请求健壮性:OpenAI 客户端 `timeout`(默认 300s,可配 `chat.request_timeout`)+ 禁重试;`General.call_ollama` 与 RAG `embed` 同样加超时
- RAG 嵌入模型改为常驻(`keep_alive=-1s`,0.40 版需带单位),避免冷加载 30s+ 拖慢对话
- 默认模型切换 `qwen3:14b`(35GB 的 q4km 对本机 67% CPU offload 不可用);`chat.keep_alive=45m` 减少大模型重载税
- 气泡停留时间调整:流式 40s / 非流式 60s

### V0.5.6

- 锚点改为 **idle 首帧视觉质心**(alpha 重心):两个朝向视觉重心都居中,换向观感平衡;锚点仅用于**水平对齐**,垂直保持图片原位,脚底紧贴输入框
- 修复 Pillow `convert("A")` 对 RGBA 抛异常被静默吞掉、导致质心锚点一直回退到包围盒中心的隐藏 bug
- 待机随机池移除 default(单帧静止),只用 Relax;清理 scripts/spine_render.py 历史副本
- 两套皮肤全部动作重渲;布局微调(输入框/角色/气泡整体上提)

### V0.5.5

- 渲染裁剪改为**逐动作独立画布**:不再被 sleep 等宽动作撑大,站姿角色占画布约 70%(原 47%),输入框不再显得比角色宽
- 帧图 meta 新增 `anchor`:锚点取 Spine **头骨(F_Head)世界坐标**,显示端按锚点对齐合成——换向时脸部稳定(位移<2px),仅头发左右换边;动作切换(站/走/睡)不跳位
- 两套皮肤(boc#4、栖玄羽)全部动作重渲

### V0.5.4

- 气泡定向留白修复:斜向目标时按包围盒四边钳制位移,本体不再越界被裁;思想泡先缩小本体为圆链留空间
- 布局编辑器:框线/缩放手柄/命中区统一按视觉边界(_visual_rect),手柄贴框角;修复画刷泄漏导致的黄块
- 修复拖动对话泡每次自动缩小(视觉框误当控件矩形写回布局)
- 编辑器参考尺寸改用当前生效窗口大小,画布与实际窗口比例严格一致
- 设置窗口关闭按钮:悬停改为叉本身变红(去掉红色圆底)

### V0.5.3

- 对话泡新增三种漫画样式:椭圆弯尾 / 尖角喊话 / 思想圆链(`bubble.style`),尾巴改为贝塞尔弯曲
- 布局编辑器重做为所见即所得:画布渲染真实皮肤帧/气泡/输入框,虚线编辑框贴合视觉边界,组件库单行多样式预览可拖入(松手即落点,重复拖入替换),拖出画布移除;删除微调输入框表格
- 气泡预览按画布比例实时缩放(尾巴/边距/字号跟随)
- 对话泡抽离为 `UI/bubble.py`,支持多实例与唯一主泡回退
- 对话移入 `ChatWorker` 线程:模型请求与工具执行不再阻塞 UI;`ask_user` 经信号桥接主线程弹窗
- 新增 `run_command` 工具:执行系统命令(前台等待输出 / background 分离启动,GBK 解码,超时保护)
- 界面可读性:布局编辑器深色背景、设置/编辑器标签提亮、提示文字加深

### V0.5.2

- 切换皮肤时助手名自动跟随角色中文名（`data/char_names.json`，471 干员映射，源自官方 character_table）
- 设置新增"使用默认名字"勾选：勾上名字跟随皮肤；取消后可自定义且切皮肤不改名
- 游戏导入列表可读化：角色包/皮肤槽位显示中文干员名，槽位只列 build 全尺寸版
- 打包脚本随包复制 char_names.json

### V0.5.1

- 皮肤支持多动作：目录约定扩展为 `pet_<动作>_<键>`（default/idle/walk/sleep/sit/special/interact），缺失动作自动回退
- 待机在 Relax/Default 动作间随机切换；新增 Sleep 动作接入睡眠状态
- 睡眠机制改为闲置计时：无操作超过 `pet.sleep_after_s`（默认 300 秒，0 关闭）自动入睡；拖动或对话唤醒，鼠标悬停不算操作
- 渲染器多动作统一标尺：跨动作统一缩放、锚点与裁剪框，动作切换不再跳位变尺寸；时长 0 的姿态动画渲染单帧
- 补渲两套皮肤（boc#4、栖玄羽）的 default/sleep 帧；提取 amiya/ascln/skybx 等角色骨骼资源入库
- 移除设置中的"睡觉权重"，改为"无操作入睡(秒)"

### V0.5.0

- 新增皮肤系统：`SpriteSkin` 类封装帧目录/元数据/镜像缓存，自动扫描 `data/sprites/pet_idle[_键]`
- 设置内皮肤切换（下拉 + 首帧缩略图预览 + 打开皮肤目录 + 移除皮肤）
- 新增"从游戏导入皮肤"：扫描游戏目录 skinpack 包 → 提取 Spine 3.8 骨骼/图集/贴图 → 子进程离屏渲染 idle/walk 帧序列
- 朝向跟随皮肤原生朝向（meta `facing`），修复非左向皮肤走路不转身问题
- 新增内置皮肤素材：逻各斯「栖玄羽」
- 新增 `scripts/ab_extract.py` / `scripts/spine_render.py` 工具壳，核心逻辑在 `Services/ark_bundle.py` / `Services/spine_render.py`
- 删除废弃的录屏/抠图管线脚本，新增依赖 UnityPy、lz4

### V0.4.0

- 窗口模式显式化（小/中/大），设置宽度滑块按模式给出合理范围，模式阈值与尺寸规则统一收进 `Elf`
- 新增桌宠行为设置：随机走动开关、速度、状态切换间隔与待机/睡觉/走动权重
- 新增回复气泡设置：流式/普通停留时长、背景与边框颜色、不透明度、字号
- 新增智能体设置：历史压缩触发与保留条数、工具调用轮数上限、Ollama 模型驻留时间（`keep_alive` 透传）
- 新增长期记忆管理窗口：按范围查看、删除单条、清空范围
- 工具参数说明从 `run()` docstring 的 `Args:` 段自动生成并写入 JSON Schema
- 设置窗口左侧改为分区快捷导航，高亮跟随滚动；关闭设置窗口自动保存（去掉保存按钮）
- 下拉框、滑块、数值框不再响应滚轮，防止滚动时误改
- 皮肤流水线脚本归入 `src/python/skin_tools/`，新增无控制台启动脚本 `scripts/run_hidden.vbs`
- 快捷方式与开机自启切换到源码版入口；配置缺键自动回退默认值，不再阻断启动

### V0.3.2

- 新增 `read_file`、`write_file` 文本读写工具
- 新增 `ask_user` 工具：模型可弹出输入框向用户提问并等待回答
- Agent 默认模型改为 `qwen4-35b-a3b:q4km`
- 重新打包 exe

### V0.3.1

- 新增 `open_file`、`list_dir`、`find_file` 文件工具
- 鼠标经过悬浮窗时暂停走动
- 回复气泡只显示最近一轮对话，设置中新增历史消息查看
- 移除发送按钮，改为回车发送
- 重新打包 exe

### V0.3

- 设置窗口改为无边框半透明
- 模型设置支持本地模型配合云端模型，并新增 `call_for_help` 工具
- 新增独立的大窗口页面布局编辑器，支持位置、宽高与像素尺寸调整
- 回复框改为漫画式椭圆气泡，尖角指向人物，并支持自动隐藏
- 人物固定长宽比，布局编辑器内按比例缩放
- 默认开启流式输出，流式结束 10 秒、非流式结束 30 秒后气泡消失
- 重新打包 exe 并更新快捷方式与开机自启动项

### V0.2

- 图标改用 `data/ICO.png`
- 新增左右行走动作，停止后保持最后朝向
- 降低桌宠行走速度
- 增加开机自启动脚本
- 重新打包 exe 并更新快捷方式

### V0.1

- 首个可运行版本
- 接入 `boc#4` 皮肤 81 帧桌宠动画
- 支持设置、托盘、随机走动、聊天工具与本地记忆
- 提供 Conda 环境、exe 打包和桌面快捷方式
