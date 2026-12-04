# 她的手（services/hands）

`Hub` 的「她 · 此刻」页和视频陪玩侧会探测 `8010` 端口的手部服务。本目录是**最小参考实现**，不包含任何真实输入、游戏内存读取或反作弊绕过。

## 启动

```text
python server.py --port 8010
```

## 接口

| 接口 | 说明 |
|---|---|
| `GET /health` | `{"ok":true}` |
| `GET /running?exe=` | 目标程序是否在运行；参考实现固定返回 `false` |
| `GET /api/state` | 左手/右手状态，只读 |
| `POST /do` | 参考实现返回 `501 reference_only`，不执行真实操作 |
| `GET /` | 简单状态页 |

## 接入自己的实现

1. 让 `GET /api/state` 返回：

```json
{
  "ok": true,
  "hands": [
    {"side": "left", "state": "idle"},
    {"side": "right", "state": "idle"}
  ]
}
```

2. 如需真实输入，请在你自己的服务中实现 `/do`，并自行处理权限、游戏条款、反作弊与误操作风险。参考实现不提供这部分能力。

## 参考代码与数据约定

完整字段约定、生命状态与激素字段示例见：`docs/REFERENCE-INTEGRATION.md`。
