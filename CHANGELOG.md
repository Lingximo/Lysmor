# 版本历史

## v0.4.7

- 修复：安装器把“已存在但为空的文件夹”误判为陌生目录，报“目标目录已存在，但它不是 Lysmor 安装目录”
- 现在允许：空文件夹、已有 Lysmor 的文件夹、只有 `data/portable.txt/icon.ico/_internal` 的失败/半装目录
- 仍拒绝：里面有任何其他文件的陌生目录，避免误覆盖用户资料
- 错误提示改为“请选择一个新的、空的文件夹（或已有 Lysmor 的文件夹）”

## v0.4.6

- 便携布局：安装目录内有 `portable.txt` 时，账号、日志、窗口状态和内置 Hub 全部收进安装目录的 `data/`，不再分散到 `%LOCALAPPDATA%`
- 安装器默认目录改为其他盘的 `D:\Lysmor`（没有 D 盘时回退 `%ProgramData%`）；桌面只保留快捷方式
- 安装器升级时先暂存 `data/`，安装完成后原位放回，避免升级吞掉账号和日志
- 卸载器保留便携版 `data/`（`-RemoveData` 才删除）
- 桌面上的测试数据目录不再参与运行

## v0.4.5

- 把开源包 Hub 内置进桌面安装包：安装后没有现成 Hub 时，桌面壳自动启动内置 Hub（127.0.0.1:8009）
- 已有 Hub（9440 或 8009）时优先复用，不抢占现有服务
- 桌面壳退出时关闭自己启动的内置 Hub；收进托盘时保留运行
- 内置 Hub 使用独立可写目录 `%LOCALAPPDATA%\Lysmor\hub`，不碰用户数据目录
- 说明：内置的是 Hub UI 与只读本机 API；AstrBot/聊天等仍由使用者自己的服务栈提供，不伪造

## v0.4.4

- 系统托盘：关闭窗口收进 Windows 通知区域，不再直接退出
- 托盘左键/双击恢复窗口，右键菜单提供“打开 Lysmor / 退出 Lysmor”
- 托盘图标使用官方月牙图标；托盘不可用时自动回退为正常关闭
- 新增 `pystray` / `six` 运行时依赖

## v0.4.3

- 桌面应用生命周期补齐：单实例运行，第二次启动会恢复并前置已有窗口
- 记住窗口大小、位置和最大化状态，下次打开恢复；越界位置自动回退
- 本机日志：`%LOCALAPPDATA%\Lysmor\logs\desktop.log`，1 MB 滚动保留 3 份
- 未处理异常写入日志并给出可读错误提示，不再直接消失
- 桌面快捷键：`Ctrl+,` 打开设置，`F5` 刷新界面，`Esc` 关闭弹窗
- 设置页版本号与桌面包版本对齐

## v0.4.2

- 应用图标改为月牙与海浪图标：exe、窗口/任务栏、安装器、桌面快捷方式、Web favicon、Hub manifest 同步
- 安装器把 `icon.ico` 一并安装，快捷方式显式引用该图标
- 桌面安装包重新构建

## v0.4.1

- 桌面应用图标更新为官方星芒图标：exe、安装器、窗口标题栏、Web UI favicon 同步
- Hub 开源包 icon 同步更新，manifest/PWA 图标与新应用一致
- 桌面安装包重新构建

## v0.4.0

- 新增 `desktop/` 桌面壳（实验性）：独立窗口、本机账号/密码、DPAPI 自动登录、版权/免责声明、环境检查、设置、安装器与卸载器
- 桌面主界面保留暖滩 Hub：通过本机 iframe 加载，不重做旧功能页；首次启动为注册/登录，随后进入 Hub
- 端口兼容：自动探测 Hub `9440` / `8009`、webchat `8788` / `8001`、AstrBot `15769` / `8011`，同时适配现役栈和开源包默认端口
- Hub 页面同步到 v5 暖滩 UI；补充开源包所需 icon、manifest、无角色占位房间图，并兼容 `/api/ui/command` 空指令
- 安装器：默认 ASCII 安装路径、用户可选择目录、旧版本备份/失败回滚、拒绝陌生目录和目录联接、WebView2 预检
- 安全：会话 30 天过期、改密/退出吊销；DeepSeek Key 仅本机 DPAPI 加密
- 测试：后端 58 个测试通过；干净 profile 注册→声明→检查→enter 全流程通过
- 已知限制：桌面壳不启动 Hub/AstrBot；AstrBot 需使用者按官方方式自行安装；安装包需 WebView2

## v0.3.8

- 安全：Hub 的「本机免口令」不再相信 `Host` 头（可伪造），改为只看真实 TCP 对端地址；局域网伪造 `Host: 127.0.0.1` 不能再绕过口令
- 安全：写接口（带TA出门等）强制 `Content-Type: application/json` + 同源 `Origin` 校验，挡住本机任意网页的 CSRF
- 安全：带口令打开一次后下发 `HttpOnly; SameSite=Strict` cookie，后续 fetch / iframe / PWA 不再丢口令；Hub 口令与配置里的 `gate_token` 统一兼容
- 安全：`/manifest.webmanifest` 的 `start_url` 不再带口令（清单免鉴权可读，旧写法等于泄露视频口令）
- 修复：Hub 状态卡只列 7 项、缺记忆星图(8006)/大平层(8007)/扫码页(8008)/NapCat(8013)等，用户会以为「服务没接进来」；现在按默认端口补全 12 项
- 优化：`/api/status` 的端口探测改为并发，不再一个个 connect 串行阻塞 Hub
- 修复：`/static/*` 的 SVG/ICO/JPG/WEBP 返回正确 MIME（以前 SVG 是 `application/octet-stream`，浏览器不渲染图标）
- 修复：视频页 `facegaze.js` 默认不再 HEAD 探测不存在的 `/static/face/vision_bundle.mjs`（仓库从不附带该资产，只会刷 404）；想用本地模型把 `LOCAL_FACE` 改 true 即可


## v0.3.7

- 修复：一键配置把 DeepSeek API Key 写成**字符串**，而 AstrBot 的 `provider_sources[].key` 是**列表**（可放多把钥匙）——会导致 AstrBot 读不到 Key。现在写成 `["sk-…"]`，并在写入前照常备份 `cmd_config.json`

## v0.3.6

- 修复：向导里填**新的数据目录**时，`apply_config` 只写 `config.json`、不创建该目录，导致口令/户型/视频配置静默失败，页面却显示“配置完成”——现在先建目录，建不了会明确报错
- 修复：配置写入失败时（只读盘、Program Files）给出可读提示，而不是一句 `[Errno 13]`

## v0.3.5

- 修复：配置向导刷新或重开页面后，QQ 号 / DeepSeek API Key / 口令被清空、每次都要重填——现在 `/api/defaults` 会回填已保存的 `config.json`（向导「一键应用」后也会立即回填）
- 修复：`一键配置.cmd` 先开浏览器、后起配置服务，第一次打开常显示“连接被拒绝”——改成先起服务、等 2 秒再开页面
- 修复：`scripts/start-all.ps1` 固定睡 3 秒就打开 Hub，机器慢/首次启动时 Hub 还没监听就报“连接被拒绝”——现在最多等 90 秒，超时会提示去看 `logs\8009.err.log`
- 修复：看门狗每次执行都闪一下 PowerShell 窗口——改用 `wscript` 隐藏启动（`code/tools/run_watchdog_hidden.vbs`），计划任务注册同步更新
- 修复：AstrBot 实例只查 `~/.astrbot_launcher`，装在别的目录/别的盘就永远“找不到实例”——现在会查家目录、`LOCALAPPDATA`、`APPDATA`、`ProgramData`，也支持环境变量 `ASTRBOT_LAUNCHER_DIR`；体检里对“没找到”给出可操作提示（只用网页可跳过）
- 改进：配置服务异常会写 `setup/setup-error.log`（带 traceback），不再只给页面一句“报错”
- 改进：`打开入口.cmd` 首次运行不再被 preflight 的“还没有 config.json”拦住，会直接进配置向导

## v0.3.4

- 新增：桌宠 OBS 直播叠加——`code/app/obs_overlay.py` 提供本地透明背景页面，OBS 里加「浏览器」源指向 `http://127.0.0.1:9455/obs-pet.html` 即可把桌宠叠到直播画面（无需绿幕）
- 新增：桌宠页面支持 `pet-word` 动作消息（提醒到点时会点头）
- 同步：`code/app/petweb/pet.js` 增加「她在做什么」状态气泡（放音乐/翻网页/画画/写字/打游戏…）

## v0.3.3

- 改进：`docs/` 下五个中文文件名改成 ASCII（`setup-checklist.md`、`model-requirements.md`、`login-checklist.md`、`architecture.md`、`ui-design.md`），避免中文文件名在终端、URL、部分编辑器/工具里出问题；文档内容与标题仍是中文
- 同步更新 README、`configure.py` 与文档之间的全部引用

## v0.3.2

- 修复：「自动装机」里 Ollama 下载失败时只显示 winget 的原始报错（`InternetOpenUrl() failed 0x80072efd`），看不懂也照着修不了——现在翻译成「连不上下载源，检查网络/代理，或去 ollama.com 手动装」
- 修复：Ollama 没装上时仍显示「已后台开始拉 qwen3-vl:4b 与 bge-m3」的假成功——现在如实标 ❌「跳过：先装 Ollama」
- 改进：装机结果底部增加汇总行（N 项没装上 / 环境齐了），并在「自动配置完成」里提醒先处理 ❌ 项
- 改进：自动配置结果标注「重写 X 个文件 / Y 处占位符」；为 0 时提示可能已配置过

## v0.3.1

- 修复：全新下载后「生命面板」「记忆星图」「3D 大平层」「QQ 监听」四个模块一启动就报 `ModuleNotFoundError: No module named 'gate'`——它们只从占位符路径（`D:\你的数据目录\tools`）导入共用模块；现在优先从仓库自带的 `code/tools` 导入，占位符保留给配置向导替换
- 验证：全新克隆 + 独立 venv，Hub(8009)、网页聊天(8001)、生命面板(8005)、记忆星图(8006) 均可访问

## v0.3.0

- 新增：`preflight.py` 装机自检——Python 版本、pip、核心依赖、config.json、ffmpeg 逐项 PASS/FAIL，并直接给出下一步命令
- 新增：`requirements.txt`（核心依赖）与 `requirements-optional.txt`（视频/语音可选），不再需要自己猜装什么
- 改进：`打开入口.cmd` / `一键配置.cmd` 改为纯 ASCII 批处理 + `chcp 65001`，先跑自检再启动；没装 Python 时给出明确的下载地址和「勾 Add to PATH」提示，窗口停住不闪退
- 文档：README 新增「装不上怎么办」对照表（缺 Python / 缺依赖 / 未配置 / 缺 ffmpeg）

## v0.2.4

- 修复：`scripts\start-all` 原来拉起的是 `services\` 下的示例栈，且不含视频服务，容易让人以为「只有控制台能用」；现在统一拉起正式栈（Hub / 网页聊天 / 视频通话 / 生命面板 / 记忆星图 / 大平层）并打开 Hub
- 修复：不再锁定 QQ / NapCat 版本，移除版本校验脚本；NapCat 安装目录改为可配置（环境变量 `NAPCAT_APP`），版本按官方文档自行选择
- 修复：示例控制台默认端口 8009 → 8010，避免与 Hub 撞端口
- 清理：移除 16 个调试脚本（`code/tools/_tmp_*`）
- 文档：常见问题补「卡片全灰」「QQ / NapCat 版本」「视频入口」三条

## v0.2.3

- 新增：3 分钟小看门狗——页面服务挂了自动拉起，并周期刷新情绪 / 状态数据

## v0.2.2

- 同步：情绪真实化 Phase A–E（情绪由身体与上下文构造、带惯性、带自我情绪与预期差）
- 新增：思念三源路径、情绪一致性召回、疤痕升级
- 修复：WAL 备份裸拷、PPR 召回崩溃

## v0.2.1

- 新增「学习式检索 Phase 0」shadow 埋点（`code/tools/retrieval_shadow.py`）：在记忆召回决策点记录 query 特征 + 情绪身体状态 + 查回条数，只记不改，为后续「什么时候该查」的门控攒数据
- 埋点挂到 `code/tools/recall.py`（空间 / 主动消息）与 `code/video/server.py`（视频通话召回）

## v0.2.0

- 新增「🧬 身份词 + 一键优化提示词」：只写身份（称呼 / 关系 / 底线），用你自己的 API 把它优化成完整人格提示词，保存为她的身份（`data_dir/video/config.json` 的 persona）
- 文档：配置清单补「记忆内核插件 astrbot_plugin_livingmemory 的安装」——不装它，聊天能回但不会记事
- 修正：许可口径统一为 AGPL-3.0；移除已删除模块（Pico / 眼镜）的文档引用

## v0.1.9

- 修复：桌宠 / 陪玩唤醒台词按小时取模轮换，可能在夜里说出「早上好」；改为先按时段过滤晨昏问候语

## v0.1.8

- 精简：移除眼镜 / 手机中继 / 视觉眼睛 / 游戏控制 / Pico 等外设扩展模块，聚焦核心伴侣体验
- 清理：删除上述扩展对应的服务与工具脚本；核心服务不再引用原外设端口
- 主入口一直只启动 6 个核心服务，本次同步收敛配置与文档

## v0.1.7

- 修复：夜间反思脚本在「future self」步骤引用未定义函数导致崩溃
- 修复：记忆快照按时间戳保留的逻辑丢失日期，可能误删最新快照
- 修复：钉子账本的原话 / 承诺会重复记录，并过滤误入内容
- 修复：一键体检把按需启动的端口误判为失败
- 修复：视频桥接在共享上下文时未同步钉子账本
- 修复：部分 PowerShell 脚本缺 UTF-8 BOM、部分 .cmd 使用 LF 换行（Windows 下可能异常）
- 调整：示例 IP 改为通用示例值

## v0.1.6

- 修复：从 venv 启动时拉起的服务会弹控制台窗口——改为底层 pythonw + 注入 venv site-packages（无窗口且依赖可用）
- `open_entry.py` 与 `code/app/launch_with_check.py` 同步该修复

## v0.1.5

- 修复：视频服务（`code/video/server.py`）在缺少 `code/video/config.json` 时启动崩溃——改为缺省配置兜底
- 新增 `code/video/config.example.json`（视频服务配置模板）；一键配置时自动复制为 `config.json`
- 入口 `open_entry.py` 现在同时拉起视频服务

## v0.1.4

- 新增桌面入口 `code/app/launch_with_check.py`：启动前可视化体检依赖服务，缺失自动拉起，就绪后打开总入口

## v0.1.3

- README 全面重写（功能特性、快速开始、素材导入、文档索引、目录结构、常见问题）
- 新增 CONTRIBUTING.md、CODE_OF_CONDUCT.md、Issue / PR 模板
- 新增 GitHub Actions 自动检查（Python 语法 + JSON 校验）

## v0.1.2

- 文档表述中性化

## v0.1.1

- **许可证切换为 GNU AGPL-3.0**（全项目统一）
- **新增「🎨 素材导入」**（配置向导内）：一键导入 Live2D 模型（保留文件夹结构）、表情包、视频通话背景、桌宠形象，素材只存本地数据目录
- README / 模型需求清单同步更新素材导入位置

## v0.1.0（首次公开发布）

Lysmor 的第一个公开版本，包含：

- **完整参考实现**：聊天、视频通话、生命面板、记忆星图、3D 大平层、画廊、控制台
- **记忆系统**：文档 + 向量检索 + 图记忆，长期记忆与召回
- **情绪与生理层**：情绪、饥饿、口渴、睡眠、精力等状态驱动
- **灾后复活工具**：打包 / 分片上传 / 换机恢复 / 自检 / 应急包（`tools/nirvana/`）
- **可视化装机向导**：账号清单、自动装机（Python / Ollama / ffmpeg / 模型）、声纹与人脸登记、一键配置与自动体检（`setup/` + `configure.py`）
- **日常入口**：`打开入口.cmd` 一键起服务、自动体检、打开总入口
- **可运行最小示例**：`services/` 下六个小服务，先跑起来感受界面
- **三份清单**：配置清单、模型需求清单、登入清单（`docs/`）

## 规划

- 更多界面与交互细节的打磨
- 记忆检索与情绪模型的更多可调参数
- 部署脚本的跨平台支持

---

*本项目的版本号从 v0.1.0 起算；后续更新记录会持续补充。*
