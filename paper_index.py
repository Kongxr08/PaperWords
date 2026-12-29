"""Local passage retrieval over one in-memory paper. Never open files or send requests."""
from collections import Counter
from dataclasses import dataclass
from heapq import nlargest
import math
import re
import struct
import unicodedata
import zlib

import offline


_TOKEN = re.compile(r'[a-zA-Z0-9]+')
_SENTENCE = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9“"])')
_STOP = frozenset("""
    a an and are as at be been being by can could did do does for from has have
    had he her his how i if in into is it its may might of on or our should such
    than that the their them there these they this those through to was we were
    what when where which who why will with would you your about also any authors
    author according discuss explain find give list main mean mention paper show
    study tell use used uses using via work describe please based
""".split())
_SECTIONS = {
    '目的': 'abstract|introduction|background|motivation|objective|objectives|summary',
    '方法': 'method|methods|materials and methods|methodology|approach|proposed method|'
            'model|experiments|experimental setup|implementation details|experimental design',
    '结果': 'results|evaluation|experimental results|results and discussion|findings',
    '结论': 'conclusion|conclusions|discussion|limitations|future work|conclusion and future work',
    '引用': 'references|bibliography|acknowledgements|acknowledgments',
}
_ROLES = {h: role for role, names in _SECTIONS.items() for h in names.split('|')}
# Expand common Chinese question words into English research concepts. Never
# replace the reader's question in the remote prompt or alter quoted passages.
_CONCEPTS = {
    'method': ('方法','技术','步骤','怎么做','如何实现','方案'),
    'experiment': ('实验','测试','验证'),
    'goal': ('目标','目的','动机','问题'),
    'contribution': ('贡献','创新','新颖'),
    'findings': ('结果','发现','结论'),
    'limitations': ('不足','局限','限制','缺陷','缺点'),
    'accuracy': ('精度','准确','精确度'),
    'performance': ('表现','性能','效果'),
    'dataset': ('样本','数据集','数据来源'),
    'model': ('模型','网络结构'),
    'training': ('训练','学习过程'),
    'baseline': ('对比','比较','基线'),
    'speed': ('速度','加速','效率'),
    'robustness': ('鲁棒','稳健'),
    'attention': ('注意力',),
    'regression': ('回归',),
    'future': ('展望','未来'),
}
_HEADER = re.compile(r'^(?:(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+)?(' +
                     '|'.join(sorted(_ROLES,key=len,reverse=True)) +
                     r')(?:\s*[:.‐—-]\s*(.*))?$',re.I)


def _root(token):
    """Light stemming. Original words are preserved in all extracts."""
    w = token.lower().replace('isation','ization')
    if len(w)>4 and w.endswith('ies'):
        w = w[:-3]+'y'
    elif len(w)>4 and w.endswith(('ches','shes','xes','sses')):
        w = w[:-2]
    elif len(w)>3 and w.endswith('s') and not w.endswith(('ss','us','is')):
        w = w[:-1]
    if len(w)>5 and w.endswith(('ing','ed')):
        w = w[:-3] if w.endswith('ing') else w[:-2]
        if len(w)>3 and w[-1]==w[-2] and w[-1] in 'bgnprtm':
            w = w[:-1]
    return w[:-1] if len(w)>4 and w.endswith('e') else w


def _tokens(text):
    return [w for w in _TOKEN.findall(text) if len(w)>1 and w.lower() not in _STOP]


def _content(text):
    return [_root(t) for t in _tokens(text)]


# Domain associations are ranking hints, not definitions.
_FAMILIES = [set(_content(s)) for s in (
    'reduce reduction decrease decline lower diminish drop',
    'increase growth rise raise improve improvement boost',
    'assess assessment evaluate evaluation measure measurement',
    'predict prediction forecast estimate estimation',
    'constraint limitation drawback weakness shortcoming',
    'contribution novelty novel propose introduce',
    'method methodology approach technique procedure',
    'purpose goal objective aim motivation',
    'result finding outcome conclusion',
    'perform performance accuracy score',
    'compute computation computational',
    'fast rapid quick speed accelerate acceleration',
    'noise noisy perturbation corruption',
    'robust robustness resilience resilient',
    'train training optimization optimize',
    'classification classify classifier',
    'comparison compare versus benchmark baseline',
    'experiment experimental test evaluation',
    'sample dataset data participant',
)]


def _expand(tokens):
    """Bounded lookups in the installed, immutable English dictionary."""
    extra = {}
    for token in tokens[:8]:
        stem = _root(token)
        for group in _FAMILIES:
            if stem in group:
                extra.update(dict.fromkeys(group,.66))
        if len(token)<3 or token.isupper():
            continue
        try:
            for row in offline.records(token.lower())[:24]:
                if row[0]!=2:  # Open English WordNet
                    continue
                for sense in row[4][:3]:
                    for word in (sense[2] if len(sense)>2 else ())[:8]:
                        if word.isalpha() and len(word)>=3 and word.lower() not in _STOP:
                            extra.setdefault(_root(word),.4)
        except (OSError,ValueError,struct.error,zlib.error):
            break
    return extra


def _definition(short,text):
    """Align acronym letters backwards. The first must start a word."""
    if sum(c.isupper() for c in short)<2:
        return
    letters = short.removesuffix('s').replace('-','').lower()
    text = ' '.join(_TOKEN.findall(text)[-min(len(letters)*2,len(letters)+4):])
    lower, pos = text.lower(), len(text)
    for i in range(len(letters)-1,-1,-1):
        pos = lower.rfind(letters[i],0,pos)
        while not i and pos>0 and lower[pos-1]!=' ':
            pos = lower.rfind(letters[i],0,pos)
        if pos<0:
            return
    if ' ' in text[pos:]:
        return text[pos:]


def _definitions(text):
    for match in re.finditer(r'\(([A-Za-z0-9-]{2,16})\)',text):
        full = _definition(match[1],text[max(0,match.start()-110):match.start()])
        if full:
            yield _root(match[1]),full
    for match in re.finditer(r'\b([A-Za-z0-9-]{2,16})\s*\(([A-Za-z0-9 -]{6,85})\)',text):
        full = _definition(match[1],match[2])
        if full:
            yield _root(match[1]),full


def _normal(text):
    text = unicodedata.normalize('NFKC',text).replace('\u00ad','')
    def join(m):
        return m[1]+'-' if m[1].lower() in {'self','high','low','non','cross','multi','pre'} else m[1]
    text = re.sub(r'\b([A-Za-z]+)-[ \t]*\n[ \t]*(?=[a-z])',join,text)
    return ' '.join(text.split())


def _sections(raw):
    lines = []
    for line in raw.split('\n'):
        line = line.strip()
        heading = _HEADER.fullmatch(line) if len(line)<1000 else None
        if heading or not line:
            if lines:
                yield None, _normal('\n'.join(lines))
                lines.clear()
            if heading:
                yield heading[1], ''
                line = heading[2] or ''
        if line:
            lines.append(line)
    if lines:
        yield None, _normal('\n'.join(lines))


def _chunks(text):
    """Avoid retaining an entire page as a passage when PDF lost line breaks."""
    start = 0
    while len(text)-start>920:
        end = text.rfind('. ',start+470,start+900)
        if end<0:
            end = text.rfind(' ',start+470,start+900)
        end = end+1 if end>=0 else start+900
        yield text[start:end].strip()
        start = end
    if text[start:].strip():
        yield text[start:].strip()


@dataclass(slots=True)
class _Passage:
    page: int
    paragraph: int
    section: str
    text: str
    counts: Counter

    @property
    def role(self):
        return _ROLES.get(self.section.lower(),'')

    def hit(self,sentence,kind,start=0):
        left = min(max(0,start-85),max(0,len(sentence)-316))
        excerpt = sentence[left:left+316].strip()
        if left:
            excerpt = '…'+excerpt
        if left+316<len(sentence):
            excerpt += '…'
        source = f'第 {self.page} 页 · 第 {self.paragraph} 段'
        if self.section:
            source += ' · '+self.section
        return dict(text=excerpt,source=source,page=self.page,paragraph=self.paragraph,
                    passage=self.text,kind=kind,section=self.section)


class PaperIndex:
    def __init__(self,text):
        self.page_count = text.count('\f')+1
        self._rows, self._aliases, self._df = [], {}, Counter()
        section = ''
        for page, raw in enumerate(text.replace('\r\n','\n').replace('\r','\n').split('\f'),1):
            paragraph = 0
            for heading, para in _sections(raw):
                if heading:
                    section = heading
                    continue
                paragraph += 1
                for chunk in _chunks(para):
                    counts = Counter(_content(chunk))
                    if counts:
                        if len(self._aliases)<2048 and '(' in chunk:
                            for short, full in _definitions(chunk):
                                self._aliases.setdefault(short,full)
                        self._rows.append(_Passage(page,paragraph,section,chunk,counts))
                        self._df.update(counts.keys())
        self._idf = {k:1+math.log((1+len(self._rows))/(1+n)) for k,n in self._df.items()}

    def _rank(self,query,context):
        query = _normal(query[:500])
        concepts = [key for key,names in _CONCEPTS.items() if any(word in query for word in names)]
        question = bool(concepts or '?' in query or '？' in query or
                        re.match(r'^(why|what|how|which|does|can|explain|describe)\b',query,re.I))
        query = ' '.join([query]+concepts)
        tokens = _tokens(query)
        core = {_root(w) for w in tokens}
        direct = {_root(w) for w in _TOKEN.findall(query)}
        nearby = set(_content(context[:1500]))-core
        aliases = {}
        for short, full in self._aliases.items():
            long = set(_content(full))
            if short in core and long:
                aliases.update(dict.fromkeys(long,.84))
            elif long and long<=core:
                aliases[short] = 1.1
        weights = _expand(tokens)
        weights.update(aliases)
        weights.update(dict.fromkeys(core,1.0))
        weights = {k:v*min(3,self._idf[k]) for k,v in weights.items() if k in self._df}
        expression = r'[\s‐‑–-]+'.join(map(re.escape,_TOKEN.findall(query)))
        phrase = re.compile(r'(?<![a-z0-9])'+(expression or r'(?!)')+r'(?![a-z0-9])',re.I)
        interests = set()
        for section, cues in [('方法','method how technique algorithm procedure train experiment'),
                              ('结果','result finding findings accuracy performance score outcome gain'),
                              ('结论','limitation conclude conclusion future discussion'),
                              ('目的','goal why purpose aim objective')]:
            if direct.intersection(_root(w) for w in cues.split()):
                interests.add(section)
        if not weights and not (question and interests):
            return []

        def score(counts,row):
            matched = counts.keys() & weights.keys()
            if not matched:
                return .5 if question and row.role in interests and counts else 0
            value = sum(weights[k]*(1.8*counts[k]/(counts[k]+.8)) for k in matched)
            value += 1.4*len(matched & core)+.8*min(4,len(nearby & counts.keys()))
            return value*(1.5 if row.role in interests else .12 if row.role=='引用' else 1)

        def candidates():
            for i,row in enumerate(self._rows):
                rank = score(row.counts,row)
                if rank:
                    if len(tokens)>1 and phrase.search(row.text) and row.role!='引用':
                        rank += 5
                    yield rank,-i,row
        ranked = []
        for _,_,row in nlargest(36,candidates()):
            for sentence in _SENTENCE.split(row.text):
                counts = Counter(_content(sentence))
                weight = score(counts,row)
                if not weight:
                    continue
                matched = counts.keys() & weights.keys()
                exact = phrase.search(sentence)
                if not matched:
                    kind,offset='章节摘录',0
                elif exact:
                    kind, offset = '原词',exact.start()
                    weight += 5 if row.role!='引用' else .1
                else:
                    best = max(matched,key=lambda k:(k in core,k in aliases,weights[k],k))
                    kind = ('词形' if best in core and len(core)==1 else '语义相关' if best in core
                            else '缩写' if best in aliases else '近义')
                    offset = next((m.start() for m in _TOKEN.finditer(sentence) if _root(m[0])==best),0)
                ranked.append((weight,row.hit(sentence,kind,offset)))
        ranked.sort(key=lambda item:item[0],reverse=True)
        return [hit for _,hit in ranked]

    def search(self,query,*,context='',limit=3):
        if not query or limit<1:
            return []
        found, seen = [], set()
        for hit in self._rank(query,context):
            if hit['text'] not in seen:
                found.append(hit)
                seen.add(hit['text'])
                if len(found)>=limit:
                    break
        return found

    def overview(self,limit=3):
        """Select actual statements across the purpose, approach and findings."""
        candidates = [row for row in self._rows if row.role!='引用']
        if not candidates or limit<1:
            return []
        groups = [('目的',), ('方法',), ('结论','结果')]
        if limit==2:
            groups.pop(1)
        selected, seen = [], set()
        for i in range(min(limit,len(candidates),12)):
            target = i*(len(candidates)-1)/max(1,limit-1)
            roles = groups[i] if i<len(groups) else ()
            def priority(j):
                row = candidates[j]
                return row.role in roles,len(row.text)>36,-abs(j-target)
            index = max((n for n in range(len(candidates)) if n not in seen),key=priority)
            seen.add(index)
            row = candidates[index]
            def centrality(sentence):
                return sum(math.log1p(self._df[w]) for w in set(_content(sentence)))/math.sqrt(max(40,len(sentence)))
            sentence = max(_SENTENCE.split(row.text),key=centrality)
            selected.append((index,row.hit(sentence,'章节摘录')))
        return [item[1] for item in sorted(selected)]

    def related(self,query,limit=5):
        """Related words are observed co-occurrences, not generated synonyms."""
        if not query or limit<1:
            return []
        omitted = set(_content(query+' also result propose provide compare introduce present paper report'))
        counts = Counter()
        forms = {}
        for hit in self.search(query,limit=12):
            for token in _TOKEN.findall(hit['text']):
                key = _root(token)
                if (key in omitted or token.lower() in _STOP or not token.isalpha() or
                        not 3<=len(token)<=38 or token.lower().endswith(('ed','ly'))):
                    continue
                counts[key] += self._idf.get(key,1)
                forms.setdefault(key,token if not token.istitle() else token.lower())
        return [forms[key] for key,_ in counts.most_common(limit)]
