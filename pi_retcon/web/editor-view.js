'use strict';

const FILTER_LABELS = {prompt:'系统提示', settings:'设置与切换', user:'用户输入', thinking:'Agent 思考',
  call:'工具调用', result:'工具结果', reply:'Agent 回复', other:'其他记录'};
const RECORD_NAMES = {session:'会话头', model_change:'模型切换', thinking_level_change:'思考强度',
  compaction:'压缩摘要', branch_summary:'分支摘要', context_edit:'上下文改写', label:'标签',
  session_info:'会话名称', custom_message:'扩展消息', custom:'扩展数据', usage:'用量记录'};
const ROLE_NAMES = {user:'用户输入', assistant:'Agent 消息', toolResult:'工具结果', system:'系统提示'};

function pathTo(index, graph = state.graph) {
  const path = [];
  while (index !== null && graph.nodes.has(index)) {
    path.push(index);
    index = graph.nodes.get(index).parent;
  }
  return path.reverse();
}

function currentGroup() { return state.graph.groups.get(state.graph.owners.get(state.cursor)) || state.graph.groups.get(state.cursor); }
function groupEnd(group) { return group.items.at(-1) ?? group.id; }

function turnTitle(turnId) {
  const turn = state.graph.turns.get(turnId);
  return turn?.number ? t('第 {n} 轮', {n:turn.number}) : t('会话设置');
}

function groupDescription(group) {
  const entry = state.entries[group.turn];
  const title = turnTitle(group.turn);
  const excerpt = group.turn ? userPreview(entry) : t('会话设置 · 会话头与初始配置');
  const choice = group.id !== group.turn ? ` · #${group.id}` : '';
  const removed = removedRowsForGroup(group.id).length;
  return `${title}${choice} · ${excerpt}${group.items.some(i => state.edits.has(i)) ? ` · ${t('已修改')}` : ''}${removed ? ` · ${t('已删除 {n} 条', {n:removed})}` : ''}`;
}

function renderRail() {
  const {graph, collapsed} = state;
  const path = new Set(pathTo(graph.active).map(i => graph.owners.get(i)));
  const layout = layoutSessionGraph(graph, collapsed, group => {
    const name = group.turn ? `${String(graph.turns.get(group.turn)?.number ?? 0).padStart(2,'0')}${group.id !== group.turn ? '·' : ''}` : t('设置');
    const labelWidth = [...name].reduce((sum, char) => sum + (char.charCodeAt(0) > 255 ? 13 : 7.5), 0);
    const foldWidth = group.children.length > 1 ? 30 : 0;
    const extra = 15 * Math.log10(1 + group.items.reduce((sum, i) =>
      sum + (state.edits.get(i) ?? state.lines[i] ?? '').length, 0) / 75);
    return Math.max(72, 38 + labelWidth + foldWidth) + extra;
  });
  const rail = $('rail');
  rail.style.width = `${layout.width + 16}px`;
  rail.style.height = `${Math.max(layout.lanes, 1) * 47 + 4}px`;
  state.layout = layout;
  const cy = ({lane}) => lane * 47 + 24;
  const edges = layout.edges.map(([a, b]) => {
    const start = layout.boxes.get(a), end = layout.boxes.get(b);
    const x = start.x + start.width + 8;
    return `<path class="link${path.has(a) && path.has(b) ? ' active-path' : ''}" pathLength="1" d="M${x} ${cy(start)} H${x + 12} V${cy(end)} H${end.x + 8}"/>`;
  }).join('');
  const current = currentGroup()?.id;
  const removedIn = new Map();
  const removedTurns = new Set();
  for (const row of state.hiddenRows) {
    const owner = removedGroup(row);
    if (owner !== null) removedIn.set(owner, (removedIn.get(owner) ?? 0) + 1);
    const original = state.original[row];
    if (original?.type === 'message' && original?.message?.role === 'user') {
      const turn = state.fullGraph.nodes.get(row)?.turn;
      if (turn !== undefined && state.graph.turns.has(turn)) removedTurns.add(turn);
    }
  }
  const signature = `${layout.order.join(',')}|${layout.edges.map(edge => edge.join('>')).join(',')}`;
  const structural = state.railSignature !== signature;
  state.railSignature = signature;
  rail.innerHTML = `<svg width="${layout.width + 16}" height="${Math.max(layout.lanes, 1) * 47 + 4}" aria-hidden="true">${edges}</svg>` + layout.order.map((id, index) => {
    const group = graph.groups.get(id), box = layout.boxes.get(id), turn = graph.turns.get(group.turn);
    const name = group.turn ? `${String(turn.number).padStart(2,'0')}${id !== group.turn ? '·' : ''}` : t('设置');
    const folded = collapsed.has(id), hasChildren = group.children.length > 1 || folded;
    const removedTurn = removedTurns.has(group.turn);
    return `<span class="tree-slot" style="left:${box.x + 8}px;top:${cy(box) - 15}px;width:${box.width}px;--i:${index}">
      <button type="button" class="node${path.has(id) ? ' active-path' : ''}${group.items.some(i => state.edits.has(i)) || removedIn.has(id) || removedTurn ? ' changed' : ''}${removedTurn ? ' removed-turn' : ''}" data-group="${id}" aria-label="${esc(groupDescription(group))}" ${current === id ? 'aria-current="true"' : ''}><span class="node-label">${esc(name)}</span></button>
      ${hasChildren ? `<button type="button" class="tree-fold" data-fold-group="${id}" aria-expanded="${!folded}" aria-label="${esc(t(folded ? '展开分支' : '收起分支'))}">${folded ? '+' : '−'}</button>` : ''}</span>`;
  }).join('');
  rail.classList.toggle('rail-fresh', structural);
  clearTimeout(state.railMotionTimer);
  if (structural) state.railMotionTimer = setTimeout(() => $('rail')?.classList.remove('rail-fresh'), 560);
  const hasTurns = [...graph.turns.values()].some(turn => turn.number > 0);
  for (const id of ['first', 'last', 'split', 'select-turns']) $(id).disabled = !hasTurns;
  $('jump-form').hidden = !hasTurns;
  $('jump-round').max = graph.turns.size - Number(graph.turns.has(0));
  updateBranchStatus();
}

function updateBranchStatus() {
  const active = state.graph.active, cursor = state.cursor;
  $('branch-status').textContent = [active !== null && t('保存整棵树时续聊到 #{i}', {i:active}),
    cursor !== null && t('正在浏览 #{i}', {i:cursor})].filter(Boolean).join(' · ');
  const number = state.graph.turns.get(currentGroup()?.turn)?.number;
  $('jump-round').value = number || '';
}

function railTarget(id, focus = false) {
  const button = $('rail').querySelector(`[data-group="${id}"]`);
  if (!button) return;
  const area = $('rail-scroll'), within = area.getBoundingClientRect(), target = button.getBoundingClientRect();
  if (target.left < within.left || target.right > within.left + area.clientWidth) {
    area.scrollLeft += target.left + target.width / 2 - (within.left + area.clientWidth / 2);
  }
  if (target.top < within.top || target.bottom > within.top + area.clientHeight) {
    area.scrollTop += target.top + target.height / 2 - (within.top + area.clientHeight / 2);
  }
  if (focus) button.focus({preventScroll:true});
}

function showTip(node) {
  const tip = $('node-tip');
  tip.textContent = node.getAttribute('aria-label');
  tip.hidden = false;
  const mast = $('mast-inner').getBoundingClientRect(), box = node.getBoundingClientRect();
  const margin = tip.offsetWidth / 2 + 8;
  tip.style.left = `${Math.max(margin, Math.min(mast.width - margin, box.left + box.width / 2 - mast.left))}px`;
}
function hideTip() { $('node-tip').hidden = true; }

function recordLabel(entry) {
  if (!entry) return t('JSON 需要修正');
  if (entry.type === 'message') return Object.hasOwn(ROLE_NAMES, entry.message?.role) ? t(ROLE_NAMES[entry.message.role]) : t('消息');
  return Object.hasOwn(RECORD_NAMES, entry.type) ? t(RECORD_NAMES[entry.type]) : trim(entry.type, 38);
}

function recordHint(entry) {
  if (!entry) return '';
  if (entry.type === 'model_change') return [entry.provider, entry.modelId].filter(x => typeof x === 'string').join('/');
  if (entry.type === 'thinking_level_change') return entry.thinkingLevel;
  if (entry.type === 'session') return `v${entry.version ?? 1}`;
  return entry.message?.model || entry.message?.toolName || entry.customType || '';
}

function partsFor(entry) {
  const parts = [];
  function add(kind, label, path, value, options = {}) {
    parts.push({id:`p${parts.length}`, kind, label, path, value, ...options});
  }
  function prompt(message, base) {
    const sections = message?.sections;
    if (typeof message?.content === 'string' && (message.content || !sections)) add('prompt', t('系统提示'), [...base,'content'], message.content);
    if (sections && typeof sections === 'object' && !Array.isArray(sections)) {
      for (const [key, value] of Object.entries(sections)) add('prompt', key, [...base,'sections',key], value);
    }
    for (const key of ['toolsAdded', 'toolsRemoved']) {
      if (Object.hasOwn(message, key)) add('settings', key, [...base,key], message[key]);
    }
  }
  const message = entry?.type === 'message' ? entry.message : null;
  if (message && typeof message === 'object') {
    if (message.role === 'system') prompt(message, ['message']);
    else {
      const kind = message.role === 'user' ? 'user' : message.role === 'assistant' ? 'reply' : message.role === 'toolResult' ? 'result' : 'other';
      const open = kind === 'user' || kind === 'reply';
      const label = kind === 'reply' ? t('Agent 回复') : t('正文');
      if (typeof message.content === 'string') add(kind, label, ['message','content'], message.content, {open});
      if (Array.isArray(message.content)) message.content.forEach((block, index) => {
        const path = ['message','content',index];
        if (block?.type === 'thinking') add('thinking', t('Agent 思考'), [...path,'thinking'], block.thinking, {thought:index});
        else if (block?.type === 'toolCall' || block?.type === 'toolUse') {
          add('call', t('工具调用'), [...path,'name'], block.name, {preview:block.arguments ?? block.input});
        } else if (block?.type === 'text') add(kind, label, [...path,'text'], block.text, {open});
        else add(kind, block?.type || t('内容'), path, block);
      });
    }
  } else if (entry?.type === 'compaction') {
    add('other', t('摘要'), ['summary'], entry.summary);
    if (entry.systemMessage && typeof entry.systemMessage === 'object') prompt(entry.systemMessage, ['systemMessage']);
  } else if (entry?.type === 'context_edit' && entry.replacement && typeof entry.replacement === 'object') {
    add('other', t('替换内容'), ['replacement','content'], entry.replacement.content);
  } else if (entry) {
    const keys = {session:['cwd'], model_change:['provider','modelId'], thinking_level_change:['thinkingLevel'],
      branch_summary:['summary'], custom_message:['content'], label:['label'], session_info:['name'], context_edit:['replacement']};
    const keyLabels = {cwd:'工作区', provider:'服务商', modelId:'模型 ID', thinkingLevel:'思考强度', summary:'摘要', name:'会话名称', replacement:'替换内容'};
    const kind = ['session','model_change','thinking_level_change','session_info'].includes(entry.type) ? 'settings' : 'other';
    for (const key of Object.hasOwn(keys, entry.type) ? keys[entry.type] : []) {
      if (Object.hasOwn(entry, key)) {
        if (entry.type === 'session' && key === 'cwd') add(kind, t(keyLabels[key] ?? '内容'), [key], entry[key], {readonly:true});
        else add(kind, t(keyLabels[key] ?? '内容'), [key], entry[key]);
      }
    }
  }
  if (!parts.length) {
    const kind = message?.role === 'system' ? 'prompt' : message?.role === 'assistant' ? 'reply'
      : message?.role === 'user' ? 'user' : message?.role === 'toolResult' ? 'result'
      : ['session','model_change','thinking_level_change','session_info'].includes(entry?.type) ? 'settings' : 'other';
    add(kind, t('完整 JSON'), null, null);
  }
  return parts;
}

function visibleParts(i) { return partsFor(state.entries[i]).filter(part => state.filters.has(part.kind)); }
function detailKey(i, id) { return `${i}:${id}`; }
function openedTag(i, id, fallback) { return (state.foldState.get(detailKey(i,id)) ?? fallback) ? 'open' : ''; }

function valueAt(entry, path) {
  let value = entry;
  for (const key of path) {
    if (!value || typeof value !== 'object' || !Object.hasOwn(value, key)) return undefined;
    value = value[key];
  }
  return value;
}

function partChanged(i, part) {
  if (!part.path || !state.edits.has(i)) return false;
  const before = valueAt(state.original[i], part.path);
  const after = valueAt(state.entries[i], part.path);
  return JSON.stringify(before ?? null) !== JSON.stringify(after ?? null);
}

function fragmentHTML(i, part, locked = false) {
  const label = esc(part.label), key = detailKey(i, part.id);
  const value = part.value;
  const fragment = value !== undefined && typeof value !== 'string' ? esc((JSON.stringify(value) ?? '').slice(0, 2400)) : '';
  const preview = part.preview !== undefined ? esc((JSON.stringify(part.preview, null, 2) ?? '').slice(0, 2400)) : '';
  const rows = typeof value === 'string' ? Math.max(2, Math.min(11, Math.ceil(value.length / 100) + value.split('\n').length - 1)) : 2;
  const text = esc(typeof value === 'string' ? value : JSON.stringify(value, null, 2) ?? '');
  const readonly = locked
    ? `<pre class="preview">${text}</pre>`
    : part.readonly ? `<pre class="preview">${text}</pre><small class="dim">${t('工作区由另存为设置决定：并列保存沿用原工作区，自定义另存为使用所选工作区。要精确改会话头可编辑完整 JSON。')}</small>` : '';
  return `<details class="part${partChanged(i, part) ? ' changed' : ''}" data-fold-key="${key}" data-part="${part.id}" ${openedTag(i,part.id,part.open)}>
    <summary><b>${label}</b></summary><div class="part-body">
    ${readonly || (typeof value === 'string' && part.path ? `<textarea spellcheck="false" rows="${rows}" data-field="${esc(JSON.stringify(part.path))}" aria-label="${esc(t('条目 {n} · {field}',{n:i,field:part.label}))}">\n${esc(value)}</textarea>`
      : fragment && part.path ? `<pre class="preview">${fragment}</pre>` : `<small class="dim">${t('用 JSON 编辑完整条目。')}</small>`)}
    ${preview ? `<pre class="preview">${preview}</pre>` : ''}
    ${part.thought !== undefined && !locked ? `<div class="lineup"><button class="quiet" data-remove-thought="${part.thought}">${t('删除此思考块')}</button></div>` : ''}</div></details>`;
}

function recordHTML(i) {
  const entry = state.entries[i];
  const removed = isRemoved(i);
  const parts = partsFor(entry), matches = parts.filter(part => state.filters.has(part.kind));
  // A deleted record stays visible whatever the filters say, so the draft stays readable.
  if (!removed && matches.length === 0) return '';
  const shown = removed ? parts : matches;
  const raw = state.rawModes.has(i) || !entry || shown.every(part => part.path === null);
  const changed = state.edits.has(i);
  const filteredRaw = raw && parts.some(part => !state.filters.has(part.kind));
  const json = state.edits.get(i) ?? state.lines[i];
  const body = raw ? `<details class="part" data-fold-key="${i}:raw" data-part="raw" ${openedTag(i,'raw',true)}>
    <summary><b>${t('完整 JSON')}</b>${filteredRaw ? `<small class="warn">${esc(t('显示整条记录，不受内容筛选影响'))}</small>` : ''}</summary><div class="part-body">
    ${removed ? `<pre class="preview raw-preview">${esc(json)}</pre>`
      : `<textarea class="raw" rows="9" aria-label="${t('条目 {n} 的完整 JSON', {n:i})}" data-raw="${i}" spellcheck="false">\n${esc(json)}</textarea>
    <small class="warn" data-invalid ${entry ? 'hidden' : ''}>${t('请输入包含 type 字段的有效 JSON 对象。')}</small>`}</div></details>`
    : shown.map(part => fragmentHTML(i, part, removed)).join('');
  const badges = `<small class="record-badge edited" ${changed ? '' : 'hidden'}>${t('已修改')}</small><small class="record-badge removed" ${removed ? '' : 'hidden'}>${t('已删除')}</small>`;
  const actions = removed
    ? `<button type="button" data-restore-record="${i}">${t('取消删除')}</button>`
    : `<button type="button" data-reset ${changed ? '' : 'hidden'}>${t('还原')}</button>
    ${parts.some(part => part.path && !part.readonly) || parts.some(part => part.readonly) || state.rawModes.has(i) ? `<button type="button" data-toggle="${raw ? 'form' : 'raw'}" ${!entry ? 'disabled' : ''}>${t(raw ? '返回表单' : '编辑 JSON')}</button>` : ''}
    ${i ? `<button type="button" data-branch-here>${t('另存至此')}</button>` : ''}
    <button type="button" data-remove-record>${t('删除记录')}</button>`;
  return `<article class="record${changed ? ' changed' : ''}${removed ? ' removed' : ''}" data-entry="${i}"><div class="lineup record-head">
    <div class="lineup"><h3>${esc(recordLabel(entry))}</h3><small>${esc(recordHint(entry))}</small><small class="mono">#${i}</small>${badges}</div>
    <div class="lineup">${actions}</div></div>${removed ? `<p class="removed-note">${t('此记录已删除，只读；取消删除后可继续编辑。')}</p>` : ''}<div data-row-checks="${i}" hidden></div>${body}</article>`;
}

function renderFilters() {
  $('filters').innerHTML = Object.entries(FILTER_LABELS).map(([key,label]) =>
    `<label><input type="checkbox" data-kind="${key}" ${state.filters.has(key) ? 'checked' : ''}><span>${t(label)}</span></label>`).join('');
}

function groupRoundRows(group) {
  if (!group) return [];
  return pathTo(groupEnd(group)).filter(i => state.graph.nodes.get(i).turn === group.turn && !isRemoved(i));
}

function orphanSection() {
  const orphans = orphanRemovedRows();
  if (!orphans.length) return '';
  return `<section class="orphan-removed"><h3>${t('已删除的记录')}</h3>${orphans.map(recordHTML).join('')}</section>`;
}

function renderRound() {
  const group = currentGroup();
  if (!group) {
    $('round').innerHTML = `<p class="dim">${t('这个文件没有会话条目。')}</p>${orphanSection()}`;
    renderOutline();
    return;
  }
  const rows = groupRoundRows(group);
  const ghosts = removedRowsForGroup(group.id);
  const all = [...new Set([...rows, ...ghosts])].sort((a, b) => a - b);
  const signature = [group.id, all.join(','), [...state.filters].join(''), state.rawModes.size].join('|');
  const structural = state.roundSignature !== signature;
  state.roundSignature = signature;
  const stamp = state.entries[group.turn]?.timestamp ?? state.entries[rows[0]]?.timestamp;
  const time = typeof stamp === 'string' && !Number.isNaN(Date.parse(stamp)) ? new Date(stamp).toLocaleString(document.documentElement.lang, {hour12:false}) : '';
  const content = all.map(recordHTML).join('');
  const branch = browsedBranch();
  const turns = [...new Set(branch.map(i => state.graph.nodes.get(i).turn))];
  const currentTurn = turns.indexOf(group.turn);
  const hasThought = state.graph.turns.get(group.turn)?.items.some(i => thoughtIndices(state.entries[i]).length);
  const round = $('round');
  round.classList.toggle('round-fresh', structural);
  round.innerHTML = `<div class="lineup round-head"><div><h2>${turnTitle(group.turn)}</h2>
    <p class="dim">${[time, t('条目：{n}', {n:rows.length}), ghosts.length ? t('已删除 {n} 条', {n:ghosts.length}) : ''].filter(Boolean).join(' · ')}</p></div>
    <div class="lineup"><button id="prev-round" ${currentTurn <= 0 ? 'disabled' : ''}>${t('‹ 上一轮')}</button>
    <button id="next-round" ${currentTurn >= turns.length - 1 ? 'disabled' : ''}>${t('下一轮 ›')}</button>
    ${content ? '<button id="fold-round"></button>' : ''}
    ${hasThought ? `<button id="clear-round-thinking">${t('删除本轮思考')}</button>` : ''}
    ${group.turn ? `<button id="delete-current-turn">${t('删除本轮')}</button>` : ''}</div></div>
    ${content || `<p class="filter-empty">${t(rows.length ? '筛选后没有可见内容。' : '这个文件没有会话条目。')}</p>`}${orphanSection()}`;
  window.motion?.index($('round'), '.record', 12);
  updateFoldButton();
  renderOutline();
  paintRowChecks();
}

function syncRawModes() {
  for (const i of [...state.rawModes]) {
    const parts = partsFor(state.entries[i]);
    if (parts.some(part => !state.filters.has(part.kind))) state.rawModes.delete(i);
  }
}

function renderOutline() {
  const nav = $('outline');
  const group = currentGroup();
  const turn = state.graph.turns.get(group?.turn);
  const children = new Map(), nearest = new Map(), visible = new Map();
  const removed = [...state.hiddenRows].filter(i => state.fullGraph.nodes.get(i)?.turn === group?.turn);
  const rowsInTurn = [...new Set([...(turn?.items ?? []), ...removed])].sort((a, b) => a - b);
  const parentOf = i => state.fullGraph.nodes.get(i)?.parent ?? state.graph.nodes.get(i)?.parent;
  for (const i of rowsInTurn) {
    const parent = nearest.get(parentOf(i)) ?? null;
    const parts = isRemoved(i) ? partsFor(state.entries[i]) : visibleParts(i);
    if (!parts.length) { nearest.set(i, parent); continue; }
    visible.set(i, parts);
    nearest.set(i, i);
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(i);
  }
  const onPath = new Set(groupRoundRows(group));
  const root = children.get(null) ?? [];
  const stack = [...root].reverse().map(i => [i,0]);
  const html = [];
  const keys = [];
  while (stack.length) {
    const [i, depth] = stack.pop();
    const parts = visible.get(i), rest = children.get(i) ?? [], collapsed = state.outlineFold.has(i);
    const record = recordLabel(state.entries[i]);
    const indent = Math.min(depth, 7) * 10;
    const toggle = rest.length > 1 ? `<button data-fold-outline="${i}" aria-expanded="${!collapsed}" aria-label="${t(collapsed ? '展开分支' : '收起分支')}">${collapsed ? '+' : '−'}</button>` : '';
    const one = parts.length === 1 ? parts[0] : null;
    const label = one ? (one.kind === 'thinking' || one.kind === 'call' || one.kind === 'reply' ? one.label : record) : record;
    const rowState = `${state.edits.has(i) ? ' changed' : ''}${isRemoved(i) ? ' removed' : ''}`;
    keys.push(`${i}:${depth}:${parts.map(part => part.id).join(',')}`);
    html.push(`<div class="outline-row${rowState}" style="--indent:${indent}px">${toggle}<button data-jump-row="${i}" data-jump-part="${one?.id ?? ''}" ${state.cursor === i ? 'aria-current="true"' : ''}><small class="mono">#${i}</small> ${esc(label)}${onPath.has(i) ? '' : ' ↳'}</button></div>`);
    if (!one) for (const part of parts) html.push(`<div class="outline-row part-node${partChanged(i, part) ? ' changed' : ''}${isRemoved(i) ? ' removed' : ''}" style="--indent:${indent + 10}px"><button data-jump-row="${i}" data-jump-part="${part.id}">${esc(part.label)}</button></div>`);
    if (!collapsed || rest.length < 2) for (let n = rest.length - 1; n >= 0; n--) stack.push([rest[n], depth + Number(rest.length > 1)]);
  }
  const markup = html.join('') || `<p class="outline-empty">${t('筛选后没有可见内容。')}</p>`;
  // Only a structural change animates; state colours alone must stay calm while typing.
  const key = keys.join('|');
  const structural = state.outlineSignature !== key;
  state.outlineSignature = key;
  const scroll = nav.scrollTop;
  nav.innerHTML = markup;
  nav.scrollTop = scroll;
  if (structural) window.motion?.fade(nav, {duration: 160});
}

function updateFoldButton() {
  if ($('fold-round')) $('fold-round').textContent = t($('round').querySelector('details.part[open]') ? '收起内容' : '展开内容');
}

function findingList(findings, jump = false) {
  if (!findings.length) return '';
  return `<ul class="finding-list">${findings.map(item => {
    const type = item.severity === 'error' ? 'error' : item.severity === 'warning' ? 'warn' : 'note';
    const label = language === 'en' ? item.en : item.zh;
    const anchor = Number.isInteger(item.index) ? jump ? `<button data-diagnostic-row="${item.index}">#${item.index}</button>` : `<small class="mono">#${item.index}</small>` : '';
    return `<li class="${type}" data-issue="${esc(item.code)}">${anchor} ${esc(label)}</li>`;
  }).join('')}</ul>`;
}

function findingSummary(findings) {
  const count = severity => findings.filter(item => item.severity === severity).length;
  return [['error','{n} 个结构错误'],['warning','{n} 项续聊警告'],['note','{n} 项说明']]
    .filter(([key]) => count(key)).map(([key, label]) => t(label,{n:count(key)})).join(' · ') || t('未发现已知冲突');
}

function paintRowChecks() {
  if (!state) return;
  const byRow = new Map();
  for (const finding of state.report?.findings ?? []) {
    if (!byRow.has(finding.index)) byRow.set(finding.index, []);
    byRow.get(finding.index).push(finding);
  }
  for (const holder of $('round').querySelectorAll('[data-row-checks]')) {
    const findings = byRow.get(Number(holder.dataset.rowChecks)) ?? [];
    const wasOpen = holder.querySelector('details')?.open ?? state.openFeedback.has(Number(holder.dataset.rowChecks));
    holder.hidden = !findings.length;
    holder.innerHTML = findings.length ? `<details class="row-checks${findings.some(item => item.severity === 'error') ? ' error' : ''}" ${wasOpen ? 'open' : ''}>
      <summary>${esc(findingSummary(findings))}</summary>${findingList(findings)}</details>` : '';
  }
}

function renderChecks() {
  const findings = state.report?.findings ?? [];
  $('check-summary').textContent = `${t('副本预检')} · ${state.checking ? t('检查中…') : state.checkError ? t('检查失败') : findingSummary(findings)}`;
  const current = state.report?.settings?.draft;
  const before = state.report?.settings?.original;
  const model = value => value || t('Pi 默认');
  $('resume-settings').textContent = current ? [t('记录推导的续聊模型：{value}', {value:model(current.model)}),
    t('思考档位：{value}', {value:model(current.thinking)}),
    before && (before.model !== current.model || before.thinking !== current.thinking) ?
      t('原设置：{model} / {level}', {model:model(before.model), level:model(before.thinking)}) : '',
    state.report.relinked ? t('自动补接 {n} 条父引用', {n:state.report.relinked}) : ''].filter(Boolean).join(' · ') : '';
  $('check-list').innerHTML = state.checkError ? `<p class="error">${esc(state.checkError)}</p><button type="button" data-retry-check>${t('重新检查')}</button>` : findingList(findings, true);
  paintRowChecks();
}

function renderRemoved() {
  const removed = [...state.hiddenRows].sort((a,b) => a-b);
  $('removed-panel').hidden = !removed.length;
  $('removed-summary').textContent = t('草稿已移除 {n} 条记录', {n:removed.length});
  $('removed-list').innerHTML = removed.map(i => `<li><span class="mono">#${i}</span> ${esc(recordLabel(state.entries[i] ?? state.original[i]))}${state.normalizedPrevious.has(i) ? ` <small class="dim">${esc(t('（空助手消息已规范化移除）'))}</small>` : ''} <button data-restore-record="${i}">${t('取消删除')}</button></li>`).join('');
  $('undo-removal').hidden = !state.undo;
}

function renderReview(target, report, error = '') {
  if (error) $(target).innerHTML = `<p class="error">${esc(error)}</p>`;
  else if (!report) $(target).textContent = t('检查中…');
  else if (!report.findings.length) $(target).textContent = '';
  else $(target).innerHTML = `<details${report.findings.some(item => item.severity === 'error') ? ' open' : ''}><summary>${esc(findingSummary(report.findings))}</summary>${findingList(report.findings)}</details>`;
}

function showRecord(i, partId = '') {
  if (!state.graph.nodes.has(i)) {
    const owner = removedGroup(i);
    if (owner === null) { $('removed-panel').open = true; $('removed-list').querySelector(`[data-restore-record="${i}"]`)?.focus(); return; }
    selectRow(groupEnd(state.graph.groups.get(owner)), {scroll:false});
  }
  const parts = partsFor(state.entries[i]);
  const part = parts.find(item => item.id === partId);
  if (part) state.filters.add(part.kind);
  else if (!visibleParts(i).length) for (const item of parts) state.filters.add(item.kind);
  syncRawModes();
  renderFilters();
  selectRow(i, {scroll:false});
  const article = $('round').querySelector(`[data-entry="${i}"]`);
  if (!article) return;
  const detail = article.querySelector(`[data-part="${part?.id ?? 'raw'}"]`) || article.querySelector('.part');
  if (detail) detail.open = true;
  (detail?.querySelector('summary') ?? article.querySelector('button'))?.focus({preventScroll:true});
  (detail ?? article).scrollIntoView({block:'start'});
}
