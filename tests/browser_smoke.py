"""Optional browser checks: python -m tests.browser_smoke [--screenshots DIR].

Requires Playwright for Python and a local Google Chrome. Uses synthetic data only.
"""
import argparse
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from pi_retcon import server


def fixture(path):
    rows = [{'type': 'session', 'version': 3, 'id': 'fixture', 'cwd': str(path.parent)}]
    indices = {}

    def add(name, parent, kind='message', **fields):
        indices[name] = len(rows)
        rows.append({'type': kind, 'id': name, 'parentId': parent, 'timestamp': '2026-06-01T12:00:00Z', **fields})

    def user(name, parent, text):
        add(name, parent, message={'role': 'user', 'content': text})

    def answer(name, parent, blocks, *, provider='deepseek'):
        add(name, parent, message={'role': 'assistant', 'content': blocks, 'provider': provider,
                                   'api': 'openai-completions' if provider == 'deepseek' else 'openai-responses',
                                   'model': 'deepseek-v4-flash' if provider == 'deepseek' else 'demo-responses'})

    def words(text):
        return {'type': 'text', 'text': text}

    def thought(label):
        return {'type': 'thinking', 'thinking': label, 'thinkingSignature': 'reasoning_content'}

    add('system', None, message={'role': 'system', 'content': '', 'sections': {'preamble': 'Synthetic prompt'}})
    add('model', 'system', 'model_change', provider='deepseek', modelId='deepseek-v4-flash')
    add('level', 'model', 'thinking_level_change', thinkingLevel='high')
    user('shared', 'level', 'Compare two synthetic branches of the same turn.')
    answer('leftCall', 'shared', [thought('Synthetic left note'), {'type': 'toolCall', 'name': 'demo_call',
           'id': 'mock-call', 'arguments': {'value': 9007199254740993}}])
    add('leftResult', 'leftCall', message={'role': 'toolResult', 'toolName': 'demo_call', 'toolCallId': 'mock-call',
                                           'content': [words('Fixture result')]})
    answer('leftReply', 'leftResult', [words('The first branch uses a mock tool.')])
    parent = 'leftReply'
    for i in range(13):
        name = f'extra{i}'
        add(name, parent, 'custom_message', customType='demo', content=f'Synthetic auxiliary record {i}')
        parent = name
    user('leftNext', parent, 'Follow up on the left branch.')
    answer('leftNextReply', 'leftNext', [words('Left branch follow-up.')])
    add('switch', 'leftNextReply', 'model_change', provider='demo', modelId='synthetic-alternate')
    answer('rightReply', 'shared', [thought('Synthetic right note'), words('The second branch keeps this turn as plain text.')])
    user('rightNext', 'rightReply', 'Follow up on the right branch.')
    answer('response', 'rightNext', [{'type': 'thinking', 'thinking': 'Display summary',
           'thinkingSignature': '{"type":"reasoning","id":"rs_synthetic"}'}, words('Right branch follow-up.')], provider='openai')
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    return indices


def exercise(page, url, path, rows, screenshots):
    original = path.read_bytes()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.get_by_role('heading', name='Recent conversations', exact=True)).to_be_visible()
    expect(page.locator('#desktop')).to_have_count(0)
    expect(page.get_by_role('button', name='Recent conversations', exact=True)).to_be_visible()
    expect(page.locator('#mode-workspace')).to_have_attribute('aria-pressed', 'true')
    assert page.evaluate("() => getComputedStyle(document.querySelector('#library h2')).outlineStyle") == 'none'
    assert page.evaluate('() => document.activeElement?.id') != 'sessions'
    expect(page.locator('#file-list [data-file]')).to_have_count(2)
    # Recent conversations are ordered newest first and show full paths.
    recent_rows = page.locator('#file-list [data-file]')
    expect(recent_rows.nth(0)).to_have_attribute('data-file', str(server.workspace_bucket(path.parent) / 'workspace-demo.jsonl'))
    expect(recent_rows.nth(0).locator('.path')).to_contain_text('workspace-demo.jsonl')
    expect(recent_rows.nth(1)).to_have_attribute('data-file', str(path))
    expect(recent_rows.nth(1).locator('.path')).to_have_text(str(path))
    assert page.evaluate('() => getComputedStyle(document.documentElement).overflowY') == 'scroll'
    x_before = page.locator('.appbar h1').bounding_box()['x']
    # The workspace/JSONL toolbar's old filter input is now a folder picker.
    expect(page.locator('#library #filter')).to_have_count(0)
    page.locator('[data-pick-directory]').click()
    expect(page.locator('#folders-dialog')).to_be_visible()
    if os.name == 'nt':
        expect(page.locator('#folder-path')).to_have_attribute('placeholder', 'This PC')
        expect(page.locator('#pick-folder')).to_be_disabled()
        expect(page.locator('#folder-tree [data-tree-path="::drives::"]')).to_contain_text('This PC')
        anchor = Path.home().anchor
        initial_tree_items = page.locator('#folder-tree [role="treeitem"]').count()
        drive_tree_label = page.locator('#folder-tree .tree-label', has_text=anchor).first
        drive_tree_label.evaluate("el => el.parentElement.querySelector('.tree-toggle').click()")
        page.wait_for_function("n => document.querySelectorAll('#folder-tree [role=treeitem]').length > n", arg=initial_tree_items)
        drive_tree_label.evaluate("el => el.parentElement.querySelector('.tree-toggle').click()")
        expect(page.locator('#folder-tree [role="treeitem"]')).to_have_count(initial_tree_items)
        page.locator('#folder-list button[data-pick-dir]', has_text=anchor).first.click()
        expect(page.locator('#folder-path')).to_have_value(anchor)
        expect(page.locator('#pick-folder')).to_be_enabled()
        expect(page.locator('#folder-tree .folder-tree-row.selected')).to_contain_text(anchor)
        page.locator('#folder-list button[data-pick-dir="::drives::"]').click()
        expect(page.locator('#folder-path')).to_have_value('')
        expect(page.locator('#pick-folder')).to_be_disabled()
        expect(page.locator('#folder-status')).to_have_text('Choose a drive')
        expect(page.locator('#folder-tree .folder-tree-row.selected')).to_contain_text('This PC')
    page.locator('#folder-path').fill(str(path.parent).lower() if os.name == 'nt' else str(path.parent))
    page.locator('#folder-path').press('Enter')
    expect(page.locator('#pick-folder')).to_be_enabled()
    expect(page.locator('#folder-tree .folder-tree-row.selected')).to_have_count(1)
    page.locator('#pick-folder').click()
    expect(page.locator('#folders-dialog')).to_be_hidden()
    expect(page.get_by_role('heading', name='Folder', exact=True)).to_be_visible()
    expect(page.locator('.workspace-caption')).to_have_text(str(path.parent))
    expect(page.locator('[data-workspaces]')).to_have_count(0)
    assert page.evaluate('() => document.activeElement?.tagName') == 'H2'
    assert abs(page.locator('.appbar h1').bounding_box()['x'] - x_before) < 0.5
    expect(page.locator('#file-list [data-file]')).to_have_count(1)
    # Clicking a folder enters its workspace directory; only Parent folder remains.
    child = path.parent / 'desktop'
    page.locator('#file-list [data-workspace]', has_text='desktop').click()
    expect(page.get_by_role('heading', name='Folder', exact=True)).to_be_visible()
    expect(page.locator('.workspace-caption')).to_have_text(str(child))
    assert abs(page.locator('.appbar h1').bounding_box()['x'] - x_before) < 0.5
    expect(page.locator('#file-list [data-file]')).to_have_count(0)
    assert page.evaluate('() => document.activeElement?.tagName') == 'H2'
    page.locator('.library-tools [data-workspace]').click()
    expect(page.locator('.workspace-caption')).to_have_text(str(path.parent))
    page.get_by_role('button', name='Recent conversations', exact=True).click()
    expect(page.get_by_role('heading', name='Recent conversations', exact=True)).to_be_visible()
    assert abs(page.locator('.appbar h1').bounding_box()['x'] - x_before) < 0.5
    page.locator('#mode-jsonl').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    expect(page.locator('#desktop')).to_have_count(0)
    expect(page.locator('#file-list [data-file] .path').first).to_contain_text(str(path.parent))
    page.locator('#file-list [data-dir]', has_text='desktop').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    assert abs(page.locator('.appbar h1').bounding_box()['x'] - x_before) < 0.5
    page.locator('.library-tools [data-dir]').click()
    expect(page.locator('#file-list [data-file]')).to_have_count(1)
    expect(page.locator('#file-list [data-file]')).to_have_attribute('data-file', str(path))
    assert abs(page.locator('.appbar h1').bounding_box()['x'] - x_before) < 0.5
    page.locator('#location').fill(str(path))
    page.locator('#location').press('Enter')
    expect(page.locator('#round h2')).to_have_text('Turn 1')
    assert page.locator('#filter-panel').evaluate('el => el.open') is False
    expect(page.locator('#check-summary')).to_contain_text('No known conflicts')
    def group(name): return page.locator(f'[data-group="{rows[name]}"]')
    def record(name): return page.locator(f'article[data-entry="{rows[name]}"]')
    def left(): group('leftCall').click()
    def right(): group('rightReply').click()
    def checked(): expect(page.locator('#check-summary')).not_to_contain_text('Checking')

    expect(group('shared')).to_have_count(1)
    fork_button = page.locator(f'[data-fold-group="{rows["shared"]}"]')
    fork_button.click()
    expect(group('rightReply')).to_have_count(0)
    fork_button.click()
    positions = page.locator('.tree-slot').evaluate_all('nodes => nodes.map(n => n.getBoundingClientRect().toJSON())')
    for i, one in enumerate(positions):
        assert not any(one['left'] < two['right'] and two['left'] < one['right'] and
                       one['top'] < two['bottom'] and two['top'] < one['bottom'] for two in positions[i+1:])

    left()
    expect(record('leftResult')).to_be_visible()
    page.mouse.move(860, 806)
    page.mouse.wheel(0, 700)
    page.wait_for_function('() => scrollY > 100')
    assert abs(page.locator('.mast').bounding_box()['y']) < 2
    assert page.locator('.outline-area').bounding_box()['y'] >= page.locator('.mast').bounding_box()['height']
    group('rightReply').click()
    expect(record('rightReply')).to_be_visible()
    expect(record('leftResult')).to_have_count(0)
    # The outline shows alternate segments of the same logical turn.
    expect(page.locator(f'#outline [data-jump-row="{rows["leftResult"]}"]')).to_have_count(1)
    page.locator('#filter-panel summary').click()
    page.locator('[data-kind="result"]').uncheck()
    expect(page.locator(f'#outline [data-jump-row="{rows["leftResult"]}"]')).to_have_count(0)
    left()
    expect(record('leftResult')).to_have_count(0)
    page.locator('#all-filters').click()
    expect(record('leftResult')).to_be_visible()
    if screenshots:
        page.screenshot(path=str(screenshots / 'branch-editor.png'))

    # Each thought can be collapsed, removed in one draft, and restored via undo.
    right()
    thought = record('rightReply').get_by_text('Agent thinking', exact=True)
    thought.click()
    field = record('rightReply').get_by_role('textbox', name=f'Entry {rows["rightReply"]} · Agent thinking')
    field.fill('Safe local edit in the no-tools scenario')
    page.locator('#check-summary').click()
    page.locator('#tools-mode').select_option('off')
    checked()
    expect(page.locator('#check-summary')).not_to_contain_text('Replay warnings')
    record('rightReply').get_by_role('button', name='Delete this reasoning block').click()
    page.get_by_role('button', name='Delete in draft').click()
    expect(record('rightReply').get_by_text('Agent thinking', exact=True)).to_have_count(0)
    page.locator('#undo-removal').click()
    expect(field).to_have_value('Safe local edit in the no-tools scenario')

    # A risky edit warns immediately; acknowledgement is required for export.
    page.locator('#tools-mode').select_option('on')
    checked()
    expect(page.locator('#check-summary')).to_contain_text('Replay warnings')
    warning = record('rightReply').locator('.row-checks')
    expect(warning).to_be_visible()
    warning.locator('summary').click()
    expect(warning.locator('.finding-list')).to_be_visible()
    warning.locator('summary').click()
    expect(warning.locator('.finding-list')).to_be_hidden()
    record('rightReply').get_by_role('button', name='Save to this point').click()
    expect(page.locator('#save-accept-row')).to_be_visible()
    expect(page.locator('#submit-save')).to_be_disabled()
    page.locator('#save-accept').check()
    page.locator('#submit-save').click()
    expect(page.locator('#result-path')).to_contain_text('source_branch.jsonl')
    branch = [json.loads(line) for line in path.with_stem('source_branch').read_bytes().splitlines()]
    assert branch[-1]['id'] == 'rightReply' and all(row['id'] != 'leftCall' for row in branch)
    expect(page.locator('#counts')).to_contain_text('Unsaved')

    # Prompt edit, individual metadata deletion, large neighboring literal, and batch undo.
    page.locator('[data-group="0"]').click()
    record('system').get_by_text('preamble', exact=True).click()
    record('system').get_by_role('textbox', name=f'Entry {rows["system"]} · preamble').fill('Revised synthetic prompt')
    left()
    record('leftCall').get_by_text('Tool calls', exact=True).click()
    record('leftCall').get_by_role('textbox', name=f'Entry {rows["leftCall"]} · Tool calls').fill('renamed_demo')
    group('leftNext').click()
    record('switch').get_by_role('button', name='Delete record').click()
    page.get_by_role('button', name='Delete in draft').click()
    # A deleted record stays in place: greyed out, read-only, one way back.
    expect(record('switch')).to_be_visible()
    expect(record('switch')).to_have_class(re.compile(r'\bremoved\b'))
    expect(record('switch').get_by_role('button', name='Delete record')).to_have_count(0)
    expect(record('switch').get_by_role('button', name='Cancel deletion')).to_have_count(1)
    expect(page.locator(f'#outline .outline-row.removed [data-jump-row="{rows["switch"]}"]').first).to_be_visible()
    # The branch rail marks the turn as changed.
    expect(page.locator('.rail .node[aria-current=true]')).to_have_class(re.compile(r'\bchanged\b'))
    page.locator('#undo-removal').click()
    expect(record('switch')).not_to_have_class(re.compile(r'\bremoved\b'))
    expect(record('switch').get_by_role('button', name='Delete record')).to_have_count(1)
    page.locator('#select-turns').click()
    page.locator(f'#delete-items input[value="{rows["rightNext"]}"]').check()
    page.get_by_role('button', name='Delete in draft').click()
    expect(group('leftNext')).to_be_visible()
    expect(group('rightNext')).to_be_visible()
    expect(group('leftNext')).to_have_class(re.compile(r'\bremoved-turn\b'))
    expect(group('rightNext')).to_have_class(re.compile(r'\bremoved-turn\b'))
    page.locator('#undo-removal').click()
    expect(group('leftNext')).not_to_have_class(re.compile(r'\bremoved-turn\b'))
    expect(group('rightNext')).not_to_have_class(re.compile(r'\bremoved-turn\b'))

    # Raw edits may be repaired after a structural error; safe changes survive language changes.
    group('rightNext').click()
    record('response').get_by_role('button', name='Edit JSON').click()
    raw = record('response').get_by_role('textbox', name=f'Full JSON for entry {rows["response"]}')
    raw.fill('{ malformed')
    checked()
    expect(page.locator('#check-summary')).to_contain_text('Structural errors')
    page.locator('#save').click()
    expect(page.locator('#save-checks')).to_contain_text('Structural errors')
    expect(page.locator('#submit-save')).to_be_disabled()
    page.locator('#cancel-save').click()
    record('response').get_by_role('button', name='Revert').click()
    page.locator('#language').select_option('zh')
    expect(page.locator('#round h2')).to_contain_text('轮')
    page.locator('#language').select_option('en')
    # Editing a tool name with an old result creates an acknowledged warning, but
    # the content and adjacent large integer are preserved in the exported copy.
    page.locator('#save').click()
    expect(page.locator('#save-accept-row')).to_be_visible()
    page.locator('#save-accept').check()
    page.locator('#submit-save').click()
    expect(page.locator('#result-path')).to_contain_text('source_edited.jsonl')
    exported = {row['id']:row for row in map(json.loads, path.with_stem('source_edited').read_bytes().splitlines())}
    assert exported['system']['message']['sections']['preamble'] == 'Revised synthetic prompt'
    assert exported['leftCall']['message']['content'][1]['arguments']['value'] == 9007199254740993
    assert path.read_bytes() == original
    page.locator('#clear-thinking').click()
    page.get_by_role('button', name='Delete in draft').click()
    right()
    expect(record('rightReply').get_by_text('Agent thinking', exact=True)).to_have_count(0)
    page.locator('#undo-removal').click()
    expect(record('rightReply').get_by_text('Agent thinking', exact=True)).to_be_visible()
    clipped = page.locator('.node-label').evaluate_all(
        'elements => elements.filter(el => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1).map(el => el.textContent)')
    assert not clipped, clipped
    page.set_viewport_size({'width':390,'height':820})
    metrics = page.evaluate('() => ({scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth, innerWidth})')
    assert metrics['scrollWidth'] <= metrics['clientWidth'], metrics
    if screenshots:
        page.screenshot(path=str(screenshots / 'branch-editor-mobile.png'))
    assert not errors, errors



def tiny_session(path, rows, workspace):
    header = {'type': 'session', 'version': 3, 'id': 'fixture', 'cwd': str(workspace)}
    path.write_text(''.join(json.dumps(row) + '\n' for row in (header, *rows)), encoding='utf-8')
    return path


def assistant_row(name, parent, blocks, provider='demo', api='openai-completions', model='demo-model'):
    return {'type': 'message', 'id': name, 'parentId': parent, 'timestamp': '2026-06-01T12:00:00Z',
            'message': {'role': 'assistant', 'content': blocks, 'provider': provider, 'api': api, 'model': model}}


def user_row(name, parent, text):
    return {'type': 'message', 'id': name, 'parentId': parent, 'timestamp': '2026-06-01T12:00:00Z',
            'message': {'role': 'user', 'content': text}}


def edge_cases(browser, url, folder):
    workspace = folder / 'workspace'
    workspace.mkdir()
    turn_file = tiny_session(folder / 'turn_edit.jsonl', [
        user_row('u1', None, 'first prompt'),
        assistant_row('a1', 'u1', [{'type': 'text', 'text': 'answer one'}]),
        user_row('u2', 'a1', 'second prompt'),
        assistant_row('a2', 'u2', [{'type': 'text', 'text': 'answer two'}]),
    ], workspace)
    reasoning_file = tiny_session(folder / 'reasoning.jsonl', [
        user_row('u', None, 'reason about this'),
        assistant_row('r', 'u', [{'type': 'thinking', 'thinking': 'only thought'}],
                      provider='deepseek', model='deepseek-v4-flash'),
    ], workspace)
    mixed_file = tiny_session(folder / 'mixed.jsonl', [
        user_row('u', None, 'mixed blocks'),
        assistant_row('m', 'u', [{'type': 'thinking', 'thinking': 'secret thought'},
                                 {'type': 'text', 'text': 'visible reply'}]),
    ], workspace)
    warn_file = tiny_session(folder / 'warn.jsonl', [
        user_row('u', None, 'signed history'),
        assistant_row('w', 'u', [{'type': 'thinking', 'thinking': 'original signed text',
                                  'thinkingSignature': 'synthetic-signature'},
                                 {'type': 'text', 'text': 'reply'}],
                      provider='anthropic', api='anthropic-messages', model='claude-synthetic'),
    ], workspace)
    save_file = tiny_session(folder / 'ws_source.jsonl', [user_row('u', None, 'workspace test')], workspace)
    branch_file = tiny_session(folder / 'branches.jsonl', [
        user_row('shared', None, 'shared turn'),
        user_row('left', 'shared', 'left branch'),
        user_row('right', 'shared', 'right branch'),
    ], workspace)
    branch_ghost_file = tiny_session(folder / 'branch_ghost.jsonl', [
        user_row('u1', None, 'shared prompt'),
        assistant_row('left', 'u1', [{'type': 'text', 'text': 'left answer'}]),
        assistant_row('leftNext', 'left', [{'type': 'text', 'text': 'left follow-up'}]),
        assistant_row('right', 'u1', [{'type': 'text', 'text': 'right answer'}]),
    ], workspace)
    merge_a = tiny_session(folder / 'merge_a.jsonl', [
        user_row('u', None, 'first session'),
        assistant_row('a', 'u', [{'type': 'toolCall', 'name': 'demo', 'id': 'repeated-call', 'arguments': {}}]),
        {'type': 'message', 'id': 'r', 'parentId': 'a', 'message': {
            'role': 'toolResult', 'toolCallId': 'repeated-call', 'toolName': 'demo',
            'content': [{'type': 'text', 'text': 'ok'}]}},
    ], workspace)
    merge_b = tiny_session(folder / 'merge_b.jsonl', [
        user_row('u', None, 'second session'),
        assistant_row('a', 'u', [{'type': 'toolCall', 'name': 'demo', 'id': 'repeated-call', 'arguments': {}}]),
        {'type': 'message', 'id': 'r', 'parentId': 'a', 'message': {
            'role': 'toolResult', 'toolCallId': 'repeated-call', 'toolName': 'demo',
            'content': [{'type': 'text', 'text': 'ok'}]}},
    ], workspace)

    def fresh(path, locale='en-US'):
        page = browser.new_page(locale=locale, viewport={'width': 1280, 'height': 900}, reduced_motion='reduce')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.locator('#mode-jsonl').click()
        expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
        page.locator('#location').fill(str(path))
        page.locator('#location').press('Enter')
        expect(page.locator('#round h2')).to_be_visible()
        return page, errors

    def check_errors(page, errors):
        page.close()
        assert not errors, errors

    # Previous/Next and Split keep the branch the user selected, even at a shared ancestor.
    page, errors = fresh(branch_file)
    page.locator('[data-group="2"]').click()
    expect(page.locator('#round h2')).to_have_text('Turn 2')
    page.locator('#prev-round').click()
    expect(page.locator('#round h2')).to_have_text('Turn 1')
    page.locator('#next-round').click()
    expect(page.locator('#round h2')).to_have_text('Turn 2')
    page.locator('#prev-round').click()
    page.locator('#split').click()
    expect(page.locator('#split-dialog')).to_be_visible()
    options = page.locator('#from option').all_text_contents()
    assert len(options) == 2 and 'Turn 3' not in ' '.join(options), options
    page.locator('#cancel-split').click()
    check_errors(page, errors)

    # A raw parent edit must re-render the body before turn actions are used.
    page, errors = fresh(turn_file)
    page.locator('[data-group="3"]').click()
    expect(page.locator('#round h2')).to_have_text('Turn 2')
    page.locator('article[data-entry="4"]').get_by_role('button', name='Edit JSON').click()
    raw_box = page.locator('article[data-entry="4"] textarea[data-raw]')
    edited = json.loads(raw_box.input_value())
    edited['parentId'] = 'u1'
    raw_box.fill(json.dumps(edited))
    expect(page.locator('#round h2')).to_have_text('Turn 1')
    expect(page.locator('article[data-entry="4"]')).to_be_visible()
    assert page.evaluate('() => document.activeElement?.matches("textarea[data-raw]")')
    page.locator('#delete-current-turn').click()
    expect(page.locator('#delete-count')).to_contain_text('3')
    page.locator('#cancel-delete').click()
    check_errors(page, errors)

    # A deleted branch-root record stays in its branch round, not the shared prefix.
    page, errors = fresh(branch_ghost_file)
    page.locator('#rail [data-group="2"]').click()
    expect(page.locator('#round h2')).to_have_text('Turn 1')
    expect(page.locator('#round article')).to_have_count(3)
    page.locator('article[data-entry="2"]').get_by_role('button', name='Delete record').click()
    page.get_by_role('button', name='Delete in draft').click()
    expect(page.locator('article[data-entry="2"]')).to_have_class(re.compile(r'\bremoved\b'))
    expect(page.locator('article[data-entry="3"]')).to_be_visible()
    expect(page.locator('#round')).to_contain_text('Deleted: 1')
    expect(page.locator('#outline .outline-row.removed [data-jump-row="2"]')).to_have_count(1)
    check_errors(page, errors)

    # Split still works after the final turn of the viewed branch is fully deleted.
    page, errors = fresh(turn_file)
    page.locator('[data-group="3"]').click()
    page.locator('article[data-entry="3"]').get_by_role('button', name='Delete record').click()
    page.get_by_role('button', name='Delete in draft').click()
    page.locator('article[data-entry="4"]').get_by_role('button', name='Delete record').click()
    page.get_by_role('button', name='Delete in draft').click()
    page.locator('#split').click()
    expect(page.locator('#split-dialog')).to_be_visible()
    expect(page.locator('#from option')).to_have_count(1)
    expect(page.locator('#split-checks .error')).to_have_count(0)
    expect(page.locator('#export-split')).to_be_enabled()
    page.locator('#cancel-split').click()
    check_errors(page, errors)

    # Deleting a whole turn strikes every outline row, including part rows.
    page, errors = fresh(mixed_file)
    page.locator('#delete-current-turn').click()
    page.get_by_role('button', name='Delete in draft').click()
    expect(page.locator('#outline .outline-row.removed')).to_have_count(4)
    expect(page.locator('#outline .outline-row.part-node.removed')).to_have_count(2)
    decorations = page.locator('#outline .outline-row.removed > button').evaluate_all(
        'els => els.map(el => getComputedStyle(el).textDecorationLine)')
    assert all('line-through' in value for value in decorations), decorations
    page.locator('#undo-removal').click()
    expect(page.locator('#outline .outline-row.removed')).to_have_count(0)
    check_errors(page, errors)

    # Deleting a user message keeps its turn on the rail, dimmed green and struck through.
    page, errors = fresh(turn_file)
    page.locator('[data-group="3"]').click()
    expect(page.locator('#round h2')).to_have_text('Turn 2')
    page.locator('article[data-entry="3"]').get_by_role('button', name='Delete record').click()
    page.get_by_role('button', name='Delete in draft').click()
    node = page.locator('[data-group="3"]')
    expect(node).to_be_visible()
    expect(node).to_have_class(re.compile(r'\bchanged\b'))
    expect(node).to_have_class(re.compile(r'\bremoved-turn\b'))
    slash = page.evaluate("() => { const s = getComputedStyle(document.querySelector('[data-group=\"3\"]'), '::after'); return [s.content, s.transform]; }")
    assert slash[0] not in ('none', 'normal', '') and slash[1] != 'none', slash
    assert float(page.evaluate("() => getComputedStyle(document.querySelector('[data-group=\"3\"]')).opacity")) < 0.9
    expect(page.locator('#round h2')).to_have_text('Turn 2')
    expect(page.locator('article[data-entry="3"]')).to_have_class(re.compile(r'\bremoved\b'))
    expect(page.locator('article[data-entry="4"]')).to_be_visible()
    removed_outline = page.locator('#outline .outline-row.removed [data-jump-row="3"]')
    expect(removed_outline).to_have_count(1)
    assert 'line-through' in removed_outline.evaluate('el => getComputedStyle(el).textDecorationLine')
    page.locator('article[data-entry="3"]').get_by_role('button', name='Cancel deletion').click()
    expect(node).not_to_have_class(re.compile(r'\bremoved-turn\b'))
    expect(page.locator('article[data-entry="3"]').get_by_role('button', name='Delete record')).to_have_count(1)
    check_errors(page, errors)

    # Restoring an auto-normalized reasoning-only row must keep its prior draft.
    page, errors = fresh(reasoning_file)
    page.locator('#check-summary').click()
    page.locator('#tools-mode').select_option('off')
    expect(page.locator('#check-summary')).not_to_contain_text('Checking')
    record = page.locator('article[data-entry="2"]')
    record.get_by_role('button', name='Edit JSON').click()
    raw_box = record.locator('textarea[data-raw]')
    edited = json.loads(raw_box.input_value())
    edited['meta'] = 'keep'
    raw_box.fill(json.dumps(edited))
    record.get_by_role('button', name='Back to fields').click()
    record.get_by_text('Agent thinking', exact=True).click()
    record.get_by_role('button', name='Delete this reasoning block').click()
    page.get_by_role('button', name='Delete in draft').click()
    expect(page.locator('article[data-entry="2"]')).to_be_visible()
    expect(page.locator('article[data-entry="2"]')).to_have_class(re.compile(r'\bremoved\b'))
    expect(page.locator('#removed-panel')).to_be_visible()
    page.locator('article[data-entry="2"]').get_by_role('button', name='Cancel deletion').click()
    expect(record).to_be_visible()
    expect(record).not_to_have_class(re.compile(r'\bremoved\b'))
    record.get_by_role('button', name='Edit JSON').click()
    restored = record.locator('textarea[data-raw]').input_value()
    assert json.loads(restored)['meta'] == 'keep' and 'only thought' in restored
    check_errors(page, errors)

    # A mixed raw record returns to filtered fields when a category is hidden.
    page, errors = fresh(mixed_file)
    page.locator('#filter-panel summary').click()
    record = page.locator('article[data-entry="2"]')
    record.get_by_role('button', name='Edit JSON').click()
    expect(record.locator('textarea[data-raw]')).to_be_visible()
    page.locator('#filters input[data-kind="thinking"]').uncheck()
    expect(record.locator('textarea[data-raw]')).to_have_count(0)
    expect(record.get_by_text('visible reply', exact=True)).to_be_visible()
    assert 'secret thought' not in record.inner_text()
    expect(page.locator('#outline')).not_to_contain_text('Agent thinking')
    page.locator('#filters input[data-kind="thinking"]').check()
    record.get_by_text('Agent thinking', exact=True).click()
    expect(record.get_by_text('secret thought', exact=True)).to_be_visible()
    check_errors(page, errors)

    # While a new preflight is pending, previous warnings must disappear.
    page, errors = fresh(warn_file)
    record = page.locator('article[data-entry="2"]')
    record.get_by_text('Agent thinking', exact=True).click()
    box = record.get_by_role('textbox', name='Entry 2 · Agent thinking')
    box.fill('locally changed thinking')
    expect(page.locator('#check-summary')).to_contain_text('Replay warnings')
    expect(page.locator('[data-row-checks="2"] details')).to_be_visible()
    page.evaluate('''() => {
      const original = window.fetch;
      window._holdInspect = false;
      window._releaseInspect = null;
      window.fetch = (input, init) => {
        if (String(input).endsWith('/api/inspect') && window._holdInspect) {
          window._holdInspect = false;
          return new Promise(resolve => {
            window._releaseInspect = () => original(input, init).then(resolve);
          });
        }
        return original(input, init);
      };
      window._holdInspect = true;
    }''')
    record.get_by_role('button', name='Revert').click()
    page.wait_for_function('() => typeof window._releaseInspect === "function"')
    expect(page.locator('#check-summary')).to_contain_text('Checking')
    expect(page.locator('[data-row-checks="2"] details')).to_have_count(0)
    expect(page.locator('#resume-settings')).to_have_text('')
    page.evaluate('() => window._releaseInspect()')
    expect(page.locator('#check-summary')).not_to_contain_text('Replay warnings')
    expect(page.locator('#check-summary')).not_to_contain_text('Checking')
    expect(page.locator('[data-row-checks="2"] details')).to_have_count(0)
    check_errors(page, errors)

    # A slow file switch must not discard an edit made after the first leave prompt.
    page, errors = fresh(turn_file)
    box = page.locator('article[data-entry="1"]').get_by_role('textbox', name='Entry 1 · Text')
    box.fill('first unsaved edit')
    page.evaluate('''(target) => {
      window._confirmCalls = 0;
      window._confirmAnswer = true;
      window.confirm = () => { window._confirmCalls++; return window._confirmAnswer; };
      const original = window.fetch;
      window._releaseLoad = null;
      window.fetch = (input, init) => {
        if (String(input).includes(encodeURIComponent(target)) && !window._releaseLoad) {
          return new Promise(resolve => { window._releaseLoad = () => original(input, init).then(resolve); });
        }
        return original(input, init);
      };
      window._opening = openFile(target, true);
    }''', str(merge_a))
    page.wait_for_function('() => typeof window._releaseLoad === "function"')
    box.fill('edit while another file is loading')
    page.evaluate('() => { window._confirmAnswer = false; window._releaseLoad(); }')
    page.evaluate('() => window._opening')
    expect(page.locator('#file-name')).to_have_text(turn_file.name)
    expect(page.locator('article[data-entry="1"]').get_by_role('textbox', name='Entry 1 · Text')).to_have_value('edit while another file is loading')
    assert page.evaluate('() => window._confirmCalls') == 2
    check_errors(page, errors)

    # Opening Save As cancels a pending switch and binds the dialog to the visible session.
    page, errors = fresh(turn_file)
    page.evaluate('''(target) => {
      const original = window.fetch;
      window._releaseLoad = null;
      window.fetch = (input, init) => {
        if (String(input).includes(encodeURIComponent(target)) && !window._releaseLoad) {
          return new Promise(resolve => { window._releaseLoad = () => original(input, init).then(resolve); });
        }
        return original(input, init);
      };
      window._opening = openFile(target, true);
    }''', str(merge_a))
    page.wait_for_function('() => typeof window._releaseLoad === "function"')
    page.locator('#save').click()
    expect(page.locator('#save-dialog')).to_be_visible()
    page.evaluate('() => window._releaseLoad()')
    page.evaluate('() => window._opening')
    expect(page.locator('#save-dialog')).to_be_visible()
    expect(page.locator('#file-name')).to_have_text(turn_file.name)
    expect(page.locator('#submit-save')).to_be_enabled()
    page.locator('#cancel-save').click()
    expect(page.locator('#save-dialog')).to_be_hidden()
    check_errors(page, errors)

    # A header workspace edit is shown as overridden and the draft remains unsaved.
    page, errors = fresh(save_file)
    page.locator('[data-group="0"]').click()
    record = page.locator('article[data-entry="0"]')
    record.get_by_role('button', name='Edit JSON').click()
    header = json.loads(record.locator('textarea[data-raw]').input_value())
    assert record.get_by_text('Save as settings control the workspace', exact=False).count() == 0  # raw mode currently open
    header['cwd'] = str(folder / 'different-workspace')
    record.locator('textarea[data-raw]').fill(json.dumps(header))
    page.locator('#save').click()
    expect(page.locator('#save-workspace')).to_contain_text('still count as unsaved')
    expect(page.locator('#submit-save')).to_be_enabled()
    page.locator('#submit-save').click()
    expect(page.locator('#result-path')).to_contain_text('ws_source_edited.jsonl')
    expect(page.locator('#editor-notice')).to_contain_text('overrode')
    expect(page.locator('#counts')).to_contain_text('Unsaved')
    exported = json.loads(save_file.with_stem('ws_source_edited').read_text(encoding='utf-8').splitlines()[0])
    assert exported['cwd'] == str(workspace)
    check_errors(page, errors)

    # Changed and deleted states coexist, and every step can be undone.
    page, errors = fresh(turn_file)
    card = page.locator('article[data-entry="2"]')
    card.get_by_role('textbox', name='Entry 2 · Agent reply').fill('edited before deletion')
    expect(page.locator('#outline .outline-row.changed')).to_have_count(1)
    expect(card.locator('.record-badge.edited')).to_be_visible()
    expect(card.locator('.part.changed')).to_have_count(1)
    bar = lambda sel: page.evaluate("([card, p]) => { const s = getComputedStyle(document.querySelector(card), p); return {content: s.content, left: s.left, width: s.width, color: s.backgroundColor, opacity: s.opacity}; }", [f'article[data-entry="2"]', sel])
    green_only = bar('::before')
    assert green_only['left'] == '-7px' and green_only['width'] == '2px' and green_only['opacity'] == '1', green_only
    assert bar('::after')['opacity'] == '0'
    card.get_by_role('button', name='Delete record').click()
    page.get_by_role('button', name='Delete in draft').click()
    expect(card).to_have_class(re.compile(r'\bremoved\b'))
    expect(card.locator('.record-badge.edited')).to_be_visible()
    expect(card.locator('.record-badge.removed')).to_be_visible()
    expect(card.locator('textarea')).to_have_count(0)
    both_green, both_gray = bar('::before'), bar('::after')
    assert both_green['left'] == '-7px' and both_gray['left'] == '-13px', (both_green, both_gray)
    assert page.evaluate("() => getComputedStyle(document.querySelector('article[data-entry=\"2\"]')).borderLeftWidth") == '1px'
    assert both_green['opacity'] == both_gray['opacity'] == '1'
    assert both_green['color'] != both_gray['color']
    expect(card.get_by_text('edited before deletion', exact=True)).to_be_visible()
    expect(page.locator('#outline .outline-row.removed')).to_have_count(1)
    card.get_by_role('button', name='Cancel deletion').click()
    expect(card).not_to_have_class(re.compile(r'\bremoved\b'))
    expect(card.get_by_role('textbox', name='Entry 2 · Agent reply')).to_have_value('edited before deletion')
    expect(card.locator('.record-badge.removed')).to_be_hidden()
    removed_only = bar('::before')
    assert removed_only['left'] == '-7px' and removed_only['opacity'] == '1' and bar('::after')['opacity'] == '0'
    card.get_by_role('button', name='Revert').click()
    expect(card.get_by_role('textbox', name='Entry 2 · Agent reply')).to_have_value('answer one')
    expect(card.locator('.record-badge.edited')).to_be_hidden()
    check_errors(page, errors)

    # The shared folder dialog still fills the Save As workspace target after library use.
    page, errors = fresh(save_file)
    page.locator('#save').click()
    expect(page.locator('#save-dialog')).to_be_visible()
    page.locator('#mode-custom').check()
    page.locator('#browse-workspace').click()
    expect(page.locator('#folders-dialog')).to_be_visible()
    page.locator('#folder-path').fill(str(folder))
    page.locator('#folder-path').press('Enter')
    expect(page.locator('#pick-folder')).to_be_enabled()
    expect(page.locator('#folder-tree')).to_be_visible()
    page.locator('#pick-folder').click()
    expect(page.locator('#folders-dialog')).to_be_hidden()
    expect(page.locator('#workspace-status')).to_contain_text('Workspace selected')
    expect(page.locator('#save-dialog')).to_be_visible()
    page.locator('#cancel-save').click()
    expect(page.locator('#save-dialog')).to_be_hidden()
    check_errors(page, errors)

    # Narrow viewports must not blow out the recent list with long previews/paths.
    page = browser.new_page(locale='en-US', viewport={'width': 390, 'height': 820}, reduced_motion='reduce')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.get_by_role('heading', name='Recent conversations', exact=True)).to_be_visible()
    metrics = page.evaluate('() => ({scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth})')
    assert metrics['scrollWidth'] <= metrics['clientWidth'], metrics
    page.locator('#mode-jsonl').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    metrics = page.evaluate('() => ({scrollWidth: document.documentElement.scrollWidth, clientWidth: document.documentElement.clientWidth})')
    assert metrics['scrollWidth'] <= metrics['clientWidth'], metrics
    check_errors(page, errors)

    # Merge preview exposes newly introduced warnings in a collapsible details view.
    page = browser.new_page(locale='en-US', viewport={'width': 1280, 'height': 900}, reduced_motion='reduce')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    page.locator('#mode-jsonl').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    page.locator('#location').fill(str(folder))
    page.locator('#location').press('Enter')
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    page.locator('details', has_text='Merge two sessions').locator('summary').click()
    page.locator('#merge-a').select_option(str(merge_a))
    page.locator('#merge-b').select_option(str(merge_b))
    page.locator('#merge-form button').click()
    expect(page.locator('#merge-dialog')).to_be_visible()
    expect(page.locator('#merge-checks')).to_contain_text('Replay warnings')
    expect(page.locator('#merge-accept-row')).to_be_visible()
    expect(page.locator('#export-merge')).to_be_disabled()
    page.locator('#merge-checks summary').click()
    expect(page.locator('#merge-checks .finding-list')).to_contain_text('reused')
    page.locator('#merge-accept').check()
    expect(page.locator('#export-merge')).to_be_enabled()
    page.locator('#cancel-merge').click()
    check_errors(page, errors)


def motion_cases(browser, url, folder):
    """With motion enabled, clicks and switches must animate and then settle."""
    page = browser.new_page(locale='en-US', viewport={'width': 1440, 'height': 900},
                            reduced_motion='no-preference')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.get_by_role('heading', name='Recent conversations', exact=True)).to_be_visible()
    assert page.evaluate("() => matchMedia('(prefers-reduced-motion: no-preference)').matches")
    page.evaluate("""() => {
      window.__started = 0;
      document.addEventListener('animationstart', () => { window.__started++; }, true);
      const animate = Element.prototype.animate;
      Element.prototype.animate = function (...args) { window.__started++; return animate.apply(this, args); };
    }""")

    def started():
        return page.evaluate('() => window.__started')

    def settled():
        page.wait_for_function('() => window.motion && window.motion.settle()')

    # The default list cascades in.
    assert page.evaluate("() => getComputedStyle(document.querySelector('#file-list li')).animationName") == 'motion-row'
    assert page.evaluate("() => document.querySelector('#file-list li').style.getPropertyValue('--i')") == '0'

    # Switching open mode slides the pill and re-renders the list.
    before = started()
    page.locator('#mode-jsonl').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    assert page.evaluate("() => document.querySelector('.mode-switch').style.getPropertyValue('--switch-x')") == '100%'
    assert started() > before
    settled()

    # Opening a session animates the editor, the rail, and the record cards.
    target = folder / 'source.jsonl'
    before = started()
    position = page.evaluate(
        "path => [...document.querySelectorAll('#file-list [data-file]')].findIndex(el => el.dataset.file === path)",
        str(target))
    assert position >= 0
    page.locator('#file-list [data-file]').nth(position).click()
    expect(page.locator('#round h2')).to_have_text('Turn 1')
    assert started() > before
    settled()

    # Typing must stay calm: no entrance animations while editing text.
    before = started()
    field = page.locator('#round textarea[data-field]').first
    field.fill('typing should not animate anything')
    page.wait_for_timeout(450)
    assert started() == before, 'typing triggered an animation'
    assert page.locator('.rail-fresh').count() == 0
    assert page.evaluate("() => [...document.querySelectorAll('.mode-switch button')].every(b => b.offsetHeight <= 40)")

    # A structural rail change (fold, then unfold) animates and leaves no overlap.
    fold = page.locator('[data-fold-group]').first
    before = started()
    fold.click()
    expect(page.locator('.rail-fresh')).to_have_count(1)
    assert page.evaluate("() => getComputedStyle(document.querySelector('.rail-fresh .tree-slot')).animationName") == 'motion-node'
    page.wait_for_function('started => window.__started > started', arg=before)
    settled()
    positions = page.locator('.tree-slot').evaluate_all('nodes => nodes.map(n => n.getBoundingClientRect().toJSON())')
    for i, one in enumerate(positions):
        assert not any(one['left'] < two['right'] and two['left'] < one['right'] and
                       one['top'] < two['bottom'] and two['top'] < one['bottom'] for two in positions[i+1:])

    # Expanding a panel animates its content instead of popping it open.
    before = started()
    page.locator('#filter-panel summary').click()
    expect(page.locator('#filter-panel')).to_have_attribute('open', '')
    settled()
    assert page.locator('#filter-panel #filters').is_visible()

    # Dialogs and the folder tree animate too.
    before = started()
    page.locator('#save').click()
    expect(page.locator('#save-dialog')).to_be_visible()
    assert started() > before
    settled()
    page.locator('#cancel-save').click()
    expect(page.locator('#save-dialog')).to_be_hidden()

    # Drop the typing edit so leaving the session needs no confirmation.
    page.locator('#round [data-reset]').first.click()
    expect(page.locator('#counts')).not_to_contain_text('Unsaved')
    before = started()
    page.locator('#back').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    page.locator('[data-pick-directory]').click()
    expect(page.locator('#folders-dialog')).to_be_visible()
    assert started() > before
    settled()
    page.locator('#cancel-folder').click()
    expect(page.locator('#folders-dialog')).to_be_hidden()

    page.close()
    assert not errors, errors

    # Reduced motion must switch every animation off.
    page = browser.new_page(locale='en-US', viewport={'width': 1440, 'height': 900}, reduced_motion='reduce')
    page.goto(url)
    expect(page.get_by_role('heading', name='Recent conversations', exact=True)).to_be_visible()
    assert page.evaluate("() => getComputedStyle(document.querySelector('#file-list li')).animationName") == 'none'
    assert page.evaluate("() => getComputedStyle(document.querySelector('button')).transitionDuration") in ('0s', '0s, 0s, 0s')
    page.close()

def picker_click_flow(browser, url, folder):
    """Human-paced picker flow with motion enabled: closing the picker must leave
    the freshly rendered library clickable (both workspace and JSONL modes)."""
    ws = folder / 'picker-ws'
    ws.mkdir()
    (ws / 'child').mkdir()
    bucket = server.workspace_bucket(ws)
    bucket.mkdir()
    session = bucket / 'picker.jsonl'
    session.write_text(''.join(json.dumps(row) + '\n' for row in [
        {'type': 'session', 'version': 3, 'id': 'picker', 'cwd': str(ws)},
        {'type': 'message', 'id': 'u', 'parentId': None, 'timestamp': '2026-06-01T12:00:00Z',
         'message': {'role': 'user', 'content': 'Synthetic picker session'}},
    ]), encoding='utf-8')
    page = browser.new_page(locale='en-US', viewport={'width': 1280, 'height': 900},
                            reduced_motion='no-preference')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.get_by_role('heading', name='Recent conversations', exact=True)).to_be_visible()

    def pick(directory):
        page.locator('[data-pick-directory]').click()
        expect(page.locator('#folders-dialog')).to_be_visible()
        expect(page.locator('#folders-overlay')).to_be_visible()
        page.wait_for_timeout(350)
        page.locator('#folder-path').fill(str(directory))
        page.locator('#folder-path').press('Enter')
        expect(page.locator('#pick-folder')).to_be_enabled()
        page.wait_for_timeout(350)
        page.locator('#pick-folder').click()
        expect(page.locator('#folders-dialog')).to_be_hidden()
        page.wait_for_timeout(350)
        expect(page.locator('#folders-overlay')).to_be_hidden()
        assert page.evaluate("() => document.documentElement.style.overflow") == ''

    pick(ws)
    expect(page.get_by_role('heading', name='Folder', exact=True)).to_be_visible()
    # Real pointer click on a freshly rendered row; inertness would make it hit <main>.
    row = page.locator('#file-list [data-workspace]').first
    box = row.bounding_box()
    assert box
    page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    expect(page.locator('.workspace-caption')).to_have_text(str(ws / 'child'))
    page.locator('.library-tools [data-workspace]').click()
    expect(page.locator('.workspace-caption')).to_have_text(str(ws))
    page.locator('#file-list [data-file]').click()
    expect(page.locator('#editor')).to_be_visible()
    page.locator('#back').click()
    expect(page.locator('#library')).to_be_visible()

    page.locator('#mode-jsonl').click()
    expect(page.get_by_role('heading', name='Files', exact=True)).to_be_visible()
    pick(ws)
    row = page.locator('#file-list [data-dir]').first
    box = row.bounding_box()
    assert box
    page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    expect(page.locator('#location')).to_have_value(str(ws / 'child'))

    page.locator('[data-pick-directory]').click()
    expect(page.locator('#folders-dialog')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#folders-dialog')).to_be_hidden()
    expect(page.locator('#folders-overlay')).to_be_hidden()
    assert page.evaluate("() => document.documentElement.style.overflow") == ''
    page.close()
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        path = root / 'source.jsonl'
        rows = fixture(path)
        server.ROOT = root
        bucket = server.workspace_bucket(root)
        bucket.mkdir()
        older = bucket / 'workspace-demo.jsonl'
        older.write_bytes(path.read_bytes())
        import os
        os.utime(path, (1000, 1000))
        os.utime(older, (2000, 2000))
        desktop = root / 'desktop'
        desktop.mkdir()
        previous_desktop = server.desktop_dir
        server.desktop_dir = lambda: desktop
        with server.bind_server(0) as http, sync_playwright() as playwright:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                url = f'http://127.0.0.1:{http.server_port}/'
                page = browser.new_page(locale='en-US', viewport={'width':1920,'height':1080}, reduced_motion='reduce')
                exercise(page, url, path, rows, args.screenshots)
                page.close()
                edge_cases(browser, url, root)
                motion_cases(browser, url, root)
                picker_click_flow(browser, url, root)
                browser.close()
            finally:
                http.shutdown()
                thread.join()
    print('Browser OK: branch navigation and layout, synchronized filters, edit/remove/undo, collapsible checks, and confirmed exports.')


if __name__ == '__main__':
    main()
