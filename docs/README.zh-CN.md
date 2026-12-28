<h1 align="center">Pi-Retcon</h1>

<p align="center"><strong>后来的一切，都有前文。</strong><br>翻阅 Pi 的会话旧稿，在副本中修订与续写。</p>

<p align="center">
  <a href="../README.md">English</a> · <strong>简体中文</strong> · <a href="porting.zh-CN.md">移植指南</a>
</p>

<p align="center"><img src="assets/project-badges.svg" alt="Python 3.11+、仅本地运行、Pi JSONL、MIT 许可证"></p>

<p align="center"><img src="assets/editor-preview.png" alt="使用合成对话演示 Pi-Retcon：分支时间轴、本轮元素树、已修改与已删除记录的标示" width="900"></p>

## 这是什么

Pi-Retcon 是一个为 [Pi](https://github.com/earendil-works/pi) 制作的本地会话编辑器。它把会话文件按对话轮次排成时间轴，方便查看、编辑和另存副本，用来观察「磁盘上的历史」如何变成「下一次请求的上下文」。编辑器本身不会发起模型 API 请求。

| 功能 | 用途 |
| --- | --- |
| **最新对话与目录浏览** | 默认按时间从新到旧列出 Pi 对话，并在每条对话下方显示完整路径。点击「选择目录」打开资源管理器式目录树，可展开盘符和文件夹，Windows 下可从任意盘符经「上一级」回到「此电脑」；进入目录后查看子目录和该工作区的会话。切到 **JSONL 路径** 后可以直接打开 `.jsonl` 文件或浏览任意目录。 |
| **会话分支与本轮元素树** | 在横向时间轴浏览会话分支，从右侧本轮元素树跳转到记录或字段。编辑区与元素树共用内容筛选（默认收起），隐藏不等于删除；被删除的记录仍留在树中并划线标示。 |
| **编辑记录** | 可以修改会话中已有的系统提示及其分节，也可以修改用户输入和 Agent 回复；其他字段可按条目打开 JSON。 |
| **草稿删除** | 可暂删单条记录、单轮或多轮，也可删除单个思考块、本轮或全会话的思考块。被删除的记录不会消失：变灰、只读、仍可展开查看，只保留一个「取消删除」入口；删掉用户消息时，时间轴上的那一轮也会保留，变暗、变绿并划掉。正文卡片左侧用绿色/灰色窄光条区分已修改与已删除，两者可以同时出现；时间轴只用绿色标示。「撤销删除」可用时可撤销最近一次删除。 |
| **副本预检** | 展开折叠面板，查看结构检查、续聊警告和从记录推导的模型及思考档位。结构错误会阻止导出；续聊警告需要确认，但确认不意味着 API 会接受副本。 |
| **整树与分支副本** | 「另存为」保留删改后剩下的会话树；「另存至此」才只导出从根到所选记录的路径。两种方式都不覆盖原会话。 |
| **拆分与合并** | 从当前浏览路径按轮次拆出片段，或合并两份 Pi 会话；结果导出到桌面。 |
| **动效** | 点击、面板展开、列表刷新和分支时间轴都带简短协调的过渡；系统开启“减少动态效果”时会自动全部关闭。 |
| **中英文切换** | 切换界面语言时保留正在编辑的内容。 |

## 快速开始

需要 **Python 3.11+** 和近期版本的浏览器，不需要安装 `pip` 或 `npm` 依赖。仅当你要在 Pi 中重开副本时，才需要安装 Pi。

**Windows 用户不装 Python 也能用：** 从 [Releases](https://github.com/Freebird415/Pi-Retcon/releases) 下载 `Pi-Retcon.exe`，双击后编辑器会在浏览器打开，不会留下常驻终端窗口。或者从源码运行：克隆 [Freebird415/Pi-Retcon](https://github.com/Freebird415/Pi-Retcon) 或下载 ZIP，Windows 上双击 `start.bat`（同样会在后台启动并自动关闭窗口），也可以运行：

```sh
git clone https://github.com/Freebird415/Pi-Retcon.git
cd Pi-Retcon
python -m pi_retcon
```

默认网址是 `http://127.0.0.1:8765/`。可用 `--port 9000` 换端口，`--no-open` 禁止自动打开浏览器。

1. 默认进入**最新对话**页面，按时间从新到旧列出对话，每条对话下方显示完整路径。点击「选择目录」可以在目录树里选择文件夹，也可以在上方输入工作区/目录路径；进入目录后会看到子目录和该工作区的会话，目录选择器里的「上一级」返回父目录，在 Windows 上会一直走到「此电脑」，可以切换到任意盘符。切换到**JSONL 路径**可以直接打开 `.jsonl` 文件或浏览任意目录。编辑页的内容筛选面板默认收起。
2. 编辑后点击「另存为」或按 `Ctrl+S` / `⌘S`。「并列保存」保留原工作区，在原文件旁生成 `_edited` 副本；「自定义另存为」先选工作区，再选位置和文件名。
3. 用 Pi 打开副本：

   ```sh
   pi --session "/path/to/session_edited.jsonl"
   ```

### 会话放在哪里，Pi 又在哪儿工作？

文件头的 `cwd` 决定 Pi 使用的工作区，和 `.jsonl` 的存放位置是两回事。按 Pi 默认的存储规则，将副本放进目标工作区对应的会话目录，才能走通常的 `pi -r` / `pi -c` 发现流程。放在其他目录时用 `pi --session <路径>`。若改过 Pi 的会话存储设置，实际发现范围以该设置为准。

**磁盘内容不等于模型输入。** 整树副本从最后一条保留记录继续，不会从你正在浏览的位置继续。Pi 只沿续聊分支组装历史，旧消息还可能被压缩摘要或后续的上下文编辑盖掉。改了磁盘上的一行，不一定会改变下一轮。可参考 [Pi 会话格式文档](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md)、[移植指南](porting.zh-CN.md)和[推理回放指南（英文）](reasoning-replay.md)，了解本地显示、实际回放与不同服务商要求的区别。

## 思考块与回放的更改边界

思考块是会话里保存的推理记录，不是普通正文。删改思考块会不会影响下一次请求，取决于服务商、请求配置以及 Pi 如何回放它。Pi-Retcon 的「副本预检」只是离线提示，不能保证某个服务商一定接受副本。

- **DeepSeek V4 思考模式**（[官方指南](https://api-docs.deepseek.com/guides/thinking_mode)）：按官方 API 文档，下一次请求带有 `tools` 参数时，所有历史轮次的 `reasoning_content` 都必须原样传回，否则可能返回 HTTP 400；不带 `tools` 时，接口会忽略历史 `reasoning_content`。这是官方 API 的规则，不应套用到所有兼容网关。
- **OpenAI Responses / Codex**（[Reasoning](https://platform.openai.com/docs/guides/reasoning)、[Conversation state](https://platform.openai.com/docs/guides/conversation-state)）：存储的推理项可能包含 ID、摘要和加密内容，与界面显示的思考摘要不是一回事。只改本地显示摘要不一定改变回放项；不要改动不透明字段。
- **Anthropic**（[Extended thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking)、[Thinking with tool use](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/tool-use)）：带签名的思考块和被隐去的思考块在部分场景（尤其是工具调用续接）必须原样返回。预检会对修改或删除保守地给出警告。
- **Pi 记录**（[Pi 会话格式文档](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md)）：`model_change` 和 `thinking_level_change` 是本地续聊设置，不是历史推理内容。压缩摘要和 `context_edit` 会决定哪些记录真正进入模型上下文，所以不在生效上下文里的修改可能根本不影响续聊。

编辑器不会伪造签名、加密数据或推理内容。更详细的对比与预检边界见[推理回放指南（英文）](reasoning-replay.md)。

> [!WARNING]
> **仅用于本地 Agent 架构学习和实验，仅编辑自己所有或经授权的副本。** 篡改后的对话不能当作可信审计记录。修改可能导致会话无法继续、改变 Agent 行为，也可能暴露提示词、工具输出和文件内容。使用隔离的试验工作区，重开或分享前先检查。不要修改服务商签名或加密的字段，不要用于冒充、伪造记录或掩盖操作。编辑器是本地单用户工具，没有多用户鉴权，不要做端口转发或公网部署。本软件按“现状”提供，不作任何明示或暗示的担保，使用风险由使用者自行承担，作者不对使用本软件造成的任何损失或损害负责。

## 仓库结构

```text
pi_retcon/               Python 服务和启动入口
  web/                   HTML、JavaScript 和界面翻译
docs/                    中文文档、推理回放与移植指南、演示素材
tests/                   使用合成会话的回归测试
start.bat                Windows 启动脚本
```

在仓库根目录运行 `python -m unittest -v`。上面的截图也使用合成会话；请不要把真实会话或凭据提交到仓库，也不要贴进问题报告。

## 许可证

[MIT](../LICENSE)。
