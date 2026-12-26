'use strict';

const english = {
  'Pi 会话编辑器': 'Pi Session Editor',
  '界面语言': 'Interface language',
  '文件或目录路径': 'File or folder path',
  '粘贴 JSONL 文件或目录路径': 'Paste a JSONL file or folder path',
  '打开': 'Open', '会话库': 'Session library', '桌面': 'Desktop', '文件': 'Files',
  '‹ 文件': '‹ Files', '返回文件列表': 'Back to files', '‹ 上一级': '‹ Parent folder',
  '无用户消息': 'No user message', '筛选文件': 'Filter files',
  '筛选当前目录': 'Filter this folder', '{n} 个会话 · {m} 个目录': 'Sessions: {n} · Folders: {m}',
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
  '带签名；修改后部分模型可能不接受。': 'Contains replay metadata; the provider may reject edits.',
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
  '选择目录': 'Browse folders', '确认工作区': 'Confirm workspace', '使用原工作区': 'Use original workspace',
  '已选定工作区': 'Workspace selected', '请先确认工作区。': 'Confirm a workspace first.',
  'Pi 的默认会话目录': 'Default Pi session directory', '自定义目录': 'Custom folder',
  '输入已有目录的完整路径': 'Enter the full path to an existing folder', '留空使用 {name}': 'Leave blank for {name}',
  '文件名可带或不带 .jsonl。': 'The .jsonl extension is optional.', '目标预览': 'Destination preview',
  '工作区：{path}': 'Workspace: {path}', '源文件未记录工作区。': 'The source file does not record a workspace.',
  '不在该工作区的 Pi 默认会话目录时，pi -r / pi -c 不会自动找到它；可用 pi --session 按路径打开。': 'Outside this workspace’s default Pi session directory, pi -r / pi -c won’t find it automatically. Open it by path with pi --session.',
  '重名会自动编号，不覆盖原文件。': 'Duplicate names are numbered; the source is never overwritten.', '保存副本': 'Save copy', '正在保存…': 'Saving…',
  '选择工作区': 'Choose a workspace', '选择保存目录': 'Choose a save folder', '进入目录': 'Go to folder',
  '选择此目录': 'Select this folder', '没有子目录。': 'No subfolders.', '正在读取目录…': 'Loading folders…',
};

let language = /^zh\b/i.test(navigator.language) ? 'zh' : 'en';
try {
  const saved = localStorage.getItem('pi-session-editor.language');
  if (saved === 'zh' || saved === 'en') language = saved;
} catch { /* Private browsing may block storage. */ }

function t(key, values = {}) {
  const text = language === 'en' && Object.hasOwn(english, key) ? english[key] : key;
  return text.replace(/\{([\w]+)\}/g, (match, name) => values[name] ?? match);
}

function applyLanguage() {
  document.documentElement.lang = language === 'en' ? 'en' : 'zh-CN';
  document.title = t('Pi 会话编辑器');
  document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll('[data-i18n-label]').forEach(el => { el.setAttribute('aria-label', t(el.dataset.i18nLabel)); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => { el.placeholder = t(el.dataset.i18nPlaceholder); });
}

function setLanguage(value) {
  language = value === 'zh' ? 'zh' : 'en';
  try { localStorage.setItem('pi-session-editor.language', language); } catch { /* Optional persistence. */ }
  applyLanguage();
}
