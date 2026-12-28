import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pi_retcon import server


def entry(id, parent=None, type='message', **fields):
    if type == 'message' and 'message' not in fields:
        fields['message'] = {'role': 'user', 'content': id}
    return {'type': type, 'id': id, 'parentId': parent, **fields}


def assistant(id, parent, blocks, provider='deepseek', api='openai-completions'):
    return entry(id, parent, message={'role': 'assistant', 'content': blocks,
                                     'api': api, 'provider': provider, 'model': 'deepseek-v4-flash' if provider == 'deepseek' else 'fixture-model'})


class DraftExportTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(temp).resolve()
        self.source = self.folder / 'source.jsonl'
        self.header = {'type': 'session', 'version': 3, 'id': 'original', 'cwd': str(self.folder)}
        self.enterContext(patch.object(server, 'desktop_dir', return_value=self.folder))

    def build(self, *rows):
        self.source.write_text(''.join(json.dumps(row) + '\n' if isinstance(row, dict) else row + '\n'
                                       for row in (self.header, *rows)), encoding='utf-8')
        self.revision, _ = server.load_source(self.source)
        self.original = self.source.read_bytes()

    def report(self, changes=None, **options):
        return server.inspect_file(self.source, self.revision, changes or {}, **options)

    def save(self, changes=None, **options):
        result = server.save_file(self.source, self.revision, changes or {}, {'mode': 'quick'}, **options)
        self.assertEqual(self.source.read_bytes(), self.original)
        return [json.loads(line) for line in Path(result['path']).read_bytes().splitlines() if line.strip()]

    def codes(self, report):
        return {item['code'] for item in report['findings']}

    def test_removing_two_ancestors_relinks_both_branches_without_rewriting_siblings(self):
        self.build(entry('a'), entry('x', 'a'), entry('y', 'x'), entry('b', 'y'),
                   entry('c', 'y'), entry('d', 'c'))
        report = self.report(removed=[2, 3])
        self.assertEqual(report['active'], [1, 5, 6])
        self.assertEqual(report['relinked'], 2)
        rows = self.save(removed=[2, 3])[1:]
        self.assertEqual([(r['id'], r['parentId']) for r in rows], [('a', None), ('b', 'a'), ('c', 'a'), ('d', 'c')])

    def test_branch_copy_stops_at_selected_record_and_preserves_other_file(self):
        self.build(entry('common'), entry('left', 'common'), entry('left-next', 'left'), entry('right', 'common'))
        report = self.report(leaf=2)
        self.assertEqual(report['active'], [1, 2])
        rows = self.save(leaf=2)[1:]
        self.assertEqual([r['id'] for r in rows], ['common', 'left'])

    def test_split_range_follows_selected_branch_not_physical_suffix(self):
        self.build(entry('common'), entry('left', 'common'), entry('left-next', 'left'), entry('right', 'common'))
        result = server.split_file(self.source, self.revision, {}, 1, 4, branch=4)
        rows = [json.loads(line) for line in Path(result['path']).read_bytes().splitlines()]
        self.assertEqual([r['id'] for r in rows[1:]], ['common', 'right'])

    def test_last_record_deletion_warns_if_resume_moves_to_other_branch(self):
        self.build(entry('root'), entry('left', 'root'), entry('right', 'root'))
        report = self.report(removed=[3])
        self.assertIn('resume_branch_changed', self.codes(report))
        self.assertEqual(report['active'], [1, 2])
        with self.assertRaisesRegex(ValueError, '确认'):
            self.save(removed=[3])
        self.assertEqual(self.save(removed=[3], acknowledged=True)[-1]['id'], 'left')

    def test_live_compaction_reference_does_not_silently_retarget(self):
        self.build(entry('a'), entry('b', 'a'), entry('summary', 'b', 'compaction', firstKeptEntryId='a', summary='fixture'))
        report = self.report(removed=[1])
        self.assertIn('invalid_compaction_anchor', self.codes(report))
        with self.assertRaisesRegex(ValueError, 'firstKeptEntryId'):
            self.save(removed=[1], acknowledged=True)
        self.assertEqual([row['id'] for row in self.save(removed=[1, 3], acknowledged=True)[1:]], ['b'])

    def test_compaction_self_anchor_is_valid_and_older_edits_get_a_visibility_note(self):
        self.build(entry('a'), entry('checkpoint', 'a', 'compaction', firstKeptEntryId='checkpoint', summary='fixture'),
                   entry('b', 'checkpoint'))
        report = self.report({'1': json.dumps(entry('a', message={'role': 'user', 'content': 'changed'}))})
        self.assertIn('compacted_edit', self.codes(report))
        self.assertNotIn('invalid_compaction_anchor', self.codes(report))
        self.save({'1': json.dumps(entry('a', message={'role': 'user', 'content': 'changed'}))})

    def test_deleted_record_is_not_parsed_and_header_remains_required(self):
        self.build(entry('a'), '{ invalid', entry('b', 'a'))
        self.assertIn('invalid_json', self.codes(self.report()))
        self.assertEqual([r['id'] for r in self.save(removed=[2])[1:]], ['a', 'b'])
        with self.assertRaisesRegex(ValueError, '会话头'):
            self.save(removed=[0, 2], acknowledged=True)

    def test_unsupported_future_format_refuses_to_write(self):
        self.header['version'] = 999
        self.build(entry('a'))
        self.assertIn('unsupported_version', self.codes(self.report()))
        with self.assertRaisesRegex(ValueError, '版本'):
            self.save()

    def test_prompt_and_effective_thinking_change_are_reported_only_when_relevant(self):
        self.build(entry('level1', type='thinking_level_change', thinkingLevel='medium'),
                   entry('a', 'level1'), entry('level2', 'a', 'thinking_level_change', thinkingLevel='high'))
        report = self.report(removed=[3])
        self.assertEqual(report['settings']['original']['thinking'], 'high')
        self.assertEqual(report['settings']['draft']['thinking'], 'medium')
        self.assertIn('settings_changed', self.codes(report))

    def test_shortening_reasoning_only_row_can_drop_empty_assistant_and_relink(self):
        a = assistant('a', 'u', [{'type': 'thinking', 'thinking': 'synthetic analysis'}])
        self.build(entry('u'), a, entry('next', 'a'))
        a['message']['content'] = []
        report = self.report({'2': json.dumps(a)}, tools='off')
        self.assertEqual(report['normalized'], [2])
        rows = self.save({'2': json.dumps(a)}, tools='off')[1:]
        self.assertEqual([(r['id'], r['parentId']) for r in rows], [('u', None), ('next', 'u')])

    def test_unpaired_tool_result_is_a_replay_warning_not_silent_auto_repair(self):
        call = assistant('call', 'user', [{'type': 'toolCall', 'name': 'demo', 'id': 'tool-id', 'arguments': {}}])
        result = entry('result', 'call', message={'role': 'toolResult', 'toolCallId': 'tool-id', 'toolName': 'demo', 'content': [{'type': 'text', 'text': 'fixture'}]})
        self.build(entry('user'), call, result)
        report = self.report(removed=[2])
        self.assertTrue(any(item['severity'] == 'warning' for item in report['findings']))
        with self.assertRaisesRegex(ValueError, '确认'):
            self.save(removed=[2])
        self.assertEqual(self.save(removed=[2], acknowledged=True)[-1]['message']['toolCallId'], 'tool-id')


    def test_header_version_cannot_be_removed_or_changed_to_migrate(self):
        self.build(entry('a'), entry('b', 'a'))
        without_version = {key: value for key, value in self.header.items() if key != 'version'}
        for header in (without_version, {**self.header, 'version': 1}):
            with self.subTest(header=header):
                report = self.report({'0': json.dumps(header)})
                self.assertIn('version_changed', self.codes(report))
                self.assertTrue(any(item['severity'] == 'error' and item['code'] == 'version_changed'
                                    for item in report['findings']))
                with self.assertRaisesRegex(ValueError, '版本'):
                    self.save({'0': json.dumps(header)})

    def test_split_preflight_and_export_agree_on_the_selected_branch(self):
        self.build(entry('common'), entry('left', 'common'), entry('right', 'common'))
        report = self.report(span=(1, 3))
        self.assertEqual(report['active'], [1, 3])
        result = server.split_file(self.source, self.revision, {}, 1, 3)
        rows = [json.loads(line) for line in Path(result['path']).read_bytes().splitlines()]
        self.assertEqual([row['id'] for row in rows[1:]], ['common', 'right'])

    def test_malformed_context_edit_replacement_is_an_error_even_when_present_on_disk(self):
        self.build(entry('a'), entry('edit', 'a', 'context_edit', targetId='a', replacement=7))
        report = self.report()
        item = next(item for item in report['findings'] if item['code'] == 'invalid_context_replacement')
        self.assertEqual(item['severity'], 'error')
        with self.assertRaisesRegex(ValueError, 'replacement'):
            self.save(acknowledged=True)

    def test_relinking_preserves_untouched_numeric_tokens(self):
        rows = [self.header, entry('a')]
        self.source.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
        raw = b'{"type":"custom","id":"b","parentId":"a","payload":{"neg":-0,"big":9007199254740993}}\r\n'
        self.source.write_bytes(self.source.read_bytes() + raw)
        self.original = self.source.read_bytes()
        self.revision, _ = server.load_source(self.source)
        result = server.save_file(self.source, self.revision, {}, {'mode': 'quick'}, removed=[1])
        output = Path(result['path']).read_bytes()
        self.assertIn(b'"payload":{"neg":-0,"big":9007199254740993}', output)
        self.assertIn(b'"parentId":null', output.splitlines()[1])
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_compacted_edits_do_not_warn_but_stored_opaque_changes_do(self):
        record = assistant('a', 'u', [{'type': 'thinking', 'thinking': 'synthetic', 'thinkingSignature': 'synthetic-sig'},
                                      {'type': 'text', 'text': 'reply'}], provider='anthropic', api='anthropic-messages')
        self.build(entry('u'), record,
                   entry('checkpoint', 'a', 'compaction', firstKeptEntryId='checkpoint', summary='fixture'),
                   entry('next', 'checkpoint'))
        changed = json.loads(json.dumps(record))
        changed['message']['content'][0]['thinking'] = 'local edit'
        report = self.report({'2': json.dumps(changed)})
        self.assertNotIn('anthropic_thinking_changed', self.codes(report))
        self.assertNotIn('replay_metadata_changed', self.codes(report))
        self.assertIn('compacted_edit', self.codes(report))
        signed = json.loads(json.dumps(record))
        signed['message']['content'][0]['thinkingSignature'] = 'changed-sig'
        report = self.report({'2': json.dumps(signed)})
        self.assertIn('stored_replay_metadata_changed', self.codes(report))

    def test_context_edit_changes_effective_context_even_when_raw_message_is_untouched(self):
        record = assistant('a', 'u', [{'type': 'thinking', 'thinking': 'synthetic', 'thinkingSignature': 'synthetic-sig'},
                                      {'type': 'text', 'text': 'reply'}], provider='anthropic', api='anthropic-messages')
        self.build(entry('u'), record,
                   entry('edit', 'a', 'context_edit', targetId='a', replacement={'content': 'safe override'}),
                   entry('next', 'edit'))
        report = self.report(removed=[3])
        self.assertIn('anthropic_thinking_changed', self.codes(report))
        self.assertTrue(any(item['severity'] == 'warning' and item['index'] == 2 for item in report['findings']))
        with self.assertRaisesRegex(ValueError, '确认'):
            self.save(removed=[3])
        rows = self.save(removed=[3], acknowledged=True)
        self.assertEqual(rows[2]['message']['content'][0]['thinking'], 'synthetic')

    def test_merged_copy_surfaces_new_tool_warning_and_requires_acknowledgement(self):
        def write(name):
            path = self.folder / name
            rows = [self.header,
                    entry('u'),
                    assistant('a', 'u', [{'type': 'toolCall', 'name': 'demo', 'id': 'shared-tool',
                                          'arguments': {'value': 9007199254740993}}]),
                    entry('result', 'a', message={'role': 'toolResult', 'toolCallId': 'shared-tool',
                                                  'toolName': 'demo', 'content': [{'type': 'text', 'text': 'ok'}]})]
            self.header = {**self.header, 'id': name}
            rows[0] = self.header
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
            return path
        first, second = write('first.jsonl'), write('second.jsonl')
        report = server.inspect_merge(first, second)
        self.assertIn('tool_call_id_duplicate', {item['code'] for item in report['findings']})
        self.assertTrue(all(item['severity'] != 'error' for item in report['findings']))
        with self.assertRaisesRegex(ValueError, '确认'):
            server.merge_files(first, second)
        merged = Path(server.merge_files(first, second, acknowledged=True)['path'])
        self.assertIn(b'9007199254740993', merged.read_bytes())

    def test_preflight_and_save_enforce_output_size_before_creating_a_file(self):
        self.build(entry('a'))
        original_size = len(self.source.read_bytes())
        with patch.object(server, 'MAX_BYTES', original_size + 8):
            big = json.dumps(entry('a', message={'role': 'user', 'content': 'x' * 100}))
            report = self.report({'1': big})
            self.assertIn('output_too_large', self.codes(report))
            with self.assertRaisesRegex(ValueError, '64 MiB'):
                self.save({'1': big}, acknowledged=True)
            # The same small source passes preflight unchanged, but the generated
            # UUID can still push the actual exported header over the limit.
            self.assertEqual(self.codes(self.report()), set())
            with self.assertRaisesRegex(ValueError, '64 MiB'):
                server.save_file(self.source, self.revision, {}, {'mode': 'quick'})
            self.assertEqual([item.name for item in self.folder.iterdir()], ['source.jsonl'])


    def test_very_large_integer_literal_is_not_rejected(self):
        huge = '9' * 5000
        raw = ('{"type":"custom","id":"a","parentId":null,"payload":' + huge + '}\n')
        self.source.write_text(json.dumps(self.header) + '\n' + raw, encoding='utf-8')
        self.revision, _ = server.load_source(self.source)
        report = server.inspect_file(self.source, self.revision, {})
        self.assertNotIn('invalid_json', self.codes(report))

    def test_lone_surrogate_in_draft_is_a_localized_error(self):
        self.build(entry('a'))
        # Simulate a caller passing a draft string that actually contains a lone surrogate.
        raw = '{"type":"message","id":"a","parentId":null,"message":{"role":"user","content":"\ud800"}}'
        with self.assertRaises(server.EditorError) as caught:
            self.report({'1': raw})
        self.assertIn('UTF-8', str(caught.exception))
        self.assertIn('UTF-8', caught.exception.en)

    def test_export_copy_skips_directory_with_the_same_filename(self):
        self.build(entry('a'))
        collision = self.folder / 'source_edited.jsonl'
        collision.mkdir()
        result = server.save_file(self.source, self.revision, {}, {'mode': 'quick'})
        self.assertEqual(Path(result['path']).name, 'source_edited (2).jsonl')
        self.assertTrue(collision.is_dir())


if __name__ == '__main__':
    unittest.main()
