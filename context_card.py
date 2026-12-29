"""Middle reading level. The card uses existing results and local evidence only."""
import re
import tkinter as tk
from tkinter import ttk

import appearance
import learning
import paper_view
import reading
from reading_panel import PAPER, INK, OLIVE, WINE, RULE


class ContextCard:
    def __init__(self, app):
        self.app=app
        self.ticket=0
        self.hits=[]
        self.frame=wrap=tk.Frame(app.root,bg=PAPER,padx=21,pady=13)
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
        self.ask=app.action(foot,'提问',app.open_ask,'spark',size=13)
        self.ask.pack(side='right',padx=(2,12))
        self.memory=app.action(foot,'记忆',lambda:app.memory(app.word.get()),color=OLIVE,size=13)
        self.memory.pack(side='left')
        tk.Frame(wrap,bg=RULE,height=1).pack(side='bottom',fill='x')
        body=tk.Frame(wrap,bg=PAPER)
        body.pack(fill='both',expand=True,pady=9)
        self.text=t=tk.Text(body,wrap='word',height=1,width=1,bg=PAPER,fg=INK,bd=0,
            relief='flat',font=('Georgia',-17),selectbackground='#e5d6d7',selectforeground=INK,
            spacing2=4,spacing3=7,highlightthickness=0)
        bar=ttk.Scrollbar(body,command=t.yview)
        bar.pack(side='right',fill='y',padx=(6,0))
        t.configure(yscrollcommand=bar.set)
        t.pack(fill='both',expand=True)
        t.tag_configure('term',font=('Baskerville Old Face',-34),foreground=WINE)
        t.tag_configure('hit',font=('Georgia',-17,'bold'),foreground=WINE)
        t.tag_configure('label',font=('Microsoft YaHei UI',-12,'bold'),foreground=OLIVE,spacing1=6,spacing3=3)
        t.tag_configure('ref',font=('Microsoft YaHei UI',-13,'bold'),foreground=WINE,underline=True,spacing1=7)
        t.tag_configure('extra',font=('Georgia',-16,'italic'),foreground=OLIVE)
        t.tag_bind('ref','<Enter>',lambda e:t.configure(cursor='hand2'))
        t.tag_bind('ref','<Leave>',lambda e:t.configure(cursor='xterm'))
        t.tag_bind('ref','<Button-1>',self.follow)
        t.bind('<BackSpace>',lambda e:self.back())
        t.bind('<Return>',lambda e:app.expand())
        t.configure(state='disabled')

    def back(self):
        self.app.show(self.app.anchor(),compact=True)

    def follow(self,event):
        where=self.text.index(f'@{event.x},{event.y}')
        ranges=self.text.tag_ranges('ref')
        for i,(a,b) in enumerate(zip(ranges[::2],ranges[1::2])):
            if i<len(self.hits) and self.text.compare(a,'<=',where) and self.text.compare(where,'<',b):
                paper_view.source_page(self.app,self.hits[i],self.version)
                return 'break'

    def load(self):
        app=self.app
        self.ticket+=1
        serial=self.ticket
        self.hits=[]
        self.related=[]
        self.version=app.paper_version
        word,context,_,_=app.topic()
        self.render()
        index=app.paper_index
        if not index or not word:
            return
        def done(result):
            if (serial!=self.ticket or not app.details or self.version!=app.paper_version
                    or word!=app.word.get().strip() or isinstance(result,Exception)):
                return
            self.hits,self.related=result
            self.render(preserve=True)
        app.worker(lambda:(index.search(word,context=context,limit=2),index.related(word,limit=4)),done)

    def render(self,preserve=False):
        a=self.app
        if not a.details:
            return
        word,sentence,_,_=a.topic()
        t=self.text
        offset=t.yview()[0] if preserve else 0
        t.configure(state='normal')
        t.delete('1.0','end')
        def line(s,tag=''):
            if tag or not word:
                t.insert('end',s+'\n',tag)
            else:
                for n,p in enumerate(re.split('('+re.escape(word)+')',s,flags=re.I)):
                    t.insert('end',p,'hit' if n%2 else '')
                t.insert('end','\n')
        line(word or 'Sentence','term')
        if sentence:
            line('选中原句  ·  OCR 请核对' if a.ocr else '选中原句','label')
            line(sentence)
        if a.pending:
            line('正在查词…','label')
        elif getattr(a,'lookup_error',''):
            line(a.lookup_error,'label')
        elif a.latest:
            src,detail,meaning=reading.brief(a.latest)
            line('  ·  '.join(filter(None,(src,detail))),'label')
            line(meaning)
        if a.ai_busy:
            line('DeepSeek 正在分析，展开可查看生成过程。','label')
        elif a.term_answer:
            line('DeepSeek  ·  AI 生成','label')
            line(a.term_answer)
        if a.paper_text and self.version==a.paper_version:
            for hit in self.hits:
                line(hit['source']+'   ↗','ref')
                line(hit['text'])
            if self.related:
                line('本篇相关词','label')
                line('   ·   '.join(self.related),'extra')
        if a.latest and a.latest['entries']:
            senses=a.latest['entries'][0]['senses']
            if senses:
                blocks=senses[0]['blocks']
                for kind,tag in [('example',''),('synonyms','extra')]:
                    item=next((b['text'] for b in blocks if b['kind']==kind),'')
                    if item:
                        if kind=='example':
                            line('词典例句','label')
                        line(item,tag)
        record=a.memory_row
        self.memory.configure(text=f"查过 {record['count']} 次" if record else '个人记忆')
        if record:
            related=learning.related(word)
            if related:
                line('同篇或同领域查过的词','label')
                line('   ·   '.join(related),'extra')
        t.configure(state='disabled')
        t.yview_moveto(offset)
