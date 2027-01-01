"""Conservative, offline checks on claims and the approved paper excerpts only.

This is a reference, wording and result consistency check, not textual entailment.
Nothing here needs a model, the opened file, or its surrounding paragraphs.
"""
from decimal import Decimal, InvalidOperation
import re
import unicodedata


PAGE_REF = re.compile(
    r'(?:第\s*(?P<page>\d+)\s*页(?:\s*[·•,，:：、/-]?\s*第?\s*(?P<para>\d+)\s*段)?'
    r'|\b(?:page\s+|p\.\s*)(?P<en_page>\d+)(?:\s*[·•,:/-]?\s*'
    r'(?:para(?:graph)?\.?|¶)\s*(?P<en_para>\d+))?)', re.I)


def location(match):
    return (match['page'] or match['en_page'], match['para'] or match['en_para'])


_PREFIX = re.compile(
    r'^\s*(?:[-*•]|\d+[.)、])?\s*\*{0,2}[\[【(（]?\s*'
    r'(?:(?P<quote>原文(?:依据|引用)?|original text|quote)|'
    r'(?P<inference>AI\s*解读|解读|推断|interpretation|inference)|'
    r'(?P<insufficient>证据不足|依据不足|insufficient(?: evidence)?))'
    r'\s*(?:[\]】)）]|[:：]|\*\*)\s*\**\s*[:：]?\s*\**\s*', re.I)
_WRAPPED = re.compile(r'[\[【]([^\[\]【】\n]{1,260})[\]】]|[(（]([^()（）\n]{1,260})[)）]')
_QUOTED = re.compile(r'"([^"\n]+)"|“([^”\n]+)”|「([^」\n]+)」|‘([^’\n]+)’')
_TOKEN = re.compile('[\ue000\ue002]([0-9]+)[\ue001\ue003]')
_BOUNDARY = re.compile(
    r'(?<=[。！？!?])\s*|(?<=\ue003)\s*(?=[A-Z\u4e00-\u9fff\[【\ue000])'
    r'|(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bal\.)(?<!\bFig\.)(?<!\bvs\.)'
    r'(?<=\.)\s+(?=[A-Z\u4e00-\u9fff\[【\ue000\ue002])')


def _lines(answer):
    """Protect quotations and references before splitting prose into sentences."""
    saved = []
    def save(text, ref):
        saved.append((text, ref))
        return ('\ue002%d\ue003' if ref else '\ue000%d\ue001') % (len(saved)-1)
    def wrapped(m):
        value = (m[1] or m[2]).strip()
        return save(value, True) if PAGE_REF.match(value) else m[0]

    answer = re.sub('[\ue000-\ue003]', '', answer)
    answer = _QUOTED.sub(lambda m:save(m[0], False), answer)
    answer = _WRAPPED.sub(wrapped, answer)
    answer = PAGE_REF.sub(lambda m:save(m[0], True), answer)
    chunks = []
    for line in answer.splitlines():
        for chunk in _BOUNDARY.split(line.strip()):
            label = _PREFIX.match(chunk)
            if label:
                chunk = chunk[label.end():]
            refs = []
            def restore(m):
                value, ref = saved[int(m[1])]
                if ref:
                    refs.append(value)
                    return ''
                return value
            text = _TOKEN.sub(restore, chunk).strip()
            text = re.sub(r'\s+([.,;!?。；，！？])',r'\1',text)
            if text.strip(' .。;；,，'):
                chunks.append((text, label.lastgroup if label else None, refs))
            elif refs and chunks:
                chunks[-1][2].extend(refs)
    return chunks


def _resolve(refs, hits):
    """Match an actual page and paragraph. Reject a conflicting named section."""
    indices = []
    invalid = []
    for ref in refs:
        matches = list(PAGE_REF.finditer(ref))
        for m in matches:
            page, para = location(m)
            suffix = ref[m.end():].strip(' ·•,，:：') if len(matches)==1 else ''
            found = False
            for i, hit in enumerate(hits):
                source = hit['source'].strip()
                at = PAGE_REF.match(source)
                if not para or not at or location(at)!=(page,para):
                    continue
                section = source[at.end():].strip(' ·•,，:：')
                if suffix and section.casefold()!=suffix.casefold():
                    continue
                found = True
                if i not in indices:
                    indices.append(i)
            if not found:
                invalid.append(m[0][:45]+(' · '+suffix[:30] if suffix else ''))
    return indices, invalid


def _literal(text):
    return ' '.join(unicodedata.normalize('NFC', text).split())


def _contains(source, phrase):
    # No partial matches inside words or numbers. Capitalisation is significant.
    if not re.search(r'\w',phrase):
        return False
    for m in re.finditer(r'(?<![A-Za-z0-9_])'+re.escape(phrase)+r'(?![A-Za-z0-9_])',source):
        # A fragment beginning inside a negation could invert the finding.
        if re.search(r'(?:\b(?:not|never|no|without)\s+(?:(?:an?|statistically|significant(?:ly)?)\s+){0,3}|non-|[不未无]|没有|未能)$',source[:m.start()],re.I):
            continue
        if phrase[0].isdigit() and re.search(r'(?:[<>≤≥=−-]\s*|\d[.,])$',source[:m.start()]):
            continue
        if phrase[-1].isdigit() and re.match(r'\s*(?:%|％|‰|percent\b|[.,]\d)',source[m.end():],re.I):
            continue
        return True
    return False


def _direct(text):
    content = text.rstrip('.。').strip()
    quote = _QUOTED.fullmatch(content)
    return _literal(next(g for g in quote.groups() if g) if quote else content)


_NUMBER = re.compile(
    r'(?<![a-zA-Z0-9_.])(?:(?P<relation><=|>=|<|>|≤|≥)\s*)?'
    r'(?P<number>[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:e[+-]?\d+)?|[+\-−]?\.\d+)'
    r'(?:\s*(?P<unit>percentage points?\b|percent(?:age)?\b|per cent\b|%|‰|个百分点|'
    r'milliseconds?|seconds?|ms|s|kg|mg|km|mm|cm|毫米|厘米|毫秒|秒))?(?![a-zA-Z0-9_])',
    re.I)
_METRICS = [
    ('accuracy',r'\baccuracy\b|准确率|正确率'),
    ('precision',r'\bprecision\b|精确率|查准率'),
    ('recall',r'\brecall\b|召回率|查全率'),
    ('error',r'\berror(?: rate)?\b|错误率|误差'),
    ('f1',r'\bf1\b|F1值'),
    ('auc',r'\bauc\b'),
]
_METRIC = re.compile('|'.join(f'(?P<{key}>{expr})' for key,expr in _METRICS),re.I)


def _results(text):
    text=unicodedata.normalize('NFKC',text).replace('−','-')
    last=0
    for match in _NUMBER.finditer(text):
        raw=match['number'].replace(',','')
        try:
            value=Decimal(raw)
        except InvalidOperation:
            continue
        unit=(match['unit'] or '').lower()
        if unit.startswith('percentage point') or unit=='个百分点':
            unit='pp'
        elif unit in ('per cent','percent','percentage'):
            unit='%'
        unit={'millisecond':'ms','milliseconds':'ms','毫秒':'ms','second':'s','seconds':'s',
              '秒':'s','毫米':'mm','厘米':'cm'}.get(unit,unit)
        rel=match['relation'] or ''
        rel={'≤':'<=','≥':'>='}.get(rel,rel)
        near=text[max(last,match.start()-44):match.start()]
        metrics=list(_METRIC.finditer(near))
        metric=metrics[-1].lastgroup if metrics else ''
        yield (rel,value,unit),metric,match[0].strip()
        last=match.end()


_UP=re.compile(r'\b(?:increas\w*|rose|rise\w*|higher|grew|improv\w*)\b|提高|提升|增长|上升|增加|更高|升至',re.I)
_DOWN=re.compile(r'\b(?:decreas\w*|fell|fall\w*|lower|declin\w*|reduc\w*|drop\w*)\b|减少|下降|降低|更低|降至',re.I)
_NEGATED_CHANGE=re.compile(
    r"(?:\b(?:never|not|no|without|failed\s+to)|n['’]t)\s+(?:(?:an?|any|significant(?:ly)?|statistically)\s+){0,3}$"
    r"|(?:不|未|无|没有|未能)(?:显著|明显)?$",re.I)
_NEGATIVE=re.compile(r'\b(?:not|no|without|never|non[- ]?significant|insignificant)\b|未见|未能|不显著|无显著|没有',re.I)
_SIGNIFICANT=re.compile(r'significan|显著',re.I)
_CAUSAL=re.compile(r'\b(?:causes?|caused|proves?|proved)\b|导致|证明了',re.I)
_OBSERVATIONAL=re.compile(r'\b(?:associat\w*|correlat\w*|observational)\b|相关性|相关联|观察性',re.I)
_FILLER = set('about after also authors before between cited data evidence excerpt excerpts finding '
              'from have into more paper report reports research result results show shows study '
              'suggest suggests than that these they this those were what which with'.split())


def _terms(text):
    # A shared stem is a reason to inspect the passage, never proof of entailment.
    return {w[:5] for w in re.findall(r'[a-z]{4,}',text.lower()) if w not in _FILLER}


def _check_results(text, excerpts):
    values={}
    for excerpt in excerpts:
        for key,metric,_ in _results(excerpt):
            values.setdefault(key,set()).add(metric)
    for key,metric,display in _results(text):
        if key not in values:
            return f'所引片段未找到匹配的数字或单位（{display[:36]}），请核对。'
        if metric and metric not in values[key] and '' not in values[key]:
            return f'数值 {display[:36]} 对应的指标可能有误。'
    source=' '.join(excerpts)
    for direction in (_UP,_DOWN):
        def polarities(sentence):
            return {bool(_NEGATED_CHANGE.search(sentence[max(0,m.start()-70):m.start()]))
                    for m in direction.finditer(sentence)}
        expected=polarities(text)
        actual=polarities(source)
        if expected and actual and expected.isdisjoint(actual):
            return '有关变化的肯定或否定表述可能与原文相反。'
    if (_UP.search(text) and not _DOWN.search(text) and _DOWN.search(source) and not _UP.search(source)
            or _DOWN.search(text) and not _UP.search(text) and _UP.search(source) and not _DOWN.search(source)):
        return '所述变化方向可能与原文相反。'
    if (_SIGNIFICANT.search(text) and _SIGNIFICANT.search(source)
            and bool(_NEGATIVE.search(text))!=bool(_NEGATIVE.search(source))):
        return '显著性结论可能与原文相反。'
    if _CAUSAL.search(text) and not _NEGATIVE.search(text) and _OBSERVATIONAL.search(source) and not _CAUSAL.search(source):
        return '原文提及相关性，不能据此确认因果关系。'
    if not re.search(r'[\u4e00-\u9fff]',text+source):
        words=_terms(text)
        if len(words)>=3 and words.isdisjoint(_terms(source)):
            return '句中关键词与所引片段未见重合，请核对语义。'
    return ''


def analyze(answer, hits):
    """Return one display row per claim. Indices refer only to the supplied hits."""
    hits=list(hits)
    rows=[]
    for text,label,refs in _lines(answer):
        indices,invalid=_resolve(refs,hits)
        excerpts=[_literal(hits[i]['text']) for i in indices]
        literal=_direct(text)
        exact=[i for i,excerpt in zip(indices,excerpts) if _contains(excerpt,literal)]
        kind='insufficient'
        warning=''
        if invalid:
            warning='本次原文无法核对引用位置：'+'、'.join(invalid[:3])+'。'
        elif label=='insufficient':
            pass
        elif not indices:
            warning='此句未标明可核对的原文页段。'
        elif exact and label!='inference':
            kind='quote'
            indices=exact
        elif label=='quote':
            warning='标为原文的内容与所引片段不一致。'
        else:
            for match in _QUOTED.finditer(text):
                quote=_literal(next(g for g in match.groups() if g))
                if not any(_contains(e,quote) for e in excerpts):
                    warning='引号中的文字未在所引片段中找到。'
                    break
            warning=warning or _check_results(text,excerpts)
            if not warning:
                kind='inference'
        rows.append(dict(text=text,kind=kind,indices=indices,warning=warning))
    return rows
