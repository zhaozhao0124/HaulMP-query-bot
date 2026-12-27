# HaulMP 查询 · QQ 机器人

只查 **HaulMP**，不查 TruckersMP。群里直接发：

---

**不需要 @ 机器人**。普通查询回复一条纯文字（QQ 里长按即可整段复制）；`HMP定位` 会回复玩家位置的地图截图。

> 本仓库只保存程序源码和示例配置。真实的 `.env`（包含 OneBot Token、机器人 QQ）以及 `data/`（玩家缓存、每日里程、在线记录）不会提交到 Git；首次运行时 `data/` 会自动创建。

---

## 指令菜单

群里发送 `HMP菜单` 即可查看所有可用指令（`HMP` 与 `菜单` 之间可以带空格）。

菜单只返回指令名称名单（不带作用、用法或说明文字），与用法提示一样都由 `hmp_bot/commands.py` 的 `COMMANDS` 指令清单自动生成：以后新增功能时在清单里加一条 `CommandSpec`，新指令会同时出现在菜单里并可通过 `pattern` 自动参与解析。

---

## 健康检查

机器人进程启动时会额外监听本地健康检查地址（默认 `http://127.0.0.1:8090/health`，可在 `.env` 用 `HEALTH_ENABLED` / `HEALTH_HOST` / `HEALTH_PORT` 调整）：

- OneBot 已连接：HTTP 200，`ok:true`，并返回 `onebot_connected`、版本、运行时间和最近事件时间；
- OneBot 未连接：HTTP 503，`ok:false`。

该地址只绑定本机，供 Uptime Kuma、绿叶主站的运维监控脚本等本机服务检查，不暴露公网。它与 `python -m hmp_bot.server` 的文字查询 API（默认 8080）相互独立。

---

## 触发规则

```text
HMP查询 chengyu520
HMP查询 66507
HMP查询chengyu520
HaulMP查询 chengyu520
```

- 整条消息必须匹配，普通聊天里出现“HMP查询”不会触发。
- 不需要 @，私聊/群聊都可以。
- 查询 / 服务器 / 定位默认 8 秒冷却；`HMP菜单` 不占冷却。
- 普通查询只发文字；`HMP定位` 会发送一张玩家位置的地图截图。
- 不发头像、不显示支持者、不显示论坛在线。

---

## 服务器在线人数

群里发送：

```text
HMP服务器
```

机器人会读取 HaulMP 官方服务器接口 `https://map.haulmp.com/api/servers`，列出每个服务器的名称、在线状态和当前在线人数，以及合计人数。

---

## 玩家地图定位

```text
HMP定位 kyyz
HMP定位+kyyz
HMP定位kyyz
```

- 玩家必须正在游戏在线；机器人会从实时地图读取玩家所在的服务器与坐标。
- 机器人使用 **HaulMP 官网同一套公开矢量瓦片和 Lambert 圆锥投影**（zoom 13 近景）实时渲染玩家附近地图，生成 1440×1000 的定位卡片。道路、场地、建筑按官网样式绘制，不再使用静态底图；同服其他在线玩家显示为蓝点，查询目标为绿点；底部显示头像占位、玩家名、服务器状态和国家/城市。
- 文字中只附带玩家名称、服务器和所在位置，不显示坐标或官方地图链接。
- 若玩家离线、地图接口或瓦片加载失败，会回复文字提示。地图瓦片直接从 `map.haulmp.com` 读取，运行环境需要能访问该站点。
- 定位图使用 Pillow + mapbox-vector-tile + pyproj 处理，见 `requirements.txt`；使用 Docker 部署时需重新构建镜像安装依赖。
- 定位卡片使用 `hmp_bot/assets/NotoSansSC-VF.ttf`（Noto Sans SC，SIL OFL 1.1，许可证见 `hmp_bot/assets/NotoSansSC-OFL.txt`）。

---

解析顺序：
1. 先按数字 handle 查 HaulMP API（有些用户 handle 就是数字）
2. 失败则访问公开主页 `https://forum.haulmp.com/id/{HMP_ID}`
3. 从 `canonical` / `og:url` 解析出用户名
4. 再用用户名查完整资料

---

| 字段 | HaulMP 来源 |
|---|---|
| 玩家名称 | `member.displayName` |
| HMP ID | `member.playerNo`（没有则用 handle） |
| 玩家用户名 | `member.handle` |
| 注册日期 / 天数 | `member.memberSince` |
| 所属分组 | `member.roleName` / `memberRoles` |
| 所在车队 | `member.company.name/tag` |
| 车队职位 | VTC 公开 roster 的 `role` |
| 总里程 | `member.km` / roster `kmTotal` |
| 今日里程 | 实时总里程 − 今日零点基线（后台自动记录总里程） |
| 是否封禁 / 原因 | `member.suspended` |
| 历史封禁 | `—`（HaulMP 没有公开历史次数） |
| 在线状态 | `map.haulmp.com/api/live` 实时匹配，只看游戏在线 |
| 上次在线 | 后台轮询游戏在线地图，记录最后一次确认游戏在线的时间 |
| 运输/驾驶 | `member.deliveries` + `member.driving.hours` |

---

### “上次在线”和“今日里程”说明

- **上次在线**：机器人每隔 `PRESENCE_POLL_SECONDS`（默认 30 秒）在后台读取游戏在线地图，记录最后一次确认游戏在线的时间。只使用游戏在线状态，不读取论坛 `lastSeen` / `lastActive`，也不使用 VTC 的 `lastDrive`。因此最多有一个轮询间隔的误差；机器人关闭期间无法记录在线。
- **今日里程**：每次查询都会读取个人主页的实时总里程。机器人启动时以及每天 `23:59:25` 之后、零点之后，会在后台刷新已知玩家的总里程，并把零点前最后一次读取的总里程保存为今日基线，所以不需要当天先查询再跑车。今日里程 = 当前总里程 − 今日基线。
- 若机器人跨日时没有运行，停机期间的里程无法补算；当天第一次记录会从当时的实时总里程开始累计。升级后旧版 `data/game_presence.json` 中不准确的在线记录会被忽略，改由后台轮询重新记录。

---

## 文件结构

```text
hmp_bot/
  bot.py                 触发、冷却、发送文字
  commands.py            指令清单、自动生成菜单与用法
  health.py              本地 /health 健康检查
  map_render.py          玩家定位图（官网矢量瓦片 + LCC 投影 + Pillow 渲染）
  assets/NotoSansSC-VF.ttf  定位卡片使用的中文字体（OFL）
  names.py               玩家名归一化（游戏内名称 / 用户名匹配）
  presence.py            只来自实时地图的游戏在线记录
  daily.py               今日里程基线计算
  service.py             只调用 HaulMP
  providers/haulmp.py    forum + VTC roster
  render/text.py         纯文字格式
  server.py              HTTP 文字接口
  onebot/client.py       OneBot v11 WebSocket 客户端
  onebot/protocol.py     “HMP查询 xxx” 解析
tests/
  test_protocol.py
  test_text.py
  test_service.py
  test_bot.py
  test_server.py
  test_ws_client.py
```

---

### 历史封禁次数为什么没有

HaulMP 公开主页只有 `suspended` 当前状态，没有历史封禁次数。不编造数据，所以显示「暂无公开数据」。
