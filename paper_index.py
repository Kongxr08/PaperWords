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
    '目的': 'abstract|introduction|background|motivation|objective|objectives|summary|'
            'research questions|aims|purpose|study objective|contributions|our contributions|'
            'introduction and background|problem statement|highlights',
    '背景': 'related work|related works|literature review|prior work|previous studies|'
            'state of the art|theoretical background|preliminaries|background and related work',
    '方法': 'method|methods|materials and methods|methodology|approach|proposed method|'
            'model|experiments|experimental setup|implementation details|experimental design|'
            'materials & methods|methods and materials|research design|proposed approach|'
            'study design|participants|datasets|dataset|data|data collection|data sources|'
            'data analysis|statistical analysis|model architecture|training|settings|'
            'evaluation metrics|experimental settings|experiments and methods|procedure',
    '结果': 'results|evaluation|experimental results|results and discussion|findings|'
            'main results|key findings|quantitative results|qualitative results|'
            'experiments and results|performance evaluation|ablation study|ablation studies',
    '结论': 'conclusion|conclusions|discussion|future work|conclusion and future work|'
            'conclusions and future work|discussion and conclusions|implications|'
            'general discussion|concluding remarks|future directions',
    '局限': 'limitations|study limitations|strengths and limitations|limitations and future work|'
            'limitations of the study|threats to validity|limitations and future directions',
    '引用': 'references|bibliography|acknowledgements|acknowledgments',
}
_ROLES = {h: role for role, names in _SECTIONS.items() for h in names.split('|')}
# Expand common Chinese question words into English research concepts. Never
# replace the reader's question in the remote prompt or alter quoted passages.
_CONCEPTS = {
    'method': ('方法','技术','步骤','怎么做','如何实现','方案'),
    'experiment': ('实验','测试','验证'),
    'validation': ('验证','检验','如何证明'),
    'reasoning': ('为什么','原因','为何','解释这一'),
    'goal': ('目标','目的','动机','问题','假设','主张','论点'),
    'evidence': ('证据','依据','支持'),
    'summary': ('概括','总结','概述','导读','讲了什么','主要内容'),
    'contribution': ('贡献','创新','新颖','新意','改进','亮点'),
    'prior': ('相关工作','前人','以往','既有','已有','现有','背景','文献综述'),
    'findings': ('结果','发现'),
    'conclusion': ('结论','启示','意义'),
    'limitations': ('不足','局限','限制','缺陷','缺点','风险','弱点','偏差'),
    'accuracy': ('精度','准确','精确度'),
    'performance': ('表现','性能','效果'),
    'dataset': ('样本','数据集','数据来源','受试者','参与者','数据收集'),
    'ablation': ('消融',),
    'model': ('模型','网络结构'),
    'training': ('训练','学习过程'),
    'baseline': ('对比','比较','基线','相比','差异','优于','区别','优势'),
    'speed': ('速度','加速','效率'),
    'robustness': ('鲁棒','稳健'),
    'attention': ('注意力',),
    'regression': ('回归',),
    'future': ('展望','未来','后续'),
}
_PREFIX = re.compile(r'^(?:[0-9]{1,2}(?:\.[0-9]{1,2}){0,4}[.)]?|[IVX]{1,5}\.?|[A-H][.)])\s+')
_HEADER = re.compile('(' + '|'.join(sorted(map(re.escape,_ROLES),key=len,reverse=True)) +
                     r')(?:\s*[:.‐–—-]\s*(.*))?',re.I)


def _heading(line):
    """Accept known inline headings and short, numbered standalone subheadings."""
    if not line or len(line)>1000:
        return None
    line=' '.join(line.split())
    prefix=_PREFIX.match(line)
    title=line[prefix.end():] if prefix else line
    known=_HEADER.fullmatch(title)
    if known:
        return known[1],known[2] or '',_ROLES[known[1].lower()]
    if not (prefix and len(title)<=65 and len(title.split())<=8
            and re.fullmatch(r'[A-Z][\w &()/–-]*',title)):
        return None
    # A specific heading such as "2.3 Feature Alignment" keeps its parent's role.
    nested=bool(re.search(r'\.\d|^[A-H][.)]',prefix[0]))
    return title,'',None if nested else ''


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


# The first role is the strongest signal. Multi-part questions may require
# evidence from sections that do not share any terms with the question.
_INTENTS = [
    ('验证', 'validate validation verify verification test reproduce replication'),
    ('推理', 'reasoning interpret mechanism rationale cause'),
    ('贡献', 'novel innovation novelty contribution new propose advance original'),
    ('比较', 'contrast compare comparison baseline versus difference differ better outperform advantage'),
    ('局限', 'limitation weakness drawback risk shortcoming bias caveat constraint validity'),
    ('目的', 'goal purpose motivation objective aim problem question address rationale hypothesis claim'),
    ('背景', 'prior previous background literature existing related earlier'),
    ('方法', 'method methodology approach technique procedure design algorithm experiment dataset data training implement'),
    ('结果', 'findings outcome result effect accuracy accurate performance score gain evidence ablation evaluate evaluation improvement'),
    ('结论', 'conclude conclusion implication discussion future interpret'),
]
_INTENTS = [(aspect,set(_content(words))) for aspect,words in _INTENTS]
_PLAN = {'验证': ('方法','结果','局限'), '推理': ('结论','结果','目的','方法'),
         '贡献': ('目的','方法','背景','结果','结论'), '比较': ('结果','背景','方法'),
         '局限': ('局限','结论')}
_GENERIC = set(_content(
    'research article researcher author key major important explain specific summarize overview '
    'provide report section investigate propose proposed much support change reason detail studies '
    'different affect more most further compare same previous above model approach system '
    'therefore draw drawn reach reached make makes made present presented central'))
_GENERIC.update(set().union(*(words for _,words in _INTENTS)))


def _plan(question):
    extra = [term for term,names in _CONCEPTS.items() if any(name in question for name in names)]
    words = _tokens(' '.join([question]+extra))
    stems = {_root(t) for t in words}
    aspects = [label for label,cues in _INTENTS if stems & cues]
    if not aspects and re.search(r'^why\b',question,re.I):
        aspects.append('推理')
    if not aspects and re.search(r'(^how\b|如何|怎样)',question,re.I):
        aspects.append('方法')
    roles = list(dict.fromkeys(role for label in aspects for role in _PLAN.get(label,(label,))))
    return words,stems,roles


def _diverse(ranked,limit):
    """Select previously unseen sections and paragraphs before repeated evidence."""
    result, sections, sources, seen = [], set(), set(), set()
    for tier in (0,1,2):
        for _, hit in ranked:
            if tier==0 and hit['section'] in sections:
                continue
            if tier==1 and hit['source'] in sources:
                continue
            identity = ' '.join(_TOKEN.findall(hit['text'].lower()))
            if not identity or identity in seen:
                continue
            result.append(hit)
            seen.add(identity)
            sections.add(hit['section'])
            sources.add(hit['source'])
            if len(result)>=limit:
                return result
    return result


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
        heading = _heading(line)
        if heading or not line:
            if lines:
                yield None, _normal('\n'.join(lines))
                lines.clear()
            if heading:
                yield (heading[0],heading[2]), ''
                line = heading[1]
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

    role: str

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
        section = role = ''
        self._sections = {}
        for page, raw in enumerate(text.replace('\r\n','\n').replace('\r','\n').split('\f'),1):
            paragraph = 0
            for heading, para in _sections(raw):
                if heading:
                    section, new_role = heading
                    if role=='引用' and not new_role:
                        # Numbered bibliography entries can look like subheadings.
                        continue
                    if new_role is not None:
                        role = new_role
                    if role!='引用':
                        self._sections.setdefault(section.casefold(),section)
                    continue
                paragraph += 1
                for chunk in _chunks(para):
                    counts = Counter(_content(chunk))
                    if counts:
                        if len(self._aliases)<2048 and '(' in chunk:
                            for short, full in _definitions(chunk):
                                self._aliases.setdefault(short,full)
                        self._rows.append(_Passage(page,paragraph,section,chunk,counts,role))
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
                              ('局限','limitation drawback weakness shortcoming'),
                              ('结论','conclude conclusion future discussion'),
                              ('背景','prior previous background literature'),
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

    def sections(self):
        return list(self._sections.values())

    def deep_overview(self,limit=8):
        """Find representative evidence per role, then per heading, in page order."""
        if limit<1:
            return []
        order = ('目的','方法','结果','局限','结论','背景','')
        sections = {}
        for row in self._rows:
            if row.role=='引用':
                continue
            key = row.role,row.section
            # Prefer specific, informative text to captions and running titles.
            value = sum(math.log1p(self._df[t]) for t in row.counts)/math.sqrt(len(row.text))
            if key not in sections or value>sections[key][0]:
                sections[key] = (value,row)
        if len(sections)<=1:
            return _diverse([(0,h) for h in self.overview(limit)],limit)
        ranked, represented = [], set()
        for role in order:
            group = [pair for (label,_),pair in sections.items() if label==role]
            for _,row in nlargest(limit,group,key=lambda item:item[0]):
                def centrality(s):
                    return sum(math.log1p(self._df[k]) for k in set(_content(s)))/math.sqrt(1+len(s))
                text = max(_SENTENCE.split(row.text),key=centrality)
                ranked.append((role in represented,row.hit(text,'章节摘录')))
                represented.add(role)
        ranked.sort(key=lambda item:item[0])
        found = _diverse(ranked,limit)
        return sorted(found,key=lambda item:(item['page'],item['paragraph']))

    def deep_search(self,query,*,previous='',context='',limit=8):
        """Two local passes. Use high-ranking passages to find linked evidence."""
        if not query or not query.strip() or limit<1:
            return []
        query = _normal(query[:500])
        words,core,roles = _plan(query)
        topic = core-_GENERIC
        if not roles and topic<={'summary'} and re.search(
                r'\b(?:overview|summari[zs]e|summary|about)\b|概括|总结|概述|导读|讲了什么|主要内容',
                query,re.I):
            return self.deep_overview(limit)
        if previous and not topic:
            prior_words,prior,_ = _plan(previous[:500])
            topic = prior-_GENERIC
            words.extend(w for w in prior_words if _root(w) in topic)
            core.update(topic)
        if not core and not roles:
            return []
        if not roles:
            topic = core
        aliases = set()
        for short,full in self._aliases.items():
            long = set(_content(full))
            if short in core:
                aliases.update(long)
            elif long and long<=core:
                aliases.add(short)
        anchors = topic|aliases
        synonyms = {w for w,v in _expand(words).items() if v>=.66}-core
        nearby = set(_content(context[:1500]))-core
        def primary(counts,role):
            matched = counts.keys() & core
            direct = counts.keys() & anchors
            if anchors and not direct:
                return 0
            aligned = role in roles
            if not (matched or direct or aligned):
                return 0
            value = sum(min(3,self._idf.get(t,1)) for t in matched|direct)
            value += min(2,len(nearby & counts.keys())) + .5*len(counts.keys() & synonyms)
            if aligned:
                value += 5/(1+roles.index(role)*.5)
            return value

        first = ((score,row) for row in self._rows if row.role!='引用'
                 and (score:=primary(row.counts,row.role)))
        seeds = nlargest(5,first,key=lambda pair:pair[0])
        if not seeds:
            # Preserve established lexical fallback for single-term queries.
            if not roles and len(words)==1:
                return [h for h in self.search(query,context=context,limit=limit)
                        if _ROLES.get(h['section'].lower())!='引用']
            return []

        # Only expand via repeated named entities or discriminative words.
        # This prevents a weak match on a generic research verb from pulling
        # an unrelated paragraph into a question about a particular method.
        terms = Counter()
        entities = set()
        for _,row in seeds:
            for word in _tokens(row.text):
                key = _root(word)
                if (key in _GENERIC or key in core or self._df[key]<2 or
                        len(word)>35 or not word.isalnum()):
                    continue
                named = (word.isupper() or any(c.isupper() for c in word[1:]))
                if named:
                    entities.add(key)
                if named or (len(word)>=6 and word.isalpha() and self._idf.get(key,1)>1.45):
                    terms[key] += (3 if named else 1)*self._idf[key]
        bridges = dict(terms.most_common(6))
        def linked(counts):
            common = counts.keys() & bridges.keys()
            if len(common)<2 and not common & entities:
                return 0
            return min(3,sum(bridges[w] for w in common)*.5)
        def candidates():
            for row in self._rows:
                if row.role=='引用':
                    continue
                direct = primary(row.counts,row.role)
                link = linked(row.counts)
                if direct or (link and (not roles or row.role in roles)):
                    yield direct+link,row

        # Keep a quota per section role: one long results section should not
        # crowd out the methods and discussion on a cross-section question.
        groups = {}
        for score,row in candidates():
            groups.setdefault(row.role,[]).append((score,row))
        ranked = []
        exact = query.lower() if len(words)>1 else ''
        for role,pairs in groups.items():
            for _,row in nlargest(16,pairs,key=lambda pair:pair[0]):
                for sentence in _SENTENCE.split(row.text):
                    counts = Counter(_content(sentence))
                    if not counts:
                        continue
                    direct = primary(counts,role)
                    link = linked(counts)
                    if not direct and not (link and (not roles or role in roles)):
                        continue
                    if exact and exact in sentence.lower():
                        direct += 5
                    if direct and not (counts.keys() & (core|aliases)) and role in roles:
                        # Prefer complete statements over headings, page numbers and captions.
                        direct *= min(1,len(sentence)/45)
                    kind = '跨段关联' if not direct else '语义相关' if counts.keys() & core else '章节摘录'
                    offset = next((m.start() for m in _TOKEN.finditer(sentence)
                                   if _root(m[0]) in (anchors or core)),0)
                    ranked.append((direct+link,row.hit(sentence,kind,offset)))
        ranked.sort(key=lambda pair:pair[0],reverse=True)
        return _diverse(ranked,limit)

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
