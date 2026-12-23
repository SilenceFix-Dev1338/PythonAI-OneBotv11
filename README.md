# QQ AI Bot 🤖

> 一个 QQ 机器人，接入 OneBot V11 协议，把 DeepSeek / GLM / Qwen / 任意 OpenAI 兼容大模型装进你的 QQ 群和私聊。

![Python](https://img.shields.io/badge/Python-2.7%20%7C%203.4%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)
![Platform](https://img.shields.io/badge/platform-Windows%20Server%202012%20R2%2B-lightgrey)
![Memory](https://img.shields.io/badge/RAM-~40MB-success)

**零依赖 · 单文件 · 低内存 · 双击即用。** 不装 pip 包，不配环境变量，一个 `bot.py` 走天下。

---

## ✨ 特性

- **🔌 OneBot V11 标准协议** —— WebSocket 正向连接，手写 RFC6455 分帧实现，无任何第三方库
- **🧠 主流大模型即插即用** —— 内置 DeepSeek / GLM / Qwen 通道，支持任意 OpenAI 兼容 API
- **📥 自动拉取模型列表** —— 填入 Token 自动获取该账号可用模型，选个序号就完事
- **🧙 交互式配置向导** —— 第一次运行跟着提示走，配置自动落盘，下次启动直接沿用
- **💬 私聊 + 群聊双支持** —— 私聊直接对话；群聊 @机器人 或 `ai ` 前缀触发
- **⌨️ 斜杠命令系统** —— `/help` `/new` `/ping`，无需 @ 即可触发
- **🔁 断线自动重连** —— 5 秒重连 + 5 秒心跳，面板重启无需人工干预
- **📝 聊天记录落盘** —— 自动保存到 `chatlog.txt`，满 5MB 自动轮转
- **🪶 极致轻量** —— 常驻内存约 40MB，老爷机 / 便宜 VPS 都能跑

---

## 🚀 快速开始

### 1. 拉取代码

**国外：**

```bash
git clone https://github.com/SilenceFix-Dev1338/PythonAI-OneBotv11.git
cd PythonAI-OneBotv11
```

或 wget / curl 直接拉压缩包：

```bash
wget https://github.com/SilenceFix-Dev1338/PythonAI-OneBotv11/archive/refs/heads/main.tar.gz -O bot.tar.gz
tar xzf bot.tar.gz && cd PythonAI-OneBotv11-main
```

**国内（直连慢/失败时走代理）：**

```bash
git clone https://v4.gh-proxy.org/https://github.com/SilenceFix-Dev1338/PythonAI-OneBotv11.git
cd PythonAI-OneBotv11
```

或：

```bash
wget https://v4.gh-proxy.org/https://github.com/SilenceFix-Dev1338/PythonAI-OneBotv11/archive/refs/heads/main.tar.gz -O bot.tar.gz
tar xzf bot.tar.gz && cd PythonAI-OneBotv11-main
```

### 2. 准备一个 OneBot V11 协议端

任意支持 OneBot V11 正向 WebSocket 的 QQ 协议端均可，例如：

| 协议端 | 说明 |
|---|---|
| [OpenQQ](https://github.com/feijx3/OpenQQ) | 有头 QQ，推荐 |
| [NapCatQQ](https://github.com/XingYunStar/NapCatQQ) | 无头 QQ |
| [Lagrange.OneBot](https://github.com/LagrangeDev/Lagrange.Core) | .NET 实现 |

在协议端面板中**添加一个 WebSocket 服务端**（正向 WS），记住地址、端口和 Token。

### 3. 运行（OneBot 协议端模式）

双击 `启动OneBot.bat`（或手动执行 `python bot.py`），跟随向导：

```
请选择你要接入的大模型:
  1. DeepSeek
  2. GLM
  3. Qwen
  4. 自定义
输入选项(1-4): 1
请输入 API Token/Key(获取可用模型的前提): sk-xxxxxxxx
正在获取可用模型列表...
可用模型(3个),输入序号选择:
  1. deepseek-chat
  2. deepseek-reasoner
  3. deepseek-coder
模型序号(1-3)或直接输入模型名: 1
AIModel已写入到aimodel.cfg
请连接ws {需在面板上添加ws协议服务端} 按回车下一步
Host: [请填写面板host地址] 127.0.0.1
Port: [端口] 3001
Token [tip:面板设置Token] (可留空直接回车): your-token
OneBot配置已保存到onebot.cfg
正在连接 127.0.0.1:3001 ...

OneBotV11协议连接成功!
等待QQ消息... (私聊直接回复; 群聊需@我或以 "ai " 开头)
```

搞定。发条私聊试试。

## 🏛️ 官方QQBot模式（gfbot.py）

不走 OneBot，直接对接 **QQ 开放平台官方机器人**（q.qq.com，官方审核通道）：

- 🔐 `AppID` + `AppSecret` 鉴权，AccessToken 自动获取、提前 5 分钟自动续期
- 🔌 直连官方 WS 网关 `api.sgroup.qq.com/websocket`，op10 hello / op2 identify / 心跳全自动
- 💬 群聊 @机器人（`GROUP_AT_MESSAGE_CREATE`）+ 单聊（`C2C_MESSAGE_CREATE`）双支持
- 📨 被动回复自动携带 `msg_id` + `msg_seq`，窗口与频控内不丢消息；消息 ID 自动去重防重复推送
- 🧠 **检测到 `aimodel.cfg` 自动沿用**，无需重新配置模型
- 🖥️ Computer Use 工具同款可用（use 文件夹沙箱、白名单命令、文件读写），官方模式下不支持@指定成员

**运行：** Windows 双击 `启动官方QQBot.bat`；Linux 执行 `./start_qqbot.sh`。按提示填 `AppID` / `AppSecret`（写入 `qqbot.cfg`，已 gitignore）。

> 官方平台限制：群聊被动回复窗口 5 分钟 / 每条消息最多回 5 次；主动消息有配额频控。机器人需在开放平台配置 intents 并上线后才能收到群聊事件。

---

## 💬 聊天规则

| 场景 | 触发方式 |
|---|---|
| 私聊 | 直接发消息，每条都会回复 |
| 群聊 | **@机器人** 或消息以 `ai ` 开头（如 `ai 今天天气怎么样`） |
| 命令 | 以 `/` 开头，**私聊群聊均无需 @** |

---

## ⌨️ 命令

```
---Python AI Menu---
/help 获取帮助
/new 新对话
/ping 检查连接模型延迟
--------------------
```

| 命令 | 功能 |
|---|---|
| `/help` | 输出上面的菜单 |
| `/new` | 清空当前会话的对话历史，开启新对话（私聊群聊独立计数） |
| `/ping` | 实测一次到模型 API 的请求延迟 |

---

## 🤖 支持的模型

| 选项 | 服务商 | 默认 API 地址 |
|---|---|---|
| 1 | DeepSeek | `https://api.deepseek.com/v1` |
| 2 | GLM (智谱) | `https://open.bigmodel.cn/api/paas/v4` |
| 3 | Qwen (通义千问) | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| 4 | 自定义 | 自己填，任意 OpenAI 兼容接口（`/chat/completions`） |

选 1-3 后输入 Token 即可**自动获取该账号下的可用模型列表**；拉取失败时回退为手填模型名。

---

## ⚙️ 配置文件

首次运行向导会自动生成，之后可直接改文件：

**aimodel.cfg**

```ini
api_key=sk-xxxxxxxx
base_url=https://api.deepseek.com/v1
model=deepseek-chat
provider=DeepSeek
```

**onebot.cfg**

```ini
host=127.0.0.1
port=3001
token=your-token
```

> ⚠️ 两个配置文件与 `chatlog.txt` 已在 `.gitignore` 中排除，不会被提交。含密钥的文件**不要**上传到任何公开仓库。

---

## 📦 环境要求

- Python **2.7** 或 **3.4 及以上**（纯标准库，无需 `pip install` 任何东西）
- **Windows**：Server 2012 R2+（双击 `启动OneBot.bat` / `启动官方QQBot.bat`）
- **Linux**：Ubuntu 20+ / Debian 11+ / CentOS 7+（`./start_onebot.sh` / `./start_qqbot.sh`）
- 一个跑着 OneBot V11 正向 WS 的 QQ 协议端
- 一个大模型 API Key

## 🪶 资源占用

| 指标 | 数值 |
|---|---|
| 磁盘 | 单文件 ~20KB |
| 常驻内存 | ~40MB |
| 网络重连 | 断线 5 秒自动重连，每 5 秒心跳保活 |

---

## 📨 独立发送窗口（panel.py）

cmd 与发送窗口分离。先启动 bot.py（OneBot 模式），再双击 `启动发送窗口.bat`（Linux: `./start_panel.sh`）打开独立 GUI 窗口：

- 左侧：实时聊天记录（收到的消息 + 机器人回复 + 系统行）
- 右侧：私聊/群聊切换、目标 QQ/群号、**发送**按钮、运行时间、onebot 连接状态
- 输入框：**Enter 发送**，**Ctrl+Enter 换行**，中文输入法回车不上屏
- 走本机 127.0.0.1:8765 控制端口，与 bot 的 OneBot 连接共用同一条 WS

---

## 🖥️ Computer Use 模式

启动后自动在程序目录创建 `use/` 文件夹——这是机器人的**全部操作权限边界**。直接在聊天里使唤它干活：

| 你说 | 它做 |
|---|---|
| "@一下群主" | 调 OneBot API 找到群主 → @群主 → 自动附注"(是这个人叫我at的，可不是我自己at的)"并@你 |
| "写个 a.txt 内容是 hello" | 在 `use/` 里创建文件并写入 |
| "运行 echo hi" | 执行白名单内的无害命令并回传输出 |
| "看看 dir 列表" | 执行 `dir` 并总结 |

**安全围栏（全部硬编码拦截，不靠模型自觉）：**

- 📁 文件读写**仅限** `use/` 文件夹内，`..` 穿越、绝对路径、UNC 路径一律拒绝
- 🚫 删除类命令（`rm` / `del` / `format` / `rd` 等）永久禁止
- 🚫 禁止运行任何代码/脚本文件（`.py` / `.exe` / `.bat` 只能读内容，不能执行）
- 🚫 套娃命令（管道 `|`、链式 `&`、重定向 `>`、环境变量 `%VAR%`）一律拒绝
- 🚫 联网下载类命令（`irm` / `iwr` / `curl` / `wget` / `Invoke-WebRequest` 等）一律拒绝，PowerShell 只放行只读白名单
- 📄 有人甩文件进来（.py / .txt 等）→ 自动拉取内容**只分析不运行**；二进制文件只报类型和大小

命令白名单（cmd）：`echo` `time` `date` `dir` `cd` `ver` `vol` `hostname` `type` `tree` `whoami` `tasklist` `systeminfo` `mkdir` `ipconfig` `ping` `nslookup` `findstr` `more`

Linux 下自动映射到等价命令：`dir→ls` `type→cat` `ver→uname -r` `findstr→grep` `ipconfig→ip a` `tasklist→ps aux` `systeminfo→uname -a`，白名单同步切换为 Linux 版（`ls` `cat` `pwd` `uptime` `free` `df` `uname` `id` 等），绝对路径参数与 `$()` 命令替换一律拒绝。

---

## ❓ FAQ

**Q: Token 可以留空吗？**
A: 模型 API 的 Token 必须填，不然拉不到模型列表；面板 WS 的 Token 如果协议端没设，直接回车跳过。

**Q: 群聊里机器人回复很慢？**
A: 取决于模型 API 响应速度，可用 `/ping` 检查延迟。

**Q: 想让群聊每条消息都回复？**
A: 把 `bot.py` 里群聊分支的 `if not (atme or trig): return` 去掉即可（注意 token 消耗）。

**Q: 支持流式输出吗？**
A: 当前为整段回复。QQ 单条消息有长度限制，超长回复自动截断到 3000 字。

---