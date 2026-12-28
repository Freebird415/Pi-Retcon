"""Preview copy edits against stable source rows; never write to the source."""
import json
import math
import re
from dataclasses import dataclass, field

from .json_line import rewrite_object

CURRENT_VERSION = 3
THINKING_LEVELS = {'off', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'}
REFS = {'compaction': 'firstKeptEntryId', 'context_edit': 'targetId',
        'label': 'targetId', 'branch_summary': 'fromId'}


class EditorError(ValueError):
    def __init__(self, zh, en):
        super().__init__(zh)
        self.en = en


def issue(severity, code, index, zh, en):
    return {'severity': severity, 'code': code, 'index': index, 'zh': zh, 'en': en}


def parse_line(line):
    def invalid_constant(value):
        raise ValueError(f'Invalid JSON number: {value}')

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('JSON number is out of range')
        return number

    def parse_int(value):
        # Leave very large integer literals as strings instead of hitting Python's
        # int-digit guard; token-preserving output never reserializes them.
        if len(value.lstrip('-')) > 4000:
            return value
        return int(value)

    return json.loads(line, parse_constant=invalid_constant, parse_float=finite_float, parse_int=parse_int)


def dump_entry(entry):
    return json.dumps(entry, ensure_ascii=True, allow_nan=False, separators=(',', ':'))


def rewrite_line(original, entry):
    suffix = b'\r\n' if original.endswith(b'\r\n') else b'\n' if original.endswith(b'\n') else b''
    bom = b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b''
    return bom + dump_entry(entry).encode('ascii') + suffix


def line_slots(lines):
    return [i for i, line in enumerate(lines) if line.strip()]


def read_record(raw):
    try:
        value = parse_line(raw)
    except (ValueError, RecursionError):
        return None
    if isinstance(value, dict) and isinstance(value.get('type'), str) and value['type']:
        return value
    return None


def message_of(entry):
    message = entry.get('message') if entry and entry.get('type') == 'message' else None
    return message if isinstance(message, dict) else {}


def graph(rows, version):
    """Map each physical row to an earlier parent. Invalid links remain diagnostic."""
    ids, parents, failures = {}, {}, {}
    for i in range(1, len(rows)):
        row = rows[i]
        if version == 1:
            parents[i] = i - 1 if i > 1 else None
            continue
        parents[i] = None
        if not row:
            continue
        key, parent = row.get('id'), row.get('parentId')
        if 'parentId' not in row or (parent is not None and (not isinstance(parent, str) or parent not in ids)):
            failures[i] = issue('error', 'invalid_parent', i, 'parentId 必须指向前面的有效条目，或为 null。',
                                'parentId must refer to an earlier valid entry, or be null.')
        elif parent is not None:
            parents[i] = ids[parent]
        if isinstance(key, str) and key:
            ids.setdefault(key, i)
    return parents, failures


def lineage(leaf, parents):
    chain = []
    while leaf is not None:
        chain.append(leaf)
        leaf = parents.get(leaf)
    return chain[::-1]


def branches(parents):
    """DFS intervals permit ancestry checks for compaction and context edits."""
    children = {}
    for child, parent in parents.items():
        children.setdefault(parent, []).append(child)
    start, end = {}, {}
    stack = list(reversed(children.get(None, [])))
    while stack:
        i = stack.pop()
        if i in start:
            end[i] = len(start)
        else:
            start[i] = len(start)
            stack.append(i)
            stack.extend(reversed(children.get(i, [])))
    return lambda ancestor, child: ancestor in start and child in start and start[ancestor] <= start[child] < end[ancestor]


def settings_on(path, rows):
    result = {'model': None, 'thinking': None}
    for i in path:
        row = rows[i] or {}
        if row.get('type') == 'thinking_level_change':
            level = row.get('thinkingLevel')
            result['thinking'] = level if isinstance(level, str) else None
        if row.get('type') == 'model_change':
            provider, model = row.get('provider'), row.get('modelId')
        else:
            message = message_of(row)
            if message.get('role') != 'assistant':
                continue
            provider, model = message.get('provider'), message.get('model')
        if isinstance(provider, str) and isinstance(model, str) and provider and model:
            result['model'] = f'{provider}/{model}'
    return result


def context_rows(rows, active):
    """Pi v3's retained window and append-only context edit targets."""
    checkpoint = next((i for i in reversed(active) if rows[i]['type'] == 'compaction'), None)
    if checkpoint is None:
        retained = set(active)
    else:
        stop = active.index(checkpoint)
        anchor = rows[checkpoint].get('firstKeptEntryId')
        start = next((n for n in range(stop) if rows[active[n]].get('id') == anchor), stop)
        retained = set(active[stop:])
        retained.update(i for i in active[start:stop]
                        if message_of(rows[i]).get('role') != 'system' and rows[i]['type'] != 'compaction')
    edited = {}
    for i in active:
        if i in retained and rows[i]['type'] == 'context_edit' and isinstance(rows[i].get('targetId'), str):
            edited[rows[i]['targetId']] = i
    return retained, edited


def project_for_replay(rows, active):
    """An offline approximation of Pi v3's visible history, not an API payload."""
    retained, edits = context_rows(rows, active)
    checkpoint = next((i for i in reversed(active) if rows[i]['type'] == 'compaction'), None)
    order = ([] if checkpoint is None else [checkpoint]) + [i for i in active if i in retained and i != checkpoint]
    effective = {}
    for i in order:
        row = rows[i]
        key = row.get('id')
        modifier = edits.get(key) if isinstance(key, str) else None
        if modifier is not None:
            replacement = rows[modifier].get('replacement')
            if replacement is None:
                continue
            if isinstance(replacement, dict) and isinstance(replacement.get('content'), (str, list)):
                content = replacement['content']
                message = message_of(row)
                if message.get('role') in ('assistant', 'toolResult') and isinstance(content, str):
                    content = [{'type': 'text', 'text': content}]
                if message:
                    row = {**row, 'message': {**message, 'content': content}}
                elif row['type'] == 'custom_message':
                    row = {**row, 'content': content}
        effective[i] = row
    return effective, list(effective)


@dataclass
class Draft:
    source: list
    slots: list
    original: list
    projected: dict
    active: list
    parents: dict
    before_active: list
    dirty_rows: set
    relinked: set
    normalized: set
    findings: list = field(default_factory=list)
    draft_texts: dict = field(default_factory=dict)
    field_updates: dict = field(default_factory=dict)
    field_drops: dict = field(default_factory=dict)

    def report(self):
        order = {'error': 0, 'warning': 1, 'note': 2}
        return {'active': self.active, 'before_active': self.before_active, 'relinked': len(self.relinked),
                'normalized': sorted(self.normalized), 'findings': sorted(self.findings, key=lambda item: order[item['severity']]),
                'settings': {'original': settings_on(self.before_active, self.original),
                             'draft': settings_on(self.active, self.projected)}}

    def update_row(self, index, row):
        """Apply a server-side top-level patch without reserializing unrelated tokens."""
        current = self.projected[index]
        updates = {key: value for key, value in row.items()
                   if key not in current or current[key] != value}
        drops = tuple(key for key in current if key not in row)
        self.projected[index] = row
        if not updates and not drops:
            return
        self.dirty_rows.add(index)
        pending_updates = self.field_updates.setdefault(index, {})
        pending_drops = self.field_drops.setdefault(index, set())
        for key in drops:
            pending_updates.pop(key, None)
            pending_drops.add(key)
        for key, value in updates.items():
            pending_drops.discard(key)
            pending_updates[key] = value

    def output_lines(self, keep_blanks=True):
        pending = {}
        for i, row in self.projected.items():
            original = self.source[self.slots[i]]
            base = self.draft_texts.get(i)
            updates = self.field_updates.get(i, {})
            drops = tuple(sorted(self.field_drops.get(i, ())))
            if base is not None or updates or drops:
                pending[self.slots[i]] = rewrite_object(original, base, updates=updates, drop=drops)
            else:
                pending[self.slots[i]] = original
        blanks = set(range(len(self.source))) - set(self.slots) if keep_blanks else ()
        return [pending.get(i, line) for i, line in enumerate(self.source) if i in pending or i in blanks]

    def require_exportable(self, acknowledged=False):
        error = next((item for item in self.findings if item['severity'] == 'error'), None)
        if error:
            prefix = f"#{error['index']}: " if error['index'] is not None else ''
            raise EditorError(prefix + error['zh'], prefix + error['en'])
        if acknowledged is not True and any(item['severity'] == 'warning' for item in self.findings):
            raise EditorError('仍有续聊风险，请查看并确认警告后再导出副本。', 'Review and acknowledge the replay warnings before exporting a copy.')


def require_draft_input(changes, removed, leaf, limit, span):
    if not isinstance(changes, dict) or not isinstance(removed, (list, tuple)):
        raise EditorError('无效的编辑或删除数据。', 'Invalid draft edits or removal list.')
    for key, raw in changes.items():
        if not isinstance(key, str) or not re.fullmatch(r'0|[1-9][0-9]{0,8}', key) or int(key) >= limit or not isinstance(raw, str):
            raise EditorError('无效的编辑条目。', 'Invalid edit entry.')
    if any(type(i) is not int or not 0 <= i < limit for i in removed):
        raise EditorError('无效的删除条目。', 'Invalid removal entry.')
    if leaf is not None and (type(leaf) is not int or not 1 <= leaf < limit):
        raise EditorError('请选择有效的分支终点。', 'Choose a valid branch endpoint.')
    if span is not None and (any(type(n) is not int for n in span) or not 1 <= span[0] <= span[1] < limit):
        raise EditorError('请选择有效的拆分范围。', 'Choose a valid split range.')


def build_draft(lines, changes=None, *, removed=(), leaf=None, span=None):
    slots = line_slots(lines)
    changes = {} if changes is None else changes
    require_draft_input(changes, removed, leaf, len(slots), span)
    raw = [lines[slot].decode('utf-8-sig').rstrip('\r\n') for slot in slots]
    original = [read_record(text) for text in raw]
    rows = original.copy()
    dirty = set()
    draft_texts = {}
    for key, text in changes.items():
        i = int(key)
        if text != raw[i]:
            dirty.add(i)
            draft_texts[i] = text
            rows[i] = read_record(text)

    removed = set(removed)
    normalized = set()
    for i in dirty - removed:
        old, new = message_of(original[i]), message_of(rows[i])
        blocks = old.get('content')
        if new.get('role') == old.get('role') == 'assistant' and new.get('content') == [] and isinstance(blocks, list) and blocks:
            if all(isinstance(b, dict) and b.get('type') == 'thinking' for b in blocks):
                normalized.add(i)
    removed |= normalized
    # A deleted row may have temporarily invalid raw JSON. Its original parent still
    # identifies the gap to close; no other malformed link is silently repaired.
    graph_rows = [((original[i] or row) if i in removed else row) for i, row in enumerate(rows)]
    header = rows[0] if rows and 0 not in removed else None
    header_version = header.get('version', 1) if header and header['type'] == 'session' else CURRENT_VERSION
    original_header = original[0] if original and original[0] and original[0]['type'] == 'session' else None
    original_version = original_header.get('version', 1) if original_header else CURRENT_VERSION
    version = original_version if original_header else header_version
    parents, parent_failures = graph(graph_rows, version)
    old_parents, _ = graph(original, original_version)
    old_active = lineage(next((i for i in reversed(old_parents) if original[i]), None), old_parents)

    if leaf is not None and (leaf in removed or not rows[leaf]):
        raise EditorError('选定的分支终点已删除或无效。', 'The selected branch endpoint was removed or is invalid.')
    # A range is always clipped to one branch, including callers omitting branch.
    end = leaf if leaf is not None else next((i for i in reversed(parents) if i not in removed and rows[i]), None)
    path = lineage(end, parents) if leaf is not None or span is not None else list(parents)
    picked = {i for i in path if i not in removed and (span is None or span[0] <= i <= span[1])}
    if rows and 0 not in removed:
        picked.add(0)
    result, relinked, final_parents, nearest, field_updates = {}, set(), {}, {None: None}, {}
    # Ordered row indices keep every tree link backwards and output predictable.
    for i in range(len(rows)):
        row = rows[i]
        parent = parents.get(i)
        new_parent = nearest.get(parent)
        nearest[i] = i if i in picked else new_parent
        if i not in picked or row is None:
            continue
        if i and version != 1 and parent != new_parent and i not in parent_failures:
            new_parent_id = rows[new_parent]['id'] if new_parent is not None and rows[new_parent] else None
            row = {**row, 'parentId': new_parent_id}
            relinked.add(i)
            field_updates[i] = {'parentId': new_parent_id}
        if i:
            final_parents[i] = new_parent if new_parent in final_parents else None
        result[i] = row

    active = lineage(next(reversed(final_parents), None), final_parents)
    draft = Draft(lines, slots, original, result, active, final_parents, old_active, dirty, relinked, normalized,
                  draft_texts=draft_texts, field_updates={i: dict(updates) for i, updates in field_updates.items()})
    if not header or header['type'] != 'session':
        draft.findings.append(issue('error', 'missing_header', 0, '条目 #0 必须保留为有效的 session 会话头。',
                                    'Entry #0 must remain a valid session header.'))
    elif type(version) is not int or not 1 <= version <= CURRENT_VERSION:
        draft.findings.append(issue('error', 'unsupported_version', 0, '此会话版本不受支持；请用对应版本的 Pi 打开。',
                                    'Unsupported session version; open the source with the matching Pi version.'))
    elif original_header and (('version' in original_header and 'version' not in header)
                              or type(header_version) is not int or header_version != version):
        draft.findings.append(issue('error', 'version_changed', 0, '不能通过编辑头字段迁移会话格式；请保留原版本，或使用 Pi 的迁移。',
                                    'Editing the header cannot migrate a session. Keep its original version or use Pi to migrate it.'))
    if span is not None and not active:
        draft.findings.append(issue('error', 'empty_split', None, '所选分支范围没有可导出的记录。', 'No records are in the selected branch range.'))
    if version == 1 and span is not None:
        draft.findings.append(issue('error', 'legacy_split', None, '拆分前请先用 Pi 迁移旧会话。', 'Open the legacy session in Pi to upgrade it before splitting.'))

    draft.findings.extend(parent_failures[i] for i in sorted(picked & parent_failures.keys()))
    for i in sorted(picked - result.keys()):
        draft.findings.append(issue('error', 'invalid_json', i, '请输入包含 type 的有效 JSON 对象，或删除此条目。',
                                    'Enter a valid JSON object with a type, or delete this record.'))
    validate_rows(draft, version, final_parents)
    if not (leaf is not None or span is not None) and old_active and active and [i for i in old_active if i in picked] != active:
        draft.findings.append(issue('warning', 'resume_branch_changed', active[-1],
                                    '编辑后恢复路径发生变化；Pi 会从副本最后一条保留记录继续。',
                                    'The resume path changed. Pi will resume from the last retained record in the copy.'))
    if not any(item['severity'] == 'error' for item in draft.findings):
        note_effects(draft)
    return draft


def validate_rows(draft, version, parents):
    projected = draft.projected
    by_id = {}
    ancestor = branches(parents)
    for i, row in projected.items():
        if i == 0:
            continue
        if row['type'] == 'session':
            draft.findings.append(issue('error', 'duplicate_header', i, '不允许第二个 session 会话头。', 'A second session header is not allowed.'))
        elif row['type'] == 'message' and not isinstance(message_of(row).get('role'), str):
            draft.findings.append(issue('error', 'invalid_message', i, 'message 必须是包含 role 的对象。', 'message must be an object with a role.'))
        if version != 1:
            key = row.get('id')
            if not isinstance(key, str) or not key or key in by_id:
                draft.findings.append(issue('error', 'duplicate_or_invalid_id', i, '条目 id 缺失、无效或重复。', 'The entry ID is missing, invalid, or duplicated.'))
            else:
                by_id[key] = i
    for i, row in projected.items():
        kind = row['type']
        field = REFS.get(kind)
        if version == 1 or not i or field is None:
            continue
        ref = row.get(field)
        target = by_id.get(ref) if isinstance(ref, str) else None
        if kind == 'compaction' and (target is None or not ancestor(target, i)):
            draft.findings.append(issue('error', 'invalid_compaction_anchor', i,
                                        'firstKeptEntryId 已缺失或不在此分支。请修正锚点，或连同压缩记录一起删除。',
                                        'firstKeptEntryId is missing or outside this branch. Fix the anchor or remove this compaction too.'))
        elif kind == 'context_edit' and (target is None or target >= i or not ancestor(target, i)
                                           or (projected[target]['type'] != 'custom_message'
                                               and message_of(projected[target]).get('role') not in ('user', 'assistant', 'toolResult'))):
            draft.findings.append(issue('error', 'invalid_context_target', i,
                                        'targetId 必须指向该分支上更早的用户、助手、工具结果或扩展消息。请修正引用或删除改写记录。',
                                        'targetId must refer to an earlier user, assistant, tool-result or extension message on this branch. Fix or remove the edit.'))
        elif kind in ('label', 'branch_summary') and target is None and (kind == 'label' or ref != 'root'):
            # Pi's own branch export can retain a summary of a branch it did not copy.
            draft.findings.append(issue('note', 'external_reference', i,
                                        f'{field} 指向副本外的记录；摘要/标签保留原值。',
                                        f'{field} refers outside this copy; the summary or label keeps its original value.'))
        if kind == 'context_edit' and version == 3 and ('replacement' not in row or (row['replacement'] is not None and not (
            isinstance(row['replacement'], dict) and isinstance(row['replacement'].get('content'), (str, list))
        ))):
            draft.findings.append(issue('error', 'invalid_context_replacement', i, '当前 Pi 的 replacement 应为 null 或含 content 的对象。',
                                        'Current Pi expects replacement to be null or an object with content.'))


def note_effects(draft):
    rows = draft.projected
    retained, edits = context_rows(rows, draft.active)
    on_path = set(draft.active)
    for i in sorted(draft.dirty_rows & rows.keys()):
        row = rows[i]
        kind, message = row['type'], message_of(row)
        if kind == 'thinking_level_change' and (not isinstance(row.get('thinkingLevel'), str) or row['thinkingLevel'] not in THINKING_LEVELS):
            draft.findings.append(issue('warning', 'unknown_thinking_level', i, '思考档位不是已知的 Pi 值，恢复时可能回退。',
                                        'Unknown Pi thinking level; Pi may fall back when resuming.'))
        if kind == 'model_change' and not all(isinstance(row.get(key), str) and row[key] for key in ('provider', 'modelId')):
            draft.findings.append(issue('warning', 'invalid_model', i, '模型切换需要 provider 和 modelId；Pi 可能无法恢复该模型。',
                                        'A model change needs provider and modelId; Pi may be unable to restore it.'))
        if message.get('role') in ('assistant', 'toolResult') and not isinstance(message.get('content'), list):
            draft.findings.append(issue('warning', 'invalid_message_content', i, '助手或工具结果的 content 应为块数组；Pi 或 API 可能拒绝。',
                                        'Assistant and tool-result content should be block arrays; Pi or the provider may reject this.'))
        if message or kind == 'custom_message':
            if i not in on_path:
                detail = ('inactive_edit', '这条记录不在副本的续聊路径上。', 'This edit is outside the copy’s resume path.')
            elif i not in retained:
                detail = ('compacted_edit', '当前压缩摘要覆盖了这条记录，改原文不会更新摘要。',
                          'Compaction covers this entry; editing the original does not update the summary.')
            elif isinstance(row.get('id'), str) and row['id'] in edits:
                detail = ('shadowed_edit', '有效的上下文改写覆盖了这条记录。', 'A context edit overrides this record.')
            else:
                continue
            draft.findings.append(issue('note', detail[0], i, detail[1], detail[2]))
    if settings_on(draft.active, rows) != settings_on(draft.before_active, draft.original):
        draft.findings.append(issue('note', 'settings_changed', None, '编辑改变了记录中的续聊设置。实际档位还取决于 Pi 的模型支持和启动覆盖。',
                                    'Recorded resume settings changed. Actual settings also depend on Pi model support and startup overrides.'))
