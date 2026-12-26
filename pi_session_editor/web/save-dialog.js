'use strict';

let pickedWorkspace = null;
let workspaceRequest = 0;
let editedFolder = false;
let pickerTarget = '';
let pickerFolder = null;
let folderRequest = 0;

function pathInput(id) { return $(id).value.trim().replace(/^"(.*)"$/, '$1'); }
function appendFilename(folder, name) {
  return folder ? folder + (/[\\/]$/.test(folder) ? '' : folder.includes('\\') ? '\\' : '/') + name + '.jsonl' : '';
}

function updateSaveOptions() {
  const custom = $('mode-custom').checked;
  const manual = $('location-folder').checked;
  const busy = state.saving;
  const pending = !pickedWorkspace;
  $('custom-route').hidden = !custom;
  $('custom-route').disabled = !custom || busy;
  $('custom-target').disabled = pending;
  $('confirm-workspace').disabled = !pathInput('workspace') || busy;
  $('original-workspace').hidden = !state.originalWorkspace || pathInput('workspace') === state.originalWorkspace;
  $('workspace-status').textContent = t(pickedWorkspace ? '已选定工作区' : '请先确认工作区。');
  $('workspace-status').classList.toggle('verified', !!pickedWorkspace);
  $('custom-folder-row').hidden = !manual;
  $('save-name').placeholder = t('留空使用 {name}', {name:`${state.suggested_name}.jsonl`});
  $('mode-quick').disabled = $('mode-custom').disabled = $('cancel-save').disabled = busy;
  $('submit-save').disabled = busy || (custom && (pending || (manual && !pathInput('save-folder'))));
  $('submit-save').textContent = t(busy ? '正在保存…' : '保存副本');
  const folder = !custom ? state.folder : !pending ? manual ? pathInput('save-folder') : pickedWorkspace.default_dir : '';
  const workspace = custom ? pickedWorkspace?.path : state.originalWorkspace;
  const filename = custom ? $('save-name').value.trim().replace(/\.jsonl$/i, '') || state.suggested_name : state.suggested_name;
  $('save-preview').hidden = !folder;
  $('save-path').textContent = appendFilename(folder, filename);
  $('save-workspace').textContent = workspace ? t('工作区：{path}', {path:workspace}) : t('源文件未记录工作区。');
  $('save-warning').hidden = custom ? !manual || pending : state.in_pi_directory;
}

function openSaveDialog() {
  if (!state || state.saving || $('save-dialog').open) return;
  $('save-form').reset();
  pickedWorkspace = null;
  editedFolder = false;
  workspaceRequest++;
  $('workspace').value = state.originalWorkspace;
  $('save-error').textContent = '';
  updateSaveOptions();
  $('save-dialog').showModal();
}

function folderData(path, browse = false) {
  const query = new URLSearchParams();
  if (path) query.set('path', path);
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
  if (state.saving || $('submit-save').disabled) return;
  $('save-error').textContent = '';
  const options = $('mode-quick').checked ? {mode:'quick'} : {
    mode:'custom', workspace:pickedWorkspace.path, location:$('location-pi').checked ? 'pi' : 'folder',
    folder:pathInput('save-folder'), name:$('save-name').value,
  };
  try {
    const saving = save(options);
    updateSaveOptions();
    if (await saving) $('save-dialog').close();
  } catch (error) { $('save-error').textContent = error.message; }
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
    pickerFolder = data.path;
    $('folder-path').value = data.path;
    const parent = data.parent ? [{name:t('‹ 上一级'), path:data.parent}] : [];
    $('folder-list').innerHTML = [...parent, ...data.dirs].map(dir =>
      `<li><button type="button" data-pick-dir="${esc(dir.path)}">${esc(dir.name)}</button></li>`).join('');
    $('folder-status').textContent = data.dirs.length ? '' : t('没有子目录。');
    $('pick-folder').disabled = false;
  } catch (error) {
    if (request !== folderRequest) return;
    $('folder-list').replaceChildren();
    $('folder-status').textContent = '';
    $('folder-error').textContent = error.message;
  }
}

function openFolderPicker(target) {
  pickerTarget = target;
  pickerFolder = null;
  const path = pathInput(target) || pickedWorkspace?.path || state.folder;
  $('folders-title').textContent = t(target === 'workspace' ? '选择工作区' : '选择保存目录');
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
$('original-workspace').onclick = () => { $('workspace').value = state.originalWorkspace; confirmWorkspace(); };
$('browse-workspace').onclick = () => openFolderPicker('workspace');
$('browse-target').onclick = () => openFolderPicker('save-folder');
$('save-form').addEventListener('submit', submitSave);
$('cancel-save').onclick = () => $('save-dialog').close();
$('save-dialog').addEventListener('cancel', event => { if (state?.saving) event.preventDefault(); });
$('save-dialog').addEventListener('close', () => { workspaceRequest++; });
$('folder-form').addEventListener('submit', event => { event.preventDefault(); browseFolders(pathInput('folder-path')); });
$('folder-path').addEventListener('input', () => { $('pick-folder').disabled = pathInput('folder-path') !== pickerFolder; });
$('folder-list').addEventListener('click', event => {
  const path = event.target.closest('button')?.dataset.pickDir;
  if (path) browseFolders(path);
});
$('pick-folder').onclick = () => {
  if (!pickerFolder) return;
  $(pickerTarget).value = pickerFolder;
  $('folders-dialog').close();
  if (pickerTarget === 'workspace') confirmWorkspace();
  else { editedFolder = true; updateSaveOptions(); }
};
$('cancel-folder').onclick = () => $('folders-dialog').close();
$('folders-dialog').addEventListener('close', () => { folderRequest++; });
