'use strict';

let pickedWorkspace = null;
let workspaceRequest = 0;
let editedFolder = false;
let pickerTarget = '';
let pickerFolder = null;
let pickerCallback = null;
let folderRequest = 0;
let folderWindows = false;
let folderRoot = '/';
let treeCache = new Map();
let treeLoading = new Map();
let treeExpanded = new Set();
let treeSelected = null;
let treeToken = 0;
let foldersReturnFocus = null;
let foldersPrevOverflow = null;
let saveLeaf = null;
let saveRequest = 0;
let saveReport = null;
let saveSession = null;

function pathInput(id) { return $(id).value.trim().replace(/^"(.*)"$/, '$1'); }
function workspaceOverride(session, target) {
  if (!session || !session.edits.has(0)) return false;
  const header = parse(session.edits.get(0) ?? session.lines[0]);
  const source = parse(session.lines[0]);
  if (!header || !source) return false;
  const draftValue = Object.hasOwn(header, 'cwd') ? header.cwd : null;
  const sourceValue = Object.hasOwn(source, 'cwd') ? source.cwd : null;
  if (draftValue === sourceValue) return false;
  return draftValue !== (target || null);
}
function appendFilename(folder, name) {
  return folder ? folder + (/[\\/]$/.test(folder) ? '' : folder.includes('\\') ? '\\' : '/') + name + '.jsonl' : '';
}

function updateSaveOptions() {
  const session = saveSession;
  if (!session) return;
  const custom = $('mode-custom').checked;
  const manual = $('location-folder').checked;
  const busy = session.saving;
  const pending = !pickedWorkspace;
  $('custom-route').hidden = !custom;
  $('custom-route').disabled = !custom || busy;
  $('custom-target').disabled = pending;
  $('confirm-workspace').disabled = !pathInput('workspace') || busy;
  $('original-workspace').hidden = !session.originalWorkspace || pathInput('workspace') === session.originalWorkspace;
  $('workspace-status').textContent = t(pickedWorkspace ? '已选定工作区' : '请先确认工作区。');
  $('workspace-status').classList.toggle('verified', !!pickedWorkspace);
  $('custom-folder-row').hidden = !manual;
  const suggested = saveLeaf === null ? session.suggested_name : session.suggested_name.replace(/_edited$/, '_branch');
  $('save-name').placeholder = t('留空使用 {name}', {name:`${suggested}.jsonl`});
  $('mode-quick').disabled = $('mode-custom').disabled = $('cancel-save').disabled = busy;
  const needsAck = saveReport?.findings.some(item => item.severity === 'warning');
  $('save-accept-row').hidden = !needsAck;
  $('submit-save').disabled = busy || !saveReport || saveReport.findings.some(item => item.severity === 'error') ||
    (needsAck && !$('save-accept').checked) || (custom && (pending || (manual && !pathInput('save-folder'))));
  $('submit-save').textContent = t(busy ? '正在保存…' : '保存副本');
  const folder = !custom ? session.folder : !pending ? manual ? pathInput('save-folder') : pickedWorkspace.default_dir : '';
  const workspace = custom ? pickedWorkspace?.path : session.originalWorkspace;
  const filename = custom ? $('save-name').value.trim().replace(/\.jsonl$/i, '') || suggested : suggested;
  $('save-preview').hidden = !folder;
  $('save-path').textContent = appendFilename(folder, filename);
  const override = Boolean(workspace) && workspaceOverride(session, workspace);
  $('save-workspace').textContent = workspace
    ? t(override ? '工作区：{path}（会话头编辑的 cwd 会被覆盖，导出后仍视为未保存）' : '工作区：{path}', {path:workspace})
    : t('源文件未记录工作区。');
  $('save-workspace').classList.toggle('warn', override);
  $('save-warning').hidden = custom ? !manual || pending : session.in_pi_directory;
}

function openSaveDialog(leaf = null) {
  if (!state || state.saving || $('save-dialog').open) return;
  saveSession = state;
  navigation++;
  $('save-form').reset();
  pickedWorkspace = null;
  editedFolder = false;
  workspaceRequest++;
  saveLeaf = leaf;
  saveReport = null;
  $('workspace').value = saveSession.originalWorkspace;
  $('save-error').textContent = '';
  $('save-branch').hidden = leaf === null;
  $('save-branch').textContent = leaf === null ? '' : t('仅导出从根到 #{i} 的这一条路径，其他分支不写入副本。',{i:leaf});
  updateSaveOptions();
  $('save-dialog').showModal();
  inspectSave();
}

async function inspectSave() {
  const request = ++saveRequest;
  saveReport = null;
  $('save-accept').checked = false;
  renderReview('save-checks', null);
  updateSaveOptions();
  try {
    const report = await api('/api/inspect', {...exportData(saveSession), leaf:saveLeaf});
    if (request !== saveRequest || !$('save-dialog').open || saveSession !== state) return;
    saveReport = report;
    renderReview('save-checks', report);
  } catch (error) {
    if (request !== saveRequest || !$('save-dialog').open || saveSession !== state) return;
    renderReview('save-checks', null, error.message);
    const retry = document.createElement('button');
    retry.type = 'button'; retry.textContent = t('重新检查'); retry.onclick = inspectSave;
    $('save-checks').append(retry);
  } finally { if (request === saveRequest && $('save-dialog').open && saveSession === state) updateSaveOptions(); }
}

function folderData(path, browse = false) {
  const query = new URLSearchParams();
  if (path === '::drives::') query.set('drives', '1');
  else if (path) query.set('path', path);
  if (browse) query.set('browse', '1');
  return api(`/api/folders?${query}`);
}

async function confirmWorkspace() {
  const path = pathInput('workspace');
  if (!path) return;
  const request = ++workspaceRequest;
  if (pickedWorkspace?.path !== path) pickedWorkspace = null;
  updateSaveOptions();
  $('confirm-workspace').disabled = true;
  $('save-error').textContent = '';
  try {
    const result = await folderData(path);
    if (request !== workspaceRequest || !$('save-dialog').open) return;
    pickedWorkspace = result;
    $('workspace').value = result.path;
    if (!editedFolder) $('save-folder').value = result.path;
  } catch (error) {
    if (request === workspaceRequest) $('save-error').textContent = error.message;
  } finally {
    if (request === workspaceRequest) updateSaveOptions();
  }
}

async function submitSave(event) {
  event.preventDefault();
  const session = saveSession;
  if (!session || session !== state || session.saving || $('submit-save').disabled) return;
  $('save-error').textContent = '';
  const options = $('mode-quick').checked ? {mode:'quick'} : {
    mode:'custom', workspace:pickedWorkspace.path, location:$('location-pi').checked ? 'pi' : 'folder',
    folder:pathInput('save-folder'), name:$('save-name').value,
  };
  try {
    const saving = save(options, saveLeaf, $('save-accept').checked, session);
    updateSaveOptions();
    if (await saving && $('save-dialog').open) $('save-dialog').close();
  } catch (error) { if ($('save-dialog').open) $('save-error').textContent = error.message; }
  finally { updateSaveOptions(); }
}

function renderFolderTree() {
  const tree = $('folder-tree');
  if (!tree) return;
  const active = document.activeElement;
  const activeToggle = tree.contains(active) ? active.closest('[data-tree-toggle]')?.dataset.treeToggle : undefined;
  const activeLabel = tree.contains(active) ? active.closest('[data-tree-path]')?.dataset.treePath : undefined;
  const branch = (path, name) => {
    const expanded = treeExpanded.has(path);
    const loaded = treeCache.has(path);
    const children = treeCache.get(path) || [];
    const canExpand = !loaded || children.length > 0;
    const toggle = canExpand
      ? `<button type="button" class="tree-toggle" data-tree-toggle="${esc(path)}" aria-label="${esc(t(expanded ? '收起' : '展开'))}" aria-expanded="${expanded}">${expanded ? '▾' : '▸'}</button>`
      : '<span class="tree-toggle-spacer" aria-hidden="true"></span>';
    let group = '';
    if (expanded) {
      if (!loaded) group = `<ul role="group"><li class="tree-loading">${t('正在读取目录…')}</li></ul>`;
      else if (children.length) group = `<ul role="group">${children.map(child => branch(child.path, child.name)).join('')}</ul>`;
    }
    return `<li role="treeitem" aria-expanded="${expanded}" aria-selected="${treeSelected === path}"><div class="folder-tree-row${treeSelected === path ? ' selected' : ''}">${toggle}<button type="button" class="tree-label" data-tree-path="${esc(path)}">${esc(name)}</button></div>${group}</li>`;
  };
  tree.innerHTML = branch(folderRoot, folderWindows ? t('此电脑') : '/');
  window.motion?.index(tree, '.folder-tree-row', 24);
  if (activeLabel !== undefined) {
    [...tree.querySelectorAll('[data-tree-path]')].find(el => el.dataset.treePath === activeLabel)?.focus({preventScroll:true});
  } else if (activeToggle !== undefined) {
    [...tree.querySelectorAll('[data-tree-toggle]')].find(el => el.dataset.treeToggle === activeToggle)?.focus({preventScroll:true});
  }
  tree.querySelector('.folder-tree-row.selected')?.scrollIntoView({block:'nearest'});
}

async function loadTreeChildren(path) {
  if (treeCache.has(path)) return treeCache.get(path);
  if (treeLoading.has(path)) return treeLoading.get(path);
  const pending = folderData(path, true).then(data => (data.dirs || []).map(dir => ({name: dir.name, path: dir.path})));
  treeLoading.set(path, pending);
  try {
    const dirs = await pending;
    treeCache.set(path, dirs);
    return dirs;
  } finally {
    treeLoading.delete(path);
  }
}

async function toggleTreeNode(path) {
  if (treeExpanded.has(path)) {
    treeExpanded.delete(path);
    renderFolderTree();
    return;
  }
  treeExpanded.add(path);
  renderFolderTree();
  const token = treeToken;
  try {
    await loadTreeChildren(path);
  } catch (error) {
    if (token === treeToken && !treeCache.has(path)) treeExpanded.delete(path);
    if (token === treeToken && $('folders-dialog').open) $('folder-error').textContent = error.message;
  }
  if (token === treeToken && $('folders-dialog').open) renderFolderTree();
}

async function revealTreePath(path) {
  if (!path || !$('folders-dialog').open) return;
  const token = ++treeToken;
  try {
    treeExpanded.add(folderRoot);
    await loadTreeChildren(folderRoot);
    if (token !== treeToken || !$('folders-dialog').open) return;
    renderFolderTree();
    if (folderWindows) {
      if (path === folderRoot) {
        treeSelected = folderRoot;
      } else {
        const drives = treeCache.get(folderRoot) || [];
        const prefix = path.slice(0, 3).toLowerCase();
        const driveNode = drives.find(item => item.path.toLowerCase() === prefix);
        if (!driveNode) {
          treeSelected = null;
          renderFolderTree();
          return;
        }
        const drive = driveNode.path;
        treeSelected = drive;
        treeExpanded.add(drive);
        await loadTreeChildren(drive);
        if (token !== treeToken || !$('folders-dialog').open) return;
        renderFolderTree();
        if (path !== drive) {
          const rest = path.slice(3).split(/[\\/]+/).filter(Boolean);
          let current = drive;
          for (let i = 0; i < rest.length; i++) {
            const children = treeCache.get(current) || [];
            const nextNode = children.find(child => child.name.toLowerCase() === rest[i].toLowerCase());
            if (!nextNode) {
              treeSelected = null;
              renderFolderTree();
              return;
            }
            current = nextNode.path;
            if (i < rest.length - 1) {
              treeExpanded.add(current);
              await loadTreeChildren(current);
              if (token !== treeToken || !$('folders-dialog').open) return;
              renderFolderTree();
            } else {
              treeSelected = current;
            }
          }
        }
      }
    } else if (path === folderRoot) {
      treeSelected = folderRoot;
    } else {
      const parts = path.split('/').filter(Boolean);
      let current = folderRoot;
      for (let i = 0; i < parts.length; i++) {
        const children = treeCache.get(current) || [];
        const nextNode = children.find(child => child.name === parts[i]);
        if (!nextNode) {
          treeSelected = null;
          renderFolderTree();
          return;
        }
        current = nextNode.path;
        if (i < parts.length - 1) {
          treeExpanded.add(current);
          await loadTreeChildren(current);
          if (token !== treeToken || !$('folders-dialog').open) return;
          renderFolderTree();
        } else {
          treeSelected = current;
        }
      }
    }
    renderFolderTree();
  } catch (error) {
    // The main folder pane reports path errors; a failed branch can stay collapsed.
  }
}

function resetFolderTree(windows) {
  folderWindows = windows;
  folderRoot = windows ? '::drives::' : '/';
  treeCache = new Map();
  treeLoading = new Map();
  treeExpanded = new Set([folderRoot]);
  treeSelected = null;
  treeToken++;
  $('folder-tree').replaceChildren();
}

async function browseFolders(path) {
  const request = ++folderRequest;
  pickerFolder = null;
  $('pick-folder').disabled = true;
  $('folder-status').textContent = t('正在读取目录…');
  $('folder-error').textContent = '';
  try {
    const data = await folderData(path, true);
    if (request !== folderRequest || !$('folders-dialog').open) return;
    const drivesRoot = data.root === true || data.path === '::drives::';
    pickerFolder = drivesRoot ? null : data.path;
    $('folder-path').value = drivesRoot ? '' : data.path;
    $('folder-path').placeholder = drivesRoot ? t('此电脑') : '';
    const parent = data.parent ? [{name:t('‹ 上一级'), path:data.parent}] : [];
    $('folder-list').innerHTML = [...parent, ...data.dirs].map(dir =>
      `<li><button type="button" data-pick-dir="${esc(dir.path)}">${esc(dir.name)}</button></li>`).join('');
    window.motion?.index($('folder-list'));
    $('folder-status').textContent = drivesRoot ? t('选择一个驱动器') : data.dirs.length ? '' : t('没有子目录。');
    $('pick-folder').disabled = drivesRoot;
    revealTreePath(drivesRoot ? folderRoot : data.path);
  } catch (error) {
    if (request !== folderRequest) return;
    $('folder-list').replaceChildren();
    $('folder-status').textContent = '';
    $('folder-error').textContent = error.message;
    if (!$('folder-tree').childElementCount) {
      treeSelected = null;
      revealTreePath(folderRoot);
    }
  }
}

function hideFolderPickerUi() {
  $('folders-overlay').hidden = true;
  $('folders-dialog').classList.remove('nonmodal');
  if (foldersPrevOverflow !== null) {
    document.documentElement.style.overflow = foldersPrevOverflow;
    foldersPrevOverflow = null;
  }
}

function cancelFolderPicker() {
  const back = foldersReturnFocus;
  foldersReturnFocus = null;
  hideFolderPickerUi();
  if ($('folders-dialog').open) $('folders-dialog').close();
  if (back && back.isConnected) back.focus({preventScroll:true});
}

function openFolderPicker(target, initialPath = null, onPick = null) {
  pickerTarget = target;
  pickerCallback = onPick;
  pickerFolder = null;
  foldersReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const windows = /Windows/i.test(navigator.userAgent);
  const targetPath = target ? pathInput(target) || pickedWorkspace?.path || saveSession?.folder || '' : '';
  const path = initialPath || targetPath || (windows ? '::drives::' : '');
  $('folders-title').textContent = t(onPick ? '选择目录' : target === 'workspace' ? '选择工作区' : '选择保存目录');
  $('folder-path').value = path === '::drives::' ? '' : path;
  $('folder-list').replaceChildren();
  resetFolderTree(windows);
  if (!target) {
    // Library picker is non-modal: native modal inert cleanup can leave the
    // freshly rendered library inert when the picker closes during navigation.
    $('folders-dialog').classList.add('nonmodal');
    $('folders-overlay').hidden = false;
    foldersPrevOverflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = 'hidden';
    $('folders-dialog').show();
    $('folder-path').focus({preventScroll:true});
  } else {
    hideFolderPickerUi();
    $('folders-dialog').showModal();
  }
  browseFolders(path);
}

$('save-form').addEventListener('input', event => {
  if (event.target === $('workspace')) {
    pickedWorkspace = null;
    workspaceRequest++;
  } else if (event.target === $('save-folder')) editedFolder = true;
  $('save-error').textContent = '';
  updateSaveOptions();
});
$('workspace').addEventListener('keydown', event => {
  if (event.key === 'Enter') { event.preventDefault(); confirmWorkspace(); }
});
$('confirm-workspace').onclick = confirmWorkspace;
$('original-workspace').onclick = () => { $('workspace').value = saveSession?.originalWorkspace ?? ''; confirmWorkspace(); };
$('browse-workspace').onclick = () => openFolderPicker('workspace');
$('browse-target').onclick = () => openFolderPicker('save-folder');
$('save-form').addEventListener('submit', submitSave);
$('cancel-save').onclick = () => $('save-dialog').close();
$('save-dialog').addEventListener('cancel', event => { if (saveSession?.saving) event.preventDefault(); });
$('save-dialog').addEventListener('close', () => { workspaceRequest++; saveRequest++; saveSession = null; saveReport = null; });
$('folder-form').addEventListener('submit', event => { event.preventDefault(); browseFolders(pathInput('folder-path')); });
$('folder-path').addEventListener('input', () => { pickerFolder = null; folderRequest++; $('pick-folder').disabled = true; });
$('folder-list').addEventListener('click', event => {
  const path = event.target.closest('button')?.dataset.pickDir;
  if (path) browseFolders(path);
});
$('folder-tree').addEventListener('click', event => {
  const toggle = event.target.closest('[data-tree-toggle]');
  if (toggle) { toggleTreeNode(toggle.dataset.treeToggle); return; }
  const label = event.target.closest('[data-tree-path]');
  if (label) browseFolders(label.dataset.treePath);
});
$('pick-folder').onclick = () => {
  if (!pickerFolder) return;
  const callback = pickerCallback, chosen = pickerFolder, target = pickerTarget;
  foldersReturnFocus = null;
  hideFolderPickerUi();
  if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
  $('folders-dialog').close();
  if (callback) { callback(chosen); return; }
  $(target).value = chosen;
  if (target === 'workspace') confirmWorkspace();
  else { editedFolder = true; updateSaveOptions(); }
};
$('cancel-folder').onclick = cancelFolderPicker;
$('folders-overlay').onclick = cancelFolderPicker;
$('folders-dialog').addEventListener('keydown', event => {
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); cancelFolderPicker(); return; }
  if (event.key !== 'Tab' || $('folders-dialog').matches(':modal')) return;
  const focusable = [...$('folders-dialog').querySelectorAll('button,input,select,textarea,[tabindex]:not([tabindex="-1"])')]
    .filter(el => !el.disabled && !el.hidden && el.offsetParent !== null);
  if (!focusable.length) return;
  const first = focusable[0], last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
});
$('folders-dialog').addEventListener('close', () => { folderRequest++; treeToken++; pickerCallback = null; pickerTarget = ''; foldersReturnFocus = null; treeCache.clear(); treeLoading.clear(); treeExpanded.clear(); treeSelected = null; hideFolderPickerUi(); $('folder-tree').replaceChildren(); });
