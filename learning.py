"""Local lookup memory and review schedule, independent of favorites and notes."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import ntpath
import re
import sqlite3

import academic
import offline
import server


def _today():
    return date.today()


def explanation_style(item):
    """Only generic writing instructions may leave the device, never the record."""
    if item and item['rating']=='easy':
        return 'Define the term in concise academic English. Mention a useful distinction.'
    if item and (item['rating'] in ('hard','again') or item['count']>=3 and not item['rating']):
        return 'Define the term in simple English. Give one short, concrete example.'
    return ''


_FIELDS = {label: key for key, label in academic.MODES.items()}
_WORD = re.compile(r"[A-Za-z0-9À-ÖØ-öø-ɏΑ-ω][A-Za-z0-9À-ÖØ-öø-ɏΑ-ω'’&+#‐‑–-]*")
_INITIALS = re.compile(r'(?:[A-Za-z]\.){2,}[A-Za-z]?')


def _term(word):
    """Accept English terms, never the selected paragraph or an arbitrary payload."""
    if not isinstance(word, str) or len(word) > 100 or not word.isprintable():
        return ''
    parts = word.split()
    if not 1 <= len(parts) <= 7 or not re.search('[A-Za-z]', word):
        return ''
    if any(not (_WORD.fullmatch(part) or _INITIALS.fullmatch(part)) for part in parts):
        return ''
    if re.match(r'(?i)^sk-[a-z0-9_-]{12,}', word.strip()):
        return ''
    return ' '.join(parts)


def _paper_label(paper):
    if not isinstance(paper, str) or not paper.isprintable():
        return ''
    # A client should pass only the explicitly enabled document's display name.
    # Even if handed a path, never persist its parent directories or drive.
    name = ntpath.basename(paper.strip())
    return name if 0 < len(name) <= 160 and name not in ('.', '..') else ''


def _add(db, word, count, seen, field):
    db.execute('''INSERT INTO learning_terms
                  (lookup_key, word, count, field, first_seen, last_seen, due)
                  VALUES (?, ?, ?, ?, ?, ?, ?)
                  ON CONFLICT(lookup_key) DO UPDATE SET
                    count=count+excluded.count,
                    first_seen=MIN(first_seen,excluded.first_seen),
                    last_seen=MAX(last_seen,excluded.last_seen),
                    field=CASE WHEN excluded.field IN ('auto','off')
                               THEN field ELSE excluded.field END''',
               (offline.key(word), word, count, field, seen, seen, seen))


def _install(db):
    # Table creation and the historical snapshot commit together. Forget/clear
    # delete rows, never the table, so a restart cannot import forgotten words.
    db.execute('''CREATE TABLE learning_terms (
        lookup_key TEXT PRIMARY KEY, word TEXT NOT NULL, count INTEGER NOT NULL,
        field TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
        due TEXT NOT NULL, interval INTEGER NOT NULL DEFAULT 0,
        reviews INTEGER NOT NULL DEFAULT 0, rating TEXT NOT NULL DEFAULT '')''')
    db.execute('''CREATE TABLE learning_sources (
        lookup_key TEXT NOT NULL REFERENCES learning_terms(lookup_key) ON DELETE CASCADE,
        paper_key TEXT NOT NULL, title TEXT NOT NULL, hits INTEGER NOT NULL,
        PRIMARY KEY(lookup_key, paper_key))''')
    db.execute('CREATE INDEX learning_by_paper ON learning_sources(paper_key, lookup_key)')
    db.execute('CREATE INDEX learning_by_due ON learning_terms(due)')
    # The old table has only the latest timestamp for each dictionary. Retain
    # the earliest and latest *known* dates across dictionaries.
    for row in db.execute('SELECT word, count, searched_at FROM history ORDER BY searched_at'):
        word = _term(row['word'])
        if not word or not isinstance(row['count'], int) or row['count'] < 1:
            continue
        try:
            day = datetime.fromisoformat(row['searched_at']).astimezone().date()
        except (TypeError, ValueError, OSError, OverflowError):
            day = _today()
        _add(db, word, row['count'], day.isoformat(), 'auto')


def _installed(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='learning_terms'").fetchone()


@contextmanager
def _db(write=False, database=None):
    with (database or server.database)() as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        if write or not _installed(db):
            # Re-check after acquiring SQLite's write lock for concurrent starts.
            db.execute('BEGIN IMMEDIATE')
            if not _installed(db):
                _install(db)
        else:
            db.execute('BEGIN')
        yield db


def initialize(*, database=None):
    """Call once after the history table exists and before serving new lookups."""
    with _db(database=database):
        pass


def _read(db, where, args, limit, today):
    # Limit terms before joining papers so multiple sources never reduce the
    # number of words shown. One snapshot covers counts, schedule and sources.
    sql = f'''WITH chosen AS (
                SELECT * FROM learning_terms t WHERE {where}
                ORDER BY (due<=?) DESC, count DESC, due, last_seen DESC, lookup_key
                LIMIT ?)
              SELECT chosen.*, s.title, s.hits FROM chosen
              LEFT JOIN learning_sources s USING(lookup_key)
              ORDER BY (due<=?) DESC, count DESC, due, last_seen DESC, lookup_key,
                       s.hits DESC, s.paper_key'''
    result = []
    last = None
    for row in db.execute(sql, (*args, today, limit, today)):
        if row['lookup_key'] != last:
            last = row['lookup_key']
            item = {k:row[k] for k in row.keys() if k not in ('lookup_key','title','hits')}
            item.update(is_due=row['due'] <= today, papers=[], paper_counts={})
            result.append(item)
        if row['title']:
            item['papers'].append(row['title'])
            item['paper_counts'][row['title']] = row['hits']
    return result


def _one(db, key, today):
    data = _read(db, 'lookup_key=?', (key,), 1, today)
    return data[0] if data else None


def record(word, field='auto', paper='', *, database=None):
    """Count one user lookup. UI refreshes and practice should use summary()."""
    word = _term(word)
    if not word:
        return None
    if not isinstance(field, str):
        field = 'auto'
    if field not in academic.MODES:
        field = _FIELDS.get(field, 'auto')
    title, key, today = _paper_label(paper), offline.key(word), _today().isoformat()
    with _db(write=True,database=database) as db:
        _add(db, word, 1, today, field)
        if title:
            db.execute('''INSERT INTO learning_sources VALUES (?,?,?,1)
                          ON CONFLICT(lookup_key,paper_key) DO UPDATE SET hits=hits+1''',
                       (key, title.casefold(), title))
        return _one(db, key, today)


def summary(word):
    key = offline.key(_term(word))
    if not key:
        return None
    with _db() as db:
        return _one(db, key, _today().isoformat())


def rows(query='', due_only=False, limit=250):
    """Find by term or paper label. Pass limit=None for an explicit full export."""
    today = _today().isoformat()
    query = offline.key(query)
    where, args = ['1'], []
    if due_only:
        where.append('due <= ?')
        args.append(today)
    if query:
        where.append('''(instr(lookup_key, ?) OR EXISTS (
                     SELECT 1 FROM learning_sources s
                     WHERE s.lookup_key=t.lookup_key AND instr(s.paper_key, ?)))''')
        args.extend((query, query))
    with _db() as db:
        return _read(db, ' AND '.join(where), args, -1 if limit is None else max(0,limit), today)


def review(word, rating):
    """Schedule from the reader's local calendar day, never by elapsed hours."""
    key, today = offline.key(_term(word)), _today()
    if rating not in ('again','hard','good','easy'):
        raise ValueError('请选择有效的复习等级。')
    with _db(write=True) as db:
        old = db.execute('SELECT interval FROM learning_terms WHERE lookup_key=?', (key,)).fetchone()
        if not old:
            return None
        days = old['interval']
        gap = {'again':1, 'hard':max(2,days//2), 'good':max(4,days*2), 'easy':max(7,days*3)}
        interval = min(180, gap[rating])
        due = (today + timedelta(days=interval)).isoformat()
        db.execute('''UPDATE learning_terms SET rating=?, interval=?, due=?, reviews=reviews+1
                      WHERE lookup_key=?''', (rating, interval, due, key))
        return _one(db, key, today.isoformat())


def forget(word):
    with _db(write=True) as db:
        cursor = db.execute('DELETE FROM learning_terms WHERE lookup_key=?', (offline.key(_term(word)),))
        return cursor.rowcount > 0


def clear():
    with _db(write=True) as db:
        return db.execute('DELETE FROM learning_terms').rowcount


def related(word, limit=4):
    """Prefer terms encountered in the same papers, then the same explicit field."""
    key = offline.key(_term(word))
    with _db() as db:
        origin = db.execute('SELECT field FROM learning_terms WHERE lookup_key=?', (key,)).fetchone()
        if not origin:
            return []
        field = origin['field'] if origin['field'] not in ('auto','off') else ''
        items = db.execute('''WITH shared AS (
                SELECT b.lookup_key, COUNT(*) AS overlap FROM learning_sources a
                JOIN learning_sources b ON a.paper_key=b.paper_key
                WHERE a.lookup_key=? GROUP BY b.lookup_key)
            SELECT t.word FROM learning_terms t LEFT JOIN shared USING(lookup_key)
            WHERE lookup_key<>? AND (shared.overlap>0 OR t.field=?)
            ORDER BY shared.overlap DESC, (t.field=?) DESC, t.count DESC,
                     t.last_seen DESC, t.lookup_key LIMIT ?''', (key, key, field, field, max(0,limit)))
        return [item['word'] for item in items]
