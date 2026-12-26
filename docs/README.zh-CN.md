<h1 align="center">Pi-Retcon</h1>

<p align="center"><strong>后来的一切，都有前文。</strong><br>翻阅 Pi 的会话旧稿，在副本中修订与续写。</p>

<p align="center">
  <a href="../README.md">English</a> · <strong>简体中文</strong> · <a href="porting.zh-CN.md">移植指南</a>
</p>

<p align="center"><img src="assets/project-badges.svg" alt="Python 3.11+、仅本地运行、Pi JSONL、MIT 许可证"></p>

<p align="center"><img src="assets/editor-preview.png" alt="使用合成对话演示 Pi-Retcon：已编辑的节点标为绿色，用户输入与 Agent 回复可分别修改" width="900"></p>

## 这是什么

Pi-Retcon 是一个为 [Pi](https://github.com/earendil-works/pi) 制作的本地会话编辑器。它把会话文件按对话轮次排成时间轴，方便查看、编辑和另存副本，用来观察「磁盘上的历史」如何变成「下一次请求的上下文」。编辑器本身不会发起模型 API 请求。

| 功能 | 用途 |
| --- | --- |
| **横向时间轴** | 悬停预览，点击跳转，绿色节点表示该轮有修改。 |
| **编辑记录** | 直接改用户输入和 Agent 回复，也能按条目编辑 JSON。 |
| **另存为** | 在原文件旁保存副本，或另选工作区、目录和文件名，不覆盖原会话。 |
| **拆分与合并** | 按轮次拆出片段，或合并两份 Pi 会话；结果导出到桌面。 |
| **中英文切换** | 切换界面语言时保留正在编辑的内容。 |

## 快速开始

需要 **Python 3.11+** 和近期版本的浏览器，不需要安装 `pip` 或 `npm` 依赖。仅当你要在 Pi 中重开副本时，才需要安装 Pi。

**Windows 用户不装 Python 也能用：** 从 [Releases](https://github.com/Freebird415/Pi-Retcon/releases) 下载 `Pi-Retcon.exe`，双击后编辑器会在浏览器打开。或者从源码运行：克隆 [Freebird415/Pi-Retcon](https://github.com/Freebird415/Pi-Retcon) 或下载 ZIP，Windows 上双击 `start.bat`，也可以运行：

```sh
git clone https://github.com/Freebird415/Pi-Retcon.git
cd Pi-Retcon
python -m pi_retcon
```

默认网址是 `http://127.0.0.1:8765/`。可用 `--port 9000` 换端口，`--no-open` 禁止自动打开浏览器。

1. 从「会话库」选择文件，或粘贴自己 `.jsonl` 文件的完整路径。
2. 编辑后点击「另存为」或按 `Ctrl+S` / `⌘S`。「并列保存」保留原工作区，在原文件旁生成 `_edited` 副本；「自定义另存为」先选工作区，再选位置和文件名。
3. 用 Pi 打开副本：

   ```sh
   pi --session "/path/to/session_edited.jsonl"
   ```

### 会话放在哪里，Pi 又在哪儿工作？

文件头的 `cwd` 决定 Pi 使用的工作区，和 `.jsonl` 的存放位置是两回事。按 Pi 默认的存储规则，将副本放进目标工作区对应的会话目录，才能走通常的 `pi -r` / `pi -c` 发现流程。放在其他目录时用 `pi --session <路径>`。若改过 Pi 的会话存储设置，实际发现范围以该设置为准。

**磁盘内容不等于模型输入。** Pi 只重放当前分支，旧消息还可能被压缩摘要或后续的上下文编辑盖掉。改了磁盘上的一行，不一定会改变下一轮。可参考 [Pi 会话格式文档](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md) 和[移植指南](porting.zh-CN.md)。

> [!WARNING]
> **仅用于本地 Agent 架构学习和实验，仅编辑自己所有或经授权的副本。** 篡改后的对话不能当作可信审计记录。修改可能导致会话无法继续、改变 Agent 行为，也可能暴露提示词、工具输出和文件内容。使用隔离的试验工作区，重开或分享前先检查。不要修改服务商签名或加密的字段，不要用于冒充、伪造记录或掩盖操作。编辑器是本地单用户工具，没有多用户鉴权，不要做端口转发或公网部署。本软件按“现状”提供，不作任何明示或暗示的担保，使用风险由使用者自行承担，作者不对使用本软件造成的任何损失或损害负责。

## 仓库结构

```text
pi_retcon/               Python 服务和启动入口
  web/                   HTML、JavaScript 和界面翻译
docs/                    中文文档、移植指南、演示素材
tests/                   使用合成会话的回归测试
start.bat                Windows 启动脚本
```

在仓库根目录运行 `python -m unittest -v`。上面的截图也使用合成会话；请不要把真实会话或凭据提交到仓库，也不要贴进问题报告。

## 许可证

[MIT](../LICENSE)。
