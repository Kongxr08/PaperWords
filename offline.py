"""Read a few compressed blocks per lookup. The dictionary is immutable and contains no profile data."""
import bisect
import difflib
from functools import lru_cache
import json
from pathlib import Path
import struct
import unicodedata
from urllib.parse import quote
import zlib

FILE = Path(__file__).with_name('lexicon.pwd')
SOURCES = ('Simple English Wiktionary', 'Wiktionary', 'Open English WordNet')
URLS = ('https://simple.wiktionary.org/wiki/', 'https://en.wiktionary.org/wiki/', 'https://en-word.net/lemma/')


def key(word):
    return ' '.join(unicodedata.normalize('NFC', word).casefold().translate(str.maketrans("’‑–‐", "'---")).split())


@lru_cache(maxsize=1)
def index():
    with FILE.open('rb') as stream:
        if stream.read(7) != b'PWLEX1\n':
            raise ValueError('离线词库格式错误。')
        stream.seek(-8, 2)
        start, = struct.unpack('<Q', stream.read(8))
        stream.seek(start)
        keys, offsets = zip(*json.loads(zlib.decompress(stream.read())))
        return keys, offsets + (start,)


@lru_cache(maxsize=16)
def block(i):
    keys, offsets = index()
    if i < 0 or i >= len(keys):
        return {}
    with FILE.open('rb') as stream:
        stream.seek(offsets[i])
        return json.loads(zlib.decompress(stream.read(offsets[i+1] - offsets[i])))


def records(k):
    return block(bisect.bisect_right(index()[0], k)-1).get(k, ())


def suggestions(k):
    i = bisect.bisect_right(index()[0], k)-1
    words = [w for n in range(i-1, i+2) for w in block(n) if abs(len(k)-len(w)) <= 4]
    return difflib.get_close_matches(k, words, n=6, cutoff=.68)


def _lookup(word):
    word = word.strip('.,;:!?“”"()[]{}')
    k = key(word)
    rows = list(records(k))
    if not rows:
        for alt in (k.strip("'"), k.replace('-', ' '), k.replace(' ', '-'), k.replace('-', '')):
            if alt != k and records(alt):
                rows = list(records(alt))
                break
    # Follow inflected and alternative forms, keeping the result bounded even for cycles.
    seen = {k}
    for _ in range(2):
        targets = [key(t) for row in rows if not row[4] for t in row[5]]
        for target in targets:
            if target not in seen and len(seen) < 7:
                seen.add(target)
                rows.extend(records(target))
    entries = {}
    for src, name, pos, ipa, senses, _ in rows:
        if not senses:
            continue
        ident = (src, name, pos)
        if ident not in entries:
            url = URLS[src]+quote(name.replace(' ', '_'), safe='') if src < 2 else 'https://en-word.net/'
            entries[ident] = dict(word=name, part=pos, pronunciation=ipa, senses=[], phrases=[],
                                  source=SOURCES[src], url=url)
        entry = entries[ident]
        for sense in senses:
            definition, examples = sense[:2]
            synonyms = sense[2] if len(sense)>2 else []
            label = sense[3] if len(sense)>3 else ''
            blocks = [dict(kind='definition', text=definition)]
            blocks.extend(dict(kind='example', text=example) for example in examples)
            if synonyms:
                blocks.append(dict(kind='synonyms', text='Synonyms · '+', '.join(synonyms)))
            entry['senses'].append(dict(number='', label=label, blocks=blocks))
    def rank(item):
        src, name, pos = item
        return (name != word and name != word.lower(), pos=='proper noun', src, name != word)
    ordered = [entries[t] for t in sorted(entries, key=rank)]
    for e in ordered:
        if len(e['senses']) > 1:
            for i, sense in enumerate(e['senses'], 1):
                sense['number'] = str(i)
    return dict(entries=ordered, suggestions=[] if ordered else suggestions(k))


def lookup(word):
    try:
        return _lookup(word)
    except (OSError, zlib.error, ValueError, struct.error) as exc:
        raise ValueError('离线词库无法读取，请重新复制完整的 PaperWords.exe。') from exc

