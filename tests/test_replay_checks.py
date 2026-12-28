import copy
import json
import unittest

from pi_retcon.replay_checks import replay_findings


HEADER = {'type': 'session', 'version': 3, 'id': 'synthetic'}
RESPONSES = {'api': 'openai-responses', 'provider': 'openai', 'model': 'sample'}
CODEX = {'api': 'openai-codex-responses', 'provider': 'openai-codex', 'model': 'sample'}
ANTHROPIC = {'api': 'anthropic-messages', 'provider': 'anthropic', 'model': 'sample'}
DEEPSEEK = {'api': 'openai-completions', 'provider': 'deepseek', 'model': 'deepseek-v4-pro'}
REASONING_ITEM = json.dumps({'type': 'reasoning', 'id': 'sample', 'summary': []})


def message(index, parent, role, content, **fields):
    return {'type': 'message', 'id': f'row-{index}',
            'parentId': None if parent is None else f'row-{parent}',
            'message': {'role': role, 'content': content, **fields}}


def text(value='synthetic reply', **fields):
    return {'type': 'text', 'text': value, **fields}


def thinking(value='synthetic summary', **fields):
    return {'type': 'thinking', 'thinking': value, **fields}


def call(call_id='sample-call', name='sample-tool', **fields):
    return {'type': 'toolCall', 'id': call_id, 'name': name, 'arguments': {}, **fields}


def result(index, parent, call_id='sample-call', name='sample-tool'):
    return message(index, parent, 'toolResult', [text()], toolCallId=call_id, toolName=name)


def assistant(index, parent, content, route=RESPONSES, stop='stop'):
    return message(index, parent, 'assistant', content, stopReason=stop, **route)


def session(*records):
    return [HEADER, message(1, None, 'user', 'synthetic prompt'), *records]


def projection(original):
    return {i: copy.deepcopy(entry) for i, entry in enumerate(original) if entry is not None}


def content(projected, index=2):
    return projected[index]['message']['content']


def codes(findings):
    return {(finding['index'], finding['code'], finding['severity']) for finding in findings}


class ReplayFindingsTest(unittest.TestCase):
    def test_responses_display_summary_only_has_stable_bilingual_note(self):
        for route in (RESPONSES, CODEX):
            with self.subTest(route=route):
                old = session(assistant(2, 1, [thinking(thinkingSignature=REASONING_ITEM), text()], route))
                draft = projection(old)
                content(draft)[0]['thinking'] = 'edited display summary'
                findings = replay_findings(old, draft, [1, 2])
                self.assertEqual(codes(findings), {(2, 'responses_summary_only', 'note')})
                self.assertEqual(set(findings[0]), {'severity', 'code', 'index', 'zh', 'en'})
                self.assertTrue(findings[0]['zh'].endswith('。'))
                self.assertTrue(findings[0]['en'].endswith('.'))
                self.assertNotIn('edited display summary', repr(findings))
                self.assertEqual(content(old)[0]['thinking'], 'synthetic summary')

    def test_adjacent_reply_changes_do_not_flag_unchanged_thinking_or_message_signature(self):
        for signature in (REASONING_ITEM, 'pre-existing malformed JSON'):
            with self.subTest(signature=signature):
                old = session(assistant(2, 1, [thinking(thinkingSignature=signature),
                                               text(textSignature='sample-message-id')]))
                draft = projection(old)
                content(draft)[1]['text'] = 'edited reply'
                content(draft).insert(0, text('additional reply block'))
                self.assertEqual(replay_findings(old, draft, [1, 2]), [])

    def test_mixed_array_omission_matches_unchanged_blocks_without_array_positions(self):
        old = session(assistant(2, 1, [thinking('first', thinkingSignature=REASONING_ITEM), text(),
                                      thinking('second', thinkingSignature=REASONING_ITEM)]))
        draft = projection(old)
        content(draft).pop(0)
        self.assertEqual(replay_findings(old, draft, [1, 2]), [])
        content(draft)[1]['thinkingSignature'] = 'not JSON'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])), {
            (2, 'thinking_changed', 'warning'), (2, 'replay_metadata_changed', 'warning'),
            (2, 'responses_reasoning_item_invalid', 'warning'),
        })

    def test_new_and_changed_opaque_replay_fields_warn_without_disclosing_data(self):
        for old_blocks in ([text()], [text(), thinking(thinkingSignature=REASONING_ITEM)]):
            with self.subTest(old_blocks=old_blocks):
                old = session(assistant(2, 1, old_blocks))
                draft = projection(old)
                new_signature = json.dumps({'type': 'reasoning', 'id': 'different-item', 'summary': []})
                draft[2]['message']['content'] = [text(), thinking(thinkingSignature=new_signature)]
                findings = replay_findings(old, draft, [1, 2])
                self.assertIn((2, 'replay_metadata_changed', 'warning'), codes(findings))
                self.assertNotIn('different-item', repr(findings))
                self.assertEqual(content(draft)[1]['thinkingSignature'], new_signature)

    def test_non_item_json_in_new_responses_signature_is_diagnosed(self):
        old = session(assistant(2, 1, [text()]))
        for not_item in ('[]', '{"type":"text","id":"sample"}', '{"id":NaN}', 7):
            with self.subTest(not_item=not_item):
                draft = projection(old)
                content(draft).insert(0, thinking(thinkingSignature=not_item))
                self.assertIn((2, 'responses_reasoning_item_invalid', 'warning'),
                              codes(replay_findings(old, draft, [1, 2])))

    def test_responses_omission_warns_for_incomplete_or_tool_related_turn(self):
        incomplete = session(assistant(2, 1, [thinking(thinkingSignature=REASONING_ITEM), text()], stop='length'))
        tool_turn = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2),
                            assistant(4, 3, [thinking(thinkingSignature=REASONING_ITEM), text()]))
        for old, index in ((incomplete, 2), (tool_turn, 4)):
            with self.subTest(index=index):
                draft = projection(old)
                content(draft, index).pop(0)
                self.assertEqual(codes(replay_findings(old, draft, list(range(1, len(old))))),
                                 {(index, 'thinking_changed', 'warning')})

    def test_tool_chain_in_an_earlier_turn_does_not_taint_pure_text_omission(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2), assistant(4, 3, [text()]),
                      message(5, 4, 'user', 'another prompt'),
                      assistant(6, 5, [thinking(thinkingSignature=REASONING_ITEM), text()]))
        draft = projection(old)
        content(draft, 6).pop(0)
        self.assertEqual(replay_findings(old, draft, [1, 2, 3, 4, 5, 6]), [])

    def test_anthropic_warns_about_signed_text_edits_and_thinking_omissions(self):
        old = session(assistant(2, 1, [thinking(thinkingSignature='synthetic-signature'),
                                      text(signature='synthetic-text-signature')], ANTHROPIC))
        draft = projection(old)
        content(draft)[1]['text'] = 'edited text'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])),
                         {(2, 'anthropic_signed_text_changed', 'warning')})
        content(draft).pop(0)
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])), {
            (2, 'anthropic_signed_text_changed', 'warning'), (2, 'anthropic_thinking_changed', 'warning'),
        })

    def test_deepseek_v4_historical_omission_depends_on_next_request_tools(self):
        old = session(assistant(2, 1, [thinking(), text()], DEEPSEEK),
                      message(3, 2, 'user', 'synthetic follow-up'), assistant(4, 3, [text()], DEEPSEEK))
        draft = projection(old)
        content(draft).pop(0)
        self.assertEqual(replay_findings(old, draft, [1, 2, 3, 4], tools='off'), [])
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3, 4], tools='on')),
                         {(2, 'deepseek_v4_reasoning_tools', 'warning')})
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3, 4])),
                         {(2, 'deepseek_v4_reasoning_tools_unknown', 'warning')})
        self.assertEqual(replay_findings(old, projection(old), [1, 2, 3, 4], tools='on'), [])

    def test_deepseek_tools_off_ignores_plaintext_changes_without_a_completed_reply(self):
        old = session(assistant(2, 1, [thinking()], DEEPSEEK, 'length'),
                      message(3, 2, 'user', 'synthetic follow-up'))
        draft = projection(old)
        content(draft)[0]['thinking'] = 'synthetic edit'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3], tools='off')),
                         {(2, 'deepseek_v4_plaintext_not_replayed', 'note')})
        content(draft).clear()
        self.assertEqual(replay_findings(old, draft, [1, 2, 3], tools='off'), [])
        del draft[2]
        draft[3]['parentId'] = 'row-1'
        self.assertEqual(replay_findings(old, draft, [1, 3], tools='off'), [])
        self.assertEqual(codes(replay_findings(old, draft, [1, 3], tools='on')),
                         {(2, 'deepseek_v4_reasoning_tools', 'warning')})

    def test_deepseek_tools_off_does_not_cover_other_providers_opaque_data_or_tool_turns(self):
        gateway = session(assistant(2, 1, [thinking(), text()], {**DEEPSEEK, 'provider': 'sample-gateway'}))
        opaque = session(assistant(2, 1, [thinking(thinkingSignature='synthetic opaque value'), text()], DEEPSEEK))
        tool_turn = session(assistant(2, 1, [call()], DEEPSEEK, 'toolUse'), result(3, 2),
                            assistant(4, 3, [thinking(), text()], DEEPSEEK))
        for old, index in ((gateway, 2), (opaque, 2), (tool_turn, 4)):
            with self.subTest(old=old):
                draft = projection(old)
                content(draft, index).pop(0)
                self.assertEqual(codes(replay_findings(old, draft, list(range(1, len(old))), tools='off')),
                                 {(index, 'thinking_changed', 'warning')})

    def test_removed_reasoning_only_row_requires_an_affected_surviving_turn(self):
        for route, signature, expected in (
            (RESPONSES, REASONING_ITEM, set()),
            (ANTHROPIC, 'sample-signature', {(2, 'anthropic_thinking_changed', 'warning')}),
            (DEEPSEEK, None, {(2, 'deepseek_v4_reasoning_tools', 'warning')}),
        ):
            with self.subTest(route=route):
                old = session(assistant(2, 1, [thinking(thinkingSignature=signature)], route),
                              assistant(3, 2, [text()], route), message(4, 3, 'user', 'another prompt'),
                              assistant(5, 4, [text()], route))
                draft = projection(old)
                del draft[2]
                draft[3]['parentId'] = 'row-1'
                self.assertEqual(codes(replay_findings(old, draft, [1, 3, 4, 5], 'on')), expected)
                del draft[1], draft[3]
                draft[4]['parentId'] = None
                self.assertEqual(replay_findings(old, draft, [4, 5], 'on'), [])

    def test_final_reasoning_row_omission_checks_its_surviving_user_parent_only(self):
        old = session(assistant(2, 1, [thinking()], DEEPSEEK, 'length'))
        draft = projection(old)
        del draft[2]
        self.assertEqual(replay_findings(old, draft, [1], tools='off'), [])
        self.assertEqual(codes(replay_findings(old, draft, [1], tools='on')),
                         {(2, 'deepseek_v4_reasoning_tools', 'warning')})
        old.append(assistant(3, 1, [text()], DEEPSEEK))
        draft[3] = old[3]
        self.assertEqual(replay_findings(old, draft, [1, 3], tools='on'), [])

    def test_many_removed_reasoning_rows_in_one_turn(self):
        size = 2000
        old = session(*(assistant(i, i - 1, [thinking()], DEEPSEEK, 'length')
                        for i in range(2, size + 2)))
        draft = {0: old[0], 1: old[1]}
        self.assertEqual(replay_findings(old, draft, [1], tools='off'), [])
        findings = replay_findings(old, draft, [1], tools='on')
        self.assertEqual(len(findings), size)
        self.assertEqual((findings[0]['index'], findings[-1]['index']), (2, size + 1))

    def test_deleted_reply_and_off_branch_edits_do_not_flag_an_unaffected_turn(self):
        old = session(assistant(2, 1, [thinking(), text()], ANTHROPIC),
                      assistant(3, 1, [text()], ANTHROPIC), message(4, 3, 'user', 'another prompt'))
        draft = projection(old)
        content(draft, 2).pop(0)
        self.assertEqual(replay_findings(old, draft, [1, 3, 4]), [])
        del draft[3]
        draft[4]['parentId'] = 'row-1'
        self.assertEqual(replay_findings(old, draft, [1, 4]), [])

    def test_stored_replay_identity_change_does_not_claim_next_model(self):
        old = session(assistant(2, 1, [thinking(thinkingSignature=REASONING_ITEM), text()]))
        draft = projection(old)
        draft[2]['message']['model'] = 'other-synthetic-model'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])),
                         {(2, 'assistant_replay_identity_changed', 'warning')})

    def test_tool_pair_id_edit_warns_for_new_dangling_and_outstanding_issues(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2))
        draft = projection(old)
        draft[3]['message']['toolCallId'] = 'different-call'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3])), {
            (2, 'tool_result_outstanding', 'warning'), (3, 'tool_result_dangling', 'warning'),
        })

    def test_tool_result_truncation_warns_but_never_warns_for_unchanged_outstanding_call(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2))
        draft = projection(old)
        del draft[3]
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])),
                         {(2, 'tool_result_outstanding', 'warning')})
        self.assertEqual(replay_findings(old[:-1], draft, [1, 2]), [])

    def test_results_do_not_match_sibling_branches_or_cross_user_turns(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2),
                      message(4, 1, 'user', 'sibling user prompt'), result(5, 4))
        draft = projection(old)
        self.assertEqual(replay_findings(old, draft, [1, 4, 5]), [])  # Existing dangling result.
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])),
                         {(2, 'tool_result_outstanding', 'warning')})  # The result at 3 shares ancestry.
        without_result = [*old[:3], None, *old[4:]]
        self.assertEqual(replay_findings(without_result, projection(without_result), [1, 2]), [])
        draft[4]['parentId'] = 'row-2'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 4, 5])),
                         {(2, 'tool_result_missing', 'warning')})

    def test_duplicate_and_missing_tool_ids_are_edit_relative(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2), result(4, 3, 'already-dangling'))
        draft = projection(old)
        content(draft).extend([call(), call('')])
        draft[4]['message']['toolCallId'] = 'sample-call'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3, 4])), {
            (2, 'tool_call_id_duplicate', 'warning'), (2, 'tool_call_id_missing', 'warning'),
            (4, 'tool_result_duplicate', 'warning'),
        })
        draft[4]['message']['toolCallId'] = None
        self.assertIn((4, 'tool_result_id_missing', 'warning'), codes(replay_findings(old, draft, [1, 2, 3, 4])))

    def test_edited_call_with_previous_result_and_name_mismatch(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'), result(3, 2))
        draft = projection(old)
        content(draft)[0]['arguments']['synthetic'] = True
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3])),
                         {(2, 'tool_call_changed_with_old_result', 'warning')})
        self.assertEqual(content(old)[0]['arguments'], {})
        content(draft)[0]['name'] = 'other-tool'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 3])), {
            (2, 'tool_call_changed_with_old_result', 'warning'), (3, 'tool_pair_name_mismatch', 'warning'),
        })

    def test_removal_does_not_silently_reassociate_a_recorded_tool_result(self):
        old = session(assistant(2, 1, [call()], stop='toolUse'),
                      assistant(3, 2, [{**call(), 'arguments': {'synthetic': True}}], stop='toolUse'),
                      result(4, 3))
        draft = projection(old)
        del draft[3]
        draft[4]['parentId'] = 'row-2'
        self.assertEqual(codes(replay_findings(old, draft, [1, 2, 4])),
                         {(4, 'tool_result_reassociated', 'warning')})

    def test_malformed_original_is_not_reconstructed(self):
        old = session(None)
        draft = projection(old)
        draft[2] = assistant(2, 1, [thinking(thinkingSignature=REASONING_ITEM), text()])
        self.assertEqual(codes(replay_findings(old, draft, [1, 2])), {
            (2, 'replay_metadata_changed', 'warning'), (2, 'thinking_changed', 'warning'),
        })
        self.assertIsNone(old[2])


if __name__ == '__main__':
    unittest.main()
