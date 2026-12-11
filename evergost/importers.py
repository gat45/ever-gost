"""Explicit imports of local text, active ChatGPT threads and memellm Markdown."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

from .memory import _digest, _text


def _content(value):
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        if 'parts' in value:
            if not isinstance(value['parts'], list):
                raise ValueError('message content.parts must be an array')
            return '\n'.join(part for part in (_content(p) for p in value['parts']) if part)
        if value.get('type') in ('text', 'input_text', 'output_text'):
            return _content(value.get('text', ''))
        return ''  # Images, audio assets and tool metadata are not conversation text.
    if isinstance(value, list):
        return '\n'.join(part for part in (_content(p) for p in value) if part)
    if value is None:
        return ''
    raise ValueError('message content must be text, text parts or a media object')


def _messages(items):
    if not isinstance(items, list):
        raise ValueError('messages must be an array')
    output, ids = [], set()
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f'message {i} must be an object')
        author = item.get('author') or {}
        if not isinstance(author, dict):
            raise ValueError('message author must be an object')
        role = item.get('role') or author.get('role')
        if role not in ('user', 'assistant', 'system', 'developer', 'tool'):
            raise ValueError(f'unsupported message role: {role!r}')
        if 'content' not in item:
            raise ValueError(f'message {i} is missing content')
        content = _content(item['content'])
        if not content:
            continue
        ident = item.get('id') or f'message-{i}'
        ident = _text(ident, 'message.id')
        if ident in ids:
            raise ValueError(f'duplicate message id: {ident}')
        ids.add(ident)
        output.append({'id': ident, 'role': role, 'content': content,
                       'created_at': item.get('created_at', item.get('create_time'))})
    return output


def _chatgpt(item):
    mapping = item.get('mapping')
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError('ChatGPT mapping must be a nonempty object')
    current = item.get('current_node')
    if not current:
        parent_ids = {node.get('parent') for node in mapping.values() if isinstance(node, dict)}
        leaves = [node_id for node_id in mapping if node_id not in parent_ids]
        if len(leaves) != 1:
            raise ValueError('branched ChatGPT export needs current_node')
        current = leaves[0]
    result, seen = [], set()
    while current is not None:
        if current in seen:
            raise ValueError('cycle in ChatGPT conversation')
        seen.add(current)
        node = mapping.get(current)
        if not isinstance(node, dict):
            raise ValueError('ChatGPT branch references an unknown node')
        message = node.get('message')
        if message is not None:
            if not isinstance(message, dict):
                raise ValueError('ChatGPT message must be an object')
            result.append(dict(message, id=message.get('id') or current))
        current = node.get('parent')
    return _messages(list(reversed(result)))


def load_conversations(path, format='auto'):
    """Normalize JSON/JSONL arrays and ChatGPT exports; preserve only active branches."""
    source = Path(path)
    if format not in ('auto', 'json', 'jsonl', 'chatgpt'):
        raise ValueError('format must be auto, json, jsonl or chatgpt')
    if source.stat().st_size > 64 * 1024 * 1024:
        raise ValueError('conversation file exceeds 64 MiB limit')
    text = source.read_text(encoding='utf-8-sig')
    try:
        data = ([json.loads(line) for line in text.splitlines() if line.strip()]
                if format == 'jsonl' or (format == 'auto' and source.suffix.lower() == '.jsonl')
                else json.loads(text))
    except json.JSONDecodeError as exc:
        raise ValueError(f'invalid JSON at line {exc.lineno}: {exc.msg}') from exc
    if isinstance(data, dict) and 'conversations' in data:
        data = data['conversations']
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise ValueError('expected messages or conversations')
    if data and all(isinstance(item, dict) and ('role' in item or 'author' in item) for item in data):
        data = [{'messages': data}]
    normalized = []
    seen = set()
    for item in data:
        if not isinstance(item, dict):
            raise ValueError('conversation must be an object')
        messages = _chatgpt(item) if 'mapping' in item else _messages(item.get('messages'))
        ident = item.get('id') or item.get('conversation_id') or _digest(messages)
        ident = _text(ident, 'conversation.id')
        if ident in seen:
            raise ValueError('duplicate conversation id in one import')
        seen.add(ident)
        normalized.append({'id': ident, 'title': _text(item.get('title', ''), 'title', empty=True),
                           'source': str(source.resolve()), 'messages': messages})
    return normalized


def import_markdown(store, path):
    """Import explicit local Markdown with hashes and evidence status, never an API."""
    target = Path(path)
    files = sorted(target.rglob('*.md')) if target.is_dir() else [target]
    if not files:
        raise ValueError('no Markdown files found')
    prepared, replacements = [], {}
    status_pattern = re.compile(r'\b(USER_OBSERVATION|REPRODUCED|CODE_CONFIRMED|DOC_CONFIRMED|HYPOTHESIS|FALSIFIED|OPEN|ASSISTANT_SUMMARY)\b')
    for file in files:
        if file.suffix.lower() != '.md' or not file.is_file() or file.is_symlink():
            raise ValueError('expected a regular Markdown file')
        raw = file.read_bytes()
        if len(raw) > 16 * 1024 * 1024:
            raise ValueError('Markdown file exceeds 16 MiB limit')
        content = raw.decode('utf-8-sig')
        digest = hashlib.sha256(raw).hexdigest()
        replacements[f'{file.resolve()}#section='] = digest
        for number, section in enumerate(re.split(r'(?m)(?=^#{1,6} )', content)):
            if not section.strip():
                continue
            statuses = sorted(set(status_pattern.findall(section)))
            status = statuses[0] if len(statuses) == 1 else 'unverified'
            citation = f'{file.resolve()}#section={number}&sha256={digest}'
            prepared.append((section.strip(), citation, 'semantic', 'global', status))
    with store.db:
        removed = _remove_previous_versions(store, replacements)
        before = store.stats()['memories']
        for values in prepared:
            store._add_memory(*values)
        added = store.stats()['memories'] - before
        if added or removed:
            store._changed('import_markdown', added)
    return {'files': len(files), 'sections': len(prepared), 'memories_added': added, 'memories_removed': removed}


def _remove_previous_versions(store, replacements):
    removed = 0
    rows = store.db.execute('SELECT id,source FROM eg_memories').fetchall()
    for row in rows:
        if any(row['source'].startswith(prefix) and f'&sha256={digest}' not in row['source']
               for prefix, digest in replacements.items()):
            removed += store.db.execute('DELETE FROM eg_memories WHERE id=?', (row['id'],)).rowcount
    if removed:
        store._forget_runs()
    return removed


def import_memellm_snapshot(store, path):
    """Import schema 1 snapshots from memellm PR #2, including supersession edges.

    This adapter does not claim that PR #2 is merged or that a live memellm API
    exists. Superseded facts remain in storage as archived records, excluded
    from active recall. Source snapshots are never modified.
    """
    file = Path(path)
    if file.stat().st_size > 64 * 1024 * 1024:
        raise ValueError('snapshot exceeds 64 MiB limit')
    raw = file.read_bytes()
    data = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(data, dict) or set(data) != {'schema', 'facts', 'relations'} or type(data['schema']) is not int or data['schema'] != 1:
        raise ValueError('expected memellm snapshot schema 1')
    if not isinstance(data['facts'], list) or not isinstance(data['relations'], list):
        raise ValueError('facts and relations must be arrays')
    statuses = {'USER_OBSERVATION', 'CODE_CONFIRMED', 'DOC_CONFIRMED', 'HYPOTHESIS', 'FALSIFIED', 'ASSISTANT_SUMMARY', 'REPRODUCED'}
    strong = {'USER_OBSERVATION', 'CODE_CONFIRMED', 'DOC_CONFIRMED', 'REPRODUCED'}
    facts, relations = {}, {}
    for row in data['facts']:
        if not isinstance(row, list) or len(row) != 7:
            raise ValueError('a fact must have 7 fields')
        for value in row[:6]:
            _text(value, 'fact field')
        ident, subject, value, source, status, observed, supersedes = row
        if supersedes is not None:
            _text(supersedes, 'supersedes')
        if ident in facts or status not in statuses:
            raise ValueError('duplicate fact or unsupported status')
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", observed):
            raise ValueError('observed must use YYYY-MM-DD format')
        try:
            date.fromisoformat(observed)
        except ValueError as exc:
            raise ValueError('observed must be a valid YYYY-MM-DD date') from exc
        expected = hashlib.sha256(json.dumps(tuple(row[1:]), ensure_ascii=False).encode()).hexdigest()
        if ident != expected:
            raise ValueError('fact digest does not match contents')
        facts[ident] = dict(zip(('id', 'subject', 'value', 'source', 'status', 'observed', 'supersedes'), row))
    superseded = set()
    for fact in facts.values():
        parent = fact['supersedes']
        if parent is not None:
            if parent not in facts or facts[parent]['subject'] != fact['subject'] or fact['observed'] < facts[parent]['observed']:
                raise ValueError('invalid supersession link')
            if facts[parent]['status'] in strong and fact['status'] not in strong:
                raise ValueError('weak evidence cannot supersede a confirmed fact')
            superseded.add(parent)
    for row in data['relations']:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError('a relation must have 4 fields')
        for value in row:
            _text(value, 'relation field')
        if row[3] not in facts:
            raise ValueError('relation references an unknown fact')
        relations.setdefault(row[3], []).append(row[:3])
    digest = hashlib.sha256(raw).hexdigest()
    prefix = f'{file.resolve()}#fact='
    with store.db:
        removed = _remove_previous_versions(store, {prefix: digest})
        before = store.stats()['memories']
        for ident, fact in facts.items():
            content = json.dumps(dict(fact, relations=relations.get(ident, [])), ensure_ascii=False, sort_keys=True)
            store._add_memory(content, f'{prefix}{ident}&sha256={digest}',
                              'archived' if ident in superseded else 'semantic', 'global', fact['status'])
        added = store.stats()['memories'] - before
        if added or removed:
            store._changed('import_memellm_snapshot', added)
    return {'facts': len(facts), 'relations': len(data['relations']), 'archived': len(superseded),
            'memories_added': added, 'memories_removed': removed}
