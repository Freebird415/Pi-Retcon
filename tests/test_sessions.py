import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pi_retcon import server as editor


class SessionExportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.desktop = Path(temp.name).resolve()
        self.workspace = self.desktop / 'Original workspace'
        self.workspace.mkdir()
        self.enterContext(patch.object(editor, 'ROOT', self.desktop / 'sessions'))
        self.enterContext(patch.object(editor, 'desktop_dir', return_value=self.desktop))
        self.source = self.desktop / '会话.jsonl'
        self.header = (json.dumps({'type': 'session', 'version': 3, 'id': 'sample', 'cwd': str(self.workspace)}) + '\r\n').encode()
        self.body = b'{"type":"message","id":"turn1","parentId":null,"message":{"role":"user","content":"original"}}'
        self.original = self.header + b'\r\n' + self.body
        self.source.write_bytes(self.original)

    def test_save_creates_versioned_copies_and_preserves_unedited_bytes(self):
        revision, _ = editor.load_source(self.source)
        edited = json.loads(self.body)
        edited['message']['content'] = '新内容'
        draft = {'1': json.dumps(edited)}
        first = Path(editor.save_file(self.source, revision, draft, {'mode': 'quick'})['path'])
        second = Path(editor.save_file(self.source, revision, draft, {'mode': 'quick'})['path'])
        self.assertEqual(first, self.source.with_stem('会话_edited'))
        self.assertNotEqual(first, second)
        self.assertEqual(self.source.read_bytes(), self.original)
        header, blank, body = first.read_bytes().splitlines(keepends=True)
        self.assertEqual(json.loads(header)['cwd'], str(self.workspace))
        self.assertNotEqual(json.loads(header)['id'], 'sample')
        self.assertNotEqual(json.loads(second.read_bytes().splitlines()[0])['id'], json.loads(header)['id'])
        self.assertEqual(blank + body, b'\r\n' + editor.dump_entry(edited).encode())

    def test_quick_save_keeps_source_workspace_even_if_header_draft_changed_it(self):
        revision, _ = editor.load_source(self.source)
        header = json.loads(self.header)
        draft = {'0': json.dumps({**header, 'cwd': str(self.desktop), 'experiment': True})}
        output = Path(editor.save_file(self.source, revision, draft, {'mode':'quick'})['path'])
        saved = json.loads(output.read_bytes().splitlines()[0])
        self.assertEqual(saved['cwd'], str(self.workspace))
        self.assertTrue(saved['experiment'])
        self.assertEqual(output.parent, self.source.parent)

    def test_custom_save_uses_selected_workspace_bucket_and_exact_filename(self):
        target = self.desktop / 'New workspace'
        target.mkdir()
        revision, _ = editor.load_source(self.source)
        result = editor.save_file(self.source, revision, {}, {'mode':'custom', 'workspace': str(target), 'location':'pi', 'name':'Review.JSONL'})
        output = Path(result['path'])
        self.assertEqual(output.parent, editor.ROOT / ('--' + str(target)[int(str(target).startswith('/')):].replace('\\', '-').replace('/', '-').replace(':', '-') + '--'))
        self.assertEqual(output.name, 'Review.jsonl')
        self.assertEqual(json.loads(output.read_bytes().splitlines()[0])['cwd'], str(target))
        self.assertTrue(result['in_pi_directory'])

    def test_custom_save_to_external_folder_does_not_use_it_as_workspace(self):
        output = self.desktop / 'Exports'
        output.mkdir()
        revision, _ = editor.load_source(self.source)
        result = editor.save_file(self.source, revision, {}, {'mode':'custom', 'workspace':str(self.workspace), 'location':'folder', 'folder':str(output)})
        self.assertEqual(Path(result['path']), output / '会话_edited.jsonl')
        self.assertFalse(result['in_pi_directory'])
        self.assertEqual(json.loads(Path(result['path']).read_bytes().splitlines()[0])['cwd'], str(self.workspace))

    def test_custom_save_requires_existing_workspace_and_plain_filename(self):
        revision, _ = editor.load_source(self.source)
        options = {'mode':'custom', 'location':'pi', 'name':'test'}
        with self.assertRaises(ValueError):
            editor.save_file(self.source, revision, {}, options)
        for name in ['../outside', 'CON', 'a/b', '.jsonl']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                editor.save_file(self.source, revision, {}, {**options, 'workspace':str(self.workspace), 'name':name})
        self.assertFalse(editor.ROOT.exists())

    def test_outdated_source_is_rejected(self):
        revision, _ = editor.load_source(self.source)
        self.source.write_bytes(self.original + b'\r\n')
        with self.assertRaisesRegex(ValueError, '已变化'):
            editor.save_file(self.source, revision, {}, {'mode':'quick'})
        self.assertCountEqual(self.desktop.iterdir(), [self.source, self.workspace])

    def test_invalid_parent_does_not_create_copy(self):
        revision, _ = editor.load_source(self.source)
        edited = json.loads(self.body)
        edited['parentId'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'parentId'):
            editor.save_file(self.source, revision, {'1': json.dumps(edited)}, {'mode':'quick'})
        self.assertCountEqual(self.desktop.iterdir(), [self.source, self.workspace])

    def test_split_includes_unsaved_edits_and_merge_remaps_references(self):
        self.source.write_bytes(self.original + b'\n' + b'{"type":"context_edit","id":"edit","parentId":"turn1","targetId":"turn1","replacement":{"content":"override"}}\n')
        revision, _ = editor.load_source(self.source)
        edited = json.loads(self.body)
        edited['message']['content'] = 'edited before split'
        split = editor.split_file(self.source, revision, {'1': json.dumps(edited)}, 1, 2)['path']
        merged = editor.merge_files(self.source, split)['path']
        lines = [json.loads(line) for line in Path(merged).read_text(encoding='utf-8').splitlines() if line.strip()]
        self.assertEqual(lines[-2]['message']['content'], 'edited before split')
        self.assertEqual(lines[-2]['parentId'], 'edit')
        self.assertEqual(lines[-1]['targetId'], lines[-2]['id'])
        self.assertEqual(lines[-1]['parentId'], lines[-2]['id'])


if __name__ == '__main__':
    unittest.main()
