<div align="center">

<img src="logo.png" width="120" alt="在线测试">

# 在线测试 · astrbot_plugin_test

一句话确认 Bot 是否在线，附带运行诊断、使用统计与 WebUI 面板。

![version](https://img.shields.io/badge/version-2.1.0-blue)
![license](https://img.shields.io/badge/license-AGPL--3.0-green)
![astrbot](https://img.shields.io/badge/AstrBot-%E2%89%A54.5-purple)
![python](https://img.shields.io/badge/Python-3.10%2B-3776AB)

</div>

## 简介

「Bot 还在吗？」——这是每个部署者最常被问、也最常自问的问题。

本插件把这件事做成一条指令：发送 `/测试`，立即得到当前时间、运行时长与
消息延迟。需要排查问题时，`/测试状态` 会给出完整运行诊断；`/测试统计`
则记录谁在什么时候测过、测了多少次。

OneBot v11 与 QQ 官方机器人开箱即用：平台名称自动汉化，昵称缺失自动回退，
管理员可用 ID 白名单补齐 QQ 官方机器人缺失的角色信息。

全部功能本地完成，不发起任何外部网络请求，不依赖第三方库。

## 功能

| 能力 | 说明 |
| --- | --- |
| 在线确认 | 当前时间、插件运行时长、端到端消息延迟，模板可自由改写 |
| 详细诊断 | 插件 / AstrBot / Python 版本、进程运行时长、内存、线程数、平台、系统、主机名 |
| 使用统计 | 累计次数、今日次数、独立用户、最近一次、高频用户 Top 5 |
| 冷却保护 | 默认 3 秒用户级冷却，管理员自动豁免，避免群内刷屏 |
| LLM 工具 | 提供 `check_bot_online`，大模型可在对话中主动确认在线状态 |
| 容错渲染 | 模板写错不会崩，未知占位符原样保留；关闭开关自动隐藏整行 |
| 持久化 | KV 存储优先，失败自动降级为 JSON 文件；原子写入、自动裁剪 |
| 国际化 | `zh-CN` / `en-US`，WebUI 切换语言时同步名称、描述与配置文案 |
| 平台兼容 | OneBot v11 / QQ 官方机器人（含 Webhook）等 19 个适配器，平台名汉化、昵称与 ID 缺失自动回退 |
| WebUI 面板 | 插件详情页内查看实时状态、统计、高频用户与最近记录，支持一键清空统计 |

## 指令

| 指令 | 别名 | 权限 | 说明 |
| --- | --- | --- | --- |
| `/测试` | `ping`、`在线`、`在线测试`、`存活` | 所有人 | 确认 Bot 在线，返回时间、运行时长、消息延迟 |
| `/测试状态` | `体检`、`自检` | 所有人（可配置为仅管理员） | 详细运行诊断与使用统计 |
| `/测试统计` | `测试数据` | 所有人 | 累计次数、独立用户、高频用户 |
| `/测试帮助` | `测试指令` | 所有人 | 指令与模板占位符说明 |

> 指令受 AstrBot 的唤醒前缀控制，`/` 为默认前缀，可按你的配置替换为其它前缀或唤醒词。

### 效果示例

```text
/测试

Bot 在线状态确认
当前时间：2026-12-02 10:55:46
运行时长：2 小时 13 分 8 秒
消息延迟：820 ms
Bot 运行正常，未检测到掉线。
发送 /测试状态 可查看详细诊断。
```

```text
/测试状态

Bot 运行诊断
──────────────
版本信息
  插件版本：2.1.0
  AstrBot：4.30.0
  Python：3.13.12
运行状态
  插件运行时长：2 小时 13 分 8 秒
  进程运行时长：1 天 4 小时 2 分 11 秒
  消息延迟：820 ms
  内存占用：312.4 MB
  线程数：24
运行环境
  消息平台：OneBot v11
  适配器 ID：aiocqhttp
  会话类型：群聊
  操作系统：Linux 6.8.0 (x86_64)
  主机名：astrbot-server
使用统计
  累计测试：128 次
  今日测试：6 次
  独立用户：17
  最近一次：2026-12-02 10:55:46 · 真纺
```

## 平台兼容

插件不绑定任何单一适配器，`metadata.yaml` 声明支持 19 个平台。
OneBot v11 与 QQ 官方机器人这两类最常见的 QQ 接入方式做了专门处理：

| 差异点 | OneBot v11（`aiocqhttp`） | QQ 官方机器人（`qq_official`） | 插件处理 |
| --- | --- | --- | --- |
| 平台名称 | `aiocqhttp` | `qq_official` / `qq_official_webhook` | 统一显示「OneBot v11」「QQ 官方机器人」，原始 ID 见 `{platform_id}` |
| 发送者昵称 | 通常有 | 部分事件为空 | 依次回退 `sender.nickname` → 会话 ID → `用户<尾号>` |
| 发送者 ID | 有 | 极少数事件为空 | 回退到会话 ID，避免统计出现空 key |
| 管理员角色 | `event.role` 可用 | 通常不填充 | 用配置项 `admin_user_ids` 手动指定，冷却豁免与仅管理员指令同样生效 |
| 会话类型 | 群聊 / 私聊 | 群聊 / 私聊 / 频道 | `{chat_type}` 输出「群聊」「私聊」 |

配置示例（QQ 官方机器人推荐填写）：

```text
admin_user_ids: 123456789, 987654321
```

## WebUI 面板

安装后在 WebUI「插件 → 在线测试 → 运行状态」打开，页面数据来自插件 Web API，
随主题自动切换深浅色，支持中英文与窄屏。

![运行状态面板](docs/panel.png)

| 区块 | 内容 |
| --- | --- |
| 概览 | 累计测试、今日测试、独立用户、运行时长 |
| 运行环境 | 插件 / AstrBot / Python 版本、进程运行时长、内存、线程、系统、主机名 |
| 高频用户 | 测试次数 Top 5 |
| 最近记录 | 最近 20 条（时间、用户、平台） |
| 配置概览 | 冷却时间、存储后端、管理员白名单人数、诊断权限 |
| 清空统计 | 二次点击确认后清空全部统计 |

面板相关接口（仅登录 Dashboard 后可用）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/astrbot_plugin_test/overview` | 状态与统计快照 |
| POST | `/astrbot_plugin_test/stats/reset` | 清空统计，需 `{"confirm": true}` |

> 面板依赖 AstrBot 的插件 Web API（4.30+ 提供）。低版本 AstrBot 会跳过注册，
> 聊天指令、统计与持久化不受影响。

## 配置

在 WebUI 的「插件 → 在线测试 → 配置」中调整，全部配置项均有默认值。

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `reply_template` | text | 见上例 | `/测试` 的回复模板 |
| `detail_template` | text | 见上例 | `/测试状态` 的回复模板 |
| `stats_template` | text | 见上例 | `/测试统计` 的回复模板 |
| `cooldown_seconds` | float | `3` | 同用户最小测试间隔，`0` 表示不限制 |
| `show_latency` | bool | `true` | 是否展示消息延迟 |
| `show_uptime` | bool | `true` | 是否展示运行时长 |
| `admin_only_detail` | bool | `false` | `/测试状态` 是否仅管理员可用 |
| `max_tracked_users` | int | `200` | 统计保留的用户上限（10–10000） |
| `time_format` | string | `%Y-%m-%d %H:%M:%S` | `strftime` 时间格式 |
| `admin_user_ids` | string | 空 | 管理员 ID 白名单，逗号/空格/换行分隔；用于 QQ 官方机器人 |

### 模板占位符

| 占位符 | 含义 | 可用模板 |
| --- | --- | --- |
| `{time}` | 当前时间 | 全部 |
| `{uptime}` | 插件运行时长 | 全部 |
| `{process_uptime}` | Bot 进程运行时长 | 全部 |
| `{latency}` | 端到端消息延迟 | 全部 |
| `{cost}` | 本次指令处理耗时 | 全部 |
| `{user}` | 触发者昵称 | 全部 |
| `{platform}` | 消息平台展示名（如 `OneBot v11`、`QQ 官方机器人`） | 全部 |
| `{platform_id}` | 适配器原始 ID（如 `aiocqhttp`、`qq_official`） | 全部 |
| `{chat_type}` | 会话类型（群聊 / 私聊） | 全部 |
| `{user_id}` | 触发者用户 ID | 全部 |
| `{version}` | 插件版本 | 全部 |
| `{total}` `{today}` `{users}` | 累计 / 今日 / 独立用户 | 全部 |
| `{last}` | 最近一次测试 | 全部 |
| `{top}` | 高频用户列表 | 统计 |
| `{astrbot}` `{python}` `{memory}` `{threads}` `{os}` `{host}` | 运行环境 | 诊断 |

说明：

- 未知占位符原样保留，便于发现拼写错误，不会导致报错。
- 关闭 `show_latency` 或 `show_uptime` 后，包含对应占位符的**整行**会被隐藏，
  无需手动删模板。

## 安装

### 插件市场

在 AstrBot WebUI 的「插件市场」中搜索「在线测试」，或直接打开
`https://github.com/Care0721/astrbot_plugin_test` 后点击安装。

### 命令行

```bash
cd AstrBot/data/plugins
git clone https://github.com/Care0721/astrbot_plugin_test.git
```

随后在 WebUI「插件」页点击刷新（重载插件）即可。

### 依赖

无第三方依赖，`requirements.txt` 不需要。内存、线程等指标在安装 `psutil`
的环境（AstrBot 官方镜像默认包含）下更完整，缺失时自动降级。

## 数据与隐私

- 统计仅记录：用户 ID、昵称、测试次数、最近测试时间。
- 存储位置：优先 AstrBot 插件 KV 存储；不可用时写入
  `data/plugin_data/astrbot_plugin_test/stats.json`。
- 自动裁剪：最多保留 30 天日期记录、`max_tracked_users` 个用户与最近 20 条记录。
- 不采集消息内容，不发起任何外部请求。

## 常见问题

**Q：为什么运行时长和我预期的「Bot 启动时间」不一致？**
`{uptime}` 是插件实例的加载时长，插件重载后重新计时；`{process_uptime}`
才是 Bot 进程的运行时长（需要 `psutil`）。

**Q：延迟显示「未知」？**
消息时间戳缺失、为 0，或与服务端时钟差异过大（超过 60 秒）时会显示未知，
避免给出误导性数字。

**Q：`/测试状态` 显示的内存占用是整机还是进程？**
是 Bot 进程的常驻内存（RSS），不是整机内存。

**Q：统计会拖慢 Bot 吗？**
统计为纯内存累加，落盘按 5 秒节流，单次开销可忽略。

**Q：QQ 官方机器人上冷却不生效、`/测试状态` 提示仅管理员可用？**
官方机器人一般不提供群管理角色，`event.role` 恒为 `member`。
在配置项 `admin_user_ids` 填入你的用户 ID（`{user_id}` 占位符可查）即可。

**Q：WebUI 里看不到「运行状态」页面？**
确认 AstrBot 版本不低于 4.30，并在插件页刷新一次；页面由
`views/overview/index.html` 提供，插件重载后出现。

## 开发

```bash
# 代码风格检查
ruff check .
ruff format --check .

# 单元测试（无需安装 AstrBot）
python -m unittest discover -s tests -t . -v
```

测试会把插件复制到临时 `data/plugins/` 目录，并按 AstrBot 的真实模块路径
`data.plugins.astrbot_plugin_test.main` 导入，因此同时验证了目录布局与相对导入。

## 更新日志

见 [CHANGELOG.md](CHANGELOG.md)。

## 许可

[AGPL-3.0](LICENSE) © Care
