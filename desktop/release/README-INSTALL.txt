Lysmor Desktop 安装说明
=======================

重要：不要直接双击压缩包里的 Lysmor.exe。
请先双击 Install-Lysmor.cmd 安装，之后从桌面 Lysmor 快捷方式启动。

步骤：
1. 解压压缩包（解压到中文目录也可以，安装器会处理）。
2. 双击 Install-Lysmor.cmd。
3. 安装器会弹出文件夹选择框，默认：
   D:\Lysmor
   你可以改选其他目录，但必须是纯英文/ASCII 路径。
4. 安装完成后会创建桌面快捷方式 Lysmor。
5. 双击桌面 Lysmor 启动。

为什么不能直接运行压缩包里的 exe？
实测 PyInstaller 产物从含中文的启动目录运行时，
创建 %LOCALAPPDATA%\Lysmor 会报 WinError 5。
安装器会把程序放到纯 ASCII 路径，避开这个问题。
默认安装路径 D:\Lysmor；程序、账号、日志、内置 Hub 都在同一个文件夹，账号数据在 D:\Lysmor\data。

安装器不会：
- 上传账号、密码、DeepSeek Key
- 删除本地账号/记忆数据
- 覆盖陌生目录（目标已存在但不是 Lysmor 时直接拒绝）
- 强制结束正在运行的 Lysmor（会提示先关闭）

安装器会：
- 覆盖旧 Lysmor 安装前先备份到 Lysmor.bak-时间戳
- 拷贝失败时自动恢复旧版本
- 安装失败时用中文提示原因

常见问题：
- 双击 Install-Lysmor.cmd 被 SmartScreen 拦：
  点“更多信息” → “仍要运行”。
- 安装成功但窗口一闪而过：
  安装已经完成；请直接双击桌面 Lysmor。
- 安装失败提示“Lysmor 正在运行”：
  先退出 Lysmor，再重新运行 Install-Lysmor.cmd。
- 卸载：
  先退出 Lysmor，双击 Uninstall-Lysmor.cmd；默认只删程序，保留账号/Key/数据。
  如确认不再使用，可显式使用 Uninstall-Lysmor.ps1 -RemoveData 删除数据。
- 需要换安装目录：
  使用 Install-Lysmor.ps1 -Destination "D:\Apps\Lysmor"（路径必须纯 ASCII）。

要求：
- Windows 10/11 x64
- Microsoft Edge WebView2 Runtime
