'use strict';

const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function trim(text, limit = 28) {
  const chars = [...String(text ?? '').slice(0, limit * 8).replace(/\s+/g, ' ').trim()];
  return chars.slice(0, limit).join('') + (chars.length > limit ? '…' : '');
}
let libraryQuery = '', libraryData = null, navigation = 0, state = null, lastExport = '';
let openMode = 'workspace';

async function api(path, data, signal) {
  const headers = {'Accept-Language': language};
  const response = await fetch(path, data === undefined ? {headers, signal} : {
    method: 'POST', headers: {...headers, 'Content-Type':'application/json'}, body: JSON.stringify(data), signal,
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) throw new Error(result?.error || t('本地服务返回异常（HTTP {status}）。', {status:response.status}));
  return result;
}

function notice(text = '') {
  $('notice').textContent = $('editor').hidden ? text : '';
  $('editor-notice').textContent = $('editor').hidden ? '' : text;
}
function show(view) {
  $('library').hidden = view !== 'library';
  $('editor').hidden = view !== 'editor';
  window.motion?.view(view === 'library' ? $('library') : $('editor'));
}
function hasUnsaved() {
  if (!state) return false;
  const {edits,removed,saved} = state;
  return edits.size !== saved.edits.size || removed.size !== saved.removed.size ||
    [...edits].some(([i, raw]) => saved.edits.get(i) !== raw) || [...removed].some(i => !saved.removed.has(i));
}
function canLeave() { return !hasUnsaved() || confirm(t('还有修改未另存。确定离开这个会话？')); }
function draftGuardToken() {
  if (!state) return '';
  return JSON.stringify([...state.edits].sort((a,b) => a[0]-b[0])) + '|' + JSON.stringify([...state.removed].sort((a,b)=>a-b));
}
function discardChecks(session) { clearTimeout(session?.timer); if (session?.checking) session.controller?.abort(); }

window.addEventListener('beforeunload', event => {
  if (hasUnsaved()) { event.preventDefault(); event.returnValue = ''; }
});
window.addEventListener('keydown', event => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && !$('editor').hidden) {
    event.preventDefault();
    if (!document.querySelector('dialog[open]')) openSaveDialog();
  }
});

function sizeText(bytes) {
  return bytes < 1024 * 1024 ? `${Math.ceil(bytes / 1024)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function applyOpenMode() {
  const workspace = openMode === 'workspace';
  $('mode-workspace').setAttribute('aria-pressed', String(workspace));
  $('mode-jsonl').setAttribute('aria-pressed', String(!workspace));
  $('mode-workspace').parentElement.style.setProperty('--switch-x', workspace ? '0%' : '100%');
  const input = $('location');
  input.placeholder = t(workspace ? '输入工作区或目录路径' : '粘贴 JSONL 文件或目录路径');
  input.setAttribute('aria-label', t(workspace ? '工作区或目录路径' : '文件或目录路径'));
}

async function switchOpenMode(mode) {
  if (mode === openMode) return;
  let guard = null;
  if (!$('editor').hidden) {
    if (!canLeave()) return;
    guard = draftGuardToken();
  }
  openMode = mode;
  applyOpenMode();
  if (mode === 'workspace') await browseRecent(false, guard);
  else await browse('', false, guard);
}

async function browse(query = '', prompt = true, guardOverride = null) {
  if (prompt && !canLeave()) return;
  const guard = guardOverride !== null ? guardOverride : prompt ? draftGuardToken() : '';
  const request = ++navigation;
  notice();
  try {
    const data = await api(`/api/list${query}`);
    if (request !== navigation) return;
    if ((prompt || guardOverride !== null) && guard !== draftGuardToken() && !canLeave()) return;
    discardChecks(state);
    state = null;
    libraryQuery = query;
    show('library');
    $('location').value = data.dir;
    libraryData = {...data, kind: 'jsonl'};
    renderLibrary(libraryData);
    window.scrollTo(0, 0);
  } catch (error) { if (request === navigation) notice(error.message); }
}

async function browseRecent(prompt = true, guardOverride = null) {
  if (prompt && !canLeave()) return;
  const guard = guardOverride !== null ? guardOverride : prompt ? draftGuardToken() : '';
  const request = ++navigation;
  notice();
  try {
    const data = await api('/api/recent');
    if (request !== navigation) return;
    if ((prompt || guardOverride !== null) && guard !== draftGuardToken() && !canLeave()) return;
    discardChecks(state);
    state = null;
    libraryQuery = '';
    show('library');
    $('location').value = '';
    libraryData = {...data, kind: 'recent'};
    renderLibrary(libraryData);
    window.scrollTo(0, 0);
  } catch (error) { if (request === navigation) notice(error.message); }
}

async function openRecent() {
  let guard = null;
  if (!$('editor').hidden) {
    if (!canLeave()) return;
    guard = draftGuardToken();
  }
  if (openMode !== 'workspace') {
    openMode = 'workspace';
    applyOpenMode();
  }
  await browseRecent(false, guard);
}

async function openWorkspace(path, prompt = true, guardOverride = null) {
  if (prompt && !canLeave()) return;
  const guard = guardOverride !== null ? guardOverride : prompt ? draftGuardToken() : '';
  const request = ++navigation;
  notice();
  try {
    const data = await api('/api/workspace?path=' + encodeURIComponent(path));
    if (request !== navigation) return;
    if ((prompt || guardOverride !== null) && guard !== draftGuardToken() && !canLeave()) return;
    discardChecks(state);
    state = null;
    show('library');
    $('location').value = data.workspace;
    libraryData = {...data, kind: 'workspace'};
    renderLibrary(libraryData);
    window.scrollTo(0, 0);
  } catch (error) { if (request === navigation) notice(error.message); }
}

function refreshLibrary(prompt = true) {
  if (libraryData?.kind === 'recent') return browseRecent(prompt);
  if (libraryData?.kind === 'workspace') return openWorkspace(libraryData.workspace, prompt);
  return browse(libraryQuery, prompt);
}

function openLibraryPicker() {
  if (typeof openFolderPicker !== 'function') return;
  let initial = '';
  if (libraryData?.kind === 'workspace' && libraryData.dir_exists) initial = libraryData.workspace;
  else if (libraryData?.kind === 'jsonl' && libraryData.dir_exists) initial = libraryData.dir;
  openFolderPicker(null, initial, path => {
    if (openMode === 'workspace') openWorkspace(path, false);
    else browse('?dir=' + encodeURIComponent(path), false);
  });
}

function renderLibrary(data, preserve = false) {
  const filter = preserve ? $('filter')?.value : '';
  const previous = preserve && $('merge-form') ? [$('merge-a').value, $('merge-b').value, $('merge-form').closest('details').open] : null;
  const recent = data.kind === 'recent';
  const singleWorkspace = data.kind === 'workspace';
  const timeOf = mtime => mtime ? new Date(mtime * 1000).toLocaleString(document.documentElement.lang, {hour12:false}) : '';
  const sessionRows = files => files.map(file => {
    const time = timeOf(file.mtime);
    return `<li><button class="file" data-file="${esc(file.path)}"><span class="file-code" aria-hidden="true">JSONL</span><span><strong>${esc(file.preview || file.name)}</strong><small class="path" title="${esc(file.path)}">${esc(file.path)}</small></span><small>${esc(time)} · ${sizeText(file.size)}</small></button></li>`;
  }).join('');
  const dirRows = (dirs, attr = 'dir') => dirs.map(dir => `<li><button class="file" data-${attr}="${esc(dir.path)}"><span class="file-code" aria-hidden="true">DIR</span><strong>${esc(dir.name)}</strong></button></li>`).join('');
  const mergeForm = (files, options) => files.length > 1 ? `<details><summary>${t('合并两个会话')}</summary><form id="merge-form" class="lineup split">
      <label>${t('前段')} <select id="merge-a">${options}</select></label><label>${t('后段')} <select id="merge-b">${options}</select></label><button class="primary">${t('合并到桌面')}</button></form></details>` : '';
  const pickerButton = `<button type="button" class="quiet" data-pick-directory>${t('选择目录')}</button>`;
  const options = files => files.map(file => `<option value="${esc(file.path)}">${esc(file.preview ? `${file.preview} · ${file.name}` : file.name)}</option>`).join('');
  if (recent) {
    const files = data.files || [];
    $('library').innerHTML = `<h2>${t('最新对话')}</h2><div class="lineup library-tools">
      ${pickerButton}
      <small>${t('{n} 个会话', {n:files.length})}</small></div>
      <p id="no-files" class="dim">${t('还没有 Pi 会话。')}</p>
      <ul class="files" id="file-list">${sessionRows(files)}</ul>`;
  } else if (singleWorkspace) {
    const files = data.files || [], dirs = data.dirs || [];
    const rows = dirRows(dirs, 'workspace') + sessionRows(files);
    $('library').innerHTML = `<h2>${t('目录')}</h2><div class="lineup library-tools">
      ${data.parent ? `<button type="button" data-workspace="${esc(data.parent)}">${t('‹ 上一级')}</button>` : ''}
      ${pickerButton}
      <small>${t('{n} 个目录 · {m} 个会话', {n:dirs.length, m:files.length})}</small></div>
      <p class="workspace-caption mono dim">${esc(data.workspace)}</p>
      <p id="no-files" class="dim">${t('这里没有子目录或 Pi 会话。')}</p>
      <ul class="files" id="file-list">${rows}</ul>
      ${mergeForm(files, options(files))}`;
  } else {
    const files = data.files || [], dirs = data.dirs || [];
    const rows = sessionRows(files) + dirRows(dirs);
    $('library').innerHTML = `<h2>${t('文件')}</h2><div class="lineup library-tools">
      ${data.parent ? `<button type="button" data-dir="${esc(data.parent)}">${t('‹ 上一级')}</button>` : ''}
      ${pickerButton}
      <input type="search" id="filter" aria-label="${t('筛选文件')}" placeholder="${t('筛选当前目录')}">
      <small>${t('{n} 个会话 · {m} 个目录', {n:files.length, m:dirs.length})}</small></div>
      <p id="no-files" class="dim">${t('这里找不到匹配的文件或目录。')}</p>
      <ul class="files" id="file-list">${rows}</ul>
      ${mergeForm(files, options(files))}`;
  }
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
  if (search) {
    search.value = filter || '';
    filterList();
    search.addEventListener('input', filterList);
  } else {
    $('no-files').hidden = $('file-list').children.length > 0;
  }
  if ($('merge-form')) {
    if (previous) {
      [$('merge-a').value, $('merge-b').value, $('merge-form').closest('details').open] = previous;
    } else $('merge-b').selectedIndex = 1;
    $('merge-form').addEventListener('submit', merge);
  }
  window.motion?.index($('file-list'));
  const heading = $('library').querySelector('h2');
  if (heading) {
    heading.tabIndex = -1;
    if (!document.activeElement || document.activeElement === document.body) heading.focus({preventScroll:true});
  }
}

const losslessInts = typeof JSON.rawJSON === 'function' && JSON.parse('0', (_key, _value, context) => context?.source) === '0';
function parse(raw) {
  try {
    // Avoid rounding untouched large integers (for instance tool arguments)
    // when a neighboring text field is changed and the record is serialized.
    const entry = JSON.parse(raw, (_key, value, context) => {
      if (typeof value !== 'number') return value;
      if (!Number.isFinite(value)) throw new RangeError('Number out of range');
      return losslessInts && Number.isInteger(value) && !Number.isSafeInteger(value) ? JSON.rawJSON(context.source) : value;
    });
    return entry && typeof entry === 'object' && !Array.isArray(entry) && typeof entry.type === 'string' && entry.type ? entry : null;
  } catch { return null; }
}

function unsafeNumbers(entry) {
  if (losslessInts) return false;
  const values = [entry];
  while (values.length) {
    const value = values.pop();
    if (typeof value === 'number' && (!Number.isFinite(value) || (Number.isInteger(value) && !Number.isSafeInteger(value)))) return true;
    if (value && typeof value === 'object') for (const child of Object.values(value)) values.push(child);
  }
  return false;
}

function userPreview(entry) {
  const content = entry?.message?.content;
  const text = typeof content === 'string' ? content : Array.isArray(content) ? content.filter(b => b?.type === 'text' && typeof b.text === 'string').map(b => b.text).join(' ') : '';
  return trim(text) || t('（没有文字输入）');
}

function thoughtIndices(entry) {
  const content = entry?.message?.content;
  return entry?.type === 'message' && entry.message?.role === 'assistant' && Array.isArray(content)
    ? content.flatMap((block, i) => block?.type === 'thinking' ? [i] : []) : [];
}

function emptyAfterThinking(i) {
  const original = state.original[i]?.message?.content, message = state.entries[i]?.message;
  return message?.role === 'assistant' && Array.isArray(message.content) && !message.content.length &&
    state.original[i]?.message?.role === 'assistant' && Array.isArray(original) && original.length > 0 && original.every(b => b?.type === 'thinking');
}
function isRemoved(i) { return state.hiddenRows.has(i); }

function nearestVisibleAncestor(row) {
  let parent = state.fullGraph.nodes.get(row)?.parent ?? null;
  while (parent !== null && !state.graph.nodes.has(parent)) parent = state.fullGraph.nodes.get(parent)?.parent ?? null;
  return parent;
}

function fullPathTo(index) {
  const path = [], seen = new Set();
  while (index !== null && state.fullGraph.nodes.has(index) && !seen.has(index)) {
    seen.add(index);
    path.push(index);
    index = state.fullGraph.nodes.get(index).parent;
  }
  return path.reverse();
}

function removedGroups(row) {
  if (!state.fullGraph.nodes.has(row)) return [];
  // A deleted user message stays in the display graph as a tombstone, so it
  // (and its deleted descendants) keep their original turn.
  if (state.graph.nodes.has(row)) {
    const owner = state.graph.owners.get(row);
    if (owner !== undefined) return [owner];
    if (state.graph.groups.has(row)) return [row];
  }
  // A deleted non-user record that still has surviving descendants belongs to
  // the branch those descendants now represent, not to the ancestor it was
  // stitched onto in the display graph.
  const turn = state.fullGraph.nodes.get(row).turn;
  const queue = [...(state.fullGraph.nodes.get(row)?.children ?? [])];
  const seen = new Set();
  while (queue.length) {
    const child = queue.shift();
    if (seen.has(child)) continue;
    seen.add(child);
    if (state.graph.nodes.has(child)) {
      // A surviving record that starts a new turn no longer belongs to this
      // deleted record's round; only same-turn descendants represent its branch.
      if (state.graph.nodes.get(child).turn === turn) {
        const owner = state.graph.owners.get(child);
        if (owner !== undefined) return [owner];
      }
      continue;
    }
    queue.push(...(state.fullGraph.nodes.get(child)?.children ?? []));
  }
  const ancestor = nearestVisibleAncestor(row);
  const owner = ancestor === null ? undefined : state.graph.owners.get(ancestor);
  if (owner !== undefined && state.graph.groups.get(owner)?.turn === turn) return [owner];
  for (const [id, group] of state.graph.groups) if (group.turn === turn) return [id];
  return [];
}

function removedGroup(row) {
  return removedGroups(row)[0] ?? null;
}

function removedRowsForGroup(groupId) {
  const group = state.graph.groups.get(groupId);
  if (!group) return [];
  const end = groupEnd(group);
  const path = new Set(fullPathTo(end));
  const rows = new Set();
  for (const row of state.hiddenRows) {
    if (removedGroups(row).includes(groupId)) rows.add(row);
    // Shared prefix records (notably a deleted user message) belong to every
    // branch round that still descends from them.
    else if (path.has(row) && state.fullGraph.nodes.get(row)?.turn === group.turn) rows.add(row);
  }
  return [...rows].sort((a, b) => a - b);
}

function orphanRemovedRows() {
  return [...state.hiddenRows].filter(row => removedGroups(row).length === 0).sort((a, b) => a - b);
}

function focusableInCard(card) {
  if (!card) return null;
  return [...card.querySelectorAll('button, summary')].find(el => !el.hidden && !el.disabled && !el.closest('[hidden]') && !(el.tagName !== 'SUMMARY' && el.closest('details') && !el.closest('details').open));
}

function focusRecord(i) {
  const card = $('round').querySelector(`article[data-entry="${i}"]`);
  const target = focusableInCard(card) ?? $('round').querySelector('button:not(:disabled), summary') ?? $('outline').querySelector('button');
  if (target) target.focus({preventScroll:true});
}

function restoreRecord(i) {
  state.undo = null;
  if (state.removed.has(i)) state.removed.delete(i);
  else if (state.normalizedPrevious.has(i)) setDraft(i, state.normalizedPrevious.get(i));
  else setDraft(i, state.lines[i]);
  refreshAfterChange(i);
  focusRecord(i);
}

function leafUnder(index) {
  if (index === null || !state.graph.nodes.has(index)) return state.graph.active;
  let leaf = index;
  while (state.graph.nodes.get(leaf)?.children.length) leaf = state.graph.nodes.get(leaf).children.at(-1);
  return leaf;
}

function refreshGraph(prefer = state.cursor) {
  const priorPath = state.graph ? pathTo(prefer) : [];
  const priorBranch = state.graph && state.browseLeaf !== null && state.graph.nodes.has(state.browseLeaf)
    ? pathTo(state.browseLeaf) : [];
  state.hiddenRows = new Set(state.removed);
  for (const i of state.edits.keys()) if (emptyAfterThinking(i)) state.hiddenRows.add(i);
  const graphLines = state.lastValid.map((entry, i) => isRemoved(i) ? state.original[i] ?? entry : entry);
  // Keep deleted user turns on the timeline as tombstones; the backend still
  // stitches them out of the exported copy.
  state.graph = buildSessionGraph(graphLines, state.hiddenRows, true);
  // The un-stitched graph keeps deleted records addressable so the editor can
  // still show them (greyed out) and tell which branch they belonged to.
  state.fullGraph = buildSessionGraph(state.lastValid);
  const active = pathTo(state.graph.active, state.graph);
  const usable = i => state.graph.nodes.has(i) && (!isRemoved(i) || Boolean(state.graph.nodes.get(i).removed));
  if (usable(prefer)) {
    state.cursor = prefer;
  } else {
    const groupId = state.fullGraph.nodes.has(prefer) ? removedGroup(prefer) : null;
    state.cursor = groupId !== null && state.graph.groups.has(groupId) ? groupEnd(state.graph.groups.get(groupId)) :
      priorPath.findLast(usable) ??
      active.find(i => state.graph.nodes.get(i).turn > 0) ?? state.graph.roots[0] ?? null;
  }
  const branchSurvives = state.browseLeaf !== null && usable(state.browseLeaf);
  if (!branchSurvives) {
    const survivor = priorBranch.findLast(usable);
    state.browseLeaf = survivor !== undefined ? leafUnder(survivor) : state.graph.active;
  }
  state.collapsed = new Set([...state.collapsed].filter(id => state.graph.groups.has(id)));
  for (const i of pathTo(state.cursor)) if (state.graph.owners.get(i) !== currentGroup()?.id) state.collapsed.delete(state.graph.owners.get(i));
}

async function openFile(path, prompt = true) {
  if (prompt && !canLeave()) return;
  const guard = prompt ? draftGuardToken() : '';
  const request = ++navigation;
  notice();
  try {
    const data = await api('/api/file?path=' + encodeURIComponent(path));
    if (request !== navigation) return;
    if (prompt && guard !== draftGuardToken() && !canLeave()) return;
    discardChecks(state);
    const entries = data.lines.map(parse);
    const originalWorkspace = typeof entries[0]?.cwd === 'string' ? entries[0].cwd : '';
    state = {...data, originalWorkspace, entries:entries.slice(), original:entries, lastValid:entries.slice(),
      edits:new Map(), removed:new Set(), saved:{edits:new Map(), removed:new Set()}, rawModes:new Set(),
      normalizedPrevious:new Map(),
      collapsed:new Set(), outlineFold:new Set(), filters:new Set(Object.keys(FILTER_LABELS)), foldState:new Map(), openFeedback:new Set(),
      cursor:null, browseLeaf:null, saving:false, undo:null, report:null, checking:false, checkError:'', tools:'unknown'};
    $('location').value = data.path;
    $('file-name').textContent = data.path.split(/[/\\]/).at(-1);
    $('file-name').title = data.path;
    $('result').hidden = true;
    $('tools-mode').value = state.tools;
    $('checks').open = false;
    $('filter-panel').open = false;
    $('removed-panel').open = false;
    $('rail-scroll').scrollLeft = $('rail-scroll').scrollTop = 0;
    hideTip();
    show('editor');
    refreshGraph();
    renderFilters(); renderRail(); renderRound(); renderRemoved(); updateCounts();
    window.scrollTo(0, 0);
    scheduleCheck(0);
  } catch (error) { if (request === navigation) notice(error.message); }
}

function selectRow(index, {scroll = true, focus = false} = {}) {
  const id = state.graph.owners.get(index) ?? (state.graph.groups.has(index) ? index : null);
  if (id === null) return;
  // Keep the chosen branch endpoint while moving between turns on that branch.
  // Changing to a row outside the browsed path switches to that row's branch.
  const branchPath = state.browseLeaf !== null && state.graph.nodes.has(state.browseLeaf)
    ? pathTo(state.browseLeaf) : [];
  if (!branchPath.includes(index)) state.browseLeaf = leafUnder(index);
  state.cursor = index;
  const parents = pathTo(index).map(i => state.graph.owners.get(i));
  let expand = false;
  for (const parent of parents) if (parent !== id && state.collapsed.delete(parent)) expand = true;
  hideTip();
  if (expand || !state.layout.boxes.has(id)) renderRail();
  else {
    $('rail').classList.remove('rail-fresh');
    $('rail').querySelector('[aria-current=true]')?.removeAttribute('aria-current');
    $('rail').querySelector(`[data-group="${id}"]`)?.setAttribute('aria-current', 'true');
    updateBranchStatus();
  }
  renderRound();
  railTarget(id, focus);
  if (scroll) window.scrollTo(0, 0);
}

function browsedBranch() {
  const leaf = state.browseLeaf !== null && state.graph.nodes.has(state.browseLeaf)
    ? state.browseLeaf : state.graph.active;
  return pathTo(leaf);
}

function stepRound(dir) {
  const group = currentGroup();
  const moments = [...new Map(browsedBranch().map(i => [state.graph.nodes.get(i).turn, i])).entries()];
  const index = moments.findIndex(([turn]) => turn === group?.turn);
  const dest = moments[index + dir];
  if (dest) selectRow(dest[1], {focus:true});
}

function updateCounts() {
  const dirty = new Set([...state.edits.keys(), ...state.removed]);
  const owner = i => state.fullGraph?.nodes.get(i)?.turn ?? state.graph.nodes.get(i)?.turn ?? i;
  const changed = new Set([...dirty].filter(i => i !== 0).map(owner));
  $('counts').textContent = [t('{n} 轮', {n:state.graph.turns.size - Number(state.graph.turns.has(0))}),
    changed.size && t('{n} 轮已修改', {n:changed.size}), dirty.has(0) && t('设置已修改'), hasUnsaved() && t('未保存')].filter(Boolean).join(' · ');
  $('clear-thinking').disabled = !state.entries.some((entry,i) => !isRemoved(i) && thoughtIndices(entry).length);
  $('save').disabled = state.saving;
}

function exportData(session = state) {
  return {path:session.path, revision:session.revision, changes:Object.fromEntries(session.edits), removed:[...session.removed], tools:session.tools};
}

function scheduleCheck(delay = 300) {
  const session = state;
  if (!session) return;
  discardChecks(session);
  const controller = new AbortController();
  session.controller = controller;
  session.checking = true;
  session.checkError = '';
  session.report = null;
  renderChecks();
  session.timer = setTimeout(async () => {
    try {
      const result = await api('/api/inspect', exportData(session), controller.signal);
      if (state !== session || controller.signal.aborted) return;
      session.report = result;
    } catch (error) {
      if (state !== session || controller.signal.aborted) return;
      session.report = null;
      session.checkError = error.message;
      $('checks').open = true;
    } finally {
      if (state === session && !controller.signal.aborted) {
        session.checking = false;
        renderChecks();
      }
    }
  }, delay);
}

function setDraft(i, raw) {
  const old = state.lastValid[i];
  const previousRaw = state.edits.get(i) ?? state.lines[i];
  if (raw === state.lines[i]) state.edits.delete(i);
  else state.edits.set(i, raw);
  const entry = parse(raw);
  state.entries[i] = entry;
  if (entry) state.lastValid[i] = entry;
  if (emptyAfterThinking(i)) {
    if (!state.normalizedPrevious.has(i)) state.normalizedPrevious.set(i, previousRaw);
  } else {
    state.normalizedPrevious.delete(i);
  }
  return Boolean(entry && ['id','parentId','type','version'].some(key => old?.[key] !== entry[key]) ||
    entry && old?.message?.role !== entry.message?.role);
}

function refreshAfterChange(prefer = state.cursor) {
  refreshGraph(prefer);
  renderRail(); renderRound(); renderRemoved(); updateCounts(); scheduleCheck(0);
}

function restoreEditFocus(i, prior) {
  if (!prior) return;
  const card = $('round').querySelector(`article[data-entry="${i}"]`);
  const textarea = prior.raw
    ? card?.querySelector('textarea[data-raw]')
    : [...(card?.querySelectorAll('textarea[data-field]') ?? [])].find(item => item.dataset.field === prior.field);
  if (!textarea) return;
  textarea.focus({preventScroll:true});
  try { textarea.setSelectionRange(prior.start, prior.end); } catch {}
  textarea.scrollTop = prior.scrollTop;
}

function editEntry(event) {
  const input = event.target;
  const card = input.closest('[data-entry]');
  if (!card || input.tagName !== 'TEXTAREA') return;
  const i = Number(card.dataset.entry), rawMode = 'raw' in input.dataset;
  if (isRemoved(i)) return notice(t('此记录已删除，只读；取消删除后可继续编辑。'));
  const previous = state.edits.get(i) ?? state.lines[i];
  const before = parse(previous);
  let raw = input.value;
  if (!rawMode) {
    if (!before) return notice(t('先修正原始 JSON，再编辑文本。'));
    if (unsafeNumbers(before)) {
      state.rawModes.add(i);
      state.foldState.set(detailKey(i,'raw'), true);
      renderRound();
      $('round').querySelector(`[data-entry="${i}"] textarea[data-raw]`)?.focus();
      return notice(t('当前浏览器无法无损保存此条目的大数。请直接编辑原始 JSON。'));
    }
    const path = JSON.parse(input.dataset.field);
    const container = path.slice(0,-1).reduce((value,key) => value && Object.hasOwn(value,key) ? value[key] : null, before);
    if (!container || !Object.hasOwn(container,path.at(-1))) return notice(t('字段已变化，请重新打开条目。'));
    container[path.at(-1)] = input.value;
    const compact = JSON.stringify(before);
    raw = compact === JSON.stringify(state.original[i]) ? state.lines[i] : JSON.stringify(before, null, 2);
  }
  if (previous === raw) return;
  notice();
  state.undo = null;
  const focus = {raw:rawMode, field:input.dataset.field, start:input.selectionStart, end:input.selectionEnd, scrollTop:input.scrollTop};
  const structural = setDraft(i, raw);
  if (structural || isRemoved(i) !== (state.removed.has(i) || emptyAfterThinking(i))) {
    // A raw parent/role edit can change which turn owns this row. Re-render the
    // complete body so delete/fold actions always describe what is on screen.
    refreshGraph(i);
    renderRail(); renderRound(); renderRemoved(); updateCounts(); scheduleCheck();
    if (isRemoved(i)) $('removed-panel').open = true;
    restoreEditFocus(i, focus);
    return;
  }
  card.classList.toggle('changed', state.edits.has(i));
  const edited = card.querySelector('.record-badge.edited');
  if (edited) edited.hidden = !state.edits.has(i);
  const resetButton = card.querySelector('[data-reset]');
  if (resetButton) resetButton.hidden = !state.edits.has(i);
  const invalid = card.querySelector('[data-invalid]');
  const toggle = card.querySelector('[data-toggle]');
  if (invalid) invalid.hidden = !!state.entries[i];
  if (toggle) toggle.disabled = !state.entries[i];
  // Keep the per-field highlight in step with the text being typed.
  const current = partsFor(state.entries[i]);
  for (const detail of card.querySelectorAll('details.part[data-part]')) {
    const part = current.find(item => item.id === detail.dataset.part);
    if (part) detail.classList.toggle('changed', partChanged(i, part));
  }
  renderRail(); renderOutline(); renderRemoved(); updateCounts(); scheduleCheck();
}

function openRemoval(mode, row = null, block = null) {
  const selected = currentGroup();
  state.removal = {mode, row, block, turn:selected?.turn, rows:groupRoundRows(selected)};
  $('delete-turns').hidden = mode !== 'turns';
  $('delete-title').textContent = t(({turns:'选择要删除的轮次', turn:'删除本轮', record:'删除记录', thought:'删除此思考块', roundThinking:'删除本轮思考', allThinking:'删除全会话思考'})[mode]);
  $('delete-help').textContent = t(mode === 'turn' || mode === 'turns'
    ? '所选轮次的各分支片段都会移除；后续轮次保留，父引用会重新连接。' : mode === 'roundThinking'
      ? '本轮各分支片段的思考都会移除；普通回复和工具记录不动。' : '只修改草稿，不覆盖源会话；删除后可撤销。');
  $('delete-items').innerHTML = mode === 'turns' ? [...state.graph.turns.values()].filter(turn => turn.number).map(turn =>
    `<label><input type="checkbox" name="turn" value="${turn.id}" ${turn.id === selected?.turn ? 'checked' : ''}> ${t('第 {n} 轮',{n:turn.number})} · ${esc(userPreview(state.entries[turn.id]))}</label>`).join('') : '';
  updateRemovalCount();
  $('delete-dialog').showModal();
}

function removalPlan() {
  const {mode,row,block,turn} = state.removal;
  let entries = [], thoughts = [];
  if (mode === 'record') entries = isRemoved(row) ? [] : [row];
  else if (mode === 'turn') entries = (state.graph.turns.get(turn)?.items ?? []).filter(i => !isRemoved(i));
  else if (mode === 'turns') entries = [...$('delete-items').querySelectorAll('input:checked')]
    .flatMap(box => state.graph.turns.get(Number(box.value))?.items ?? []).filter(i => !isRemoved(i));
  else if (mode === 'thought') thoughts = [[row,[block]]];
  else {
    const scope = mode === 'roundThinking' ? state.graph.turns.get(turn)?.items ?? [] : [...state.entries.keys()];
    thoughts = scope.filter(i => !isRemoved(i)).map(i => [i,thoughtIndices(state.entries[i])]).filter(([,blocks]) => blocks.length);
  }
  return {entries, thoughts};
}

function updateRemovalCount() {
  const {entries,thoughts} = removalPlan();
  const count = entries.length || thoughts.reduce((sum,[,blocks]) => sum + blocks.length, 0);
  $('delete-count').textContent = t(entries.length ? '将删除 {n} 条记录。' : '将删除 {n} 个思考块。',{n:count});
  $('apply-delete').disabled = count === 0;
}

function applyRemoval(event) {
  event.preventDefault();
  const {entries,thoughts} = removalPlan();
  const updates = [];
  for (const [i,blocks] of thoughts) {
    const raw = state.edits.get(i) ?? state.lines[i];
    const entry = parse(raw);
    if (!entry || unsafeNumbers(entry)) {
      $('delete-count').textContent = t('有条目不能无损重写，请直接编辑其原始 JSON。没有删除任何内容。');
      return;
    }
    entry.message.content = entry.message.content.filter((_,n) => !blocks.includes(n));
    updates.push([i, JSON.stringify(entry, null, 2)]);
  }
  if (!entries.length && !updates.length) return;
  state.undo = {entries, drafts:updates.map(([i]) => [i,state.edits.get(i) ?? state.lines[i]])};
  entries.forEach(i => state.removed.add(i));
  updates.forEach(([i,raw]) => setDraft(i,raw));
  $('delete-dialog').close();
  refreshAfterChange();
  $('removed-panel').open = true;
  const focusRow = entries[0] ?? updates[0]?.[0];
  if (focusRow !== undefined) focusRecord(focusRow);
}

function undoRemoval() {
  const undo = state.undo;
  if (!undo) return;
  state.undo = null;
  undo.entries.forEach(i => state.removed.delete(i));
  undo.drafts.forEach(([i,raw]) => setDraft(i,raw));
  const focusRow = undo.entries[0] ?? undo.drafts[0]?.[0];
  refreshAfterChange();
  if (focusRow !== undefined) focusRecord(focusRow);
}

function clickRound(event) {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.id === 'prev-round') return stepRound(-1);
  if (button.id === 'next-round') return stepRound(1);
  if (button.id === 'delete-current-turn') return openRemoval('turn');
  if (button.id === 'clear-round-thinking') return openRemoval('roundThinking');
  if (button.id === 'fold-round') {
    const parts = [...$('round').querySelectorAll('details.part')];
    const expand = parts.every(part => !part.open);
    for (const part of parts) { part.open = expand; state.foldState.set(part.dataset.foldKey, expand); }
    return updateFoldButton();
  }
  const card = button.closest('[data-entry]');
  if (!card) return;
  const i = Number(card.dataset.entry);
  if ('restoreRecord' in button.dataset) return restoreRecord(i);
  if ('branchHere' in button.dataset) return openSaveDialog(i);
  if ('removeRecord' in button.dataset) return openRemoval('record', i);
  if ('removeThought' in button.dataset) return openRemoval('thought', i, Number(button.dataset.removeThought));
  if ('reset' in button.dataset) {
    state.undo = null; setDraft(i,state.lines[i]); refreshAfterChange(i);
  } else if ('toggle' in button.dataset) {
    if (button.dataset.toggle === 'raw') { state.rawModes.add(i); state.foldState.set(detailKey(i,'raw'), true); }
    else state.rawModes.delete(i);
    renderRound();
    const replacement = $('round').querySelector(`[data-entry="${i}"]`);
    (button.dataset.toggle === 'raw' ? replacement?.querySelector('[data-raw]') : replacement?.querySelector('[data-toggle]'))?.focus({preventScroll:true});
  }
}

function publish(path) {
  lastExport = path;
  $('result-path').textContent = t('已保存：{path}', {path});
  $('copy-command').textContent = t('复制 Pi 打开命令');
  $('open-copy').hidden = state?.path === path;
  $('result').hidden = false;
}

async function save(options, leaf, acknowledged, session = state) {
  if (!session || session.saving) return false;
  notice();
  session.saving = true;
  const snapshot = {edits:new Map(session.edits), removed:new Set(session.removed)};
  try {
    const result = await api('/api/save', {...exportData(session), options, leaf, acknowledged});
    if (state !== session) return false;
    if (leaf === null && !result.header_cwd_override) session.saved = snapshot;
    publish(result.path);
    if (result.header_cwd_override) notice(t('副本已保存，但会话头中的工作区修改被另存设置覆盖，仍标记为未保存。'));
    return true;
  } finally { session.saving = false; if (state === session) updateCounts(); }
}

let splitScope = [], splitId = 0, splitReport = null, splitting = false;
function splitData() {
  const from = Number($('from').value), to = Number($('to').value);
  const start = splitScope.find(scope => scope.turn === from), end = splitScope.find(scope => scope.turn === to);
  if (!start || !end || start.first > end.last) return null;
  return {...exportData(), from:start.first, to:end.last, branch:splitScope.at(-1).last};
}
function allowSplit() {
  const risk = splitReport?.findings.some(item => item.severity === 'warning');
  $('split-accept-row').hidden = !risk;
  $('export-split').disabled = splitting || !splitReport || splitReport.findings.some(item => item.severity === 'error') || (risk && !$('split-accept').checked);
}
async function inspectSplit() {
  const id = ++splitId, data = splitData();
  splitReport = null; $('split-accept').checked = false; $('split-error').textContent = ''; allowSplit();
  if (!data) return renderReview('split-checks', null, t('结束轮次不能早于开始轮次。'));
  renderReview('split-checks', null);
  try {
    const report = await api('/api/inspect', data);
    if (id !== splitId) return;
    splitReport = report;
    renderReview('split-checks', report);
  } catch (error) { if (id === splitId) renderReview('split-checks', null, error.message); }
  finally { if (id === splitId) allowSplit(); }
}
function openSplit() {
  const groups = new Map();
  for (const i of browsedBranch()) {
    if (isRemoved(i)) continue;
    const turn = state.graph.nodes.get(i).turn;
    if (!turn) continue;
    const group = groups.get(turn);
    if (group) group.last = i;
    else groups.set(turn,{turn,first:i,last:i});
  }
  splitScope = [...groups.values()];
  if (!splitScope.length) return notice(t('当前分支没有可拆分的轮次。'));
  const options = splitScope.map(({turn}) => `<option value="${turn}">${esc(turnTitle(turn))} · ${esc(userPreview(state.entries[turn]))}</option>`).join('');
  const selected = groups.has(currentGroup()?.turn) ? currentGroup().turn : splitScope[0].turn;
  for (const id of ['from','to']) { $(id).innerHTML = options; $(id).value = selected; }
  $('split-dialog').showModal();
  inspectSplit();
}
async function split(event) {
  event.preventDefault();
  const data = splitData();
  if (!data || $('export-split').disabled) return;
  splitting = true; allowSplit();
  try {
    const {path} = await api('/api/split', {...data, acknowledged:$('split-accept').checked});
    $('split-dialog').close();
    publish(path);
  } catch (error) { $('split-error').textContent = error.message; }
  finally { splitting = false; allowSplit(); }
}

let mergePair = null, mergeReport = null, mergeRequest = 0, merging = false;
function updateMergeDialog() {
  const risk = mergeReport?.findings.some(item => item.severity === 'warning');
  const errors = mergeReport?.findings.some(item => item.severity === 'error');
  $('merge-accept-row').hidden = !risk;
  $('export-merge').disabled = merging || !mergeReport || errors || (risk && !$('merge-accept').checked);
  $('cancel-merge').disabled = merging;
  $('export-merge').textContent = t(merging ? '正在合并…' : '合并到桌面');
}
async function inspectMerge() {
  const id = ++mergeRequest;
  mergeReport = null;
  $('merge-accept').checked = false;
  $('merge-error').textContent = '';
  renderReview('merge-checks', null);
  updateMergeDialog();
  try {
    const report = await api('/api/merge', {a:mergePair.a, b:mergePair.b, preview:true});
    if (id !== mergeRequest || !$('merge-dialog').open) return;
    mergeReport = report;
    renderReview('merge-checks', report);
  } catch (error) {
    if (id !== mergeRequest || !$('merge-dialog').open) return;
    $('merge-checks').textContent = '';
    $('merge-error').textContent = error.message;
  } finally {
    if (id === mergeRequest && $('merge-dialog').open) updateMergeDialog();
  }
}
function merge(event) {
  event.preventDefault();
  const a = $('merge-a').value, b = $('merge-b').value;
  if (a === b) return notice(t('请为前段和后段选择不同文件。'));
  if ($('merge-dialog').open) return;
  mergePair = {a, b};
  mergeReport = null;
  $('merge-files').textContent = `${a}\n${b}`;
  $('merge-error').textContent = '';
  $('merge-accept').checked = false;
  $('merge-dialog').showModal();
  inspectMerge();
}
async function submitMerge(event) {
  event.preventDefault();
  if (!mergePair || merging || $('export-merge').disabled) return;
  const pair = mergePair;
  const id = ++mergeRequest;
  merging = true;
  $('merge-error').textContent = '';
  updateMergeDialog();
  try {
    const {path} = await api('/api/merge', {a:pair.a, b:pair.b, acknowledged:$('merge-accept').checked});
    if (id !== mergeRequest) return;
    merging = false;
    $('merge-dialog').close();
    await openFile(path);
    if (state?.path === path) publish(path);
  } catch (error) {
    if (id !== mergeRequest) return;
    merging = false;
    $('merge-error').textContent = error.message;
    updateMergeDialog();
  }
}

$('open-form').addEventListener('submit', event => {
  event.preventDefault();
  const path = $('location').value.trim().replace(/^"(.*)"$/, '$1');
  if (!path) return;
  if (openMode === 'workspace') {
    if (path.toLowerCase().endsWith('.jsonl')) return notice(t('当前是工作区打开方式；要打开 .jsonl 文件，请先切换到 JSONL 路径。'));
    openWorkspace(path);
  } else {
    path.toLowerCase().endsWith('.jsonl') ? openFile(path) : browse('?dir=' + encodeURIComponent(path));
  }
});
$('library').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button?.dataset.file) openFile(button.dataset.file);
  if (button?.dataset.dir) browse('?dir=' + encodeURIComponent(button.dataset.dir));
  if (button?.dataset.workspace) openWorkspace(button.dataset.workspace);
  if (button && 'pickDirectory' in button.dataset) openLibraryPicker();
});
$('round').addEventListener('input', editEntry);
$('round').addEventListener('click', clickRound);
$('round').addEventListener('toggle', event => {
  const key = event.target.dataset.foldKey;
  if (key && state && event.target.isConnected) {
    state.foldState.set(key, event.target.open);
    updateFoldButton();
  }
  if (state && event.target.matches('.row-checks') && event.target.isConnected) {
    const i = Number(event.target.parentElement.dataset.rowChecks);
    if (event.target.open) state.openFeedback.add(i);
    else state.openFeedback.delete(i);
  }
}, true);
$('rail').addEventListener('click', event => {
  const node = event.target.closest('[data-group]'), fold = event.target.closest('[data-fold-group]');
  if (node) selectRow(groupEnd(state.graph.groups.get(Number(node.dataset.group))));
  if (fold) {
    const id = Number(fold.dataset.foldGroup);
    if (!state.collapsed.delete(id)) {
      state.collapsed.add(id);
      if (pathTo(state.cursor).some(i => state.graph.owners.get(i) === id)) state.cursor = groupEnd(state.graph.groups.get(id));
    }
    hideTip(); renderRail(); renderRound();
    $('rail').querySelector(`[data-fold-group="${id}"]`)?.focus({preventScroll:true});
  }
});
$('rail').addEventListener('keydown', event => {
  const button = event.target.closest('[data-group]');
  if (!button) return;
  const id = Number(button.dataset.group), group = state.graph.groups.get(id), order = state.layout.order;
  const pos = order.indexOf(id);
  const next = {ArrowLeft:group.parent, ArrowRight:group.children[0], ArrowUp:order[pos-1],
    ArrowDown:order[pos+1], Home:order[0], End:order.at(-1)}[event.key];
  if (next == null) return;
  event.preventDefault();
  selectRow(groupEnd(state.graph.groups.get(next)), {focus:true});
});
for (const event of ['pointerover','focusin']) $('rail').addEventListener(event, e => {
  const node = e.target.closest('[data-group]');
  if (node) showTip(node);
});
for (const event of ['pointerleave','focusout']) $('rail').addEventListener(event, hideTip);
$('rail-scroll').addEventListener('scroll', hideTip, {passive:true});
$('outline').addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button?.dataset.jumpRow !== undefined) showRecord(Number(button.dataset.jumpRow), button.dataset.jumpPart);
  if (button?.dataset.foldOutline !== undefined) {
    const i = Number(button.dataset.foldOutline);
    if (!state.outlineFold.delete(i)) state.outlineFold.add(i);
    renderOutline();
    $('outline').querySelector(`[data-fold-outline="${i}"]`)?.focus({preventScroll:true});
  }
});
$('filters').addEventListener('change', event => {
  const kind = event.target.dataset.kind;
  if (!kind) return;
  if (event.target.checked) state.filters.add(kind); else state.filters.delete(kind);
  syncRawModes();
  renderRound();
});
$('all-filters').onclick = () => { state.filters = new Set(Object.keys(FILTER_LABELS)); renderFilters(); syncRawModes(); renderRound(); };
$('tools-mode').onchange = event => { state.tools = event.target.value; scheduleCheck(0); };
$('check-list').onclick = event => {
  const button = event.target.closest('button');
  if (button?.dataset.diagnosticRow !== undefined) showRecord(Number(button.dataset.diagnosticRow));
  if (button && 'retryCheck' in button.dataset) scheduleCheck(0);
};
$('removed-list').onclick = event => {
  const button = event.target.closest('[data-restore-record]');
  if (button) restoreRecord(Number(button.dataset.restoreRecord));
};
$('undo-removal').onclick = undoRemoval;
$('select-turns').onclick = () => openRemoval('turns');
$('clear-thinking').onclick = () => openRemoval('allThinking');
$('delete-form').addEventListener('submit', applyRemoval);
$('delete-items').addEventListener('change', updateRemovalCount);
$('delete-select-all').onclick = () => { $('delete-items').querySelectorAll('input').forEach(box => { box.checked = true; }); updateRemovalCount(); };
$('delete-select-none').onclick = () => { $('delete-items').querySelectorAll('input').forEach(box => { box.checked = false; }); updateRemovalCount(); };
$('cancel-delete').onclick = () => $('delete-dialog').close();
$('sessions').onclick = openRecent;
$('back').onclick = () => refreshLibrary();
$('mode-workspace').onclick = () => switchOpenMode('workspace');
$('mode-jsonl').onclick = () => switchOpenMode('jsonl');
$('first').onclick = () => {
  const branch = browsedBranch();
  const i = branch.find(row => state.graph.nodes.get(row).turn > 0) ?? [...state.graph.turns.keys()].find(turn => turn > 0);
  if (i !== undefined) selectRow(groupEnd(state.graph.groups.get(state.graph.owners.get(i))), {focus:true});
};
$('last').onclick = () => { const i = browsedBranch().at(-1); if (i !== undefined) selectRow(i, {focus:true}); };
$('jump-form').addEventListener('submit', event => {
  event.preventDefault();
  const turn = [...state.graph.turns.values()].find(item => item.number === Number($('jump-round').value));
  if (turn) selectRow(groupEnd(state.graph.groups.get(state.graph.owners.get(turn.id))), {focus:true});
});
$('save').onclick = () => openSaveDialog();
$('split').onclick = openSplit;
$('merge-dialog-form').addEventListener('submit', submitMerge);
$('cancel-merge').onclick = () => { if (!merging) $('merge-dialog').close(); };
$('merge-accept').onchange = updateMergeDialog;
$('merge-dialog').addEventListener('cancel', event => { if (merging) event.preventDefault(); });
$('merge-dialog').addEventListener('close', () => { mergeRequest++; mergePair = null; mergeReport = null; merging = false; });
$('split-form').addEventListener('submit', split);
$('from').onchange = $('to').onchange = inspectSplit;
$('split-accept').onchange = allowSplit;
$('cancel-split').onclick = () => { if (!splitting) $('split-dialog').close(); };
$('split-dialog').addEventListener('cancel', event => { if (splitting) event.preventDefault(); });
$('split-dialog').addEventListener('close', () => { splitId++; });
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
  applyOpenMode();
  notice();
  if (state) {
    hideTip();
    renderFilters(); renderRail(); renderRound(); renderRemoved(); updateCounts(); renderChecks();
    if (!$('result').hidden) publish(lastExport);
  } else if (libraryData) renderLibrary(libraryData, true);
};
new ResizeObserver(entries => {
  $('editor').style.setProperty('--mast-height', `${entries[0].target.offsetHeight}px`);
}).observe(document.querySelector('.mast'));
applyLanguage();
applyOpenMode();
browseRecent(false);
