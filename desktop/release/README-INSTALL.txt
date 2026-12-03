Lysmor Desktop 安装说明
=======================

1. 把压缩包解压到任意位置（中文路径也可以，安装器会处理）。
2. 双击 Install-Lysmor.cmd。
3. 安装器会把程序装到：
   %LOCALAPPDATA%\Programs\Lysmor
   并创建桌面快捷方式 Lysmor。
4. 双击桌面 Lysmor 启动。

为什么不能直接从压缩包目录运行？
因为实测 PyInstaller 产物从含中文的启动目录运行时，
创建 %LOCALAPPDATA%\Lysmor 数据目录会报 WinError 5。
安装到纯 ASCII 路径后正常。

安装器不会：
- 上传账号、密码、DeepSeek Key
- 删除本地账号/记忆数据
- 覆盖旧的用户数据目录 %LOCALAPPDATA%\Lysmor

要求：
- Windows 10/11 x64
- Microsoft Edge WebView2 Runtime
