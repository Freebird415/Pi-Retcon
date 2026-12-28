'use strict';

const english = {
  '界面语言': 'Interface language',
  '文件或目录路径': 'File or folder path',
  '粘贴 JSONL 文件或目录路径': 'Paste a JSONL file or folder path',
  '打开': 'Open', '文件': 'Files',
  '‹ 返回': '‹ Back', '返回列表': 'Back to list', '‹ 上一级': '‹ Parent folder',
  '无用户消息': 'No user message', '筛选文件': 'Filter files',
  '筛选当前目录': 'Filter this folder', '{n} 个会话 · {m} 个目录': 'Conversations: {n} · Folders: {m}',
  '这里找不到匹配的文件或目录。': 'No matching files or folders.',
  '合并两个会话': 'Merge two sessions', '前段': 'First file', '后段': 'Second file', '合并到桌面': 'Merge to Desktop',
  '请为前段和后段选择不同文件。': 'Choose two different files.',
  '还有修改未另存。确定离开这个会话？': 'You have unsaved edits. Leave this session?',
  '会话时间轴': 'Session timeline', '会话轮次': 'Session turns', '悬停预览 · 点击跳转': 'Hover to preview · click to jump',
  '首轮': 'First', '末轮': 'Last', '轮号': 'Turn', '跳转到轮号': 'Go to turn number', '跳转': 'Go',
  '（没有文字输入）': '(No text input)', '设置': 'Setup', '会话设置': 'Session setup',
  '会话设置 · 会话头与初始配置': 'Session setup · header and initial settings',
  '第 {n} 轮': 'Turn {n}', '{n} 轮': 'Turns: {n}', '{n} 轮已修改': 'Edited: {n}',
  '已修改': 'Edited', '设置已修改': 'Setup edited', '未保存': 'Unsaved', '条目：{n}': 'Entries: {n}',
  '‹ 上一轮': '‹ Previous', '下一轮 ›': 'Next ›', '收起内容': 'Collapse all', '展开内容': 'Expand all',
  '这个文件没有会话条目。': 'This file has no session entries.',
  '会话头': 'Session header', '模型切换': 'Model change', '思考强度': 'Thinking level',
  '压缩摘要': 'Compaction summary', '分支摘要': 'Branch summary', '上下文改写': 'Context edit',
  '标签': 'Label', '扩展消息': 'Extension message', '扩展数据': 'Extension data', '用量记录': 'Usage',
  '用户输入': 'User input', 'Agent 消息': 'Agent message', '工具结果': 'Tool result', '系统提示': 'System prompt',
  'JSON 需要修正': 'Invalid JSON', '消息': 'Message', '正文': 'Text', 'Agent 回复': 'Agent reply', 'Agent 思考': 'Agent thinking',
  '工具调用 · 名称': 'Tool call · name', '内容': 'Content', '完整 JSON': 'Full JSON',
  '条目 {n} 的完整 JSON': 'Full JSON for entry {n}', '条目 {n} · {field}': 'Entry {n} · {field}',
  '请输入包含 type 字段的有效 JSON 对象。': 'Enter a valid JSON object with a type field.',
  '还原': 'Revert', '返回表单': 'Back to fields', '编辑 JSON': 'Edit JSON',
  '不在当前分支': 'Outside the active branch', '已归入压缩摘要': 'Summarized by compaction', '受上下文改写覆盖': 'Overridden by a context edit',
  '拆分': 'Split', '拆分轮次': 'Split turns', '导出的新文件含当前编辑，原文件不变。': 'The export includes your edits and leaves the source untouched.',
  '起始轮': 'First turn', '结束轮': 'Last turn', '结束轮次不能早于开始轮次。': 'The last turn cannot precede the first.', '导出到桌面': 'Export to Desktop',
  '取消': 'Cancel', '已保存：{path}': 'Saved: {path}', '复制 Pi 打开命令': 'Copy Pi command',
  '已复制': 'Copied', '复制失败，可手动复制保存路径。': 'Could not copy. Copy the saved path manually.',
  '打开副本': 'Open copy', '关闭保存提示': 'Dismiss save confirmation',
  '另存为': 'Save as', '并列保存': 'Save alongside source', '自定义另存为': 'Custom save',
  '沿用原工作区，保存到原文件旁边。': 'Keep the original workspace and save next to the source file.',
  '选定工作区后，再选择位置和文件名。': 'Choose a workspace first, then set the location and filename.',
  '工作区': 'Workspace', '保存位置': 'Save location', '文件名': 'Filename',
  '输入已有工作区的完整路径': 'Enter the full path to an existing workspace',
  '选择目录': 'Choose folder', '确认工作区': 'Confirm workspace', '使用原工作区': 'Use original workspace',
  '已选定工作区': 'Workspace selected', '请先确认工作区。': 'Confirm a workspace first.',
  'Pi 的默认会话目录': 'Default Pi session directory', '自定义目录': 'Custom folder',
  '输入已有目录的完整路径': 'Enter the full path to an existing folder', '留空使用 {name}': 'Leave blank for {name}',
  '文件名可带或不带 .jsonl。': 'The .jsonl extension is optional.', '目标预览': 'Destination preview',
  '工作区：{path}': 'Workspace: {path}', '源文件未记录工作区。': 'The source file does not record a workspace.',
  '不在该工作区的 Pi 默认会话目录时，pi -r / pi -c 不会自动找到它；可用 pi --session 按路径打开。': 'Outside this workspace’s default Pi session directory, pi -r / pi -c won’t find it automatically. Open it by path with pi --session.',
  '重名会自动编号，不覆盖原文件。': 'Duplicate names are numbered; the source is never overwritten.', '保存副本': 'Save copy', '正在保存…': 'Saving…',
  '选择工作区': 'Choose a workspace', '选择保存目录': 'Choose a save folder', '进入目录': 'Go to folder',
  '选择此目录': 'Select this folder', '没有子目录。': 'No subfolders.', '正在读取目录…': 'Loading folders…',
  '此电脑': 'This PC', '选择一个驱动器': 'Choose a drive',
  '目录树': 'Folder tree', '展开': 'Expand', '收起': 'Collapse',
  '会话分支和轮次': 'Session branches and turns', '内容筛选': 'Filter content', '显示内容类别': 'Visible content types', '显示全部': 'Show all',
  '本轮元素树': 'Turn outline', '设置与切换': 'Settings and switches', '工具调用': 'Tool calls', '其他记录': 'Other records',
  '服务商': 'Provider', '模型 ID': 'Model ID', '会话名称': 'Session name', '摘要': 'Summary', '替换内容': 'Replacement content',
  '用 JSON 编辑完整条目。': 'Open the full entry as JSON to edit this field.', '筛选后没有可见内容。': 'No visible content with these filters.',
  '正在浏览 #{i}': 'Viewing #{i}', '保存整棵树时续聊到 #{i}': 'Full copy resumes at #{i}',
  '展开分支': 'Expand branches', '收起分支': 'Collapse branches', '另存至此': 'Save to this point',
  '仅导出从根到 #{i} 的这一条路径，其他分支不写入副本。': 'The copy will include only the path from the root to #{i}, not the other branches.',
  '多选删除轮次': 'Select turns to delete', '选择要删除的轮次': 'Choose turns to delete', '删除本轮': 'Delete this turn',
  '删除记录': 'Delete record', '删除此思考块': 'Delete this reasoning block', '删除本轮思考': 'Delete thinking in this turn', '删除全会话思考': 'Delete all thinking',
  '全选': 'Select all', '清空选择': 'Clear selection', '在草稿中删除': 'Delete in draft', '撤销删除': 'Undo deletion', '恢复': 'Restore',
  '将删除 {n} 条记录。': 'Records to delete: {n}.', '将删除 {n} 个思考块。': 'Reasoning blocks to delete: {n}.',
  '草稿已移除 {n} 条记录': 'Records removed in draft: {n}',
  '所选轮次的各分支片段都会移除；后续轮次保留，父引用会重新连接。': 'All variants of the selected turns will be removed. Later turns stay and their parent links are reconnected.',
  '本轮各分支片段的思考都会移除；普通回复和工具记录不动。': 'Thinking is removed from all variants of the turn. Replies and tool records stay.',
  '只修改草稿，不覆盖源会话；删除后可撤销。': 'This only changes the draft. It does not overwrite the source and can be undone.',
  '副本预检': 'Replay preflight', '检查中…': 'Checking…', '检查失败': 'Check failed', '重新检查': 'Check again',
  '未发现已知冲突': 'No known conflicts', '{n} 个结构错误': 'Structural errors: {n}', '{n} 项续聊警告': 'Replay warnings: {n}', '{n} 项说明': 'Notes: {n}',
  '续聊时发送工具定义': 'Next request includes tool definitions', '未知（默认）': 'Unknown (default)', '会发送': 'Yes', '确认不发送': 'Confirmed no',
  '此项只影响预检，不会改 Pi 的工具设置。': 'This is a preflight assumption only. It does not change which tools Pi sends.',
  '我已阅读续聊警告，仍保存副本。': 'I have reviewed the replay warnings and want to export this copy.',
  '记录推导的续聊模型：{value}': 'Recorded model for resume: {value}', '思考档位：{value}': 'Thinking level: {value}',
  '原设置：{model} / {level}': 'Previous: {model} / {level}', 'Pi 默认': 'Pi default', '自动补接 {n} 条父引用': 'Reconnected parent links: {n}',
  '先修正原始 JSON，再编辑文本。': 'Fix the raw JSON before editing text.', '字段已变化，请重新打开条目。': 'This field changed. Reopen the record.',
  '当前浏览器无法无损保存此条目的大数。请直接编辑原始 JSON。': 'This browser cannot preserve large numbers in the form. Edit this record as raw JSON.',
  '有条目不能无损重写，请直接编辑其原始 JSON。没有删除任何内容。': 'Some records cannot be rewritten without loss in this browser. Edit their raw JSON instead. Nothing was removed.',
  '本地服务返回异常（HTTP {status}）。': 'Unexpected local server response (HTTP {status}).',
  '只导出浏览路径中的范围；不自动补齐所选范围之外的上下文。': 'Export a range on the viewed path. Context outside the selected range is not added.',
  '当前分支没有可拆分的轮次。': 'There are no turns to split on this branch.',
  '合并会生成桌面副本，不会补齐缺失的工具状态。继续吗？': 'Merging creates a desktop copy. It does not reconstruct missing tool state. Continue?',
  '打开方式': 'Open mode', 'JSONL 路径': 'JSONL path', '输入工作区或目录路径': 'Enter a workspace or folder path',
  '最新对话': 'Recent conversations', '目录': 'Folder',
  '还没有 Pi 会话。': 'No Pi sessions yet.',
  '这里没有子目录或 Pi 会话。': 'No subfolders or Pi sessions here.',
  '{n} 个目录 · {m} 个会话': 'Folders: {n} · Conversations: {m}',
  '工作区或目录路径': 'Workspace or folder path', '{n} 个会话': 'Conversations: {n}',
  '当前是工作区打开方式；要打开 .jsonl 文件，请先切换到 JSONL 路径。': 'Workspace mode is active. Switch to JSONL path to open a .jsonl file.',
  '合并会生成桌面副本，不会补齐缺失的工具状态。': 'Merging creates a desktop copy. It does not reconstruct missing tool state.',
  '我已阅读续聊警告，仍导出合并副本。': 'I have reviewed the replay warnings and want to export this merged copy.',
  '正在合并…': 'Merging…',
  '工作区由另存为设置决定：并列保存沿用原工作区，自定义另存为使用所选工作区。要精确改会话头可编辑完整 JSON。': 'The Save as dialog controls the workspace: Save alongside source keeps the original workspace, and Custom save uses the selected workspace. Edit the full JSON to change the stored header directly.',
  '显示整条记录，不受内容筛选影响': 'Shows the whole record and is not affected by content filters',
  '（空助手消息已规范化移除）': '(Empty assistant message normalized away)',
  '取消删除': 'Cancel deletion', '已删除': 'Deleted', '已删除 {n} 条': 'Deleted: {n}',
  '此记录已删除，只读；取消删除后可继续编辑。': 'This record is deleted and read-only. Cancel the deletion to edit it again.',
  '已删除的记录': 'Deleted records',
  '工作区：{path}（会话头编辑的 cwd 会被覆盖，导出后仍视为未保存）': 'Workspace: {path} (the edited header cwd will be overridden; the draft will still count as unsaved)',
  '副本已保存，但会话头中的工作区修改被另存设置覆盖，仍标记为未保存。': 'The copy was saved, but the Save as setting overrode the edited header workspace. The draft is still marked unsaved.',
};

const LANGUAGE_KEY = 'pi-retcon.language';
let language = /^zh\b/i.test(navigator.language) ? 'zh' : 'en';
try {
  const saved = localStorage.getItem(LANGUAGE_KEY) ?? localStorage.getItem('pi-session-editor.language');
  if (saved === 'zh' || saved === 'en') language = saved;
} catch { /* Private browsing may block storage. */ }

function t(key, values = {}) {
  const text = language === 'en' && Object.hasOwn(english, key) ? english[key] : key;
  return text.replace(/\{([\w]+)\}/g, (match, name) => values[name] ?? match);
}

function applyLanguage() {
  document.documentElement.lang = language === 'en' ? 'en' : 'zh-CN';
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll('[data-i18n-label]').forEach(el => { el.setAttribute('aria-label', t(el.dataset.i18nLabel)); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => { el.placeholder = t(el.dataset.i18nPlaceholder); });
}

function setLanguage(value) {
  language = value === 'zh' ? 'zh' : 'en';
  try { localStorage.setItem(LANGUAGE_KEY, language); } catch { /* Optional persistence. */ }
  applyLanguage();
}
