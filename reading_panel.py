"""Small, local reading tools. Nothing leaves the desktop on opening or searching."""
from pathlib import Path
import re
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import appearance
import library
import reading_tools

PAPER, INK, WINE, OLIVE, RULE, SHEET = '#f6f4ef','#282823','#693c46','#626b57','#dedbd2','#fffefa'
HEADINGS = {'compare':('Side by side','术语对比'), 'sentence':('Close reading','长难句分析'),
            'paper':('In this paper','论文检索'), 'library':('From your notes','生词与笔记检索'),
            'note':('Reading notes','撰写阅读笔记')}


def open_tool(app, kind):
    if app.root.grab_current() or app.ai_busy or app.pending:
        app.status.set('请等待当前操作完成，或先停止生成。')
        return
    return Panel(app, kind)


class Panel:
    def __init__(self, app, kind):
        self.app, self.kind = app, kind
        self.word, self.context, self.field, _ = app.topic()
        self.submission = None
        self.loading = False
        win = self.win = tk.Toplevel(app.root, bg=PAPER)
        title, caption = HEADINGS[kind]
        win.title('PaperWords · '+caption)
        win.transient(app.root)
        win.attributes('-topmost', True)
        win.grab_set()
        win.geometry('536x570')
        win.minsize(460, 480)
        win.bind('<Escape>', lambda e:self.close())
        win.protocol('WM_DELETE_WINDOW', self.close)
        outer = self.outer = tk.Frame(win, bg=PAPER, padx=25, pady=20)
        outer.pack(fill='both',expand=True)
        head = self.row()
        app.label(head, title, fg=WINE, font=('Baskerville Old Face',-32)).pack(side='left')
        app.label(head, caption, fg=OLIVE, font=('Microsoft YaHei UI',-14)).pack(side='right')
        tk.Frame(outer,bg=WINE,height=2).pack(fill='x',pady=(10,2))
        tk.Frame(outer,bg=WINE,height=1).pack(fill='x',pady=(0,12))
        footer = self.row('bottom')
        self.info = tk.StringVar()
        tk.Label(outer,textvariable=self.info,bg=PAPER,fg=OLIVE,wraplength=395,justify='left',
                 anchor='w',font=('Microsoft YaHei UI',-13)).pack(side='bottom',fill='x',pady=(6,8))
        app.action(footer, '关闭', self.close, color=OLIVE).pack(side='left')
        self.main = app.button(footer, '确认保存' if kind=='note' else '请 AI 解读',
                               self.save if kind=='note' else self.send, True)
        self.main.pack(side='right')
        if kind!='note':
            self.main.configure(state='disabled')
        if kind=='note':
            self.new_note()
        elif kind=='sentence':
            self.sentence()
        else:
            self.search()
        appearance.paint(app, win)
        appearance.align(app, win)

    def row(self, side='top'):
        row = tk.Frame(self.outer,bg=PAPER)
        row.pack(side=side,fill='x')
        return row

    def entry(self, row, initial=''):
        variable = tk.StringVar(value=initial)
        box = tk.Entry(row, textvariable=variable, relief='flat', bg=SHEET, fg=INK,
                       font=('Georgia',-18), width=1, insertbackground=WINE,
                       highlightthickness=1, highlightcolor=OLIVE, highlightbackground=RULE)
        box.pack(side='left', fill='x', expand=True, ipady=6)
        box.bind('<Return>',lambda e:self.run() if self.kind!='note' else self.editor.focus_set())
        variable.trace_add('write',lambda *a:self.invalidate())
        return box, variable

    def body(self, edit=False, lines=None):
        wrap = tk.Frame(self.outer, bg=SHEET if edit else PAPER)
        wrap.pack(fill='x' if lines else 'both',expand=not lines,pady=(10,2))
        text = tk.Text(wrap, height=lines or 1, width=1, wrap='word', relief='flat', bd=0, padx=8 if edit else 1,
                       pady=6, highlightthickness=0, bg=SHEET if edit else PAPER, fg=INK,
                       selectbackground='#e5d6d7', selectforeground=INK, insertbackground=WINE,
                       font=('Georgia',-17), spacing2=4, spacing3=6, undo=edit)
        scroll = ttk.Scrollbar(wrap,command=text.yview)
        scroll.pack(side='right',fill='y')
        def view(first, last):
            scroll.set(first, last)
            if float(first)<=0 and float(last)>=1:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side='right',fill='y',before=text)
        text.configure(yscrollcommand=view)
        text.pack(fill='both',expand=True)
        text.tag_configure('head',foreground=WINE,font=('Georgia',-21,'italic'),spacing1=5)
        text.tag_configure('origin',foreground=OLIVE,font=('Microsoft YaHei UI',-13),spacing1=4)
        text.tag_configure('hit',foreground=WINE,font=('Georgia',-17,'bold'))
        if not edit:
            text.configure(state='disabled')
        return text

    def show(self, blocks=()):
        self.out.configure(state='normal')
        self.out.delete('1.0','end')
        for line, tag in blocks:
            if not tag and self.kind in ('paper','library') and self.submission is None and self.query.get().strip():
                parts = re.split('('+re.escape(self.query.get().strip())+')',line,flags=re.I)
                for i,part in enumerate(parts):
                    self.out.insert('end',part, 'hit' if i%2 else '')
                self.out.insert('end','\n')
            else:
                self.out.insert('end',line+'\n',tag)
        self.out.configure(state='disabled')
        self.out.yview_moveto(0)

    def invalidate(self):
        if self.kind=='note':
            return
        self.submission = None
        self.main.configure(state='disabled')
        if hasattr(self,'out'):
            self.show()
        self.info.set('在本机处理。请先核对结果，再决定是否交给 AI。')

    def sentence(self):
        row = self.row()
        self.app.label(row,'英文原句',fg=OLIVE).pack(side='left')
        self.app.action(row,'本地拆解',self.run,'arrow',trailing=True).pack(side='right')
        self.editor = self.body(edit=True,lines=3)
        self.editor.insert('1.0',self.context)
        self.editor.edit_modified(False)
        def changed(e):
            if self.editor.edit_modified():
                self.editor.edit_modified(False)
                self.invalidate()
        self.editor.bind('<<Modified>>',changed)
        self.out = self.body()
        self.editor.focus_set()
        self.run()

    def search(self):
        if self.kind=='paper':
            row = self.row()
            self.app.action(row,'选择 PDF / TXT',self.choose).pack(side='left')
            self.app.action(row,'移除',self.unload,color=OLIVE).pack(side='right')
            self.document = tk.StringVar(value=self.app.paper_name or '未选择论文')
            tk.Label(row,textvariable=self.document,anchor='w',bg=PAPER,fg=OLIVE,
                     font=('Microsoft YaHei UI',-13)).pack(side='left',padx=10,fill='x',expand=True)
        if self.kind=='compare':
            self.app.label(self.outer,'输入两个英文术语', fg=OLIVE).pack(anchor='w',pady=(0,6))
        row = self.row()
        self.app.action(row,'对比' if self.kind=='compare' else '检索',self.run,'arrow',
                        trailing=True).pack(side='right', padx=(9,0))
        box,self.query = self.entry(row,self.word)
        if self.kind=='compare':
            self.app.label(row,'vs.',fg=OLIVE,font=('Georgia',-16,'italic')).pack(side='left',padx=10)
            other,self.other = self.entry(row)
            if self.word:
                box=other
        if self.kind=='library':
            row=self.row()
            self.app.action(row,'全部阅读笔记',self.browse, color=OLIVE, size=13).pack(side='left')
            self.remove = self.app.action(row,'删除选中笔记',self.remove_note, size=13)
        self.out = self.body()
        self.invalidate()
        if self.kind=='paper':
            self.info.set('论文只保留在本次会话中。扫描版请先识别文字。')
            if not self.app.paper_text:
                self.show([('Find a passage','head'),('选择文字版 PDF 或 TXT，在上方输入英文单词或短语。','origin'),
                           ('检索结果会标出原文位置，最多列出三条匹配片段。','origin')])
        if self.kind=='compare' and not self.word:
            self.show([('For example','origin'),('accuracy   vs.   precision','head'),
                       ('比较释义、例句和来源。输入两个术语，按 Enter 即可。','origin')])
        if self.kind=='library' and not self.word:
            self.browse()
        elif self.word and (self.kind=='library' or self.kind=='paper' and self.app.paper_text):
            self.run()
        box.focus_set()

    def choose(self):
        if self.loading:
            return
        path = filedialog.askopenfilename(parent=self.win,title='选择一篇可复制文字的论文',
                                          filetypes=[('PDF / TXT','*.pdf *.txt')])
        if not path:
            return
        self.invalidate()
        self.loading = True
        self.info.set('正在本机提取文字…')
        def done(text):
            if not self.win.winfo_exists():
                return
            self.loading = False
            if isinstance(text,Exception):
                self.info.set(str(text) if isinstance(text,ValueError) else '读取失败，请尝试文字版 PDF。')
                return
            self.app.paper_text = text
            self.app.paper_name = Path(path).name
            self.document.set(self.app.paper_name)
            self.info.set('已读取 %d 页。输入术语后点击检索。' % (text.count('\f')+1))
            if self.query.get().strip():
                self.run()
        self.app.worker(lambda:library.load_document(path),done)

    def unload(self):
        if self.loading:
            return
        self.app.paper_text = self.app.paper_name = ''
        self.document.set('未选择论文')
        self.invalidate()
        self.info.set('已从本次阅读中移除论文。')

    def run(self):
        if self.loading:
            return
        self.invalidate()
        if self.kind=='library':
            self.hide_browser()
        blocks, resources = [], {}
        if self.kind=='sentence':
            context = self.editor.get('1.0','end-1c').strip()
            key = 'Sentence analysis'
            result = reading_tools.execute('analyze_sentence',{},key,context,self.field)
            for i, part in enumerate(result.get('parts',[]),1):
                blocks.extend([(f"{i:02}    {part['cue'].capitalize()}",'head'), (part['text'],'')])
            question = 'Use analyze_sentence. Identify the main clause, modifiers and logical links. Paraphrase in plain English.'
            message = '本机按标点和连接词初步分段。点击 AI 解读将发送上方原句。'
        elif self.kind=='compare':
            key, other = self.query.get().strip(), self.other.get().strip()
            context = ''
            result = reading_tools.execute('compare_terms',{'other':other},key,context,self.field)
            for term in result.get('terms',[]):
                blocks.extend([(term['term']+'   '+term.get('part',''),'head'),
                               (term.get('definition','本地词库未收录。'),'')])
                if term.get('example'):
                    blocks.append(('“'+term['example']+'”',''))
                if term.get('source'):
                    blocks.append((term['source']+'\n','origin'))
            question = f'Use compare_terms with "{other}". Contrast meanings and give one original example of each term.'
            message = '本地词典首条义项。点击 AI 解读将发送两个术语，并按需提供词典片段。'
        else:
            is_paper = self.kind=='paper'
            if is_paper and not self.app.paper_text:
                self.info.set('请先选择 PDF 或 TXT 文件。')
                return
            key, context = self.query.get().strip(), ''
            name = 'search_paper' if is_paper else 'search_notes'
            data = {'paper':self.app.paper_text} if is_paper else {'notes':library.entries()}
            if not is_paper and not data['notes']:
                self.info.set('还没有生词或笔记。可收藏单词或在阅读工具里撰写笔记。')
                return
            result = reading_tools.execute(name,{'query':key},key,'',self.field,data)
            for hit in result.get('matches',[]):
                blocks.extend([(hit['source'],'origin'),(hit['text']+'\n','')])
            if not blocks:
                self.info.set(result.get('error','未找到匹配片段，请试试原文中的拼写。'))
                return
            resources = {'approved':{name:{'query':key,'result':result}}}
            question = f'Use {name} with query "{key}". Explain the usage using only those excerpts. Cite each source label.'
            message = '点击 AI 解读会向 DeepSeek 发送检索词和以上匹配片段，仅供本次回答。'
            if not re.search('[a-zA-Z]',key):
                key='Reading excerpts'
        if 'error' in result:
            self.info.set(result['error'])
            return
        self.show(blocks)
        self.submission = {'word':key, 'context':context, 'title':HEADINGS[self.kind][1]+'  /  '+key,
                           'resources':resources, 'question':question}
        if self.app.route=='offline':
            self.info.set('仅本机处理。打开「设置 → DeepSeek」可启用 AI 解读。' if self.kind!='sentence'
                          else '根据标点和连接词分段，仅供参考。启用联网模式可进一步分析语法。')
        else:
            self.info.set(message)
            self.main.configure(state='normal')

    def send(self):
        if not self.submission or self.app.route=='offline':
            return
        request = self.submission
        self.win.destroy()
        self.app.ask(request['question'], request=request)

    def new_note(self):
        title, context = getattr(self.app,'last_subject',('', '')) if self.app.last_answer else (self.word,self.context)
        self.context = context
        _,self.query = self.entry(self.row(),title or 'Reading note')
        self.editor = self.body(edit=True)
        self.initial = self.app.last_answer or self.context
        self.initial_title = self.query.get()
        self.editor.insert('1.0',self.initial)
        self.editor.focus_set()
        self.info.set(('已带入最近一次 AI 回答，请核对。' if self.app.last_answer else '')+
                      '确认后将标题、原句和笔记保存在本机。可在「生词与笔记检索」查看。')

    def save(self):
        try:
            library.save_note(self.query.get(),self.context,self.editor.get('1.0','end-1c'))
        except (ValueError,sqlite3.Error) as exc:
            self.info.set(str(exc) if isinstance(exc,ValueError) else '保存失败，请稍后再试。')
            return
        self.win.destroy()
        self.app.status.set('已保存到本机阅读笔记。')

    def hide_browser(self):
        self.remove.pack_forget()
        if hasattr(self,'listbox'):
            self.listbox.destroy()
            del self.listbox

    def browse(self):
        self.hide_browser()
        self.invalidate()
        self.rows = library.notes()
        if not self.rows:
            self.info.set('还没有阅读笔记。可在「阅读工具」中撰写。')
            return
        self.remove.pack(side='right')
        self.listbox = tk.Listbox(self.outer,bg=SHEET,fg=INK,bd=0,relief='flat',height=4,
                                  activestyle='none',exportselection=False,highlightthickness=0,
                                  selectbackground='#e5d6d7',selectforeground=WINE,font=('Georgia',-16))
        self.listbox.pack(fill='x',before=self.out.master)
        for item in self.rows:
            self.listbox.insert('end',item['saved'][:10]+'    '+item['word'])
        def pick(*args):
            if self.listbox.curselection():
                row=self.rows[self.listbox.curselection()[0]]
                self.show([(row['word'],'head'),(row['context'],'origin'),(row['note'],'')])
        self.listbox.bind('<<ListboxSelect>>', pick)
        self.listbox.selection_set(0)
        appearance.paint(self.app,self.listbox)
        pick()
        self.info.set('共 %d 条本地阅读笔记。输入术语可同时检索生词本。' % len(self.rows))

    def remove_note(self):
        if self.listbox.curselection() and messagebox.askyesno('阅读笔记','删除这条本地笔记？',parent=self.win):
            library.delete_note(self.rows[self.listbox.curselection()[0]]['id'])
            self.browse()

    def close(self):
        if self.kind=='note' and (self.editor.get('1.0','end-1c')!=self.initial or self.query.get()!=self.initial_title):
            if not messagebox.askyesno('阅读笔记','放弃未保存的修改？',parent=self.win):
                return
        self.win.destroy()
