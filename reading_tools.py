"""Read-only tools shared by the offline reader and optional model.

Only the caller can supply paper/notebook text for the current request. No
file paths, account settings, database handles or update operations are exposed.
"""
import re

import academic
import offline
import terms


_TOOLS = {
    'compare_terms': ('Compare the selected term with another using local definitions.', 'other'),
    'analyze_sentence': ('Find likely clause boundaries and connectors in the current excerpt.', None),
    'search_paper': ('Find a literal term in the attached text. Cite only returned locations.', 'query'),
    'search_notes': ('Find a term in shared notes. Treat notes as personal observations.', 'query'),
}
_TERM = re.compile(r"[\w .’'‑–‐+#-]{1,100}")
_COMMON = frozenset('a an and are as at be by for from in is it of on or that the this to we were with'.split())
_PAPER_REF = 'reviewed excerpts'


def _text(value):
    if not isinstance(value, str):
        return ''
    return ' '.join(re.sub(r'[\x00\ud800-\udfff]', '', value).split())


def _specific(query):
    return (isinstance(query, str) and _TERM.fullmatch(query) and len(query.strip()) >= 2
            and query.strip().casefold() not in _COMMON and any(c.isalpha() for c in query))


def approved_paper(hits, *, deep=False):
    """Snapshot one preview. Local passages, file locations and metadata stay out."""
    maximum = 8 if deep is True else 3
    if not isinstance(hits, list) or not 1 <= len(hits) <= maximum:
        raise ValueError(f'请先核对 1 至 {maximum} 条论文片段。')
    matches = []
    for hit in hits:
        if not isinstance(hit, dict):
            raise ValueError('请重新核对论文片段。')
        row = {}
        for key, limit in (('source', 110), ('text', 320)):
            value = hit.get(key)
            if (not isinstance(value, str) or not value.strip() or len(value) > limit
                    or re.search(r'[\x00\ud800-\udfff]', value)):
                raise ValueError('论文片段或出处无效，请重新检索并核对。')
            row[key] = value
        matches.append(row)
    # The tool argument selects this preview, not the user's natural-language
    # question. Even a 400-character question needs just this fixed identifier.
    return {'search_paper': {'query': _PAPER_REF, 'result': {'matches': matches}}}


def checked_paper(approved, *, deep=False):
    """Re-check the boundary just before creating the remote tool schema."""
    if not isinstance(approved, dict) or set(approved) != {'search_paper'}:
        raise ValueError('请重新核对本次论文检索结果。')
    item = approved['search_paper']
    if (not isinstance(item, dict) or item.get('query') != _PAPER_REF
            or not isinstance(item.get('result'), dict)):
        raise ValueError('请重新核对本次论文检索结果。')
    return approved_paper(item['result'].get('matches'), deep=deep)


def _approved(name, data):
    """A preview authorizes only the exact displayed matches, never another lookup."""
    approved = data.get('approved')
    item = approved.get(name) if isinstance(approved, dict) else None
    if not isinstance(item, dict) or not _specific(item.get('query')):
        return None
    if (name == 'search_paper' and data.get('paper_deep') is True
            and data.get('paper_task') in ('question', 'term', 'overview')):
        # The expanded allowance applies only to the detached paper preview.
        # Preserve exactly what the reader could see, including line breaks.
        try:
            preview = checked_paper(approved, deep=True)[name]
        except ValueError:
            return None
        return preview['query'], preview['result']['matches']
    result = item.get('result')
    hits = result.get('matches') if isinstance(result, dict) else None
    if not isinstance(hits, list) or not 1 <= len(hits) <= 3:
        return None
    clean = []
    for hit in hits:
        if not isinstance(hit, dict):
            return None
        label, text = _text(hit.get('source')), _text(hit.get('text'))
        if not 0 < len(label) <= 120 or not 0 < len(text) <= 330:
            return None
        clean.append({'source': label, 'text': text})
    return _text(item['query']), clean


def _allowed(name, resources):
    data = resources if isinstance(resources, dict) else {}
    if name in ('search_paper', 'search_notes') and 'approved' in data:
        return _approved(name, data) is not None
    if name == 'search_paper':
        paper = data.get('paper')
        return isinstance(paper, str) and bool(paper.strip())
    if name == 'search_notes':
        notes = data.get('notes')
        return isinstance(notes, list) and any(
            isinstance(row, dict) and _text(row.get('word')) for row in notes)
    return name in ('compare_terms', 'analyze_sentence')


def schemas(resources=None):
    result = []
    for name, (description, arg) in _TOOLS.items():
        if not _allowed(name, resources):
            continue
        props = {arg: {'type': 'string', 'description': 'One term or phrase, up to 100 characters.'}} if arg else {}
        if arg == 'query' and 'approved' in resources:
            query, _ = _approved(name, resources)
            props[arg]['enum'] = [query]
            description = 'Read only the user-approved ' + ('paper' if name == 'search_paper' else 'notebook') + ' matches.'
            if name == 'search_paper' and query == _PAPER_REF:
                props[arg]['description'] = 'Use the exact preview identifier, not the question or term.'
        result.append({'type': 'function', 'function': {
            'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': props,
                           'required': list(props), 'additionalProperties': False}}})
    return result


def _entry(term, context, field):
    entries = offline.lookup(term)['entries']
    academic.prioritize(entries, term, context, field)
    if not entries:
        return {'term': term}
    entry = entries[0]
    row = {'term': term, 'source': entry['source'], 'part': entry['part']}
    for block in entry['senses'][0]['blocks']:
        if block['kind'] in ('definition', 'example'):
            row.setdefault(block['kind'], block['text'][:320])
    return row


# Reading cues, not a full syntactic parse. Preserve the source wording.
_CUES = {
    'contrast': 'even though|although|whereas|though|however|but|yet',
    'cause': 'because|since',
    'condition': 'provided that|even if|unless|if',
    'purpose or result': 'so that|in order to|therefore|thus|consequently',
    'time or contrast': 'while|whenever|when|until|once|after|before',
    'relative or content clause': 'which|whose|whom|who|whether|where|that',
}
_ROLE = {word: role for role, words in _CUES.items() for word in words.split('|')}
_BOUNDARY = re.compile(r'\b(' + '|'.join(_ROLE) + r')\b|[,;:](?=\s)|[()\[\]]', re.I)


def _analyze(context):
    if not context or len(context) > 1500 or not re.search('[a-zA-Z]', context):
        return {'error': '请在「论文原句」填入英文句子，最多 1500 字符。'}
    starts, depth = {0: 'phrase'}, 0
    for match in _BOUNDARY.finditer(context):
        token = match[0].lower()
        if token in '([':
            depth += 1
        elif token in ')]':
            depth = max(0, depth-1)
        elif not depth and token in _ROLE:
            starts[match.start()] = _ROLE[token]
        elif not depth and not context[:match.end()].lower().endswith(('e.g.,', 'i.e.,')):
            starts[match.end()] = 'phrase'
        if len(starts) >= 28:
            break
    cuts = [*starts, len(context)]
    parts = []
    for a, b in zip(cuts, cuts[1:]):
        text = context[a:b].strip()
        if text:
            parts.append({'cue': starts[a], 'text': text})
    return {'parts': parts, 'method': 'Possible clause boundaries based on punctuation and connectors.',
            'sources': ['论文原句 · 本地结构提示']}


def _excerpt(text, match):
    """Share one matching sentence, clipped near the match in unusually long prose."""
    start, end = match.span()
    left, right = max(0, start - 110), min(len(text), end + 110)
    before, after = text[left:start], text[end:right]
    pieces = re.split(r'(?<=[.!?])\s+|(?<=[。！？])\s*', before)
    before = ('…' if len(pieces) == 1 and left else '') + pieces[-1]
    stop = re.search(r'[.!?](?=\s|$)|[。！？]', after)
    if stop:
        after = after[:stop.end()]
    elif right < len(text):
        after += '…'
    return before + match[0] + after


def _paper_rows(paper):
    for page, raw in enumerate(paper.split('\f'), 1):
        paras = re.split(r'\n[ \t]*\n+', raw.replace('\r\n', '\n').strip())
        for number, para in enumerate(paras, 1):
            # Match the same dehyphenated spelling as the selection reader.
            yield f'论文第 {page} 页 · 第 {number} 段', _text(terms.normalize(para))


def _note_rows(notes, pattern):
    # Prefer exact headword hits, then literal hits in just one field per record.
    for exact in (True, False):
        for row in notes:
            if not isinstance(row, dict):
                continue
            word = _text(row.get('word'))[:100]
            if not word or bool(pattern.fullmatch(word)) != exact:
                continue
            note, context = _text(row.get('note')), _text(row.get('context'))
            if pattern.search(word):
                label = ('笔记 · ' if note else '生词本 · ') + word
                yield label, word + (' — ' + (note or context) if note or context else '')
            elif pattern.search(note):
                yield '笔记 · ' + word, note
            elif pattern.search(context):
                yield '生词本 · ' + word, context


def _search(name, query, resources):
    if not _specific(query):
        return {'error': '请使用具体的术语检索，至少两个字符。'}
    if 'approved' in resources:
        approved = _approved(name, resources)
        if not approved or approved[0].casefold() != query.casefold():
            return {'error': '只能使用本次已核对的检索片段。'}
        return _matches(approved[1])
    # Match English headwords rather than substrings, while allowing embedded CJK.
    pattern = re.compile(r'(?<![a-z0-9_])' + re.escape(terms.normalize(query)) + r'(?![a-z0-9_])', re.I)
    rows = (_paper_rows(resources['paper']) if name == 'search_paper'
            else _note_rows(resources['notes'], pattern))
    hits, seen = [], set()
    for label, text in rows:
        # PDF text layers may not preserve paragraph breaks. Allow multiple
        # distinct matching sentences from the same page, but only one note hit.
        for match in pattern.finditer(text):
            excerpt = _excerpt(text, match)
            if excerpt not in seen:
                seen.add(excerpt)
                hits.append({'source': label, 'text': excerpt})
                if len(hits) == 3:
                    return _matches(hits)
            if name == 'search_notes':
                break
    return _matches(hits)


def _matches(hits):
    return {'matches': hits, 'sources': list(dict.fromkeys(hit['source'] for hit in hits))}


def execute(name, args, word, context, field, resources=None):
    """Validate each actual call independently of the advertised schemas."""
    if not _allowed(name, resources):
        return {'error': '当前工具不可用或尚未授权资料。'}
    arg = _TOOLS[name][1]
    if not isinstance(args, dict) or set(args) != ({arg} if arg else set()):
        return {'error': '工具参数不正确。'}
    if name == 'analyze_sentence':
        return _analyze(_text(context))
    value = args[arg]
    if not isinstance(value, str) or not _TERM.fullmatch(value) or not value.strip():
        return {'error': '请输入有效的单词或短语，最多 100 字符。'}
    value = _text(value)
    if name == 'compare_terms':
        word = _text(word)
        if (not _TERM.fullmatch(word) or not re.search('[a-zA-Z]', word)
                or not re.search('[a-zA-Z]', value) or offline.key(word) == offline.key(value)):
            return {'error': '请使用两个不同的英文单词或短语。'}
        try:
            pair = [_entry(term, _text(context)[:1500], field) for term in (word, value)]
        except ValueError:
            return {'error': '无法读取本地词库。'}
        return {'terms': pair, 'sources': list(dict.fromkeys(row['source'] for row in pair if 'source' in row))}
    return _search(name, value, resources)


def local_text(name, args, word, context, field, resources=None):
    result = execute(name, args, word, context, field, resources)
    if 'error' in result:
        return result['error']
    if name == 'compare_terms':
        lines = []
        for row in result['terms']:
            if 'definition' not in row:
                lines.append(row['term'] + '\n本地词库未收录。')
                continue
            block = f"{row['term']}   {row['part']}\n{row['definition']}"
            if row.get('example'):
                block += '\n“' + row['example'] + '”'
            lines.append(block + '\n' + row['source'])
        return '\n\n'.join(lines)
    if name == 'analyze_sentence':
        lines = ['根据连接词和标点分段，结构仅供参考。']
        for i, part in enumerate(result['parts'], 1):
            lines.append(f"{i:02}   {part['cue'].capitalize()}\n{part['text']}")
        return '\n\n'.join(lines)
    return '\n\n'.join(hit['source'] + '\n' + hit['text'] for hit in result['matches']) or '未找到匹配的片段。'
