<h1 align="center">Pi-Retcon</h1>

<p align="center"><strong>Everything that follows has a backstory.</strong><br>Revisit Pi's conversation history, revise a copy, and write on.</p>

<p align="center">
  <strong>English</strong> · <a href="docs/README.zh-CN.md">简体中文</a> · <a href="docs/porting.md">Porting guide</a>
</p>

<p align="center"><img src="docs/assets/project-badges.svg" alt="Python 3.11+, local only, Pi JSONL, MIT license"></p>

<p align="center"><img src="docs/assets/editor-preview.png" alt="Pi-Retcon showing a synthetic conversation, a green edited turn, and separate editors for user input and agent reply" width="900"></p>

## What is it?

Pi-Retcon is a local browser UI for [Pi](https://github.com/earendil-works/pi) session files. It groups conversation records into a turn-by-turn timeline and lets you make a separate copy to test how a change to the stored history affects what Pi passes to the model. The editor makes no model API calls.

| Feature | What you can do |
| --- | --- |
| **Timeline** | Hover to preview a turn, click to jump, and spot edited turns in green. |
| **Editing** | Edit user and assistant text in place, or open individual entries as JSON. |
| **Save As** | Save beside the source or choose a workspace, destination, and filename. Originals are never overwritten by Save As. |
| **Split and merge** | Export a range of turns or combine two Pi sessions. Both outputs go to the desktop. |
| **English / 中文** | Switch languages without discarding your edits. |

## Quick start

Requires **Python 3.11+** and a recent browser. No `pip` or `npm` dependencies. Pi is required only if you want to reopen the copy in Pi.

**Windows users can skip Python entirely:** download `Pi-Retcon.exe` from [Releases](https://github.com/Freebird415/Pi-Retcon/releases), double-click it, and the editor opens in the browser. Or run from source — clone [Freebird415/Pi-Retcon](https://github.com/Freebird415/Pi-Retcon) or download the repository as a ZIP, then double-click `start.bat` on **Windows**, or run:

```sh
git clone https://github.com/Freebird415/Pi-Retcon.git
cd Pi-Retcon
python -m pi_retcon
```

The editor opens at `http://127.0.0.1:8765/`. To set another port or skip launching the browser: `python -m pi_retcon --port 9000 --no-open`.

1. Open a file from the **Session library**, or paste the path to your own `.jsonl`.
2. Edit a turn, then choose **Save as** (`Ctrl+S` / `⌘S`). **Save alongside source** keeps the original workspace and adds `_edited` to the filename. **Custom save** asks for the workspace first, then the destination and filename.
3. Reopen the saved copy in Pi:

   ```sh
   pi --session "/path/to/session_edited.jsonl"
   ```

## How Pi reopens the copy

The session file’s `cwd` tells Pi which workspace to use; it is independent of the directory that contains the `.jsonl` file. Under default Pi storage, choose the destination workspace’s session directory to make a copy discoverable by the usual `pi -r` / `pi -c` workflow. For any other location, use `pi --session <path>`. Custom Pi session-directory settings may change discovery.

The file stores more than the model sees. Pi follows the active branch and can replace older history with a compaction summary or apply a later context edit. Changing a line in the file may therefore have no effect on the next request. See [Pi's session format](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md) and the [porting guide](docs/porting.md) for a way to verify that distinction.

> [!WARNING]
> **For learning and testing agent architecture on sessions you own or have permission to edit.** An edited transcript is not a trustworthy audit record. Editing can break replay, change an agent’s behavior, or expose sensitive prompts, tool output, and file contents. Use a scratch workspace and review a copy before opening it in Pi or sharing it. Do not edit provider-signed or encrypted fields, or use the editor to impersonate someone or falsify a record. The local editor has no multi-user authentication: do not expose it over a network or port forward. The software is provided “as is”, without warranty of any kind; you use it at your own risk, and the authors are not liable for any loss or damage arising from its use.

## Repository layout

```text
pi_retcon/               Python server and entry point
  web/                   HTML, JavaScript, and interface translations
docs/                    Chinese README, porting guides, and preview assets
tests/                   Regression tests using synthetic sessions
start.bat                Windows launcher
```

Run `python -m unittest -v` from the repository root. The preview above also uses a synthetic conversation. Keep real session files and credentials out of issue reports and commits.

## License

[MIT](LICENSE).
