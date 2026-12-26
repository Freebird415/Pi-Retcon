import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import session_editor as editor


class SessionExportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.desktop = Path(temp.name)
        self.enterContext(patch.object(editor, 'desktop_dir', return_value=self.desktop, create=True))
        self.source = self.desktop / '会话.jsonl'
        self.header = b'{ "type": "session", "version": 3, "id": "sample" }\r\n'
        self.body = b'{"type":"message","id":"turn1","parentId":null,"message":{"role":"user","content":"original"}}'
        self.original = self.header + b'\r\n' + self.body
        self.source.write_bytes(self.original)

    def test_save_creates_versioned_copies_and_preserves_unedited_bytes(self):
        revision, _ = editor.load_source(self.source)
        edited = json.loads(self.body)
        edited['message']['content'] = '新内容'
        draft = {'1': json.dumps(edited)}
        first = Path(editor.save_file(self.source, revision, draft)['path'])
        second = Path(editor.save_file(self.source, revision, draft)['path'])
        self.assertEqual(first.parent, self.desktop)
        self.assertNotEqual(first, second)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(first.read_bytes(), self.header + b'\r\n' + editor.dump_entry(edited).encode())

    def test_outdated_source_is_rejected(self):
        revision, _ = editor.load_source(self.source)
        self.source.write_bytes(self.original + b'\r\n')
        with self.assertRaisesRegex(ValueError, '已变化'):
            editor.save_file(self.source, revision, {})
        self.assertEqual(list(self.desktop.iterdir()), [self.source])

    def test_invalid_parent_does_not_create_copy(self):
        revision, _ = editor.load_source(self.source)
        edited = json.loads(self.body)
        edited['parentId'] = 'missing'
        with self.assertRaisesRegex(ValueError, 'parentId'):
            editor.save_file(self.source, revision, {'1': json.dumps(edited)})
        self.assertEqual(list(self.desktop.iterdir()), [self.source])

    def test_split_includes_unsaved_edits_and_merge_remaps_references(self):
        self.source.write_bytes(self.original + b'\n' + b'{"type":"context_edit","id":"edit","parentId":"turn1","targetId":"turn1","replacement":"override"}\n')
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
