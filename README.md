# 问枝 · deepseek-chat-tree

一个在本地运行的聊天树：每条消息是一个节点，每一次追问都会从你选中的回答后面长出一条新分支。每条分支只带自己从根到当前的上下文，随时可以回到旧回答换一条路再问。

界面是原生 HTML/CSS/JS，后端是只依赖 Python 标准库和 `requests` 的小服务，对话保存在本机 SQLite。默认使用 DeepSeek 官方 API 的 `deepseek-flash` 模型，并提供按需开启的联网搜索、语音输入、思考模式与思考强度。

> 非官方开源项目，与 DeepSeek 没有隶属或合作关系。使用联网搜索、语音识别和模型 API 会产生 DeepSeek 账号下的用量，费用由使用者自己的账号承担。

![查看全图：根在左，分支向右横排](screenshots/18-full-map-41-nodes.png)

![问枝：从一条回答长出两条分支](screenshots/03-branching.png)

## 功能

- **双击启动**：Windows 的 `start.bat` 和 macOS 的 `start.command` 会自动准备 Python 环境和依赖，服务就绪后用默认浏览器打开页面，不需要再手动输入本地端口。
- **公式正确排版**：回答、上下文摘要、追问建议和用户消息里的 `$...$`、`$$...$$`、`\(...\)`、`\[...\]` LaTeX 公式用本地打包的 KaTeX 渲染；代码块和行内代码里的美元符号保持原样，`$5 和 $10` 这类价格写法不会被误当成公式。
- **一键复制回答**：每条助手回答的操作区都有「复制」按钮，点击后把回答原文（Markdown，含 LaTeX 公式源码和代码块）写入剪贴板，按钮短暂显示「已复制」并自动恢复；不复制追问建议、来源或界面文字，也不调用模型。浏览器不支持新版剪贴板 API 时会自动使用兼容方案。
- **亮色 / 暗色主题**：右上角的主题按钮在暖色纸面和暖墨绿暗色之间切换；暗色主题覆盖聊天、设置、上下文监测、全图和移动端，**首次打开默认暗色**，选择保存在浏览器 `localStorage` 中，刷新后保持。
- **点建议才分叉**：模型回答后可以给出若干追问建议，但建议只是候选；点哪一条才创建一条子分支，也可以从任意旧回答手动另起一问。同一建议不会重复调用模型。
- **当前路径与全图**：侧栏只显示从根到当前的路径，每层的同级切换按需展开；宽面板的「查看全图」按根在左、分支向右排布，可缩放、拖动、适应窗口，还能折叠长链。
- **上下文压缩与监测**：可以把较早的问答存成按分支继承的摘要检查点，不改原始消息，随时查看摘要或恢复原文；自动压缩阈值、保留最近几轮都可设置。上下文条显示最近一次输入 tokens 的使用率，达到阈值时分级提醒。
- **思考模式**：输入框旁有思考开关与强度选择器（`low` / `high` / `max`），改动立即保存在本机。关闭时请求发送 `thinking: disabled`；开启时附带 `reasoning_effort`。
- **DeepSeek 联网搜索**：输入框旁的「联网」是本次发送的开关，默认关闭；开启后由 DeepSeek 服务端使用 `deepseek_web_search`，回答下方显示来源链接。目前只支持 `deepseek-flash`。
- **DeepSeek 语音输入**：浏览器录音并转成 16 kHz 单声道 WAV，由本地后端转发 DeepSeek ASR，转写只填入输入框、不自动发送；单次最长 120 秒，音频不保存。
- **本地与分支化**：多棵树互不共享上下文；支持重命名、删除整支、折叠长链、拖动侧栏宽度和移动端布局。

更多截图见 [screenshots/](screenshots/)；图中对话由测试用的本地 Mock 模型生成，不包含任何用户的真实聊天记录。

![公式渲染：独立公式、行内公式与含公式的追问建议](screenshots/27-math-rendering.png)

![暗色主题](screenshots/30-theme-dark-chat.png)
## 快速开始

需要 **Python 3.10 或更高版本**，以及一个较新的浏览器（Chrome、Edge、Safari 等）。不需要 Node，不需要编译。

### Windows

1. 从 GitHub 下载仓库 ZIP 并解压，或 `git clone` 后进入 `deepseek-chat-tree` 文件夹。
2. 双击 `start.bat`。第一次启动会在当前目录创建 `.venv` 并安装 `requests`，需要联网一次。
3. 服务就绪后会自动用默认浏览器打开 `http://127.0.0.1:8765`，不需要手动输入地址。如果浏览器没有自动弹出，再手动打开终端里显示的地址。
4. 点左下角的模型名或「设置」，填入你自己的 DeepSeek API Key 并保存，就可以开始提问。

如果电脑没有 Python，从 <https://www.python.org/downloads/windows/> 下载安装，安装时勾选 **Add python.exe to PATH**；装好后重新双击 `start.bat`。首次启动请保持命令行窗口打开，按 `Ctrl+C` 可停止服务。

### macOS

1. 下载 ZIP 解压或 `git clone` 后进入文件夹。
2. 双击 `start.command`。第一次启动会创建 `.venv` 并安装 `requests`，需要联网一次；服务就绪后会自动用默认浏览器打开 `http://127.0.0.1:8765`，不需要手动输入地址。如果浏览器没有自动弹出，再手动打开终端里显示的地址。
3. 点左下角的模型名或「设置」，填入自己的 DeepSeek API Key 并保存。

如果没有 Python，从 <https://www.python.org/downloads/macos/> 安装，或用 Homebrew 执行 `brew install python`。如果 `start.command` 被系统拦截，请右键 →「打开」；如果提示没有权限，可在终端执行：

```sh
cd ~/Downloads/deepseek-chat-tree   # 改成你实际解压的位置
chmod +x start.command
./start.command
```

更详细的双击、权限、端口、麦克风权限和查找问题说明见 [MACOS.md](MACOS.md)。目前项目主要在 Windows 上开发验证；macOS 启动脚本和跨平台测试路径已经提供，但尚未在真实 Mac 上逐一实测，欢迎带终端报错反馈。

## API Key 与设置

首次打开若还没有 Key，界面会自动弹出设置面板。也可以随时点左下角的模型名或「设置」：

- **API Key**：推荐在设置里粘贴 Key 并保存。保存后只存在本机 `data/chat_tree.db`，是明文存储；API 返回不会回显完整 Key。自己的 Key 需要到 DeepSeek 开放平台申请并确保账号有可用额度。
- **环境变量**：适合不想把 Key 写进数据库的人。`CHAT_TREE_API_KEY` 优先于 `DEEPSEEK_API_KEY`，两者都优先于界面保存的 Key。Windows 还会读取当前用户环境变量。启动前在终端设置，例如 `export DEEPSEEK_API_KEY='...'`，再运行启动脚本。
- **模型与 Base URL**：设置面板可测试连接并更换模型或 OpenAI 兼容的 Base URL。默认服务是 `https://api.deepseek.com`，默认模型 `deepseek-flash`。联网搜索、思考模式和语音识别等扩展依赖 DeepSeek 官方接口能力，其他兼容服务不一定支持。

常用环境变量：

| 变量 | 作用 | 默认值 |
| --- | --- | --- |
| `CHAT_TREE_API_KEY` / `DEEPSEEK_API_KEY` | 模型 API Key，前者的优先级更高 | 未设置时使用设置面板里保存的 Key |
| `CHAT_TREE_BASE_URL` | OpenAI 兼容服务地址 | `https://api.deepseek.com` |
| `CHAT_TREE_MODEL` | 模型名称 | `deepseek-flash` |
| `CHAT_TREE_DB` | SQLite 数据库路径 | `data/chat_tree.db` |
| `CHAT_TREE_HOST` | 监听地址 | `127.0.0.1` |
| `CHAT_TREE_PORT` | 监听端口 | `8765` |

## 功能怎么用

### 分叉、回跳与整理

1. 在输入框里问第一个问题，`Enter` 发送，`Shift + Enter` 换行。
2. 点击某个回答下面的建议，就立刻从那条回答新长出一支；同一个建议已经长过时只会切换过去，不会重复调用模型。也可以点「从这里自己问」，在输入框上方确认分叉位置后另起一问。
3. 侧栏「当前路径」的每一行对应一层，右侧的 `2 / 5` 表示同级位置，点它按需展开兄弟分支切换；点击任意行就跳回那一层。
4. 在路径行右侧的 `⋯` 可以重命名或删除这一支；根节点的删除是删除整棵树。操作前有确认框，不调用模型。
5. 「查看全图」打开宽面板：根在左、分支向右排，当前路径有高亮；可点节点跳转，拖动或滚轮平移缩放，点「适应窗口」看全树。开启「折叠长链」可以把连续的单孩子长链收成摘要，点摘要再展开。折叠偏好和侧栏宽度保存在浏览器 `localStorage`。
6. 「新的对话树」或右上角「新对话」进入草稿欢迎页，发出第一个问题后才真正创建树；不同树之间互不共享上下文。



### 思考与联网搜索

- 输入框旁依次是语音、联网、思考开关、强度下拉框和发送。点击「思考」切换开关，旁边的下拉框选择 `low` / `high` / `max`；默认开启、强度 `high`，改动会立即保存。关闭思考时强度选择器禁用，请求改回普通 `temperature`。
- 联网搜索只对 `deepseek-flash` 开放。开启后请求发送 `tools: [{"type": "deepseek_web_search"}]`、不发送 `response_format`，由服务端决定是否检索；来源来自 DeepSeek 返回的 `annotations` 与 `server_tool_calls`，显示在回答下方。设置里的「允许联网搜索」是总开关，关闭后按钮隐藏。
- 同时开启思考和联网时使用 DeepSeek 的深度思考搜索；本地会保存并回传历史助手消息的 `reasoning_content` 与 `server_tool_calls`，旧消息缺少这些字段时用空值占位。关闭联网后恢复普通 JSON 回答和追问建议。
- 联网时 `prompt_tokens` 还包含服务端检索和抓取网页的输入，不同问题用量可能明显波动，不代表本地历史丢失。

### 上下文压缩与监测

- 顶部的上下文条显示当前分支最近一次实际输入 tokens 与阈值的比例；点「监测」可以查看使用率、阈值、当前路径轮数、最近最多 8 轮趋势，以及压缩后「待更新」等状态。80% 时黄色提醒，达到阈值时红色提醒。
- 「压缩当前上下文」至少需要 3 轮问答（可通过设置调整保留原文的最近轮数）。它只把较早的问答交给同一个模型生成摘要检查点，原始消息、侧栏树和全图都不会被改写；检查点按分支继承，从锚点之后分叉的路径也会沿用，之前分叉的兄弟路径不受影响。
- 摘要可在界面中查看；「恢复原文」会移除当前路径上的检查点，让之后的请求重新使用完整原文。压缩后仍保留最近轮数的原文；压缩本身会额外调用一次模型并消耗 tokens。
- 设置里可以开启自动压缩：默认阈值 `258000` tokens（可设 500–900000），保留最近 `2` 轮（可设 1–10）；自动摘要失败时会退回原文继续回答。真实用量以你的对话和模型实际返回为准。

![上下文监测面板](screenshots/25-context-monitor.png)

### 语音输入

- 点麦克风开始录音，再点一次停止；浏览器把录到的音频转成 16 kHz 单声道 16 位 PCM WAV，本地后端再转发到 DeepSeek 官方 `POST /v1/tools/asr`，转写只回填输入框，不自动发送。
- 最长 120 秒、单次不超过 8 MiB，需要浏览器麦克风权限和有效 API Key。音频不保存在本地数据库里；ASR 按官方计费规则计费。
- 麦克风要求安全来源：请使用 `http://127.0.0.1:8765` 或 `https://`。通过局域网 IP 的普通 `http://` 地址访问时，浏览器不会提供麦克风。设置里的「允许语音输入」总开关关闭后，麦克风按钮会隐藏。

### 公式、复制与主题

- **公式渲染**：回答、上下文摘要、追问建议和用户消息里的 `$...$`、`$$...$$`、`\(...\)`、`\[...\]` 使用本地打包的 KaTeX 渲染，不依赖外部 CDN；代码块和行内代码里的美元符号、`$5 和 $10` 这类价格写法保持原样。
- **一键复制回答**：每条助手回答的操作区都有「复制」按钮，把原始 Markdown（含 LaTeX 公式源码和代码块）写入剪贴板，不复制追问建议、来源或界面文字，也不调用模型；成功后按钮短暂显示「已复制」。
- **暗色主题**：点右上角的主题按钮即可在亮色与暗色之间切换；选择保存在当前浏览器的 `localStorage`，刷新或重新打开后保持。切换只改变外观，不会修改对话数据或模型请求；首次打开默认暗色。

## 数据与安全

- **本地存储**：对话、设置、上下文检查点都在 `data/chat_tree.db`（SQLite，WAL 模式），启动时自动创建或迁移旧库。该目录和 `.env` 已在 [.gitignore](.gitignore) 中排除；项目仓库不包含任何人的聊天记录或 API Key。
- **单用户本地应用**：默认只监听 `127.0.0.1`，没有账号系统或访问控制，**不要直接暴露到公网或不可信局域网**。需要让其他设备访问时，请自行加反向代理、认证和 HTTPS；普通 HTTP 的局域网地址下浏览器也会禁用麦克风。
- **密钥**：界面保存的 Key 存在本机 SQLite 中且是明文；环境变量里的 Key 不写入数据库。不要把 Key 打印到日志、截图或提交到 Git。公开仓库里的截图均由本地 Mock 模型生成。
- **网络请求**：本地后端只把对话发给你在设置里配置的模型 Base URL（默认 `api.deepseek.com`），并把语音转写请求发给 DeepSeek；页面只允许连接自身（CSP `connect-src 'self'`）。第三方链接在新标签页打开，Markdown 用本地打包的 DOMPurify 清理，外部图片被 CSP 限制在 `self` 与 `data:`。
- **删除**：删除树或分支前会弹出确认；原始消息、备份和签名 Key 都不会自动上传到 GitHub。

## 它如何工作

- 每个节点是一条 `user` 或 `assistant` 消息，通过 `parent_id` 形成树；回答下面的 `follow_ups` 只是候选建议，不是节点。只有点击建议或手动另起一问才创建新用户节点并调用模型。
- 没有检查点时，发给模型的是 `system` 提示 + 当前分支从根到末尾的真实消息 + 新问题；有检查点时用摘要替代较早问答，再附上保留的原文和新问题。兄弟分支的消息不会被带上。
- 普通聊天请求要求模型返回 `{"answer": "...", "follow_ups": [...]}` 的 JSON；上游不支持 `response_format` 或只返回空白时会自动做一次回退重试。模型没有按 JSON 回答时，整段 Markdown 仍会作为回答显示，只是没有建议。
- 一次请求失败不会留下悬空节点：问题和回答都拿到后才一起写入 SQLite，失败时输入框里的文字仍保留。当前版本没有流式输出。

## 开发与测试

后端接口、解析、回退、上下文压缩、联网搜索、语音输入、思考模式与旧库迁移测试全部使用本地 Mock 模型，不消耗真实 API 额度。

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: . .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p "test_api.py" -v
python -m unittest discover -s tests -p "test_launch.py" -v
```

界面测试用 Playwright 驱动无头浏览器，连的也是本地 Mock，不需要真实 Key。先安装测试依赖（若系统已安装 Chrome/Edge，脚本会自动查找；否则安装 Playwright 自带 Chromium，或用 `CHAT_TREE_CHROME` 指定浏览器路径）：

```sh
python -m pip install playwright
python -m playwright install chromium
python tests/test_ui.py
python tests/test_ui_features.py
python tests/test_ui_path_map.py
python tests/test_ui_compress.py
python tests/test_ui_context_monitor.py
python tests/test_ui_web_search.py
python tests/test_ui_voice.py
python tests/test_ui_resize.py
python tests/test_ui_math.py
python tests/test_ui_copy.py
python tests/test_ui_theme.py
```

界面脚本会在项目的 `screenshots/` 下生成公开演示截图。`tests/live_smoke.py` 是可选的真实 API 冒烟测试，会消耗少量 DeepSeek 额度，并自动删除它创建的测试树；普通开发测试不需要运行它。

GitHub Actions 的 `backend-tests` 工作流在 Ubuntu、Windows 和 macOS 上运行同一套后端测试。

## 目录结构

```text
deepseek-chat-tree/
├── app.py                     后端：HTTP 路由、SQLite、模型调用与解析
├── start.bat                  Windows 双击启动（自动创建 .venv）
├── start.command              macOS 双击启动（自动创建 .venv）
├── requirements.txt           运行时依赖：requests
├── MACOS.md                   macOS 首次启动、权限和数据说明
├── static/
│   ├── index.html
│   ├── styles.css
│   ├── app.js                 前端状态与渲染
│   ├── theme-init.js           首屏前恢复已保存的亮暗主题
│   ├── favicon.svg
│   └── vendor/                marked、DOMPurify、KaTeX（本地打包）
├── tests/
│   ├── mock_llm.py            本地 OpenAI 兼容 Mock 服务
│   ├── test_api.py            后端单元与接口测试
│   ├── test_launch.py         自动打开浏览器的启动逻辑测试
│   ├── test_ui*.py            Playwright 界面测试
│   ├── test_ui_support.py     跨平台浏览器查找
│   └── live_smoke.py          可选的真实 API 冒烟
├── screenshots/               由 Mock 界面测试生成的截图
├── data/                      运行后生成（不提交）
├── LICENSE                    MIT
└── README.md
```

## 接口速览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查、可用扩展标识 |
| `GET` / `PUT` | `/api/settings` | 读取或保存模型、Base URL、Key、压缩、思考与功能开关 |
| `POST` | `/api/settings/test` | 用当前表单值测试 `/models` 连接，不保存 |
| `GET` | `/api/trees` | 对话树列表 |
| `GET` / `DELETE` | `/api/trees/{id}` | 读取整棵树（含检查点）或删除整棵树 |
| `PATCH` | `/api/nodes/{id}` | 重命名一个用户问题节点；只改显示名称 |
| `DELETE` | `/api/nodes/{id}` | 删除一个用户问题节点及其全部子分支 |
| `POST` | `/api/context/compress` | 为当前分支较早的问答生成摘要检查点 |
| `POST` | `/api/context/restore` | 恢复当前分支的原文上下文 |
| `POST` | `/api/chat` | 发送消息并保存一对问答，返回更新后的树 |
| `POST` | `/api/voice/transcribe` | 转发 WAV/Ogg Opus 到 DeepSeek ASR，不保存音频 |

## 许可证

本项目采用 [MIT License](LICENSE)。第三方前端库的许可见 `static/vendor/` 中对应文件的头部说明。
