# HaulMP 查询 · QQ 文字机器人

只查 **HaulMP**，不查 TruckersMP。群里直接发：

```text
HMP查询 kyyz
```

**不需要 @ 机器人**，机器人回复一条纯文字，QQ 里长按即可整段复制。

> 本仓库只保存程序源码和示例配置。真实的 `.env`（包含 OneBot Token、机器人 QQ）以及 `data/`（玩家缓存、每日里程、在线记录）不会提交到 Git；首次运行时 `data/` 会自动创建。

```text
【HaulMP 玩家查询】
━━━━━━━━━━━━
HMP ID：66507
玩家名称：Lvye-Cheng Yu Ya
玩家用户名：@chengyu520
注册日期：2026-11-15 08:39（24 天）
所属分组：玩家
所属车队：绿叶物流 | LvYe Logistics [LVYE]
总里程：2,155 km
今日里程：暂无公开数据
是否封禁：否
历史封禁：—
在线状态：游戏离线
上次在线：1 天前
运输/驾驶：1 单 · 1.6 h
━━━━━━━━━━━━
数据来源：HaulMP
```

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
- 群里默认 8 秒冷却。
- **不发头像、不发图片、不显示支持者、不显示论坛在线**。

### 按 HMP ID 查询

现在直接支持：

```text
HMP查询 66507
HMP查询 9415
```

解析顺序：

1. 先按数字 handle 查 HaulMP API（有些用户 handle 就是数字）
2. 失败则访问公开主页 `https://forum.haulmp.com/id/{HMP_ID}`
3. 从 `canonical` / `og:url` 解析出用户名
4. 再用用户名查完整资料

不需要手动映射。  
`data/hmp_ids.json` 只是解析成功后的缓存，用来加速下次查询。整个 `data/` 都是运行期私有数据，已被 `.gitignore` 排除。

---

## 只保留 HaulMP

项目里已经没有：

- TruckersMP API
- TMP ID / Steam ID / TMP 封禁历史
- Trucky / World of Trucks
- HMP 外部 API
- 图片卡片渲染

只调用：

```text
https://forum.haulmp.com/api/forum/u/{handle}
https://vtc.haulmp.com/api/public/company/{slug}
```

所以不需要 Pillow，也没有图片。

---

## 方式一：直接当 QQ 机器人（OneBot v11）

适合你已经有 SnowLuma / NapCat / LLOneBot 的情况。

### 1. SnowLuma 开 OneBot WS

打开 SnowLuma 后台（第一个 `5099`，第二个 `5100`）：

1. 左侧 **节点配置**
2. 选中 QQ
3. **WS 服务端** → 新建
4. 端口 `3001`
5. Token 自己设一个

宿主机地址：

| 部署 | WebUI | hmp-query 填 |
|---|---:|---|
| 第一个 SnowLuma | 5099 | `ws://127.0.0.1:3001` |
| 第二个 SnowLuma | 5100 | `ws://127.0.0.1:3011` |

### 2. 安装

```bash
cd /www/wwwroot/hmp-query
python3 -m venv .venv
. .venv/bin/activate
# 没有第三方依赖，requirements 可为空
```

### 3. `.env`

```dotenv
ONEBOT_WS_URL=ws://127.0.0.1:3001
ONEBOT_ACCESS_TOKEN=你的Token
BOT_QQ=机器人QQ号

TRIGGER_WORDS=HMP查询,HaulMP查询
ALLOW_GROUPS=
COOLDOWN_SECONDS=8
CACHE_TTL=300
QUOTE_REPLY=true
DATA_DIR=data
REQUEST_TIMEOUT=9
TZ=Asia/Shanghai
```

### 4. 测试

```bash
python -m hmp_bot.cli kyyz
```

### 5. 启动

```bash
python -m hmp_bot
```

看到：

```text
HaulMP 查询机器人启动（不需要 @）
OneBot 已连接
机器人账号: xxx
```

### 6. 群里发

```text
HMP查询 kyyz
```

---

## 方式二：HTTP 文字接口

如果你之后接 AstrBot / NoneBot2 / Koishi，只跑文字服务：

```bash
python -m hmp_bot.server --host 127.0.0.1 --port 8080
```

```text
GET http://127.0.0.1:8080/api/text/kyyz
```

返回就是上面那段文字。机器人只需要 GET 然后原样发送。

---

## 数据字段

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
| 今日里程 | HaulMP 公开接口无字段，显示「暂无公开数据」 |
| 是否封禁 / 原因 | `member.suspended` |
| 历史封禁 | `—`（HaulMP 没有公开历史次数） |
| 在线状态 | `map.haulmp.com/api/live` 实时匹配，只看游戏在线 |
| 上次在线 | `member.lastSeen` / `lastActive` |
| 运输/驾驶 | `member.deliveries` + `member.driving.hours` |

---

## 文件结构

```text
hmp_bot/
  bot.py                 触发、冷却、发送文字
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

没有 Pillow、aiohttp、playwright、Docker 依赖。

---

## 自动测试

无需安装第三方依赖，在项目根目录运行：

```bash
python -m unittest discover -s tests -v
```

---

## 常见问题

### 发了没反应

- 消息必须是完整命令：`HMP查询 kyyz`
- 不要写成 `查询 kyyz` 或 `今天 HMP查询 kyyz`
- 看日志有没有 `HaulMP 查询 kyyz`

### 提示未找到

- 确认 HaulMP 用户名正确，例如 `kyyz`
- 浏览器打开 `https://forum.haulmp.com/u/kyyz` 能访问
- 数字 handle 也可以，例如 `3485224306`

### 401 / 连接失败

- `ONEBOT_ACCESS_TOKEN` 和 SnowLuma 里的 Token 不一致
- 端口写错：第一个 `3001`，第二个容器 `3011`
- SnowLuma 的 WS 服务端没启用

### 历史封禁次数为什么没有

HaulMP 公开主页只有 `suspended` 当前状态，没有历史封禁次数。不编造数据，所以显示「暂无公开数据」。
