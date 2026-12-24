# 问枝 · macOS 使用说明

问枝的后端只依赖 Python 3.10+ 和 `requests`，页面是原生 HTML/CSS/JS，不需要 Node、Xcode 或 Windows 组件。分支聊天、全图、上下文压缩、思考与强度、联网搜索和语音转写都运行在你的 Mac 上。

`start.command` 是给 Finder 双击用的启动器：第一次运行会在当前文件夹里创建 `.venv`，并从 PyPI 安装 `requests`；以后启动直接复用这个环境。服务就绪后会自动用默认浏览器打开页面，不需要手动输入本地地址。

## 第一次启动

1. 从 GitHub 下载仓库的 ZIP 并解压，或者 `git clone` 仓库，进入 `deepseek-chat-tree` 文件夹。**不要直接在压缩包里运行脚本**。
2. 确认 Mac 有 Python 3.10 或更高版本。终端执行 `python3 --version` 可查看；如果没有，从 <https://www.python.org/downloads/macos/> 安装（Apple 芯片和 Intel 都有对应安装包），或者用 Homebrew 执行 `brew install python`。安装后重新打开终端。
3. 双击文件夹里的 `start.command`。首次启动会先创建 `.venv`、安装 `requests`（这一步需要联网），然后终端会显示 `打开地址：http://127.0.0.1:8765`，服务就绪后会自动用默认浏览器打开页面。如果浏览器没有自动弹出，再手动用 Safari、Chrome 或 Edge 打开这个地址。服务运行期间请保持终端窗口打开；在终端按 `Control+C` 可停止服务。
4. 第一次使用时点左下角的模型名或「设置」，填入自己的 DeepSeek API Key 并保存。也可以只在当前这次启动时通过环境变量传入：

   ```sh
   cd ~/Downloads/deepseek-chat-tree
   DEEPSEEK_API_KEY='sk-你的Key' ./start.command
   ```

   环境变量优先于界面里保存的 Key。若界面里保存 Key，它只存在本机的 `data/chat_tree.db` 中（明文，默认只有本机可访问）。

### 双击没有反应或打不开

- 如果系统提示无法验证开发者，先确认项目来源可信，然后右键 `start.command` →「打开」→ 再确认「打开」。
- 如果提示没有执行权限，在终端进入解压后的文件夹并执行：

  ```sh
  cd ~/Downloads/deepseek-chat-tree
  chmod +x start.command
  ./start.command
  ```

- 如果从浏览器下载后被隔离，可在确认来源可信后执行 `xattr -dr com.apple.quarantine ~/Downloads/deepseek-chat-tree` 再双击；不要对来历不明的脚本这样做。
- 如果提示未找到 `python3`，先安装 Python 3.10+，再重新打开终端或双击脚本。
- 如果端口 8765 已被占用，换一个端口启动，并打开终端里实际显示的地址：

  ```sh
  ./start.command --port 8766
  ```

首次启动需要联网安装 `requests`；若安装失败，请检查网络或代理后重新双击。之后启动不再需要安装依赖。

## 数据与 API Key

- 对话数据、设置和上下文摘要都在项目目录的 `data/chat_tree.db` 中，不会写入系统目录。该目录已写进 `.gitignore`，不会被提交。
- API Key 不会随项目或 Git 仓库分发，使用者需要填写自己的 Key。需要自己拥有 DeepSeek API 账号与可用额度。
- 界面保存的 Key 以明文存在本机 SQLite 数据库中；通过环境变量传入的 Key 不会写入数据库。备份或分享 `data/` 前请留意其中的聊天内容和 Key。
- 如果以后更新项目，只替换程序文件（`app.py`、`static/`、`start.command`、`requirements.txt` 等），保留自己的 `data/` 文件夹即可。旧数据库会在启动时自动补齐新增的列和表。

## 语音、联网与思考

- 输入框旁的语音、联网、思考开关和强度选择与 Windows 版一致。
- 麦克风只在安全来源上可用：请通过 `http://127.0.0.1:8765` 或 `https://` 打开页面。通过局域网 IP 的 `http://` 地址访问时浏览器会禁用麦克风；语音还需要在 macOS「系统设置 → 隐私与安全性 → 麦克风」里允许所用浏览器访问，并允许页面的麦克风权限。
- 联网搜索、语音识别和思考模式都调用 DeepSeek 官方接口；需要有效的 API Key 和网络。联网搜索只支持 `deepseek-flash`。这些功能与 Windows 版一样按官方计费规则使用额度。
- 本地数据默认只监听 `127.0.0.1`，不要直接暴露到公网，也没有多用户登录。

## 项目里有什么

```text
deepseek-chat-tree/
├── start.command      Finder 双击启动；首次运行会创建 .venv
├── start.bat          Windows 双击启动
├── app.py             本地后端
├── requirements.txt   运行时依赖（requests）
├── static/            页面、样式、脚本与打包的第三方库
├── tests/             后端与 Playwright 界面测试
└── data/              运行后生成：chat_tree.db（不提交）
```

更完整的功能、环境变量和开发测试说明见 [README.md](README.md)。
