"""Rewrite a JSONL object without round-tripping its untouched values."""
from codecs import BOM_UTF8
import json
import re


_WHITESPACE = re.compile(r'[ \t\r\n]*')
_STRING_OR_SPACE = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"|[ \t\r\n]+')
_NON_ASCII = re.compile(r'[\x7f-\U0010ffff]+')


def _invalid_constant(token):
    raise ValueError(f'Invalid JSON number: {token}')


# Decode only to validate and locate tokens; number conversion can lose precision
# or reject valid literals outside Python's supported conversion range.
_DECODER = json.JSONDecoder(parse_int=str, parse_float=str, parse_constant=_invalid_constant)


def _members(text):
    """Yield (decoded key, raw key, raw value) for each top-level member."""
    def skip(pos):
        return _WHITESPACE.match(text, pos).end()

    pos = skip(0)
    if text[pos:pos + 1] != '{':
        raise json.JSONDecodeError('Expected a JSON object', text, pos)
    pos = skip(pos + 1)
    if text[pos:pos + 1] != '}':
        while True:
            if text[pos:pos + 1] != '"':
                raise json.JSONDecodeError('Expected an object key', text, pos)
            name, key_end = _DECODER.raw_decode(text, pos)
            raw_key = text[pos:key_end]
            pos = skip(key_end)
            if text[pos:pos + 1] != ':':
                raise json.JSONDecodeError('Expected a colon', text, pos)
            start = skip(pos + 1)
            _, end = _DECODER.raw_decode(text, start)
            yield name, raw_key, text[start:end]
            pos = skip(end)
            if text[pos:pos + 1] != ',':
                break
            pos = skip(pos + 1)
    if text[pos:pos + 1] != '}':
        raise json.JSONDecodeError('Expected a comma or closing brace', text, pos)
    pos = skip(pos + 1)
    if pos != len(text):
        raise json.JSONDecodeError('Extra data', text, pos)


def _compact(text):
    def compact_token(match):
        token = match[0]
        if token[0] == '"':
            return _NON_ASCII.sub(lambda part: json.dumps(part[0])[1:-1], token)
        return ''

    return _STRING_OR_SPACE.sub(compact_token, text)


def _dump(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':'))


def rewrite_object(original_line: bytes, draft_text: str | None = None, *,
                   updates: dict | None = None, drop: tuple = ()) -> bytes:
    """Compact the selected object and carry over the original BOM and line ending.

    A draft replaces the original payload, which need not be valid in that case.
    Updates replace only the last occurrence of a key or append a missing key;
    drops remove every occurrence of a key. The two sets of names must be disjoint.
    Untouched tokens keep their spelling except for ASCII-escaping raw Unicode in
    strings; existing escapes are unchanged.
    """
    if not isinstance(original_line, bytes):
        raise TypeError('original_line must be bytes')
    if draft_text is not None and not isinstance(draft_text, str):
        raise TypeError('draft_text must be str or None')
    if updates is None:
        updates = {}
    if not isinstance(updates, dict) or any(not isinstance(name, str) for name in updates):
        raise TypeError('updates must be a dict with string keys or None')
    if not isinstance(drop, tuple) or any(not isinstance(name, str) for name in drop):
        raise TypeError('drop must be a tuple of strings')
    dropped = set(drop)
    if dropped.intersection(updates):
        raise ValueError('Cannot update and drop the same key')

    bom = BOM_UTF8 if original_line.startswith(BOM_UTF8) else b''
    ending = b'\r\n' if original_line.endswith(b'\r\n') else b'\n' if original_line.endswith(b'\n') else b''
    if draft_text is None:
        text = original_line[len(bom):].decode('utf-8')
    else:
        draft_text.encode('utf-8')  # Reject raw surrogate code points; escaped ones stay intact.
        text = draft_text

    members = list(_members(text))
    last = {name: index for index, (name, _, _) in enumerate(members)}
    replacements = {name: _dump(value) for name, value in updates.items()}
    parts = []
    for index, (name, key, value) in enumerate(members):
        if name in dropped:
            continue
        if name in replacements and last[name] == index:
            value = replacements[name]
        else:
            value = _compact(value)
        parts.append(f'{_compact(key)}:{value}')
    parts.extend(f'{_dump(name)}:{value}' for name, value in replacements.items() if name not in last)
    return bom + ('{' + ','.join(parts) + '}').encode('ascii') + ending
