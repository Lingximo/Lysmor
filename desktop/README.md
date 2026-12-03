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
- 版权/免责声明：同意记录按账号保存
- 环境检查：DeepSeek、Watt Toolkit、AstrBot 等
- DeepSeek Key：本机 DPAPI 加密，不上传
- WELCOME TO LYSMOR：必需项通过后进入

## 边界

- 本应用不复制 AstrBot 源码；只提供官方仓库入口和连接配置。
- 不收集用户密码、API Key、记忆内容。
- 应用锁是本机 UI 锁，不能防木马、管理员或物理接触。
- 第三方组件、模型、素材版权归各自作者。
