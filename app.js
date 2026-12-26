'use strict';

const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const trim = (text, limit = 28) => {
  const clean = text.slice(0, limit * 8).replace(/\s+/g, ' ').trim();
  const chars = [...clean];
  return chars.slice(0, limit).join('') + (chars.length > limit ? '…' : '');
};
let libraryQuery = '';
let libraryData = null;
let navigation = 0;
let state = null;
let lastExport = '';

async function api(path, data) {
  const headers = {'Accept-Language': language};
  const response = await fetch(path, data === undefined ? {headers} : {
    method: 'POST', headers: {...headers, 'Content-Type':'application/json'}, body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || response.statusText);
  return result;
}

function notice(text = '') {
  $('notice').textContent = $('editor').hidden ? text : '';
  $('editor-notice').textContent = $('editor').hidden ? '' : text;
}
function show(view) { $('library').hidden = view !== 'library'; $('editor').hidden = view !== 'editor'; }
function hasUnsaved() { return state && state.unsaved.size > 0; }
function canLeave() { return !hasUnsaved() || confirm(t('还有修改未另存。确定离开这个会话？')); }

window.addEventListener('beforeunload', event => {
  if (hasUnsaved()) { event.preventDefault(); event.returnValue = ''; }
});
window.addEventListener('keydown', event => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && !$('editor').hidden && !$('split-dialog').open) {
    event.preventDefault();
    if (!$('save-dialog').open && !$('folders-dialog').open) openSaveDialog();
  }
});

function sizeText(bytes) {
  return bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

async function browse(query = '', prompt = true) {
  if (prompt && !canLeave()) return;
  const request = ++navigation;
  notice();
  try {
    const data = await api(`/api/list${query}`);
    if (request !== navigation) return;
    state = null;
    libraryQuery = query;
    show('library');
    $('location').value = data.dir;
    libraryData = data;
    renderLibrary(data);
    window.scrollTo(0, 0);
  } catch (error) { if (request === navigation) notice(error.message); }
}

function renderLibrary(data, preserve = false) {
  const filter = preserve ? $('filter')?.value : '';
  const previous = preserve && $('merge-form') ? [$('merge-a').value, $('merge-b').value, $('merge-form').closest('details').open] : null;
  const files = data.files.map(file => {
    const time = new Date(file.mtime * 1000).toLocaleString(document.documentElement.lang, {hour12:false});
    return `<li><button class="file" data-file="${esc(file.path)}"><span class="file-code" aria-hidden="true">JSONL</span><span><strong>${esc(file.preview || file.name)}</strong><small>${esc(file.preview ? file.name : t('无用户消息'))}</small></span><small>${esc(time)} · ${sizeText(file.size)}</small></button></li>`;
  }).join('');
  const dirs = data.dirs.map(dir => `<li><button class="file" data-dir="${esc(dir.path)}"><span class="file-code" aria-hidden="true">DIR</span><strong>${esc(dir.name)}</strong></button></li>`).join('');
  const options = data.files.map(file => `<option value="${esc(file.path)}">${esc(file.preview ? `${file.preview} · ${file.name}` : file.name)}</option>`).join('');
  $('library').innerHTML = `<h2>${t('文件')}</h2><div class="lineup library-tools">
    ${data.parent ? `<button data-dir="${esc(data.parent)}">${t('‹ 上一级')}</button>` : ''}
    <input type="search" id="filter" aria-label="${t('筛选文件')}" placeholder="${t('筛选当前目录')}">
    <small>${t('{n} 个会话 · {m} 个目录', {n:data.files.length, m:data.dirs.length})}</small></div>
    <p id="no-files" class="dim">${t('这里找不到匹配的文件或目录。')}</p>
    <ul class="files" id="file-list">${files}${dirs}</ul>
    ${data.files.length > 1 ? `<details><summary>${t('合并两个会话')}</summary><form id="merge-form" class="lineup split">
      <label>${t('前段')} <select id="merge-a">${options}</select></label><label>${t('后段')} <select id="merge-b">${options}</select></label><button class="primary">${t('合并到桌面')}</button></form></details>` : ''}`;
  const search = $('filter');
  function filterList() {
    const needle = search.value.trim().toLowerCase();
    let matches = 0;
    for (const li of $('file-list').children) {
      li.hidden = !li.textContent.toLowerCase().includes(needle);
      matches += Number(!li.hidden);
    }
    $('no-files').hidden = matches > 0;
  }
  search.value = filter || '';
  filterList();
  search.addEventListener('input', filterList);
  if ($('merge-form')) {
    if (previous) {
      [$('merge-a').value, $('merge-b').value, $('merge-form').closest('details').open] = previous;
    } else $('merge-b').selectedIndex = 1;
    $('merge-form').addEventListener('submit', merge);
  }
}

function parse(raw) {
  try {
    const entry = JSON.parse(raw);
    return entry && typeof entry === 'object' && !Array.isArray(entry) && typeof entry.type === 'string' ? entry : null;
  } catch { return null; }
}

function isUser(entry) { return entry?.type === 'message' && entry.message?.role === 'user'; }
function userPreview(entry) {
  const content = entry?.message?.content;
  const text = typeof content === 'string' ? content : Array.isArray(content) ? content.filter(b => b?.type === 'text').map(b => b.text).join(' ') : '';
  return trim(text) || t('（没有文字输入）');
}

function groupEntries(entries, lines) {
  const rounds = [];
  const owners = [];
  const weights = [];
  let round = {first:0, end:-1, weight:0, number:0, changed:0};
  rounds.push(round);
  entries.forEach((entry, i) => {
    if (isUser(entry)) {
      round = {first:i, end:i, weight:0, number:rounds.length, changed:0};
      rounds.push(round);
    }
    owners[i] = round.number;
    round.end = i;
    weights[i] = entry ? JSON.stringify(entry).length : lines[i].length;
    round.weight += weights[i];
  });
  return {rounds, owners, weights};
}

async function openFile(path, prompt = true) {
  if (prompt && !canLeave()) return;
  const request = ++navigation;
  notice();
  try {
    const data = await api('/api/file?path=' + encodeURIComponent(path));
    if (request !== navigation) return;
    const entries = data.lines.map(parse);
    const originalWorkspace = typeof entries[0]?.cwd === 'string' ? entries[0].cwd : '';
    state = {...data, originalWorkspace, entries, ...groupEntries(entries, data.lines), active:-1, edits:new Map(), saved:new Map(), unsaved:new Set(), saving:false};
    $('location').value = data.path;
    $('file-name').textContent = data.path.split(/[/\\]/).at(-1);
    $('file-name').title = data.path;
    $('result').hidden = true;
    $('node-tip').hidden = true;
    show('editor');
    renderRail();
    updateCounts();
    selectRound(state.rounds.length > 1 ? 1 : 0);
  } catch (error) { if (request === navigation) notice(error.message); }
}

function renderRail() {
  $('rail').innerHTML = state.rounds.filter(r => r.end >= r.first || state.rounds.length === 1).map(r =>
    `<button class="node" data-round="${r.number}"><span class="node-label">${r.number ? String(r.number).padStart(2,'0') : t('设置')}</span></button>`).join('');
  state.nodes = new Map([...$('rail').children].map(node => [Number(node.dataset.round), node]));
  for (const number of state.nodes.keys()) updateNode(number);
  const empty = state.rounds.length < 2;
  $('first').disabled = $('last').disabled = $('split').disabled = empty;
  $('jump-form').hidden = empty;
  $('jump-round').max = state.rounds.length - 1;
  $('save').disabled = false;
}

function nodeDescription(number) {
  const round = state.rounds[number];
  const title = number ? `${t('第 {n} 轮', {n:number})} · ${userPreview(state.entries[round.first])}` : t('会话设置 · 会话头与初始配置');
  return title + (round.changed ? ` · ${t('已修改')}` : '');
}

function updateNode(number) {
  const node = state.nodes.get(number);
  if (!node) return;
  const round = state.rounds[number];
  // Keep size differences visible without letting one large tool output dominate the whole rail.
  const span = number ? 47 + 19 * Math.log10(1 + round.weight / 80) : 70;
  node.style.setProperty('--span', `${span.toFixed(2)}px`);
  node.classList.toggle('changed', round.changed > 0);
  node.setAttribute('aria-label', nodeDescription(number));
}

function showTip(node) {
  const tip = $('node-tip');
  tip.textContent = nodeDescription(Number(node.dataset.round));
  tip.hidden = false;
  const mast = $('mast-inner').getBoundingClientRect(), box = node.getBoundingClientRect();
  const margin = tip.offsetWidth / 2 + 8;
  tip.style.left = `${Math.max(margin, Math.min(mast.width - margin, box.left + box.width / 2 - mast.left))}px`;
}
function hideTip() { $('node-tip').hidden = true; }

function selectRound(number, focus = false) {
  const node = state?.nodes.get(number);
  if (!node) return;
  state.nodes.get(state.active)?.removeAttribute('aria-current');
  state.active = number;
  $('jump-round').value = number || '';
  node.setAttribute('aria-current', 'true');
  hideTip();
  renderRound();
  const scroll = $('rail-scroll');
  const bounds = scroll.getBoundingClientRect(), target = node.getBoundingClientRect();
  if (target.left < bounds.left || target.right > bounds.right) {
    scroll.scrollLeft += target.left + target.width / 2 - (bounds.left + bounds.width / 2);
  }
  window.scrollTo(0, 0);
  if (focus) node.focus({preventScroll:true});
}

function roundNavigation(event) {
  const btn = event.target.closest('.node');
  if (!btn || !state) return;
  let next;
  if (event.key === 'ArrowLeft') next = btn.previousElementSibling;
  else if (event.key === 'ArrowRight') next = btn.nextElementSibling;
  else if (event.key === 'Home') next = $('rail').firstElementChild;
  else if (event.key === 'End') next = $('rail').lastElementChild;
  else return;
  if (next) { event.preventDefault(); selectRound(Number(next.dataset.round), true); }
}

const names = {session:'会话头', model_change:'模型切换', thinking_level_change:'思考强度',
  compaction:'压缩摘要', branch_summary:'分支摘要', context_edit:'上下文改写', label:'标签',
  custom_message:'扩展消息', custom:'扩展数据', usage:'用量记录'};
const roles = {user:'用户输入', assistant:'Agent 消息', toolResult:'工具结果', system:'系统提示'};

function recordLabel(entry) {
  if (!entry) return t('JSON 需要修正');
  if (entry.type === 'message') return Object.hasOwn(roles, entry.message?.role) ? t(roles[entry.message.role]) : entry.message?.role || t('消息');
  return Object.hasOwn(names, entry.type) ? t(names[entry.type]) : entry.type;
}

function recordHint(entry) {
  if (!entry) return '';
  if (entry.type === 'model_change') return [entry.provider, entry.modelId].filter(Boolean).join('/');
  if (entry.type === 'thinking_level_change') return entry.thinkingLevel;
  if (entry.type === 'session') return `v${entry.version ?? 1} · ${entry.cwd || ''}`;
  return entry.message?.model || entry.message?.toolName || entry.customType || '';
}

function fieldsFor(entry) {
  const fields = [];
  const message = entry?.type === 'message' ? entry.message : null;
  function add(title, path, value, open = false, warn = '') {
    if (typeof value === 'string') fields.push({title, path, value, open, warn});
  }
  if (message) {
    const role = message.role;
    const open = role === 'user' || role === 'assistant';
    if (typeof message.content === 'string') add(t('正文'), ['message','content'], message.content, open);
    if (Array.isArray(message.content)) message.content.forEach((block, index) => {
      const path = ['message','content',index];
      if (block?.type === 'text') add(t(role === 'assistant' ? 'Agent 回复' : '正文'), [...path,'text'], block.text, open);
      if (block?.type === 'thinking') add(t('Agent 思考'), [...path,'thinking'], block.thinking, false,
        block.thinkingSignature ? t('带签名；修改后部分模型可能不接受。') : '');
      if (block?.type === 'toolCall' || block?.type === 'toolUse') add(t('工具调用 · 名称'), [...path,'name'], block.name);
    });
    if (role === 'system' && message.sections && typeof message.sections === 'object') {
      for (const [key, value] of Object.entries(message.sections)) add(key, ['message','sections',key], value);
    }
  } else if (entry) {
    const key = {compaction:'summary', branch_summary:'summary', custom_message:'content', label:'label',
      model_change:'modelId', thinking_level_change:'thinkingLevel', context_edit:'replacement'};
    if (Object.hasOwn(key, entry.type)) add(t('内容'), [key[entry.type]], entry[key[entry.type]]);
  }
  return fields;
}

function recordHTML(i, rawMode = false) {
  const entry = state.entries[i];
  const fields = fieldsFor(entry);
  const raw = rawMode || !fields.length;
  const changed = state.edits.has(i);
  const content = raw ? `<details class="part" ${rawMode || !entry ? 'open' : ''}><summary><b>${t('完整 JSON')}</b></summary><div class="part-body">
    <textarea class="raw" rows="9" aria-label="${t('条目 {n} 的完整 JSON', {n:i})}" data-raw="${i}" spellcheck="false">\n${esc(state.edits.get(i) ?? state.lines[i])}</textarea>
    <small class="warn" data-invalid ${entry ? 'hidden' : ''}>${t('请输入包含 type 字段的有效 JSON 对象。')}</small></div></details>` : fields.map((field, j) => `
    <details class="part" ${field.open ? 'open' : ''}><summary><b>${esc(field.title)}</b>${field.warn ? `<small class="warn">${esc(field.warn)}</small>` : ''}</summary>
    <div class="part-body"><textarea rows="${Math.max(2, Math.min(12, Math.ceil(field.value.length / 100) + field.value.split('\n').length - 1))}" data-field="${j}" aria-label="${esc(t('条目 {n} · {field}', {n:i, field:field.title}))}" spellcheck="false">\n${esc(field.value)}</textarea></div></details>`).join('');
  return `<article class="record${changed ? ' changed' : ''}" data-entry="${i}"><div class="lineup record-head">
    <div class="lineup"><h3>${esc(recordLabel(entry))}</h3><small>${esc(recordHint(entry))}</small><small class="mono">#${i}</small>${state.contextNotes.has(i) ? `<small class="warn">${t(state.contextNotes.get(i))}</small>` : ''}<small class="record-badge" ${changed ? '' : 'hidden'}>${t('已修改')}</small></div>
    <div class="lineup"><button type="button" data-reset ${changed ? '' : 'hidden'}>${t('还原')}</button>
    ${fields.length || rawMode ? `<button type="button" data-toggle="${raw ? 'form' : 'raw'}" ${!entry ? 'disabled' : ''}>${t(raw ? '返回表单' : '编辑 JSON')}</button>` : ''}</div>
    </div>${content}</article>`;
}

function getContextNotes() {
  const entries = state.entries;
  const last = entries.at(-1);
  const notes = new Map();
  if (!last?.id || last.type === 'session' || !('parentId' in last)) return notes;
  const byId = new Map(entries.flatMap((entry, i) => entry?.id && entry.type !== 'session' ? [[entry.id, i]] : []));
  const chain = new Set();
  let i = entries.length - 1;
  while (i !== undefined && !chain.has(i)) {
    chain.add(i);
    i = byId.get(entries[i].parentId);
  }
  const compacted = [...chain].find(i => entries[i].type === 'compaction');
  const kept = byId.get(entries[compacted]?.firstKeptEntryId);
  const replaced = new Set([...chain].filter(i => entries[i].type === 'context_edit').map(i => entries[i].targetId));
  entries.forEach((entry, i) => {
    if (!entry || entry.type !== 'message' || entry.message?.role === 'system') return;
    if (!chain.has(i)) notes.set(i, '不在当前分支');
    else if (kept !== undefined && i < kept) notes.set(i, '已归入压缩摘要');
    else if (replaced.has(entry.id)) notes.set(i, '受上下文改写覆盖');
  });
  return notes;
}

function renderRound(preserve = false) {
  const prior = new Map(preserve ? [...$('round').querySelectorAll('.record')].map(card => [Number(card.dataset.entry), {
    raw: card.querySelector('[data-toggle="form"]') !== null, open: [...card.querySelectorAll('details')].map(part => part.open),
  }]) : []);
  state.contextNotes = getContextNotes();
  const number = state.active;
  const round = state.rounds[number];
  const stamp = state.entries[round.first]?.timestamp;
  const time = typeof stamp === 'string' && !Number.isNaN(Date.parse(stamp)) ? new Date(stamp).toLocaleString(document.documentElement.lang, {hour12:false}) : '';
  let content = '';
  for (let i = round.first; i <= round.end; i++) content += recordHTML(i, prior.get(i)?.raw);
  $('round').innerHTML = `<div class="lineup round-head"><div>
    <h2>${number ? t('第 {n} 轮', {n:number}) : t('会话设置')}</h2><p class="dim">${[time, t('条目：{n}', {n:round.end - round.first + 1})].filter(Boolean).join(' · ')}</p></div>
    <div class="lineup"><button id="prev-round" ${number <= 1 ? 'disabled' : ''}>${t('‹ 上一轮')}</button><button id="next-round" ${number >= state.rounds.length - 1 ? 'disabled' : ''}>${t('下一轮 ›')}</button>
    ${content ? '<button id="fold-round"></button>' : ''}</div></div>
    ${content || `<p class="dim">${t('这个文件没有会话条目。')}</p>`}`;
  for (const [i, saved] of prior) $('round').querySelectorAll(`[data-entry="${i}"] details`).forEach((part, j) => { part.open = saved.open[j] ?? part.open; });
  updateFoldButton();
}

function updateFoldButton() {
  if ($('fold-round')) $('fold-round').textContent = t($('round').querySelector('details[open]') ? '收起内容' : '展开内容');
}

function updateCounts() {
  const changedRounds = state.rounds.filter(r => r.changed && r.number).length;
  $('counts').textContent = [t('{n} 轮', {n:state.rounds.length - 1}), changedRounds && t('{n} 轮已修改', {n:changedRounds}), state.rounds[0].changed && t('设置已修改'), hasUnsaved() && t('未保存')].filter(Boolean).join(' · ');
}

function setDraft(i, raw, entry) {
  const old = state.edits.has(i);
  if (raw === state.lines[i]) state.edits.delete(i);
  else state.edits.set(i, raw);
  if (state.edits.get(i) === state.saved.get(i)) state.unsaved.delete(i);
  else state.unsaved.add(i);
  state.entries[i] = entry;
  const changed = state.edits.has(i);
  const number = state.owners[i];
  const round = state.rounds[number];
  const weight = entry ? JSON.stringify(entry).length : raw.length;
  round.weight += weight - state.weights[i];
  state.weights[i] = weight;
  round.changed += Number(changed) - Number(old);
  updateNode(number);
  updateCounts();
  const card = $('round').querySelector(`[data-entry="${i}"]`);
  card.classList.toggle('changed', changed);
  card.querySelector('.record-badge').hidden = !changed;
  card.querySelector('[data-reset]').hidden = !changed;
}

function editEntry(event) {
  const input = event.target;
  const card = input.closest('[data-entry]');
  if (!card || input.tagName !== 'TEXTAREA') return;
  const i = Number(card.dataset.entry);
  if ('raw' in input.dataset) {
    const entry = parse(input.value);
    setDraft(i, input.value, entry);
    card.querySelector('[data-invalid]').hidden = !!entry;
    const toggle = card.querySelector('[data-toggle]');
    if (toggle) toggle.disabled = !entry;
    return;
  }
  const entry = structuredClone(state.entries[i]);
  const {path} = fieldsFor(entry)[Number(input.dataset.field)];
  const container = path.slice(0, -1).reduce((value, key) => value[key], entry);
  container[path.at(-1)] = input.value;
  const original = parse(state.lines[i]);
  const raw = JSON.stringify(entry);
  setDraft(i, raw === JSON.stringify(original) ? state.lines[i] : JSON.stringify(entry, null, 2), entry);
}

function clickRound(event) {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.id === 'prev-round') return selectRound(state.active - 1, true);
  if (button.id === 'next-round') return selectRound(state.active + 1, true);
  if (button.id === 'fold-round') {
    const parts = [...$('round').querySelectorAll('details')];
    const expand = parts.every(part => !part.open);
    for (const part of parts) part.open = expand;
    updateFoldButton();
    return;
  }
  const card = button.closest('[data-entry]');
  if (!card) return;
  const i = Number(card.dataset.entry);
  if ('reset' in button.dataset) setDraft(i, state.lines[i], parse(state.lines[i]));
  if ('toggle' in button.dataset || 'reset' in button.dataset) {
    const raw = button.dataset.toggle === 'raw';
    card.outerHTML = recordHTML(i, raw);
    const replacement = $('round').querySelector(`[data-entry="${i}"]`);
    (raw ? replacement.querySelector('textarea') : replacement.querySelector('[data-toggle], summary, textarea'))?.focus({preventScroll:true});
    updateFoldButton();
  }
}

function publish(path) {
  lastExport = path;
  $('result-path').textContent = t('已保存：{path}', {path});
  $('copy-command').textContent = t('复制 Pi 打开命令');
  $('open-copy').hidden = state?.path === path;
  $('result').hidden = false;
}

function exportData(session) {
  return {path:session.path, revision:session.revision, changes:Object.fromEntries(session.edits)};
}

async function save(options) {
  const session = state;
  if (!session || session.saving) return false;
  notice();
  session.saving = true;
  const snapshot = new Map(session.edits);
  try {
    const {path} = await api('/api/save', {...exportData(session), options});
    if (state !== session) return false;
    session.saved = snapshot;
    session.unsaved = new Set([...new Set([...session.edits.keys(), ...snapshot.keys()])].filter(i => session.edits.get(i) !== snapshot.get(i)));
    updateCounts();
    publish(path);
    return true;
  } finally { session.saving = false; }
}

async function split(event) {
  event.preventDefault();
  const from = Number($('from').value), to = Number($('to').value);
  if (to < from) { $('split-error').textContent = t('结束轮次不能早于开始轮次。'); return; }
  $('split-error').textContent = '';
  $('export-split').disabled = true;
  try {
    const {path} = await api('/api/split', {...exportData(state), from:state.rounds[from].first, to:state.rounds[to].end});
    $('split-dialog').close();
    publish(path);
  } catch (error) { $('split-error').textContent = error.message; }
  finally { $('export-split').disabled = false; }
}

async function merge(event) {
  event.preventDefault();
  const a = $('merge-a').value, b = $('merge-b').value;
  if (a === b) { notice(t('请为前段和后段选择不同文件。')); return; }
  const button = event.submitter;
  if (button) button.disabled = true;
  notice();
  try {
    const {path} = await api('/api/merge', {a,b});
    await openFile(path);
    if (state?.path === path) publish(path);
  } catch (error) { notice(error.message); }
  finally { if (button) button.disabled = false; }
}

$('open-form').addEventListener('submit', event => {
  event.preventDefault();
  const path = $('location').value.trim().replace(/^"(.*)"$/, '$1');
  if (path) path.toLowerCase().endsWith('.jsonl') ? openFile(path) : browse('?dir=' + encodeURIComponent(path));
});
$('library').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button?.dataset.file) openFile(button.dataset.file);
  if (button?.dataset.dir) browse('?dir=' + encodeURIComponent(button.dataset.dir));
});
$('round').addEventListener('input', editEntry);
$('round').addEventListener('click', clickRound);
$('round').addEventListener('toggle', updateFoldButton, true);
$('rail').addEventListener('click', event => {
  const node = event.target.closest('.node');
  if (node) selectRound(Number(node.dataset.round));
});
$('rail').addEventListener('keydown', roundNavigation);
for (const event of ['pointerover','focusin']) $('rail').addEventListener(event, e => {
  const node = e.target.closest('.node');
  if (node) showTip(node);
});
for (const event of ['pointerleave','focusout']) $('rail').addEventListener(event, hideTip);
$('rail-scroll').addEventListener('scroll', hideTip, {passive:true});
$('sessions').onclick = () => browse();
$('desktop').onclick = () => browse('?desktop=1');
$('back').onclick = () => browse(libraryQuery);
$('first').onclick = () => { selectRound(1, true); $('rail-scroll').scrollLeft = 0; };
$('last').onclick = () => selectRound(state.rounds.length - 1, true);
$('jump-form').addEventListener('submit', event => {
  event.preventDefault();
  selectRound(Number($('jump-round').value), true);
});
$('save').onclick = () => openSaveDialog();
$('split').onclick = () => {
  const number = Math.max(1, state.active);
  for (const id of ['from','to']) { $(id).value = number; $(id).max = state.rounds.length - 1; }
  $('split-error').textContent = '';
  $('split-dialog').showModal();
};
$('split-form').addEventListener('submit', split);
$('cancel-split').onclick = () => $('split-dialog').close();
$('dismiss-result').onclick = () => { $('result').hidden = true; };
$('open-copy').onclick = () => openFile(lastExport);
$('copy-command').onclick = async () => {
  const windows = /Windows/i.test(navigator.userAgent);
  const argument = `'${lastExport.replaceAll("'", windows ? "''" : "'\\''")}'`;
  try { await navigator.clipboard.writeText(`pi --session ${argument}`); $('copy-command').textContent = t('已复制'); }
  catch { notice(t('复制失败，可手动复制保存路径。')); }
};
$('language').value = language;
$('language').onchange = event => {
  setLanguage(event.target.value);
  notice();
  if (state) {
    hideTip();
    const scroll = $('rail-scroll').scrollLeft;
    renderRail();
    state.nodes.get(state.active)?.setAttribute('aria-current', 'true');
    $('rail-scroll').scrollLeft = scroll;
    renderRound(true);
    updateCounts();
    if (!$('result').hidden) publish(lastExport);
  } else if (libraryData) renderLibrary(libraryData, true);
};
applyLanguage();
browse('', false);
