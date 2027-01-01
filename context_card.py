"""Middle reading level. The card uses existing results and local evidence only."""
import re
import tkinter as tk
from tkinter import ttk

import answer_style
import paper_view
from quick_card import bind_actions, pin_state, reading_actions, type_size
import reading
from reading_panel import PAPER, INK, OLIVE, WINE, RULE


def _key(text):
    """Compare the selected text with line-wrapped PDF excerpts."""
    text = re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', text)
    return ' '.join(text.casefold().split()).strip(' “”…."')


def _highlight(word):
    if not word.strip():
        return None
    pattern = r'\s+'.join(map(re.escape, word.split()))
    return re.compile(r'(?<![a-z0-9])' + pattern + r'(?![a-z0-9])', re.I)


def _source_hit(nearby):
    """Build a local navigation target only if the source contains a real location."""
    page=nearby.get('page')
    source=nearby.get('source','')
    if not page and source:
        found=re.search(r'第\s*([1-9]\d{0,3})\s*页',source)
        page=int(found[1]) if found else None
    if isinstance(page,int) and page>0 and source and nearby.get('sentence'):
        return dict(page=page,source=source,text=nearby['sentence'])


class ContextCard:
    def __init__(self, app):
        self.app=app
        self.ticket=0
        self.hits=[]
        self.links=[]
        self.expanded=False
        self.version=app.paper_version
        self.frame=wrap=tk.Frame(app.root,bg=PAPER,padx=20,pady=10)
        head=tk.Frame(wrap,bg=PAPER)
        head.pack(fill='x')
        app.action(head,'‹  速览',self.back,color=OLIVE,size=13).pack(side='left')
        self.star=app.action(head,'☆ 收藏',app.save_word,size=13)
        self.star.pack(side='right')
        app.label(head,'In context',font=('Georgia',-16,'italic'),fg=WINE).pack(fill='x',expand=True)
        tk.Frame(wrap,bg=WINE,height=2).pack(fill='x',pady=(5,2))
        tk.Frame(wrap,bg=WINE,height=1).pack(fill='x')
        foot=tk.Frame(wrap,bg=PAPER)
        foot.pack(side='bottom',fill='x',pady=(5,0))
        app.action(foot,'完整浮窗',app.expand,'arrow',WINE,14,True,True).pack(side='right')
        self.speak,self.pin=reading_actions(app,foot)
        self.ask=app.action(foot,'提问',app.open_ask,'spark',size=13)
        self.ask.pack(side='left')
        tk.Frame(wrap,bg=RULE,height=1).pack(side='bottom',fill='x')
        body=tk.Frame(wrap,bg=PAPER)
        body.pack(fill='both',expand=True,pady=8)
        self.text=t=tk.Text(body,wrap='word',height=1,width=1,bg=PAPER,fg=INK,bd=0,
            relief='flat',font=('Georgia',-17),selectbackground='#e5d6d7',selectforeground=INK,
            spacing2=4,spacing3=5,highlightthickness=0,takefocus=True)
        bar=ttk.Scrollbar(body,command=t.yview)
        def scroll(first,last):
            if float(first)<=0 and float(last)>=1:
                bar.pack_forget()
            elif not bar.winfo_manager():
                bar.pack(side='right',fill='y',padx=(6,0),before=t)
            bar.set(first,last)
        t.configure(yscrollcommand=scroll)
        t.pack(fill='both',expand=True)
        t.tag_configure('term',foreground=WINE,spacing3=0)
        t.tag_configure('phrase',foreground=WINE,spacing3=0)
        t.tag_configure('hit',foreground=WINE)
        t.tag_configure('label',foreground=OLIVE,spacing1=7,spacing3=4)
        t.tag_configure('ref',foreground=WINE,underline=True,spacing1=5,spacing3=4)
        t.tag_configure('fold',foreground=WINE,underline=True,spacing1=5,spacing3=5)
        t.tag_configure('near',foreground=OLIVE,lmargin1=10,lmargin2=10)
        self.refresh()
        t.tag_raise('sel')
        for tag in ('ref','fold'):
            t.tag_bind(tag,'<Enter>',lambda e:t.configure(cursor='hand2'))
            t.tag_bind(tag,'<Leave>',lambda e:t.configure(cursor='xterm'))
        t.tag_bind('ref','<Button-1>',self.follow)
        t.tag_bind('fold','<Button-1>',self.toggle_nearby)
        t.bind('<Alt-r>',self.toggle_nearby)
        bind_actions(t,self.speak,self.pin)
        t.bind('<BackSpace>',lambda e:self.back())
        t.bind('<Return>',lambda e:app.expand())
        for n in (1,2):
            t.bind(f'<Alt-Key-{n}>',lambda e,i=n-1:self.open_source(i))
        t.configure(state='disabled')

    def refresh(self):
        a=self.app
        gap=getattr(a,'line_gap',0)
        t=self.text
        t.configure(font=('Georgia',type_size(a,17)),spacing2=4+gap,spacing3=5+gap)
        t.tag_configure('term',font=('Baskerville Old Face',type_size(a,34)))
        t.tag_configure('phrase',font=('Baskerville Old Face',type_size(a,26)))
        t.tag_configure('hit',font=('Georgia',type_size(a,17),'bold'))
        t.tag_configure('near',font=('Georgia',type_size(a,16),'italic'))
        t.tag_configure('label',font=('Microsoft YaHei UI',type_size(a,12),'bold'))
        answer_style.configure(a,t,compact=True)
        for tag in ('ref','fold'):
            t.tag_configure(tag,font=('Microsoft YaHei UI',type_size(a,13)))
        pin_state(a,self.pin)

    def toggle_nearby(self,event=None):
        if self.version==self.app.paper_version and self.text.tag_ranges('fold'):
            self.expanded=not self.expanded
            self.render(preserve=True)
            self.text.see('fold.first')
            self.text.focus_set()
        return 'break'

    def back(self):
        self.app.show(self.app.anchor(),compact=True)
        return 'break'

    def open_source(self,i):
        if i<len(self.links) and self.version==self.app.paper_version:
            window=paper_view.source_page(self.app,self.links[i],self.version)
            if isinstance(window,tk.Toplevel):
                def restore(event):
                    if event.widget is window and self.app.details and self.text.winfo_exists():
                        self.text.after_idle(self.text.focus_set)
                window.bind('<Destroy>',restore,add='+')
        return 'break'

    def follow(self,event):
        where=self.text.index(f'@{event.x},{event.y}')
        ranges=self.text.tag_ranges('ref')
        for i,(a,b) in enumerate(zip(ranges[::2],ranges[1::2])):
            if self.text.compare(a,'<=',where) and self.text.compare(where,'<',b):
                return self.open_source(i)

    def load(self):
        app=self.app
        self.ticket+=1
        serial=self.ticket
        self.hits=[]
        self.expanded=False
        self.version=app.paper_version
        word,context,_,_=app.topic()
        self.render()
        index=app.paper_index
        if not index or not word:
            return
        def done(result):
            if (serial!=self.ticket or not app.details or self.version!=app.paper_version
                    or (word,context)!=app.topic()[:2] or isinstance(result,Exception)):
                return
            self.hits=result
            self.render(preserve=True)
        app.worker(lambda:index.search(word,context=context,limit=2),done)

    def render(self,preserve=False):
        a=self.app
        if not a.details:
            return
        word,sentence,_,_=a.topic()
        match=_highlight(word)
        self.links=[]
        current=a.paper_text and self.version==a.paper_version
        hits=self.hits if current else []
        nearby=(getattr(a,'paper_nearby',None) or {}) if current else {}
        recovered=nearby.get('sentence','')
        # Reject stale results after a quick change of word or document.
        if not match or not match.search(re.sub(r'(?<=\w)-\s*\n\s*(?=\w)','',recovered)):
            nearby={}
            recovered=''
        origin=_source_hit(nearby)
        previous=nearby.get('before','')
        following=nearby.get('after','')
        local=bool(recovered and not sentence)
        sentence=sentence or recovered
        selected={_key(s) for s in re.split(r'(?<=[.!?])\s+', sentence)}
        selected.add(_key(sentence))
        selected.discard('')
        t=self.text
        offset=t.yview()[0] if preserve else 0
        t.configure(state='normal')
        t.delete('1.0','end')
        def line(s,tag=''):
            if t.compare('end-1c','>','1.0'):
                t.insert('end','\n')
            if tag or not match:
                t.insert('end',s,tag)
            else:
                start=0
                for m in match.finditer(s):
                    t.insert('end',s[start:m.start()])
                    t.insert('end',m.group(),'hit')
                    start=m.end()
                t.insert('end',s[start:])
        def source(hit):
            self.links.append(hit)
            line(hit['source']+'   ↗','ref')
        line(word or 'Sentence','term' if len(word)*getattr(a,'reader_scale',1.0)<18 else 'phrase')
        if sentence:
            same=_key(recovered) in selected
            can_expand=bool(previous or following or (recovered and not same))
            line('本篇原句' if local else '选中原句  ·  OCR 请核对' if a.ocr else '选中原句','label')
            if can_expand and same and self.expanded:
                line('收起前后文','fold')
                if previous and _key(previous) not in selected:
                    line(previous,'near')
                    selected.add(_key(previous))
            line(sentence)
            if can_expand and same and self.expanded and following and _key(following) not in selected:
                line(following,'near')
                selected.add(_key(following))
            if origin and same:
                source(origin)
            for hit in hits:
                if (_key(hit['text']) in selected and
                        not any(h['source']==hit['source'] for h in self.links)):
                    source(hit)
            if can_expand and not (same and self.expanded):
                line('收起前后文' if self.expanded else '展开前后文','fold')
                if self.expanded:
                    line('本篇原句','label')
                    for paragraph in (previous,recovered,following):
                        key=_key(paragraph)
                        if key and key not in selected:
                            line(paragraph,'near' if paragraph!=recovered else '')
                            selected.add(key)
                    if origin and not any(h['source']==origin['source'] for h in self.links):
                        source(origin)
        seen=selected.copy()
        src,_,meaning=reading.brief(a.latest) if a.latest else ('','','')
        if a.ai_busy:
            line('DeepSeek 正在分析…','label')
        elif a.term_answer and _key(a.term_answer) not in seen and _key(a.term_answer)!=_key(meaning):
            line('语境释义  ·  DeepSeek 生成' if sentence else '释义  ·  DeepSeek 生成','label')
            t.insert('end','\n')
            answer_style.insert(t,a.term_answer,word)
            seen.add(_key(a.term_answer))
        if a.pending:
            line('正在查词…','label')
        elif getattr(a,'lookup_error',''):
            line(a.lookup_error,'label')
        elif a.latest:
            if _key(meaning) not in seen and (a.latest.get('entries') or not a.term_answer):
                line((a.latest.get('ranked') or '词典释义')+'  ·  '+src,'label')
                line(meaning)
                seen.add(_key(meaning))
        for hit in hits:
            excerpt=_key(hit['text'])
            if excerpt not in seen:
                source(hit)
                line(hit['text'])
                seen.add(excerpt)
        if not sentence and not hits and a.latest and a.latest.get('entries'):
            # Keep an example only when there is no actual passage to read.
            entry=a.latest['entries'][0]
            blocks=next((s['blocks'] for s in entry['senses']
                         if any(b['kind']=='definition' for b in s['blocks'])), ())
            example=next((b['text'] for b in blocks if b['kind']=='example'), '')
            if example and _key(example) not in seen:
                line('词典例句','label')
                line(example)
        t.configure(state='disabled')
        t.yview_moveto(offset)
        if hasattr(a,'fit_card'):
            a.fit_card()
