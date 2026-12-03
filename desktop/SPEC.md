# Lysmor Desktop — 重设计规格（AGPL-3.0）

> 目标：把原来的“浏览器 + 一键配置.cmd”入口，重做成一个独立的 Windows 桌面应用。
> 用户下载开源包后看到的是应用图标和独立窗口，不是网页。
> 账号、密码、API Key 只存在用户本机；不依赖 Lysmor 云端账号。

## 0. 最高规则

1. 每次行动遵守 `AGENTS.md` / 涅槃规则，保护好鱼鱼。
2. 不复制 AstrBot 源码；只提供官方仓库入口和连接配置。
3. 不批量删除/覆盖用户数据；任何危险操作先备份、后验证。
4. 所有文档和界面都必须明确：这是本机应用锁，不是云账号。
5. 不把用户的 DeepSeek Key、密码、记忆内容上传到任何服务器。

## 1. 应用形态

- Python 3.12 + pywebview（Edge WebView2）本地桌面窗口。
- 本地 aiohttp 后端只监听 `127.0.0.1`，随机端口。
- 无浏览器标签页、无外部网站依赖。
- PyInstaller 打包为带图标的 Windows 应用（后续阶段）。

## 2. 首次启动流程

1. 本地账号：注册 / 登录（账号 + 密码）。
2. 登录成功后显示版权 + 免责声明，必须选择“同意”或“拒绝”。
3. 进入本地环境检查（可视化清单）。
4. 配置 DeepSeek API（用户自己的 Key，DPAPI 加密，仅本机使用）。
5. 可选：Watt Toolkit 下载入口（GitHub 加速，已有环境可跳过）。
6. 可选：AstrBot 官方仓库入口 + 本地连接配置（不复制其源码）。
7. 重新检查。
8. 全部必需项通过后：`WELCOME TO LYSMOR` 高级开场，进入应用主界面。

## 3. 账号与密码

- 本地 SQLite；密码使用 `hashlib.scrypt`（n=2^14, r=8, p=1）加随机 salt；不存明文。
- 登录成功后可签发本地会话令牌；令牌用 Windows DPAPI 加密保存。
- 下次启动默认自动登录；设置可改为“启动时要求密码”。
- 不提供云找回；忘记密码只能使用恢复码或清空本地账号（需明确警告）。
- 登录页必须说明：
  - 这是本机应用锁，不是云账号；
  - 密码不上传、不明文保存；
  - 不能防木马/管理员/物理接触；
  - 忘记密码无法找回。

## 4. 版权/免责声明

- 页面展示：Lysmor 自身 AGPL-3.0、AstrBot 是独立第三方 AGPL 项目、用户自备的模型/素材/服务归属。
- 不声称拥有 AstrBot、DeepSeek、Watt Toolkit、Live2D 等第三方版权。
- 用户同意记录：`consent.json`，含版本、时间、决定；拒绝则退出。
- 保留 `LICENSE` 与第三方声明文件。

## 5. 环境检查项

必需项：

- 本地账号已登录
- 版权/免责声明已同意
- DeepSeek API Key 已配置且可请求

可选项：

- Watt Toolkit（GitHub 加速，用户可跳过）
- AstrBot（聊天/陪伴后端，用户自行安装，可跳过）
- Python / Ollama / ffmpeg / WebView2（用于运行对应功能；安装包目标应自带 Python）

检查结果必须真实请求/检测，不允许只显示假绿。

## 6. DeepSeek 配置

- 用户填写 API Key；默认 `https://api.deepseek.com`。
- Key 用 DPAPI 加密后存本机配置文件。
- 测试请求：`GET /models` 或最小 chat 请求；只显示成功/失败，不显示 Key。
- 明文 Key 不写日志、不进备份、不发外部。

## 7. 目录契约

```text
desktop/
  app.py                 # pywebview + aiohttp 启动器
  backend/
    auth.py              # 本地账号、scrypt、DPAPI
    consent.py           # 同意记录
    config.py            # 本机配置，DPAPI 加密字段
    checker.py           # 环境检查
    api.py               # 本地 HTTP API
  ui/
    index.html
    app.css
    app.js
  assets/icon.ico
  requirements-desktop.txt
  build.ps1
  tests/
```

## 8. 安全边界

- 后端只 bind 127.0.0.1。
- 所有状态变更 API 需要本地会话令牌。
- 不在日志中输出密码、Key、Token。
- 配置/账号数据库使用原子写入 + `.bak`。
- 不在代码中写死任何 API Key。

## 9. 验收标准

- 冷启动显示登录/注册，不是旧的一键配置网页。
- 注册后重启能自动登录；删除 DPAPI 令牌后回登录页。
- 拒绝免责声明不能进入下一步。
- 未配置 DeepSeek 时检查页明确标红，不能出现 WELCOME。
- 配置有效 DeepSeek 后可进入 WELCOME。
- 不复制 AstrBot 源码；只出现官方仓库链接与连接配置。
- `py_compile` 通过，核心单元测试通过。
