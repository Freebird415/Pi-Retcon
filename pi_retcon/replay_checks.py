"""Offline, edit-relative diagnostics for one projected Pi replay branch."""
import json
from collections import Counter, defaultdict, deque
from collections.abc import Mapping, Sequence


RESPONSES_APIS = ('openai-responses', 'openai-codex-responses', 'azure-openai-responses')
TOOL_BLOCKS = ('toolCall', 'toolUse')
OPAQUE_FIELDS = ('thinkingSignature', 'textSignature', 'thoughtSignature',
                 'signature', 'redacted', 'encrypted_content', 'encryptedContent')
REASONS = {
    'responses_summary_only': ('note',
        '仅修改了 Responses 推理的显示摘要，原有回放数据未变。',
        'Only the displayed Responses thinking summary changed; the stored replay item is unchanged.'),
    'responses_reasoning_item_invalid': ('warning',
        '新增或修改的 Responses 推理回放数据不是有效的推理项 JSON。',
        'The added or changed Responses replay data is not valid reasoning-item JSON.'),
    'replay_metadata_changed': ('warning',
        '不透明回放数据已修改、添加或移除，无法离线确认提供商是否接受。',
        'Opaque replay data was changed, added or removed; provider acceptance cannot be verified offline.'),
    'stored_replay_metadata_changed': ('warning',
        '这条记录当前不在生效的上下文中，但存储的不透明回放数据已改变；切回该分支或受上下文改写影响时可能无法回放。',
        'This record is outside the effective context, but its stored opaque replay data changed; it may fail to replay if restored or exposed by a context edit.'),
    'assistant_replay_identity_changed': ('warning',
        '带有推理、工具调用或回放数据的助手消息更改了原始模型、提供商或 API 标识。',
        'The stored model, provider or API changed on an assistant message with thinking, tool calls or replay data.'),
    'anthropic_signed_text_changed': ('warning',
        'Anthropic 助手消息的带签名文本已更改，回放可能不接受。',
        'Signed Anthropic assistant text changed and may not be accepted on replay.'),
    'signed_text_changed': ('warning',
        '带签名的助手文本已更改，无法离线确认是否仍可回放。',
        'Signed assistant text changed and its replay compatibility cannot be verified offline.'),
    'anthropic_thinking_changed': ('warning',
        'Anthropic 推理块已更改或移除，回放可能需要原样保留其文本及签名。',
        'Anthropic thinking changed or was removed; replay may require the original blocks and signatures.'),
    'deepseek_v4_reasoning_tools': ('warning',
        '下次请求带有工具时，DeepSeek V4 要求原样传递历史推理，更改或遗漏可能导致 HTTP 400。',
        'With tools on the next request, DeepSeek V4 requires original historical reasoning; edits or omissions can cause HTTP 400.'),
    'deepseek_v4_reasoning_tools_unknown': ('warning',
        '下次请求是否带有工具未知；DeepSeek V4 在带有工具时仍要求原样传递历史推理。',
        'Tools on the next request are unknown; DeepSeek V4 requires original historical reasoning when tools are sent.'),
    'deepseek_v4_plaintext_not_replayed': ('note',
        '下次请求不带工具，DeepSeek V4 会忽略历史纯文本推理的修改。',
        'DeepSeek V4 ignores changes to historical plaintext thinking when the next request has no tools.'),
    'thinking_changed': ('warning',
        '推理块已更改或移除，无法离线确认这段历史能否回放。',
        'Thinking changed or was removed; this history cannot be confirmed replayable offline.'),
    'tool_call_id_missing': ('warning',
        '回放中的工具调用没有可用的标识，无法与工具结果配对。',
        'A replayed tool call lacks a usable ID to pair it with a result.'),
    'tool_result_id_missing': ('warning',
        '回放中的工具结果没有可用的调用标识。',
        'A replayed tool result lacks a usable call ID.'),
    'tool_call_id_duplicate': ('warning',
        '同一回放分支重复使用了工具调用标识，结果可能无法正确配对。',
        'A tool call ID is reused on this replay branch, which may make result pairing ambiguous.'),
    'tool_result_duplicate': ('warning',
        '同一批工具结果重复使用了调用标识。',
        'A tool call ID is repeated in the same batch of replayed results.'),
    'tool_result_dangling': ('warning',
        '回放中的工具结果没有对应的待处理调用。',
        'A replayed tool result has no matching pending call.'),
    'tool_result_missing': ('warning',
        '回放进入下一条消息前，工具调用缺少对应结果。',
        'A replayed tool call has no matching result before the next message.'),
    'tool_result_outstanding': ('warning',
        '回放分支在工具调用得到对应结果之前结束。',
        'The replay branch ends before a tool call receives its matching result.'),
    'tool_pair_name_mismatch': ('warning',
        '配对的工具调用和结果使用了不同的工具名称。',
        'A paired tool call and result have different tool names.'),
    'tool_call_changed_with_old_result': ('warning',
        '工具调用已更改，但仍使用原调用记录的结果。',
        'A tool call changed but still uses the result recorded for the original call.'),
    'tool_result_reassociated': ('warning',
        '未修改的工具结果现在与另一条调用记录配对。',
        'An unchanged tool result now pairs with a different recorded call.'),
}


def _message(entry, role=None):
    if isinstance(entry, dict) and entry.get('type') == 'message':
        message = entry.get('message')
        if isinstance(message, dict) and (role is None or message.get('role') == role):
            return message
    return {}


def _blocks(message):
    content = message.get('content')
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def _thinking(message):
    return [block for block in _blocks(message) if block.get('type') == 'thinking']


def _calls(message):
    return [block for block in _blocks(message) if block.get('type') in TOOL_BLOCKS]


def _opaque(block):
    return {key: block[key] for key in OPAQUE_FIELDS if key in block}


def _metadata(message, *, thinking):
    return ([_opaque(message)] if not thinking and _opaque(message) else []) + [
        (block.get('type'), fields) for block in _blocks(message)
        if (block.get('type') == 'thinking') == thinking and (fields := _opaque(block))
    ]


def _route(message):
    return tuple(message.get(key) for key in ('api', 'provider', 'model'))


def _is_anthropic(message):
    api, provider, model = _route(message)
    return (api == 'anthropic-messages' or (not api and provider == 'anthropic')
            or (api == 'bedrock-converse-stream' and isinstance(model, str) and 'anthropic.claude' in model))


def _is_deepseek_v4(message):
    api, provider, model = _route(message)
    # https://api-docs.deepseek.com/guides/thinking_mode (official API only).
    return (provider == 'deepseek' and api in (None, 'openai-completions')
            and isinstance(model, str) and (model.lower() == 'deepseek-v4'
                                           or model.lower().startswith('deepseek-v4-')))


def _valid_responses_reasoning(signature):
    def reject_constant(_):
        raise ValueError('Non-JSON constant')

    if not isinstance(signature, str):
        return False
    try:
        item = json.loads(signature, parse_constant=reject_constant)
    except (ValueError, RecursionError):
        return False
    return (isinstance(item, dict) and item.get('type') == 'reasoning'
            and isinstance(item.get('id'), str) and bool(item['id']))


def _display_summary_only(old, new):
    return len(old) == len(new) and all(
        before == after or (
            isinstance(before.get('thinking'), str) and isinstance(after.get('thinking'), str)
            and {k: v for k, v in before.items() if k != 'thinking'}
            == {k: v for k, v in after.items() if k != 'thinking'}
            and not after.get('redacted') and _valid_responses_reasoning(after.get('thinkingSignature')))
        for before, after in zip(old, new)
    )


def _new_invalid_responses_item(old, new):
    def signatures(blocks):
        return Counter(json.dumps(block['thinkingSignature'], sort_keys=True) for block in blocks
                       if 'thinkingSignature' in block)

    previous = signatures(old)
    for block in new:
        if 'thinkingSignature' not in block:
            continue
        value = block['thinkingSignature']
        key = json.dumps(value, sort_keys=True)
        if previous[key]:
            previous[key] -= 1
        elif not _valid_responses_reasoning(value):
            return True
    return False


def _subsequence(shorter, longer):
    remaining = iter(longer)
    return all(any(block == candidate for candidate in remaining) for block in shorter)


def _text_only(message, *, allow_thinking=False):
    content = message.get('content')
    if isinstance(content, str):
        return True
    allowed = ('text', 'thinking') if allow_thinking else ('text',)
    return isinstance(content, list) and all(
        isinstance(block, dict) and block.get('type') in allowed for block in content)


def _has_text(message):
    content = message.get('content')
    if isinstance(content, str):
        return bool(content.strip())
    return any(block.get('type') == 'text' and isinstance(block.get('text'), str)
               and block['text'].strip() for block in _blocks(message))


def _turns(path, entries):
    """Index turn membership, completed text turns, and turns without recorded tools."""
    turns = []
    for index in path:
        entry = entries[index]
        message = _message(entry)
        if not message and entry.get('type') != 'custom_message':
            continue
        if not turns or message.get('role') == 'user' or entry.get('type') == 'custom_message':
            turns.append([])
        turns[-1].append(index)
    membership = {}
    completed = set()
    tool_free = set()
    for turn in turns:
        membership.update(dict.fromkeys(turn, turn[0]))
        messages = [_message(entries[index]) for index in turn]
        if not any(msg.get('role') == 'toolResult' or msg.get('stopReason') == 'toolUse'
                   or (msg.get('role') == 'assistant' and _calls(msg)) for msg in messages):
            tool_free.update(turn)
        if (messages[-1].get('role') == 'assistant' and _has_text(messages[-1])
                and all(
                    (msg.get('role') == 'user' and _text_only(msg)) or
                    (msg.get('role') == 'assistant' and msg.get('stopReason') == 'stop'
                     and _text_only(msg, allow_thinking=True))
                    for msg in messages)):
            completed.update(turn)
    return membership, completed, tool_free


def _nonplain_thinking(blocks):
    # In Pi's DeepSeek Completions adapter this exact string names the plain
    # replay field; it is not an opaque signature. No other payload is inferred.
    return [block for block in blocks if (block.keys() - {'type', 'thinking', 'thinkingSignature'}
            or block.get('thinkingSignature') not in (None, 'reasoning_content')
            or not isinstance(block.get('thinking'), str))]


def _reasoning_only(message):
    return (bool(_thinking(message)) and _text_only(message, allow_thinking=True)
            and all(block.get('type') == 'thinking' for block in _blocks(message)))


def _original_paths(original, active):
    body = {i: entry for i, entry in enumerate(original)
            if isinstance(entry, dict) and entry.get('type') != 'session'}
    by_id = {}
    for index, entry in body.items():
        entry_id = entry.get('id')
        if isinstance(entry_id, str) and entry_id:
            by_id[entry_id] = index if entry_id not in by_id else None
    legacy = (bool(original) and isinstance(original[0], dict) and original[0].get('version', 1) == 1
              and not by_id)

    def ancestry(index):
        if index is None:
            return []
        if legacy:
            return [i for i in body if i <= index]
        path = []
        seen = set()
        while index is not None and index not in seen:
            seen.add(index)
            path.append(index)
            parent = body[index].get('parentId')
            index = by_id.get(parent) if isinstance(parent, str) else None
        return path[::-1]

    children = defaultdict(list)
    if legacy:
        children.update({parent: [child] for parent, child in zip(body, list(body)[1:])})
    else:
        for index, entry in body.items():
            parent = entry.get('parentId')
            if isinstance(parent, str) and (parent_index := by_id.get(parent)) is not None:
                children[parent_index].append(index)
    baseline = ancestry(next((i for i in reversed(active) if i in body), None))
    source_default = ancestry(next(reversed(body), None))
    return body, baseline, source_default, children


def _tool_id(value):
    return value if isinstance(value, str) and value.strip() else None


def _tool_boundary(entry, message):
    return bool(message) or entry.get('type') in ('compaction', 'branch_summary', 'custom_message')


def _continued_tool_ids(source, children, anchor, pending_ids):
    """Find evidence of a dropped result on an original continuation of this prefix."""
    matched = set()
    remaining = list(children[anchor])
    seen = {anchor}
    while remaining and matched != pending_ids:
        index = remaining.pop()
        if index in seen:
            continue
        seen.add(index)
        entry = source[index]
        message = _message(entry)
        if message.get('role') == 'toolResult':
            call_id = _tool_id(message.get('toolCallId'))
            if call_id in pending_ids:
                matched.add(call_id)
        elif _tool_boundary(entry, message):
            continue
        remaining.extend(children[index])
    return matched


def _tool_state(entries, path):
    issues = Counter()
    pairs = {}
    pending = defaultdict(deque)
    seen_calls = set()
    seen_results = set()

    def flush(code):
        for call_id, calls in pending.items():
            for index, _ in calls:
                issues[(index, code, call_id)] += 1
        pending.clear()
        seen_results.clear()

    for index in path:
        entry = entries[index]
        message = _message(entry)
        if message.get('role') == 'toolResult':
            call_id = _tool_id(message.get('toolCallId'))
            if call_id is None:
                issues[(index, 'tool_result_id_missing', None)] += 1
                continue
            if call_id in seen_results:
                issues[(index, 'tool_result_duplicate', call_id)] += 1
            seen_results.add(call_id)
            if not pending.get(call_id):
                issues[(index, 'tool_result_dangling', call_id)] += 1
                continue
            call_index, call = pending[call_id].popleft()
            if not pending[call_id]:
                del pending[call_id]
            pairs[index] = (call_index, call_id, call)
            call_name, result_name = call.get('name'), message.get('toolName')
            if isinstance(call_name, str) and isinstance(result_name, str) and call_name != result_name:
                issues[(index, 'tool_pair_name_mismatch', call_id)] += 1
        elif _tool_boundary(entry, message):
            flush('tool_result_missing')
            for call in _calls(message) if message.get('role') == 'assistant' else ():
                call_id = _tool_id(call.get('id'))
                if call_id is None:
                    issues[(index, 'tool_call_id_missing', None)] += 1
                    continue
                if call_id in seen_calls:
                    issues[(index, 'tool_call_id_duplicate', call_id)] += 1
                seen_calls.add(call_id)
                pending[call_id].append((index, call))
    flush('tool_result_outstanding')
    return issues, pairs


def _replay_compare(original: Sequence[dict | None], projected: Mapping[int, dict],
                    active: Sequence[int], tools: str = 'unknown') -> list[dict]:
    """Compare one projected branch with its source; indices identify source rows."""
    findings = set()

    def report(index, code):
        findings.add((index, code))

    source, baseline, source_default, children = _original_paths(original, active)
    # A dropped final reasoning row can leave its original user as the new branch tip.
    before_path = source_default if baseline and source_default[:len(baseline)] == baseline else baseline
    before_turns, before_complete, before_tool_free = _turns(before_path, source)
    after_turns, after_complete, after_tool_free = _turns(active, projected)
    retained_turns = {turn for i, turn in before_turns.items() if i in after_turns}
    retained_complete_turns = {turn for i, turn in before_turns.items() if i in after_complete}
    retained_tool_free_turns = {turn for i, turn in before_turns.items() if i in after_tool_free}
    baseline_rows = set(baseline)
    removed_reasoning = []
    for index in before_path:
        turn = before_turns.get(index)
        if (index not in projected and turn in retained_turns
                and (index in baseline_rows or (turn in after_turns and _message(source[turn], 'user')
                                             and _message(projected[turn], 'user')))
                and _reasoning_only(_message(source[index], 'assistant'))):
            removed_reasoning.append(index)
    for index in (*active, *removed_reasoning):
        old_record, new_record = source.get(index), projected.get(index)
        old, new = _message(old_record, 'assistant'), _message(new_record, 'assistant')
        if old == new:
            continue
        before, after = _thinking(old), _thinking(new)
        same_route = _route(old) == _route(new)
        old_responses, new_responses = (_route(msg)[0] in RESPONSES_APIS for msg in (old, new))
        anthropic = _is_anthropic(old) or _is_anthropic(new)
        deepseek = _is_deepseek_v4(old) or _is_deepseek_v4(new)
        omission = len(after) < len(before) and _subsequence(after, before)
        retained_turn = (index in after_complete if new
                         else before_turns.get(index) in retained_complete_turns)
        responses_optional = (omission and old_responses and (same_route or not new)
                              and index in before_complete and retained_turn)
        deepseek_tool_free_turn = (index in after_tool_free if new
                                   else before_turns.get(index) in retained_tool_free_turns)
        deepseek_plaintext_ignored = (deepseek and tools == 'off' and (same_route or not new)
                                     and index in before_tool_free and deepseek_tool_free_turn
                                     and _nonplain_thinking(before) == _nonplain_thinking(after))

        if before != after and not responses_optional:
            if deepseek_plaintext_ignored:
                if not omission:
                    report(index, 'deepseek_v4_plaintext_not_replayed')
            elif same_route and new_responses and _display_summary_only(before, after):
                report(index, 'responses_summary_only')
            elif anthropic:
                report(index, 'anthropic_thinking_changed')
            elif deepseek and tools != 'off':
                report(index, 'deepseek_v4_reasoning_tools' if tools == 'on'
                       else 'deepseek_v4_reasoning_tools_unknown')
            else:
                report(index, 'thinking_changed')
        if new_responses and (before != after or not old_responses) and _new_invalid_responses_item(
                before if old_responses else [], after):
            report(index, 'responses_reasoning_item_invalid')
        if (_metadata(old, thinking=False) != _metadata(new, thinking=False)
                or (not omission and _metadata(old, thinking=True) != _metadata(new, thinking=True))):
            report(index, 'replay_metadata_changed')
        if not (old_responses or new_responses):
            def signed_text(message):
                return [block for block in _blocks(message) if block.get('type') == 'text' and _opaque(block)]

            if signed_text(old) != signed_text(new):
                report(index, 'anthropic_signed_text_changed' if anthropic else 'signed_text_changed')
        if old and new and not same_route and (
                before or after or _calls(old) or _calls(new)
                or _metadata(old, thinking=False) or _metadata(new, thinking=False)):
            report(index, 'assistant_replay_identity_changed')

    old_issues, old_pairs = _tool_state(source, baseline)
    new_issues, new_pairs = _tool_state(projected, active)
    same_outstanding = {issue for issue in old_issues.keys() & new_issues.keys()
                        if issue[1] == 'tool_result_outstanding'}
    if baseline and same_outstanding:
        pending_ids = {call_id for _, _, call_id in same_outstanding}
        continued = _continued_tool_ids(source, children, baseline[-1], pending_ids)
        old_issues -= Counter(issue for issue in same_outstanding if issue[2] in continued)
    for index, code, _ in new_issues - old_issues:
        report(index, code)
    for result_index, (call_index, _, call) in new_pairs.items():
        previous = old_pairs.get(result_index)
        if not previous:
            continue
        old_result, new_result = _message(source[result_index]), _message(projected[result_index])
        if previous[0] != call_index and old_result == new_result:
            report(result_index, 'tool_result_reassociated')
        elif (previous[0] == call_index
              and all(old_result.get(key) == new_result.get(key) for key in ('content', 'isError'))
              and any(previous[2].get(key) != call.get(key) for key in ('name', 'arguments'))):
            report(call_index, 'tool_call_changed_with_old_result')

    return [dict(severity=REASONS[code][0], code=code, index=index,
                 zh=REASONS[code][1], en=REASONS[code][2]) for index, code in sorted(findings)]


def _effective_view(original, before_eff, before_order, after_eff, after_order):
    """Rebuild explicit path links for effective rows while keeping source row indices."""
    size = max([len(original), *(i + 1 for i in (*before_order, *after_order))], default=0)
    source = [None] * size
    if original and isinstance(original[0], dict) and original[0].get('type') == 'session':
        source[0] = original[0]
    previous_id = None
    for index in before_order:
        row = {**before_eff[index], 'parentId': previous_id}
        source[index] = row
        previous_id = row.get('id')
    projected = {}
    previous_id = None
    for index in after_order:
        row = {**after_eff[index], 'parentId': previous_id}
        projected[index] = row
        previous_id = row.get('id')
    return source, projected, list(after_order)


def _stored_opaque(message):
    return (
        _metadata(message, thinking=False),
        _metadata(message, thinking=True),
        [(block.get('type'), _opaque(block)) for block in _blocks(message)
         if block.get('type') != 'thinking' and _opaque(block)],
    )


def replay_findings(original: Sequence[dict | None], projected: Mapping[int, dict],
                    active: Sequence[int], tools: str = 'unknown') -> list[dict]:
    """Compare a projected replay branch to its source; do not validate or rewrite records."""
    return _replay_compare(original, projected, active, tools)


def replay_findings_for_draft(original: Sequence[dict | None], projected: Mapping[int, dict],
                              active: Sequence[int], before_active: Sequence[int],
                              tools: str = 'unknown') -> list[dict]:
    """Compare effective Pi contexts, then flag stored opaque changes hidden by compaction/edits."""
    # Internal import avoids coupling session_draft to replay diagnostics.
    from .session_draft import project_for_replay

    before_eff, before_order = project_for_replay(original, before_active)
    after_eff, after_order = project_for_replay(projected, active)
    source_view, projected_view, active_view = _effective_view(
        original, before_eff, before_order, after_eff, after_order)
    findings = {(item['index'], item['code']): item
                for item in _replay_compare(source_view, projected_view, active_view, tools)}
    covered = {'replay_metadata_changed', 'responses_reasoning_item_invalid'}
    for index in sorted(projected):
        old = original[index] if index < len(original) else None
        new = projected[index]
        if old is None or old == new or any((index, code) in findings for code in covered):
            continue
        old_message, new_message = _message(old, 'assistant'), _message(new, 'assistant')
        if old_message and new_message and _stored_opaque(old_message) != _stored_opaque(new_message):
            findings[(index, 'stored_replay_metadata_changed')] = dict(
                severity=REASONS['stored_replay_metadata_changed'][0],
                code='stored_replay_metadata_changed', index=index,
                zh=REASONS['stored_replay_metadata_changed'][1],
                en=REASONS['stored_replay_metadata_changed'][2])
    return [findings[key] for key in sorted(findings)]


def joined_tool_findings(original, projected, active, inputs) -> list[dict]:
    """Report tool-state problems added by joining branches compared with each input.

    `inputs` are (projected, active) pairs from the separate sessions. Counts by
    code and call ID avoid equating unrelated row numbers after ID remapping.
    """
    def counts(entries, path):
        issues, _ = _tool_state(entries, path)
        return Counter((code, call_id) for _, code, call_id in issues)

    existing = Counter()
    for entries, path in inputs:
        existing += counts(entries, path)
    merged_issues, _ = _tool_state(projected, active)
    seen = Counter()
    findings = set()
    for index, code, call_id in sorted(merged_issues):
        key = (code, call_id)
        seen[key] += 1
        if seen[key] > existing[key]:
            findings.add((index, code))
    return [dict(severity=REASONS[code][0], code=code, index=index,
                 zh=REASONS[code][1], en=REASONS[code][2]) for index, code in sorted(findings)]
