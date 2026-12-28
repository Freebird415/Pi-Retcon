'use strict';

let pickedWorkspace = null;
let workspaceRequest = 0;
let editedFolder = false;
let pickerTarget = '';
let pickerFolder = null;
let pickerCallback = null;
let folderRequest = 0;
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
    $('folder-status').textContent = drivesRoot ? t('选择一个驱动器') : data.dirs.length ? '' : t('没有子目录。');
    $('pick-folder').disabled = drivesRoot;
  } catch (error) {
    if (request !== folderRequest) return;
    $('folder-list').replaceChildren();
    $('folder-status').textContent = '';
    $('folder-error').textContent = error.message;
  }
}

function openFolderPicker(target, initialPath = null, onPick = null) {
  pickerTarget = target;
  pickerCallback = onPick;
  pickerFolder = null;
  const windows = /Windows/i.test(navigator.userAgent);
  const targetPath = target ? pathInput(target) || pickedWorkspace?.path || saveSession?.folder || '' : '';
  const path = initialPath || targetPath || (windows ? '::drives::' : '');
  $('folders-title').textContent = t(onPick ? '选择目录' : target === 'workspace' ? '选择工作区' : '选择保存目录');
  $('folder-path').value = path;
  $('folder-list').replaceChildren();
  $('folders-dialog').showModal();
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
$('pick-folder').onclick = () => {
  if (!pickerFolder) return;
  if (pickerCallback) {
    const callback = pickerCallback;
    const chosen = pickerFolder;
    $('folders-dialog').close();
    callback(chosen);
    return;
  }
  $(pickerTarget).value = pickerFolder;
  $('folders-dialog').close();
  if (pickerTarget === 'workspace') confirmWorkspace();
  else { editedFolder = true; updateSaveOptions(); }
};
$('cancel-folder').onclick = () => $('folders-dialog').close();
$('folders-dialog').addEventListener('close', () => { folderRequest++; pickerCallback = null; pickerTarget = ''; });
