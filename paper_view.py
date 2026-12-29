"""One in-memory document. Only the visible, short evidence list can be shared."""
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, ttk

import appearance
import library
import reader_agent
from paper_index import PaperIndex
from reading_panel import Panel, PAPER, WINE, OLIVE, INK, SHEET, RULE


def attach(app, text='', name='', index=None):
    # Invalidate citations from the previous document, even when names coincide.
    app.paper_version += 1
    app.paper_text, app.paper_name, app.paper_index = text, name, index
    app.remember_paper = False
    app.paper_button.configure(text='本篇论文' if text else '读论文')


def source_page(app, hit, version, parent=None):
    if not app.paper_text or version!=app.paper_version:
        app.status.set('这条引用来自另一篇论文，请重新打开原文。')
        return
    parent = parent or app.root
    pages = app.paper_text.split('\f')
    original = min(len(pages),max(1,hit['page']))-1
    win = tk.Toplevel(parent,bg=PAPER)
    win.transient(parent)
    win.attributes('-topmost',True)
    win.title('PaperWords · 论文原文')
    win.geometry('584x606')
    win.minsize(420,380)
    win.grab_set()
    wrap=tk.Frame(win,bg=PAPER,padx=24,pady=18)
    wrap.pack(fill='both',expand=True)
    def close(*args):
        win.destroy()
        if parent is not app.root and parent.winfo_exists():
            parent.grab_set()
    win.protocol('WM_DELETE_WINDOW',close)
    win.bind('<Escape>',close)
    head=tk.Frame(wrap,bg=PAPER)
    head.pack(fill='x')
    app.action(head,'返回',close).pack(side='right')
    app.label(head,app.paper_name,fg=WINE,font=('Georgia',-18),anchor='w').pack(side='left',fill='x',expand=True)
    tk.Frame(wrap,bg=WINE,height=2).pack(fill='x',pady=(6,10))
    nav=tk.Frame(wrap,bg=PAPER)
    nav.pack(side='bottom',fill='x',pady=(12,0))
    number=app.label(nav,'',fg=OLIVE)
    area=tk.Frame(wrap,bg=PAPER)
    area.pack(fill='both',expand=True)
    text=tk.Text(area,bg=PAPER,fg=INK,font=('Georgia',-18),spacing2=5,spacing3=5,
                 selectbackground='#e5d6d7',selectforeground=INK,relief='flat',wrap='word',height=1,width=1)
    text.tag_configure('focus',background='#e5d6d7',foreground=INK)
    bar=ttk.Scrollbar(area,command=text.yview)
    bar.pack(side='right',fill='y')
    text.configure(yscrollcommand=bar.set)
    text.pack(fill='both',expand=True)
    pos=original
    def jump(i):
        nonlocal pos
        pos=max(0,min(i,len(pages)-1))
        back.configure(state='normal' if pos else 'disabled')
        forward.configure(state='normal' if pos+1<len(pages) else 'disabled')
        number.configure(text=f'{pos+1}  /  {len(pages)}')
        text.configure(state='normal')
        text.delete('1.0','end')
        text.insert('end',pages[pos] or '本页没有可提取的文字。')
        text.yview_moveto(0)
        if pos==original:
            start,end=locate(pages[pos],hit)
            if end>start:
                text.tag_add('focus',f'1.0+{start}c',f'1.0+{end}c')
                text.see(f'1.0+{start}c')
        text.configure(state='disabled')
    back=app.action(nav,'上一页',lambda:jump(pos-1),color=OLIVE)
    back.pack(side='left')
    forward=app.action(nav,'下一页',lambda:jump(pos+1),color=OLIVE)
    forward.pack(side='right')
    app.action(nav,'回到引用',lambda:jump(original)).pack(side='right',padx=16)
    number.pack(side='left',padx=16)
    appearance.paint(app,win)
    appearance.align(app,win)
    jump(original)
    return win


def locate(raw, hit):
    """Find the indexed words in the original page, tolerating PDF line breaks."""
    # Retain original character offsets while normalizing white space and hyphenation.
    positions=[m.start() for m in re.finditer(r'[^\s\u00ad-]',raw)]
    flat=''.join(raw[i] for i in positions).lower()
    for candidate in (hit['text'],hit.get('passage','')):
        needle=re.sub(r'[\s\u00ad-]','',candidate.strip('… .')).lower()
        if not needle:
            continue
        at=flat.find(needle)
        if at>=0 and at+len(needle)<=len(positions):
            return positions[at],positions[at+len(needle)-1]+1
    return 0,0


class PaperView(Panel):
    def search(self):
        self.hits=[]
        self.ticket=0
        self.version=self.app.paper_version
        row=self.row()
        self.app.action(row,'选择 PDF / TXT',self.choose).pack(side='left')
        self.app.action(row,'移除',self.unload,color=OLIVE,size=13).pack(side='right')
        self.document=tk.StringVar(value=self.app.paper_name or '尚未选择论文')
        tk.Label(row,textvariable=self.document,anchor='w',bg=PAPER,fg=OLIVE,
                 font=('Microsoft YaHei UI',-13)).pack(side='left',padx=10,fill='x',expand=True)
        row=self.row()
        self.app.action(row,'找原文',self.run,'arrow',trailing=True).pack(side='right',padx=(7,0))
        box,self.query=self.entry(row,self.word)
        row=self.row()
        self.app.action(row,'全文导读',self.overview,size=13).pack(side='left')
        self.app.action(row,'研究方法',lambda:self.preset('What methods did the authors use?'),color=OLIVE,size=13).pack(side='left',padx=8)
        self.app.action(row,'主要发现',lambda:self.preset('What were the main findings?'),color=OLIVE,size=13).pack(side='left')
        self.app.action(row,'局限性',lambda:self.preset('What are the limitations?'),color=OLIVE,size=13).pack(side='left',padx=8)
        self.store_name=tk.BooleanVar(value=self.app.remember_paper)
        self.check=tk.Checkbutton(self.footer,text='记住本篇查词来源',variable=self.store_name,
                         command=self.record_source,bg=PAPER,fg=OLIVE,activebackground=PAPER,
                         selectcolor=SHEET,font=('Microsoft YaHei UI',-12))
        self.check.pack(side='left',padx=(14,0))
        self.out=self.body()
        self.out.tag_configure('jump',foreground=WINE,font=('Microsoft YaHei UI',-14,'bold'),underline=True,spacing1=7)
        self.out.tag_bind('jump','<Enter>',lambda e:self.out.configure(cursor='hand2'))
        self.out.tag_bind('jump','<Leave>',lambda e:self.out.configure(cursor='xterm'))
        self.out.tag_bind('jump','<Button-1>',self.follow)
        self.out.tag_configure('topic',foreground=OLIVE,font=('Georgia',-15,'italic'))
        self.main.configure(text='用这些片段回答')
        self.sync()
        if self.app.paper_text:
            if self.app.paper_index is None:
                self.app.paper_index=PaperIndex(self.app.paper_text)
            self.run() if self.word else self.overview()
        else:
            self.empty()
        box.focus_set()

    def record_source(self):
        self.app.remember_paper=bool(self.store_name.get() and self.app.paper_text and self.app.memory_enabled)
        text = '后续查词在本机记下论文名。' if self.app.remember_paper else '已停止记录论文名。'
        if self.submission and self.app.route!='offline':
            text += '点击回答会向 DeepSeek 发送问题及以上原文片段和来源。'
        self.info.set(text)

    def sync(self):
        self.version=self.app.paper_version
        self.document.set(self.app.paper_name or '尚未选择论文')
        self.store_name.set(self.app.remember_paper)
        self.check.configure(state='normal' if self.app.paper_text and self.app.memory_enabled else 'disabled')

    def preset(self,text):
        self.query.set(text)
        self.run('question')

    def empty(self):
        self.invalidate()
        self.show([('Read the paper','head'),('选择一篇可以复制文字的 PDF 或 TXT 文件。','origin'),
                   ('全文导读会从不同章节选取原文。也可以输入术语，或用自然语言提出问题。','origin'),
                   ('What are the main findings?','topic'),('这项研究有哪些局限？','topic')])
        self.info.set('只在本机建立索引。点击页码可以回到原文。')

    def choose(self):
        if self.loading:
            return
        path=filedialog.askopenfilename(parent=self.win,title='选择一篇可复制文字的论文',
                                        filetypes=[('PDF / TXT','*.pdf *.txt')])
        if not path:
            return
        self.invalidate()
        self.loading=True
        self.info.set('正在本机提取全文，构建索引…')
        def load():
            text=library.load_document(path)
            return text,PaperIndex(text)
        def done(value):
            if not self.win.winfo_exists():
                return
            self.loading=False
            if isinstance(value,Exception):
                self.info.set(str(value) if isinstance(value,ValueError) else '无法建立索引，请尝试文字版 PDF。')
                return
            attach(self.app,value[0],Path(path).name,value[1])
            self.sync()
            self.run() if self.query.get().strip() else self.overview()
        self.app.worker(load,done)

    def unload(self):
        if self.loading:
            return
        attach(self.app)
        self.sync()
        self.empty()

    def invalidate(self):
        self.ticket+=1
        self.hits=[]
        super().invalidate()
        if not self.loading and self.app.paper_text:
            self.info.set('输入术语或问题，按 Enter 查找相关原文。')

    def overview(self):
        self.query.set('')
        self.run('overview')

    def run(self, task=None):
        if self.loading:
            return
        self.invalidate()
        query=' '.join(self.query.get().split())
        index=self.app.paper_index
        if index is None:
            self.info.set('请先选择 PDF 或 TXT 文件。')
            return
        if not query:
            task='overview'
        if len(query)>400:
            self.info.set('问题最多 400 字，请缩短后重试。')
            return
        if task is None:
            task='question' if (len(query)>100 or len(query.split())>5 or
                re.search(r'[?？\u4e00-\u9fff]|\b(what|why|how|where|which|does|can|describe|explain|summarize)\b',query,re.I)) else 'term'
        ticket=self.ticket
        context=self.context if query.casefold()==self.word.casefold() else ''
        self.info.set('正在查找相关段落…')
        def find():
            if task=='overview':
                return index.overview(limit=3),[]
            return index.search(query,context=context,limit=3),index.related(query,limit=4)
        def done(value):
            if not self.win.winfo_exists() or ticket!=self.ticket or self.version!=self.app.paper_version:
                return
            if isinstance(value,Exception):
                self.info.set('检索失败，请换一个术语或问题。')
                return
            self.hits,topics=value
            if not self.hits:
                self.info.set('没有找到可靠匹配。可改用论文中的英文术语，或选择全文导读。')
                return
            blocks=[]
            for i,h in enumerate(self.hits):
                blocks.extend([(f"{i+1:02}    {h['source']}   ↗",'jump'),(h['text']+'\n','')])
            if topics:
                blocks.append(('Related    '+'   ·   '.join(topics),'topic'))
            self.show(blocks)
            try:
                self.submission=reader_agent.paper_request(query,self.hits,task=task,term=query if task=='term' else '')
            except ValueError as exc:
                self.info.set(str(exc))
                return
            if self.app.route=='offline':
                self.info.set('点击页码回看原文。开启智能或 Agent 模式后可用这些片段回答。')
            else:
                self.info.set('点击页码回看原文。生成时向 DeepSeek 提供问题、页段标签和以上片段。')
                self.main.configure(state='normal')
            self.main.configure(text='生成导读' if task=='overview' else '用这些片段回答')
        self.app.worker(find,done)

    def follow(self,event):
        where=self.out.index(f'@{event.x},{event.y}')
        ranges=self.out.tag_ranges('jump')
        for i,(start,end) in enumerate(zip(ranges[::2],ranges[1::2])):
            if i<len(self.hits) and self.out.compare(start,'<=',where) and self.out.compare(where,'<',end):
                source_page(self.app,self.hits[i],self.version,self.win)
                return 'break'

    def send(self):
        if self.version!=self.app.paper_version:
            self.invalidate()
            return
        if self.submission:
            # Keep page numbers and excerpts for local navigation outside the network request.
            self.submission['links']=(self.version,[
                {k:h[k] for k in ('text','source','page')} for h in self.hits])
        super().send()
