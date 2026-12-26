# Porting the local session editor idea

[简体中文](porting.zh-CN.md) · [Back to Pi Session Editor](../README.md)

An agent **harness** is the application around a model: it stores sessions, builds requests, and handles tools and workspaces. This guide explains how to build a local editor for another open-source harness, **when that harness actually uses a local artifact as the source of replay**. This repository implements Pi only; it is not a generic JSONL compatibility layer.

> [!WARNING]
> This workflow is for architecture study with synthetic conversations or authorized copies. A modified transcript is not evidence of what happened. Never overwrite a live session, edit someone else’s history, publish private transcripts, or use a copy to impersonate a participant. Resume unfamiliar or edited files only in a disposable workspace with restricted tools and no secrets.

## 1. Find the source of replay, not just the log

Create a tiny session in a scratch workspace, exit the harness cleanly, and inspect its documented save, resume, and fork paths. Trace these separately:

```text
Disk records → session loader → active history → request builder → provider or test double
                                   └──────────→ transcript UI (may differ)
```

| What the harness owns locally | What to build |
| --- | --- |
| An authoritative linear JSONL transcript | A copy-and-edit adapter that preserves event order, roles, and non-message records. |
| An event log with branches, snapshots, or summaries | Use the native loader and projection to find the live branch and the entries it actually replays. Do not flatten the file into a chat transcript. |
| SQLite or another authoritative structured store | Prefer the harness’s supported export, import, or fork API. A JSONL editor cannot substitute for the database. |
| A display-only cache, diagnostic log, or server-owned conversation | Offer a viewer or a clearly separate local simulation. Editing that file does not change the remote conversation. |

Record the supported format versions, header and ID rules, active branch selection, compaction or context-edit semantics, workspace rules, and registry or index behavior. In Pi, the interesting boundary is the session context built from the selected branch, not the entire JSONL file. `cwd` and the copy’s storage directory are separate settings.

## 2. Prove the effect with one harmless edit

Use your own local instance and an ordinary user message. For example, save a turn containing `The sample project is called Alder.` and fork or copy that synthetic session. Change only `Alder` to `Birch` in the copy.

1. Use the native loader to reopen the original and the copy in the same scratch workspace. Check which session and branch were opened.
2. Compare the **projected messages** with the official loader, SDK, or a local test double for the model. In the baseline, the user message should contain `Alder`; in the copy it should contain `Birch`.
3. Verify the source file is unchanged. If only the editor or transcript UI shows `Birch`, the edit did not reach replay. Check whether the harness used a different branch, summary, checkpoint, or canonical store.

This test does not need a real model call. A live model response is optional, and its wording is not a reliable assertion about which data was sent.

## 3. Keep the adapter small

Start with a viewer and a single editable field for ordinary user text. Add more entry types only after a save-and-reopen test passes.

- **Read:** use the documented parser where available. Preserve unknown fields and records, ordering, and a revision of the source you opened. Do not quietly discard malformed lines or silently migrate unknown versions.
- **Project:** distinguish raw history, the active branch, and the provider-facing request. A visible message can be shadowed by a later entry or replaced by a summary.
- **Write a copy:** preserve untouched content, validate links and required metadata, and refuse stale or invalid input. Prefer a documented fork/import operation; allocate the new identity and update indexes only as the harness requires. Keep source scope and output location explicit and never overwrite an existing file by default.
- **Reopen:** use the native load path. Check the new workspace, whether the copy appears in the picker, and what reaches the request builder. Preserve provider-specific replay data unchanged; signed, encrypted, or server-owned data is not a portable editable field.

For a first implementation, the UI only needs an open action, a local text editor, and **Save copy**. A timeline, workspace picker, splitting, and merging are optional. Do not add splitting or merging until tests cover branch references, tool-call/result pairing, and summaries that refer outside the selected range.

## 4. Test the trust boundary

- Use only synthetic fixtures in version control. Assert that original files and unrelated entries stay unchanged, and reject malformed data, dangling references, and concurrent changes.
- Treat all imported text, tool output, and paths as untrusted data. Render text as text; the editor should not execute tools or submit model requests on import. Keep any local file server on loopback and do not expose it as a network service.
- Use the harness’s real loader or a local mock provider to test replay. Keep tools disabled or restricted in the lab, and do not use this workflow to modify a production log or evade verification.

**The deciding test:** can the harness demonstrably resume a valid copy and project a different ordinary message under your control? If the file only changes what the UI displays, label the tool a transcript editor, not a session replay editor.
