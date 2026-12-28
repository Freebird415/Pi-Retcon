# Reasoning replay in Pi-Retcon

[English README](../README.md) · [简体中文 README](README.zh-CN.md)

Pi-Retcon edits local session copies and makes no model API calls. A valid Pi JSONL copy is not necessarily a valid or equivalent provider request.

## What a change affects

- **Local display.** Turning off the thinking filter hides those blocks in the editor and outline without removing anything. Where Pi stores a separate replay item, editing only the display summary leaves that item unchanged.
- **Omission versus replayed text.** Deleting a thinking block removes it from the draft and exported copy. Some request paths can omit historical reasoning; others need the original text or blocks. If Pi sends a block's text as historical reasoning and the provider uses it, an edit changes that input. The resumed branch, compaction, and context edits also affect which history Pi uses. See [Pi's session format](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md).
- **Local settings records.** `model_change` and `thinking_level_change` guide Pi’s next-request model and thinking level locally; they are not provider reasoning blocks. Pi infers them from the resumed branch, subject to provider/model support and startup overrides.
- **New thinking.** Editing or deleting old thinking does not turn reasoning on or off for the next request. Preflight shows the model and thinking level inferred from the saved records; the actual request depends on Pi's active provider, adapter, version, and configuration. **Next request includes tool definitions** is a preflight assumption, not a change to Pi. Leave it **Unknown** if you have not confirmed what Pi will send.

## Provider comparison

| Provider | What to preserve or expect |
| --- | --- |
| [DeepSeek V4 thinking mode](https://api-docs.deepseek.com/guides/thinking_mode) | If the **next request includes the `tools` parameter**, pass back the original historical `reasoning_content` across all prior turns, even turns where the model made no tool call. Incorrect replay can produce HTTP 400. Without `tools` on the next request, the API ignores historical `reasoning_content` even if it is sent. This is the published rule for the official DeepSeek API, not a promise about compatible endpoints. |
| OpenAI Responses / Codex ([Reasoning](https://platform.openai.com/docs/guides/reasoning), [Conversation state](https://platform.openai.com/docs/guides/conversation-state)) | Pi-Retcon can note that only the local thinking summary changed and the stored Responses reasoning item did not. That item is separate from the displayed summary and may be needed for tool continuity. Preflight treats some omissions in completed text-only turns differently from omissions in tool-related or incomplete turns; this is not a general replay guarantee. |
| Anthropic ([Extended thinking](https://platform.claude.com/docs/en/build-with-claude/extended-thinking), [Thinking with tool use](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/tool-use)) | When the API requires signed thinking or redacted thinking blocks back, such as when returning tool results under the applicable rules, return them unchanged. Preflight warns conservatively about edits or removals; it does not determine when every model or adapter will require them. |

**Preflight is offline.** Structural errors block export; replay warnings, including possible tool-call/result pairing problems, require acknowledgment. “No known conflicts” does not certify API acceptance or unchanged behavior. If the provider, model version, adapter, or request configuration is unknown, keep the original replay data. Do not edit or fabricate signed, encrypted, redacted, or other opaque provider metadata.

Work only on sessions you own or have permission to edit. The source is not overwritten, but a copy is not a sanitized transcript: it can still contain private prompts, reasoning, tool output, and file contents. Use a scratch workspace and review the copy before reopening it in Pi (which can send context to the provider) or sharing it.
