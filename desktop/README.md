# Lysmor Desktop

Lysmor Desktop 是 Lysmor 的新桌面入口。目标是让用户下载后得到一个带图标的独立应用，而不是先打开浏览器、再手动运行一堆脚本。

## 开发运行

```powershell
cd desktop
python -m pip install -r requirements-desktop.txt
python app.py
```

后端只监听 `127.0.0.1`，UI 位于 `desktop/ui`。

## 打包

```powershell
cd desktop
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

输出：

```text
desktop\dist\Lysmor\Lysmor.exe
```

## 当前阶段（MVP）

- 本地账号：注册/登录，scrypt 哈希，DPAPI 自动登录令牌
- 会话安全：30 天过期、改密/退出吊销
- 版权/免责声明：同意记录按账号保存
- 环境检查：DeepSeek、Watt Toolkit、AstrBot 等
- DeepSeek Key：本机 DPAPI 加密，不上传
- 设置页：自动登录开关、修改密码、重新配置入口、退出登录
- WELCOME TO LYSMOR：必需项通过后进入
- 安装器：安装到 `C:\ProgramData\Lysmor`（纯 ASCII，不依赖用户名）
- 卸载器：默认保留账号/Key/数据，只有 `-RemoveData` 才删数据

## 收尾清理

每次开发/打包完成后运行：

```powershell
cd desktop
.\tools\clean.ps1            # 只检查，不删除
.\tools\clean.ps1 -Apply     # 删除 PyInstaller 中间目录/spec/缓存
```

可选：

```powershell
-IncludeDeps         # 删除 .deps（下次构建需重新下载）
-IncludeRawBuild     # 删除 dist\Lysmor（保留 zip）
-IncludeOldBackups   # 保留最新一份旧版本备份，删除更老的
```

清理脚本会先验证：

```text
已安装的 Lysmor.exe 存在
安装包 zip 存在
```

验证失败则拒绝删除。账号、密码、Key、鱼鱼数据、源码、安装包永远不在清理范围。

## 边界

- 本应用不复制 AstrBot 源码；只提供官方仓库入口和连接配置。
- 不收集用户密码、API Key、记忆内容。
- 应用锁是本机 UI 锁，不能防木马、管理员或物理接触。
- 第三方组件、模型、素材版权归各自作者。

## 已知问题：启动目录不能含中文

实测同一个 `Lysmor.exe`：

```text
从 <repo>\desktop\dist\Lysmor 启动
→ PermissionError [WinError 5]，无法创建 %LOCALAPPDATA%\Lysmor

复制到 C:\LysmorTest（纯 ASCII 路径）启动
→ 正常进入登录页，数据目录创建成功
```

结论：这是启动路径/packaging 在中文路径下的兼容问题，不是账号权限或应用代码写错。

打包/安装要求：

```text
最终安装目录必须是纯 ASCII 路径
推荐：C:\Users\<用户>\AppData\Local\Programs\Lysmor
不要装到桌面上的 "AI伴侣开源版" 中文目录
```

开发时也请从 ASCII 输出目录运行构建产物。

## 桌面生命周期（v0.4.3）

- 单实例：重复双击只恢复并前置已有窗口，不创建第二个实例。
- 窗口状态：退出时记住大小、位置和最大化；下次打开恢复，越界位置自动回退。
- 本机日志：`%LOCALAPPDATA%\Lysmor\logs\desktop.log`，1 MB 滚动保留 3 份。
- 错误处理：未处理异常写入日志并弹可读提示，不会无提示消失。
- 快捷键：`Ctrl+,` 设置，`F5` 刷新，`Esc` 关闭弹窗。
- 本地 API 访问日志不记录 `?t=` 令牌。

## 托盘行为（v0.4.4）

- 点窗口关闭：窗口收进 Windows 通知区域，桌面壳继续运行。
- 双击/左键托盘图标：恢复窗口。
- 托盘右键：打开 Lysmor / 退出 Lysmor。
- 托盘不可用时自动回退为正常关闭。
- 托盘图标使用官方月牙图标。

## 内置 Hub（v0.4.5）

- 安装包内含开源包 Hub（`code/hub` 的 v5 暖滩 UI 与只读本机 API）。
- 启动桌面壳时：若 9440/8009 已有 Hub，直接复用；若都没有，自动在 `127.0.0.1:8009` 启动内置 Hub。
- 内置 Hub 使用 `%LOCALAPPDATA%\Lysmor\hub` 作为可写目录，不写入源码目录。
- 桌面壳退出时关闭自己启动的 Hub；收进托盘时保持运行。
- AstrBot / 网页聊天 / 视频等服务不随包内置，仍由使用者自己的本机栈提供。
