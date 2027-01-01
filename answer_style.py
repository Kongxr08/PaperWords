"""Presentation only. Model output, chat history and evidence remain unchanged."""
import re

import appearance


_CJK = re.compile(r'[\u3400-\u9fff]')
_STRONG = re.compile(r'(?<![a-zA-Z0-9_*\\])\*\*([^*\n]{1,120})\*\*(?![a-zA-Z0-9_*])')
_LABEL = re.compile(
    r'^(?:(?:plain (?:English )?|core |contextual |general |English )?'
    r'(?:meaning|definition|explanation)|in (?:this )?context|key (?:point|finding)|'
    r'conclusion|answer|核心(?:含义|句|观点|结论|释义)|语境(?:释义|解释)|含义|释义|结论|简言之)'
    r'\s*[:：]\s*', re.I)
_META = re.compile(
    r'^(?:(?:part of speech|pronunciation|词性|发音|音标)\s*[:：]|'
    r'(?:noun|verb|adjective|adverb|preposition|phrase|n\.|v\.|adj\.|adv\.)[.:：]?$|'
    r'(?:example|for example|e\.g\.|例句|例如)[,，:：]|(?:sure|of course)[!,.]|'
    r'.{1,40}[:：]$)', re.I)
_POS = re.compile(r"""^(?:the (?:word|term) )?["'“”]?[\w -]{1,45}["'“”]? (?:is (?:a|an) |\()"""
                  r'(?:noun|verb|adjective|adverb|phrase|preposition)\)?\.?$',re.I)
_STOP = re.compile(
    r'[。！？!?][”’」』"\')]*|(?<!\be\.g)(?<!\bi\.e)(?<!\bal)(?<!\bFig)(?<!\bDr)'
    r'(?<!\b[A-Z])\.[”’"\')]*(?=\s|$)')


def configure(app, widget, compact=False):
    """Shared text tags for all three reading surfaces and linked paper answers."""
    scale=getattr(app,'reader_scale',1)
    gap=getattr(app,'line_gap',2)
    def colour(value):
        return appearance.color(app,value)
    wine,green=colour('#693c46'),colour('#356147')
    body,lead=(19,21) if compact else (20,23)
    for suffix,family,delta in [('', 'Georgia',0),('_zh','Microsoft YaHei UI',-1)]:
        for tag,size,bold,ink in (
            ('answer',body,False,colour('#282823')),
            ('answer_lead',lead,True,wine),
            ('answer_term',body,True,green),
            ('answer_key',lead,True,green),
        ):
            widget.tag_configure(tag+suffix,foreground=ink,
                wrap='char' if suffix else 'word',
                font=(family,-round((size+delta)*scale),'bold' if bold else 'normal'),
                spacing2=3+gap,spacing3=(9 if size==lead else 6)+gap*2)
    widget.tag_configure('answer_label',foreground=green,
        font=('Microsoft YaHei UI',-round(14*scale),'bold'),spacing2=3+gap,spacing3=5+gap)
    widget.tag_configure('answer_balance',rmargin=round(42*scale))
    widget.tag_raise('sel')


def caption(app):
    out=app.output
    scale=app.reader_scale
    out.tag_configure('ai',font=('Georgia',-round(18*scale),'italic'),
        foreground=appearance.color(app,'#356147'),spacing1=5,spacing3=8)
    out.tag_configure('ai_zh',font=('Microsoft YaHei UI',-round(16*scale)),
        foreground=appearance.color(app,'#356147'),spacing1=5,spacing3=8,wrap='char')
    out.tag_configure('ai_source',font=('Microsoft YaHei UI',-round(13*scale)),
        foreground=appearance.color(app,'#615d53'),spacing1=5,spacing3=8)
    for tag in ('proof_quote','proof_inference','proof_insufficient','proof_source'):
        out.tag_configure(tag,font=('Microsoft YaHei UI',-round(14*scale),
            'normal' if tag=='proof_source' else 'bold'),spacing1=5,spacing3=5)


def heading(text):
    return 'ai_zh' if _CJK.search(text) else 'ai'


def _lead(lines,word):
    """Prefer an explicit definition, otherwise the first substantive sentence."""
    first=None
    for i,line in enumerate(lines):
        if not line or line.casefold()==word.strip().casefold() or _META.match(line) or _POS.match(line):
            continue
        label=_LABEL.match(line)
        if label and label.end()<len(line):
            return i,label.end()
        if first is None:
            stop=_STOP.search(line)
            start=stop.end() if stop and _POS.match(line[:stop.end()]) else 0
            first=(i,start)
    return first or (-1,0)


def _spans(text,term,focus):
    """Limit emphasis to the first term occurrence per paragraph."""
    suffix='_zh' if _CJK.search(text) else ''
    base=('answer_lead' if focus else 'answer')+suffix
    hit=term.search(text) if term else None
    if hit:
        if hit.start():
            yield text[:hit.start()],base
        yield hit.group(),('answer_key' if focus else 'answer_term')+suffix
        text=text[hit.end():]
    if text:
        yield text,base


def blocks(text,word=''):
    """Typeset plain prose without asking the model for a second response."""
    clean=_STRONG.sub(r'\1',text)
    lines=[s.strip() for s in clean.splitlines() if s.strip()]
    index,offset=_lead(lines,word)
    term=None
    if 1<len(word.strip())<=100:
        term=re.compile(r'(?<![a-z0-9])'+re.escape(word.strip())+r'(?![a-z0-9])',re.I)
    parts=[]
    for i,line in enumerate(lines):
        if parts:
            parts.append(('\n',parts[-1][1]))
        if i==index:
            if offset:
                if _LABEL.match(line):
                    parts.append((line[:offset]+' ', 'answer_label'))
                else:
                    parts.append((line[:offset]+'\n','answer'))
                line=line[offset:].lstrip()
            stop=_STOP.search(line)
            n=stop.end() if stop else len(line)
            # Avoid turning a whole paragraph with no sentence breaks into a heading.
            if n+len(_CJK.findall(line[:n]))<=210:
                parts.extend(_spans(line[:n],term,True))
                line=line[n:].lstrip()
                if line:
                    parts.append(('\n',parts[-1][1]))
        if line:
            parts.extend(_spans(line,term,False))
    return parts or [(text,'answer')]


def insert(widget,text,word):
    for fragment,tag in blocks(text,word):
        widget.insert('end',fragment,tag)
    widget.after_idle(lambda:balance(widget,'1.0'))


def balance(widget,start):
    """Bring a few characters onto a Chinese line ending in isolated punctuation."""
    if not widget.winfo_ismapped() or widget.winfo_width()<130:
        return
    widget.tag_remove('answer_balance',start,'end')
    lines=set()
    for tag in ('answer_zh','answer_lead_zh','answer_key_zh','answer_term_zh'):
        pos=start
        while span:=widget.tag_nextrange(tag,pos,'end'):
            pos=span[1]
            first=int(str(span[0]).split('.')[0])
            last=int(widget.index(f'{pos} -1c').split('.')[0])
            lines.update(range(first,last+1))
    for n in lines:
        end=f'{n}.end'
        tail=widget.get(f'{end} display linestart',end)
        if 0<len(tail)<=2 and tail[-1] in '。！？；”』':
            widget.tag_add('answer_balance',f'{n}.0',end)


def align(widget):
    """Keep a short reply from leaving half of the old dictionary headword above it."""
    start='new_explanation'
    balance(widget,start)
    widget.yview(start)
    line=widget.dlineinfo(start)
    if line and line[1]>2 and widget.yview()[0]>0:
        last='end-1c linestart'
        widget.tag_configure('answer_end',spacing3=line[1]+20)
        widget.tag_add('answer_end',last,'end-1c')
        widget.tag_raise('answer_end')
        widget.yview(start)


def paper_tag(text,focus):
    # Keep verbatim quotations intact, including any literal punctuation.
    return ('answer_lead' if focus else 'answer')+('_zh' if _CJK.search(text) else '')
