# Pi Session Editor / Pi 会话编辑器

A local browser-based editor for Pi’s JSONL sessions. Inspect the timeline, edit messages or individual JSON records, and save an independent copy without changing the original. The app does not call any model API.

[简体中文](#简体中文)

## Start

Requires Python 3.11+ and a recent browser. No Python packages to install. Double-click `启动.bat` on Windows, or run:

```sh
python session_editor.py
```

The app opens at `http://127.0.0.1:8765/`. Select **English / 中文** in the top bar; switching languages keeps your edits.

## Edit and save

- Open a session from the library or paste its `.jsonl` path. Click any node on the timeline to jump to that turn. Green nodes mark edits.
- **Save as** (`Ctrl+S` or `⌘S`) → **Save alongside source** keeps the original workspace and writes `<name>_edited.jsonl` next to the original.
- **Custom save** asks you to confirm a workspace, then choose the default Pi session directory or another folder, and optionally set the filename. A blank name uses `_edited`; collisions are numbered rather than overwritten.
- The selected **workspace** is Pi’s working directory, not the folder where the JSONL lives. Under the default Pi storage settings, use the workspace’s Pi session directory for `pi -r` / `pi -c` discovery. A copy elsewhere can still be opened with `pi --session "<path>"`.
- Split and merge are also available and export to the desktop. Conversation files may contain private data; review them before sharing.

Run the regression tests with `python -m unittest -v`.

## 简体中文

本地浏览和编辑 Pi 的 `.jsonl` 会话，可按轮跳转、修改消息或查看完整 JSON。不调用模型 API。Windows 双击 `启动.bat`，或运行 `python session_editor.py`；右上角可随时切换中英文，不会丢失编辑。

- **另存为 → 并列保存**：保留原工作区，把 `原名_edited.jsonl` 写到原文件旁边。
- **自定义另存为**：先确认工作区，再选择保存目录和文件名。默认保存到该工作区对应的 Pi 会话目录；也可以选其他目录。文件名留空用 `_edited`，重名自动编号，不覆盖原文件。
- **工作区和文件位置独立**：工作区决定 Pi 从哪儿读取项目文件。按默认存储规则，只有放到对应工作区的 Pi 会话目录，才会被 `pi -r` / `pi -c` 自动发现；否则用 `pi --session "<文件路径>"` 打开。
- 拆分和合并仍导出到桌面。分享会话前请先检查其中是否有私密信息。
