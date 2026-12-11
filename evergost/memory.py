"""Local, provenance-preserving memory. Proposals never become preferences silently."""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .goals import (GOAL_STATUS, bounded_text, canonical, is_project_scope,
                    normalize_brief, require_project_scope, validate_goal_record)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _text(value, name, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()):
        raise ValueError(f"{name} must be a {'possibly empty ' if empty else 'nonempty '}string")
    return value.strip()


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _message_source(source, conversation_id, message_id):
    separator = '' if source.endswith('#') else '&' if '#' in source else '#'
    return (f'{source}{separator}conversation={quote(conversation_id, safe="")}'
            f'&message={quote(message_id, safe="")}')


def _tokens(text):
    normalized = ''.join(c for c in unicodedata.normalize('NFKD', text.casefold())
                         if not unicodedata.combining(c))
    return set(re.findall(r'\w+', normalized))


class Store:
    """SQLite storage with explicit confirmation, scoped revisions and hard deletion.

    Legacy ``memory`` and ``feedback`` tables are preserved, never promoted to
    confirmed preferences. The ``eg_`` tables belong to this version.
    """

    def __init__(self, path):
        self.path = str(path)
        fresh = self.path != ':memory:' and not Path(self.path).exists()
        if self.path != ':memory:':
            Path(self.path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(self.path, timeout=15)
        if fresh:
            Path(self.path).chmod(0o600)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS eg_meta(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
            INSERT OR IGNORE INTO eg_meta VALUES('version', 0);
            CREATE TABLE IF NOT EXISTS eg_conversations(
                id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL,
                created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS eg_messages(
                conversation_id TEXT NOT NULL REFERENCES eg_conversations(id) ON DELETE CASCADE,
                id TEXT NOT NULL, position INTEGER NOT NULL, role TEXT NOT NULL,
                content TEXT NOT NULL, created_at TEXT,
                PRIMARY KEY(conversation_id,id));
            CREATE TABLE IF NOT EXISTS eg_memories(
                id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL,
                source TEXT NOT NULL, kind TEXT NOT NULL, scope TEXT NOT NULL,
                status TEXT NOT NULL, fingerprint TEXT NOT NULL UNIQUE,
                conversation_id TEXT REFERENCES eg_conversations(id) ON DELETE CASCADE,
                message_id TEXT, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS eg_project_briefs(
                scope TEXT PRIMARY KEY, content TEXT NOT NULL, source TEXT NOT NULL,
                revision INTEGER NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS eg_observations(
                id INTEGER PRIMARY KEY AUTOINCREMENT, rule TEXT NOT NULL, context TEXT NOT NULL,
                correction TEXT NOT NULL, source TEXT NOT NULL, scope TEXT NOT NULL,
                polarity TEXT NOT NULL CHECK(polarity IN ('support','oppose')),
                status TEXT NOT NULL CHECK(status IN ('proposed','accepted','rejected')),
                reason TEXT NOT NULL, kind TEXT NOT NULL,
                conversation_id TEXT REFERENCES eg_conversations(id) ON DELETE CASCADE,
                message_id TEXT, fingerprint TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS eg_reviews(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                observation_id INTEGER NOT NULL REFERENCES eg_observations(id) ON DELETE CASCADE,
                accepted INTEGER NOT NULL CHECK(accepted IN (0,1)), scope TEXT NOT NULL,
                reason TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS eg_audit(
                id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL,
                count INTEGER NOT NULL, created_at TEXT NOT NULL);
        ''')

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _changed(self, action, count=1):
        self.db.execute("UPDATE eg_meta SET value=value+1 WHERE key='version'")
        self.db.execute('INSERT INTO eg_audit(action,count,created_at) VALUES(?,?,?)',
                        (action, count, _now()))

    def _add_memory(self, content, source, kind, scope, status, conversation_id=None, message_id=None):
        fields = [_text(v, n) for v, n in zip((content, source, kind, scope, status),
                                             ('content', 'source', 'kind', 'scope', 'status'))]
        fingerprint = _digest([*fields, conversation_id, message_id])
        self.db.execute('''INSERT OR IGNORE INTO eg_memories(content,source,kind,scope,status,
                        fingerprint,conversation_id,message_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)''',
                        (*fields, fingerprint, conversation_id, message_id, _now()))
        return self.db.execute('SELECT id FROM eg_memories WHERE fingerprint=?', (fingerprint,)).fetchone()[0]

    def add_memory(self, content, source, kind='episodic', scope='global', status='observed'):
        with self.db:
            before = self.db.total_changes
            ident = self._add_memory(content, source, kind, scope, status)
            if self.db.total_changes != before:
                self._changed('add_memory')
            return ident

    def set_project_brief(self, scope, brief, source):
        """Explicit local confirmation; never called by extraction or an agent."""
        require_project_scope(scope)
        content = canonical(normalize_brief(brief))
        source = bounded_text(source, "source", 512)
        with self.db:
            # First write acquires SQLite's write lock; revision uses the same transaction.
            self._changed('set_project_brief')
            revision = self.db.execute("SELECT value FROM eg_meta WHERE key='version'").fetchone()[0]
            self.db.execute("""INSERT INTO eg_project_briefs VALUES(?,?,?,?,?)
                ON CONFLICT(scope) DO UPDATE SET content=excluded.content,
                source=excluded.source, revision=excluded.revision, updated_at=excluded.updated_at""",
                (scope, content, source, revision, _now()))
            result = self.get_project_brief(scope)
        return result

    def get_project_brief(self, scope):
        """Exact project lookup, independent of token matching; never global."""
        if not is_project_scope(scope):
            return None
        row = self.db.execute("SELECT * FROM eg_project_briefs WHERE scope=?", (scope,)).fetchone()
        if row is None:
            return None
        record = {"scope": scope, "brief": json.loads(row["content"]), "source": row["source"],
                  "revision": row["revision"], "updated_at": row["updated_at"], "status": GOAL_STATUS}
        return validate_goal_record(record, scope)

    def clear_project_brief(self, scope):
        """Remove the active objective and conservatively invalidate derived runs."""
        require_project_scope(scope)
        with self.db:
            removed = self.db.execute("DELETE FROM eg_project_briefs WHERE scope=?", (scope,)).rowcount
            if removed:
                self._forget_runs()
                self._changed('clear_project_brief')
        return bool(removed)

    def import_conversation(self, conversation):
        if not isinstance(conversation, dict):
            raise ValueError('conversation must be an object')
        ident = _text(conversation.get('id'), 'conversation.id')
        source = _text(conversation.get('source'), 'conversation.source')
        title = _text(conversation.get('title', ''), 'conversation.title', empty=True)
        messages = conversation.get('messages')
        if not isinstance(messages, list):
            raise ValueError('conversation.messages must be an array')
        prepared, seen = [], set()
        for i, message in enumerate(messages):
            if not isinstance(message, dict):
                raise ValueError('message must be an object')
            mid = _text(message.get('id'), 'message.id')
            if mid in seen:
                raise ValueError(f'duplicate message id: {mid}')
            seen.add(mid)
            role = message.get('role')
            if role not in ('user', 'assistant', 'system', 'developer', 'tool'):
                raise ValueError(f'invalid message role: {role!r}')
            content = _text(message.get('content'), 'message.content')
            created = message.get('created_at')
            if created is not None and not isinstance(created, (str, int, float)):
                raise ValueError('created_at must be a timestamp or null')
            if isinstance(created, (int, float)) and not math.isfinite(created):
                raise ValueError('created_at must be finite')
            prepared.append((ident, mid, i, role, content, None if created is None else str(created)))
        with self.db:
            existing = {r['id']: dict(r) for r in self.db.execute(
                'SELECT * FROM eg_messages WHERE conversation_id=?', (ident,))}
            previous = self.db.execute('SELECT * FROM eg_conversations WHERE id=?', (ident,)).fetchone()
            source_changed = previous is not None and previous['source'] != source
            title_changed = previous is not None and previous['title'] != title
            if previous is None:
                self.db.execute('INSERT INTO eg_conversations VALUES(?,?,?,?)', (ident, title, source, _now()))
            elif source_changed or title_changed:
                self.db.execute('UPDATE eg_conversations SET title=?,source=? WHERE id=?', (title, source, ident))
            # A changed active ChatGPT branch replaces only its removed/edited messages.
            removed = set(existing) - seen
            changed = {p[1] for p in prepared if p[1] in existing and
                       (existing[p[1]]['role'], existing[p[1]]['content']) != (p[3], p[4])}
            timeline_changed = {p[1] for p in prepared if p[1] in existing and
                                (existing[p[1]]['position'], existing[p[1]]['created_at']) != (p[2], p[5])}
            for mid in removed | changed:
                self.db.execute('DELETE FROM eg_observations WHERE conversation_id=? AND message_id=?', (ident, mid))
                self.db.execute('DELETE FROM eg_memories WHERE conversation_id=? AND message_id=?', (ident, mid))
                self.db.execute('DELETE FROM eg_messages WHERE conversation_id=? AND id=?', (ident, mid))
            invalidated = bool(removed or changed or timeline_changed or source_changed)
            if invalidated:
                # A correction can quote or depend on an earlier assistant turn.
                # Its interpretation also depends on ordering and source provenance.
                self.db.execute('DELETE FROM eg_observations WHERE conversation_id=?', (ident,))
            added = skipped = 0
            for p in prepared:
                if p[1] in existing and p[1] not in changed:
                    skipped += 1
                    if p[1] in timeline_changed:
                        self.db.execute('UPDATE eg_messages SET position=?,created_at=? WHERE conversation_id=? AND id=?',
                                        (p[2], p[5], ident, p[1]))
                else:
                    self.db.execute('INSERT INTO eg_messages VALUES(?,?,?,?,?,?)', p)
                    added += 1
                    # Assistant output is retained as context, not promoted as a user fact.
                    if p[3] == 'user':
                        self._add_memory(p[4], _message_source(source, ident, p[1]), 'episodic',
                                         'global', 'user_statement', ident, p[1])
            # Upgrade old ambiguous citations only during this explicit import.
            # Keep memory IDs and ingestion times; reopening a database does no migration.
            citation_updates = 0
            linked = self.db.execute("""SELECT * FROM eg_memories WHERE conversation_id=?
                AND kind='episodic' AND status='user_statement' AND message_id IS NOT NULL""", (ident,)).fetchall()
            for row in linked:
                citation = _message_source(source, ident, row['message_id'])
                if row['source'] != citation:
                    fingerprint = _digest([row['content'], citation, row['kind'], row['scope'], row['status'],
                                           row['conversation_id'], row['message_id']])
                    self.db.execute('UPDATE eg_memories SET source=?,fingerprint=? WHERE id=?',
                                    (citation, fingerprint, row['id']))
                    citation_updates += 1
            if invalidated or citation_updates:
                self._forget_runs()
            if added or invalidated or citation_updates or title_changed or previous is None:
                self._changed('import_conversation', added)
            return {'conversation_id': ident, 'added_messages': added,
                    'skipped_messages': skipped, 'removed_messages': len(removed | changed)}

    def recall(self, query, scope='global', limit=5):
        _text(scope, 'scope')
        if not isinstance(query, str):
            raise ValueError('query must be a string')
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('limit must be between 1 and 100')
        q = _tokens(query)
        if not q:
            return []
        rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM eg_memories WHERE scope IN (?,?) AND kind!='archived'", ('global', scope))]
        vocabulary = [_tokens(row['content']) for row in rows]
        frequencies = {t: sum(t in terms for terms in vocabulary) for t in q}
        matches = []
        for row, terms in zip(rows, vocabulary):
            overlap = q & terms
            if overlap:
                row['score'] = sum(math.log(1 + len(rows) / (1 + frequencies[t])) for t in overlap) / math.sqrt(max(1, len(terms)))
                matches.append(row)
        return sorted(matches, key=lambda x: (x['score'], x['id']), reverse=True)[:limit]

    def forget_memory(self, ident):
        with self.db:
            row = self.db.execute('SELECT * FROM eg_memories WHERE id=?', (ident,)).fetchone()
            found = self.db.execute('DELETE FROM eg_memories WHERE id=?', (ident,)).rowcount > 0
            if found:
                if (row['kind'] == 'episodic' and row['status'] == 'user_statement'
                        and row['conversation_id'] is not None and row['message_id'] is not None):
                    self.db.execute('DELETE FROM eg_observations WHERE conversation_id=? AND message_id=?',
                                    (row['conversation_id'], row['message_id']))
                self._forget_runs()
                self._changed('forget_memory')
            return found

    def _forget_runs(self):
        # Plans can quote retrieved text; deleting all checkpoints is conservative.
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='eg_runs'").fetchone():
            return self.db.execute('DELETE FROM eg_runs').rowcount
        return 0

    def add_observations(self, observations):
        if not isinstance(observations, list):
            raise ValueError('observations must be an array')
        ids = []
        with self.db:
            before = self.db.total_changes
            for item in observations:
                if not isinstance(item, dict):
                    raise ValueError('observation must be an object')
                fields = {k: _text(item.get(k, ''), k, empty=k == 'context')
                          for k in ('rule', 'context', 'correction', 'source')}
                for k, default in [('scope', 'global'), ('polarity', 'support'), ('kind', 'preference'), ('reason', '')]:
                    fields[k] = _text(item.get(k, default), k, empty=k == 'reason')
                if fields['polarity'] not in ('support', 'oppose'):
                    raise ValueError('polarity must be support or oppose')
                cid, mid = item.get('conversation_id'), item.get('message_id')
                if cid is not None:
                    cid = _text(cid, 'conversation_id')
                    if self.db.execute('SELECT 1 FROM eg_conversations WHERE id=?', (cid,)).fetchone() is None:
                        raise ValueError('conversation must be imported before its observations')
                if mid is not None:
                    mid = _text(mid, 'message_id')
                    if cid is not None and self.db.execute('SELECT 1 FROM eg_messages WHERE conversation_id=? AND id=?', (cid, mid)).fetchone() is None:
                        raise ValueError('observation references an unknown message')
                fingerprint = _digest([{k: v for k, v in fields.items() if k != 'reason'}, cid, mid])
                self.db.execute('''INSERT OR IGNORE INTO eg_observations(rule,context,correction,source,
                    scope,polarity,status,reason,kind,conversation_id,message_id,fingerprint,created_at)
                    VALUES(?,?,?,?,?,?,'proposed',?,?,?,?,?,?)''',
                    (fields['rule'], fields['context'], fields['correction'], fields['source'],
                     fields['scope'], fields['polarity'], fields['reason'], fields['kind'], cid, mid, fingerprint, _now()))
                ids.append(self.db.execute('SELECT id FROM eg_observations WHERE fingerprint=?', (fingerprint,)).fetchone()[0])
            if self.db.total_changes != before:
                self._changed('add_observations', len(set(ids)))
        return ids

    def observations(self, status=None):
        if status is not None and status not in ('proposed', 'accepted', 'rejected'):
            raise ValueError('invalid observation status')
        query = 'SELECT * FROM eg_observations'
        args = ()
        if status:
            query += ' WHERE status=?'
            args = (status,)
        return [dict(r) for r in self.db.execute(query + ' ORDER BY id', args)]

    def review_observation(self, ident, accepted, scope=None, reason=''):
        if type(accepted) is not bool:
            raise ValueError('accepted must be a boolean')
        reason = _text(reason, 'reason', empty=True)
        with self.db:
            row = self.db.execute('SELECT * FROM eg_observations WHERE id=?', (ident,)).fetchone()
            if row is None:
                raise KeyError(f'unknown observation: {ident}')
            scope = _text(row['scope'] if scope is None else scope, 'scope')
            self.db.execute('UPDATE eg_observations SET status=? WHERE id=?', ('accepted' if accepted else 'rejected', ident))
            review = self.db.execute('INSERT INTO eg_reviews(observation_id,accepted,scope,reason,created_at) VALUES(?,?,?,?,?)',
                                    (ident, int(accepted), scope, reason, _now())).lastrowid
            self._changed('review_observation')
        return {'id': ident, 'review_id': review, 'status': 'accepted' if accepted else 'rejected',
                'scope': scope, 'polarity': row['polarity']}

    def active_preferences(self, scope='global'):
        _text(scope, 'scope')
        # A rule name alone loses the reviewed answer, especially for interview axes.
        rows = self.db.execute('''SELECT o.rule,o.polarity,o.source,o.reason,o.context,o.correction,o.id AS observation_id,
            r.scope,r.id AS review_id,r.created_at FROM eg_reviews r JOIN eg_observations o ON o.id=r.observation_id
            WHERE o.status='accepted' AND r.accepted=1 AND r.scope IN (?,?)
              AND r.id=(SELECT MAX(id) FROM eg_reviews WHERE observation_id=o.id)
            ORDER BY r.id''', ('global', scope))
        states = {}
        for row in rows:
            states[(row['scope'], row['rule'])] = dict(row)
        merged = {rule: value for (s, rule), value in states.items() if s == 'global'}
        if scope != 'global':
            merged.update({rule: value for (s, rule), value in states.items() if s == scope})
        return sorted((v for v in merged.values() if v['polarity'] == 'support'), key=lambda v: v['rule'])

    def profile(self, scope='global'):
        return {'version': self.db.execute("SELECT value FROM eg_meta WHERE key='version'").fetchone()[0],
                'scope': scope, 'preferences': self.active_preferences(scope)}

    def forget_conversation(self, ident):
        with self.db:
            counts = {name: self.db.execute(f'SELECT COUNT(*) FROM eg_{name} WHERE conversation_id=?', (ident,)).fetchone()[0]
                      for name in ('messages', 'memories', 'observations')}
            counts['conversations'] = self.db.execute('DELETE FROM eg_conversations WHERE id=?', (ident,)).rowcount
            if counts['conversations']:
                counts['runs'] = self._forget_runs()
                self._changed('forget_conversation', counts['conversations'])
        return counts

    def purge(self):
        """Erase this database's data, including prototype tables and derived runs.

        External backups and imported source files are intentionally outside scope.
        VACUUM and secure_delete reduce SQLite remnants; storage-device erasure is
        not guaranteed by a software database operation.
        """
        tables = [r[0] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                  if r[0].startswith('eg_') or r[0] in ('memory', 'feedback')]
        version = self.profile()['version']
        with self.db:
            self.db.execute('PRAGMA defer_foreign_keys=ON')
            for name in tables:
                self.db.execute('DELETE FROM "' + name.replace('"', '""') + '"')
            self.db.execute("INSERT INTO eg_meta(key,value) VALUES('version',?)", (version + 1,))
            self.db.execute("INSERT INTO eg_audit(action,count,created_at) VALUES('purge',?,?)", (len(tables), _now()))
        self.db.execute('VACUUM')
        return {'purged_tables': len(tables), 'version': version + 1}

    def backup(self, path):
        destination = Path(path)
        if destination.exists():
            raise FileExistsError('backup destination already exists')
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with destination.open('xb'):
            pass
        destination.chmod(0o600)
        try:
            target = sqlite3.connect(str(destination))
            try:
                self.db.backup(target)
            finally:
                target.close()
        except BaseException:
            destination.unlink(missing_ok=True)
            raise

    def stats(self):
        return {name: self.db.execute(f'SELECT COUNT(*) FROM eg_{name}').fetchone()[0]
                for name in ('conversations', 'messages', 'memories', 'observations', 'reviews')}
