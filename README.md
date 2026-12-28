<h1 align="center">Pi-Retcon</h1>

<p align="center"><strong>Everything that follows has a backstory.</strong><br>Revisit Pi's conversation history, revise a copy, and write on.</p>

<p align="center">
  <strong>English</strong> · <a href="docs/README.zh-CN.md">简体中文</a> · <a href="docs/porting.md">Porting guide</a>
</p>

<p align="center"><img src="docs/assets/project-badges.svg" alt="Python 3.11+, local only, Pi JSONL, MIT license"></p>

<p align="center"><img src="docs/assets/editor-preview.png" alt="Pi-Retcon showing a synthetic conversation with a branch timeline, turn outline, and edited and deleted record markers" width="900"></p>

## What is it?

Pi-Retcon is a local browser UI for [Pi](https://github.com/earendil-works/pi) session files. It groups conversation records into a turn-by-turn timeline and lets you make a separate copy to test how a change to the stored history affects what Pi passes to the model. The editor makes no model API calls.

| Feature | What you can do |
| --- | --- |
| **Latest conversations and folders** | The editor opens on a newest-first list of Pi conversations, showing each file’s full path. **Choose folder** opens an Explorer-style folder tree: expand drives and folders, and on Windows go up through a drive root to **This PC** to reach any drive. A folder view shows its subfolders and that workspace’s sessions, with a **Parent folder** button. Switch to **JSONL path** to open a `.jsonl` file or browse any folder directly. |
| **Branches and outline** | Browse session branches on the horizontal timeline and jump to records or fields in the right-hand turn outline. The editor and outline share content filters (collapsed by default); hiding content does not delete it, and deleted records stay in the tree with a strike-through. |
| **Editing** | Edit stored system prompts and prompt sections where present, as well as user and assistant text. Open individual records as JSON for other fields. |
| **Draft deletion** | Stage removal of a record, one or more turns, or thinking blocks (one block, a turn, or the whole session). Deleted records stay visible in place — greyed out, read-only, still expandable — with a single **Cancel deletion** action. A deleted user message keeps its turn on the timeline, dimmed green and struck through. Narrow green/grey glow bars outside a card show changed/deleted state and can coexist; the timeline uses green only. Undo the latest deletion while **Undo deletion** is available. |
| **Replay preflight** | Expand the collapsible panel for structure checks, replay warnings, and the model and thinking level inferred from the records. Structure errors block export; replay warnings require acknowledgment, not a promise that the API will accept the copy. |
| **Full and branch copies** | **Save as** keeps the remaining tree. **Save to this point** explicitly exports only the path from the root to the chosen record. Neither overwrites the source. |
| **Split and merge** | Export a range on the viewed path or combine two Pi sessions. Both outputs go to the desktop. |
| **Motion** | Clicks, panels, lists, and the branch rail animate with short, coordinated transitions. Everything turns off automatically when your system asks for reduced motion. |
| **English / 中文** | Switch languages without discarding your edits. |

## Quick start

Requires **Python 3.11+** and a recent browser. No `pip` or `npm` dependencies. Pi is required only if you want to reopen the copy in Pi.

**Windows users can skip Python entirely:** download `Pi-Retcon.exe` from [Releases](https://github.com/Freebird415/Pi-Retcon/releases), double-click it, and the editor opens in the browser without leaving a terminal window open. Or run from source — clone [Freebird415/Pi-Retcon](https://github.com/Freebird415/Pi-Retcon) or download the repository as a ZIP, then double-click `start.bat` on **Windows** (it also launches in the background), or run:

```sh
git clone https://github.com/Freebird415/Pi-Retcon.git
cd Pi-Retcon
python -m pi_retcon
```

The editor opens at `http://127.0.0.1:8765/`. To set another port or skip launching the browser: `python -m pi_retcon --port 9000 --no-open`.

1. The editor starts on **Recent conversations**, newest first, with the full path shown under each conversation. Click **Choose folder** to pick a directory in the folder tree, or enter a workspace/folder path above; enter a folder to see its subfolders and sessions. In the folder picker, **Parent folder** goes up one level and on Windows continues past a drive root to **This PC**, so you can pick folders on any drive. Switch to **JSONL path** to open a `.jsonl` file or browse any folder directly. The filter panel in the editor starts collapsed.
2. Edit a turn, then choose **Save as** (`Ctrl+S` / `⌘S`). **Save alongside source** keeps the original workspace and adds `_edited` to the filename. **Custom save** asks for the workspace first, then the destination and filename.
3. Reopen the saved copy in Pi:

   ```sh
   pi --session "/path/to/session_edited.jsonl"
   ```

## How Pi reopens the copy

The session file’s `cwd` tells Pi which workspace to use; it is independent of the directory that contains the `.jsonl` file. Under default Pi storage, choose the destination workspace’s session directory to make a copy discoverable by the usual `pi -r` / `pi -c` workflow. For any other location, use `pi --session <path>`. Custom Pi session-directory settings may change discovery.

The file stores more than the model sees. A full copy resumes from its last retained record, not the point you were browsing. Pi follows that branch and can replace older history with a compaction summary or apply a later context edit. Changing a line in the file may therefore have no effect on the next request. See [Pi's session format](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md), the [porting guide](docs/porting.md), and the [reasoning replay guide](docs/reasoning-replay.md) for what the editor shows, what may be replayed, and why it varies by provider.

## Thinking blocks and replay: what edits can change

A thinking block is stored reasoning, not ordinary visible text. Whether removing or editing one affects the next request depends on the provider, the request configuration, and how Pi replays that block. Pi-Retcon highlights these differences as offline preflight warnings; it does not claim a copy will be accepted by every provider.

- **DeepSeek V4 thinking mode** ([official guide](https://api-docs.deepseek.com/guides/thinking_mode)): for the official DeepSeek API, when the next request includes `tools`, historical `reasoning_content` from all prior turns must be passed back unchanged, or the API can return HTTP 400. When `tools` is absent, the API ignores historical `reasoning_content`. This is the documented rule for the official API, not a guarantee for compatible gateways.
- **OpenAI Responses / Codex** ([Reasoning](https://platform.openai.com/docs/guides/reasoning), [Conversation state](https://platform.openai.com/docs/guides/conversation-state)): the stored reasoning item can contain an ID, summary, and encrypted content separate from the displayed thinking summary. Editing only what the editor displays does not necessarily change that replay item; leaving opaque fields untouched is safest.
- **Anthropic** ([Extended thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking), [Thinking with tool use](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/tool-use)): signed thinking and redacted thinking blocks may need to be returned unchanged, especially around tool continuations. Preflight warns conservatively on edits or removals.
- **Pi records** ([Pi session format](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md)): `model_change` and `thinking_level_change` are local next-request settings, not historical reasoning blocks. Compaction and `context_edit` decide which stored records reach the model, so an edit outside the effective context may not affect replay at all.

The editor never fabricates signatures, encrypted data, or reasoning content. See the [detailed reasoning replay notes](docs/reasoning-replay.md) for the provider comparison and the limits of preflight.

> [!WARNING]
> **For learning and testing agent architecture on sessions you own or have permission to edit.** An edited transcript is not a trustworthy audit record. Editing can break replay, change an agent’s behavior, or expose sensitive prompts, tool output, and file contents. Use a scratch workspace and review a copy before opening it in Pi or sharing it. Do not edit provider-signed or encrypted fields, or use the editor to impersonate someone or falsify a record. The local editor has no multi-user authentication: do not expose it over a network or port forward. The software is provided “as is”, without warranty of any kind; you use it at your own risk, and the authors are not liable for any loss or damage arising from its use.

## Repository layout

```text
pi_retcon/               Python server and entry point
  web/                   HTML, JavaScript, and interface translations
docs/                    Chinese README, replay and porting guides, and preview assets
tests/                   Regression tests using synthetic sessions
start.bat                Windows launcher
```

Run `python -m unittest -v` from the repository root. The preview above also uses a synthetic conversation. Keep real session files and credentials out of issue reports and commits.

## License

[MIT](LICENSE).
