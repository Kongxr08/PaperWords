"""Private vocabulary, review and Anki export. No model requests."""
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import academic
import appearance
import learning
import offline
import reading
import server
from reading_panel import PAPER, INK, WINE, OLIVE, RULE, SHEET


def definition(record):
    term = record['word']
    evidence = offline.lookup(term)
    if not evidence['entries']:
        return '', '', ''
    academic.prioritize(evidence['entries'], term, '', record['field'])
    source,_,meaning = reading.brief(evidence)
    blocks = evidence['entries'][0]['senses'][0]['blocks']
    example = next((b['text'] for b in blocks if b['kind']=='example'), '')
    return meaning,example,source


def export_cards(records,path):
    lines = ['#separator:tab','#html:false']
    for row in records:
        meaning,example,source = definition(row)
        if meaning:
            back=' '.join(filter(None,(meaning,example,'('+source+')')))
            lines.append(' '.join(row['word'].split())+'\t'+' '.join(back.split()))
    if len(lines)>2:
        Path(path).write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return len(lines)-2


class MemoryPanel:
    def __init__(self,app,word=''):
        self.app=app
        self.win=win=tk.Toplevel(app.root,bg=PAPER)
        win.title('PaperWords · 个人记忆')
        win.geometry('548x610')
        win.minsize(475,490)
        win.transient(app.root)
        win.attributes('-topmost',True)
        win.grab_set()
        win.bind('<Escape>',lambda e:self.close())
        win.protocol('WM_DELETE_WINDOW', self.close)
        outer=tk.Frame(win,bg=PAPER,padx=24,pady=18)
        outer.pack(fill='both',expand=True)
        def row(side='top',pad=0):
            frame=tk.Frame(outer,bg=PAPER)
            frame.pack(fill='x',side=side,pady=pad)
            return frame
        head=row()
        app.label(head,'Word memory',font=('Baskerville Old Face',-32),fg=WINE).pack(side='left')
        app.action(head,'关闭',self.close,color=OLIVE).pack(side='right')
        self.enabled=tk.BooleanVar(value=app.memory_enabled)
        tk.Checkbutton(head,text='记录查词',variable=self.enabled,command=self.toggle,
                       fg=WINE,bg=PAPER,activebackground=PAPER,selectcolor=SHEET,
                       font=('Microsoft YaHei UI',-13)).pack(side='right',padx=12)
        tk.Frame(outer,bg=WINE,height=2).pack(fill='x',pady=(8,2))
        tk.Frame(outer,bg=WINE,height=1).pack(fill='x')
        selectors=row(pad=(8,4))
        self.due=False
        self.all_btn=app.action(selectors,'全部词汇',lambda:self.choose(False))
        self.due_btn=app.action(selectors,'今日复习',lambda:self.choose(True))
        self.all_btn.pack(side='left')
        self.due_btn.pack(side='left',padx=(12,18))
        self.query=tk.StringVar(value=word)
        field=tk.Entry(selectors,textvariable=self.query,fg=INK,bg=SHEET,font=('Georgia',-17),
                       width=1,relief='flat',insertbackground=WINE,highlightcolor=OLIVE,
                       highlightthickness=1,highlightbackground=RULE)
        field.pack(side='right',expand=True,fill='x',ipady=5)
        self.hint=app.label(field,'搜索单词或论文名',fg=OLIVE,font=('Microsoft YaHei UI',-13))
        self.hint.configure(bg=SHEET)
        self.hint.bind('<Button-1>',lambda e:field.focus_set())
        field.bind('<FocusOut>',lambda e:self.place_hint())
        field.bind('<FocusIn>',lambda e:self.hint.place_forget())
        self.search_field=field
        self.status=tk.StringVar()
        footer=row('bottom',(5,0))
        self.export_btn=app.action(footer,'导出 Anki',self.export,color=OLIVE,size=13)
        self.export_btn.pack(side='left')
        self.adapt=tk.BooleanVar(value=server.settings().get('desktop',{}).get('adjust_level',False))
        tk.Checkbutton(footer,text='调整 AI 难度',variable=self.adapt,command=self.set_adaptation,
                       fg=OLIVE,bg=PAPER,activebackground=PAPER,selectcolor=SHEET,
                       font=('Microsoft YaHei UI',-12)).pack(side='left',padx=10)
        app.action(footer,'清空记忆',self.clear,color=OLIVE,size=13).pack(side='right')
        self.forget_btn=app.action(footer,'忘记此词',self.forget,size=13)
        self.forget_btn.pack(side='right',padx=12)
        tk.Frame(outer,bg=RULE,height=1).pack(side='bottom',fill='x')
        tk.Label(outer,textvariable=self.status,wraplength=429,anchor='w',justify='left',
                 font=('Microsoft YaHei UI',-12),fg=OLIVE,bg=PAPER).pack(side='bottom',fill='x',pady=7)
        self.controls=row('bottom',5)
        self.reveal=app.button(self.controls,'查看释义',self.answer,True)
        self.grades=[]
        for label,rating in [('忘记','again'),('较难','hard'),('记得','good'),('熟悉','easy')]:
            self.grades.append(app.button(self.controls,label,lambda r=rating:self.rate(r),rating=='good'))
        listing=row(pad=4)
        self.listbox=tk.Listbox(listing,bg=SHEET,fg=INK,bd=0,highlightthickness=0,
            selectbackground='#e5d6d7',selectforeground=WINE,font=('Georgia',-16),
            relief='flat',height=5,width=1,activestyle='none',exportselection=False)
        scroll=ttk.Scrollbar(listing,command=self.listbox.yview)
        scroll.pack(side='right',fill='y')
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(fill='x',expand=True,ipady=4)
        self.listbox.bind('<<ListboxSelect>>',lambda e:self.select())
        body=tk.Frame(outer,bg=PAPER)
        body.pack(fill='both',expand=True,pady=(7,0))
        self.text=tk.Text(body,fg=INK,bg=PAPER,height=1,width=1,wrap='word',relief='flat',
                          highlightthickness=0,font=('Georgia',-17),spacing2=4,spacing3=6,
                          selectbackground='#e5d6d7',selectforeground=INK)
        self.text.tag_configure('title',foreground=WINE,font=('Baskerville Old Face',-29))
        self.text.tag_configure('meta',foreground=OLIVE,font=('Microsoft YaHei UI',-13),spacing3=8)
        self.text.tag_configure('example',foreground=OLIVE,font=('Georgia',-16,'italic'))
        bar=ttk.Scrollbar(body,command=self.text.yview)
        bar.pack(side='right',fill='y')
        self.text.configure(yscrollcommand=bar.set)
        self.text.pack(fill='both',expand=True)
        self.query.trace_add('write',lambda *_:self.fill())
        self.fill()
        appearance.paint(app,win)
        appearance.align(app,win)

    def place_hint(self):
        if self.query.get() or self.win.focus_get()==self.search_field:
            self.hint.place_forget()
        else:
            self.hint.place(x=5,rely=.5,anchor='w')

    def toggle(self):
        state=self.enabled.get()
        try:
            config=server.settings()
            config.setdefault('desktop',{})['memory']=state
            server.save_settings(config)
        except OSError:
            self.enabled.set(not state)
            self.status.set('未能保存偏好。')
            return
        self.app.memory_enabled=state
        if not state:
            self.app.remember_paper=False
        self.status.set('新查词会记在本机。论文名需在论文窗口另行勾选。' if state else
                        '已暂停新增记忆。词典查询历史仍单独保留。')

    def close(self):
        self.win.destroy()
        self.app.refresh_memory()

    def set_adaptation(self):
        state=self.adapt.get()
        if state and not messagebox.askokcancel('根据记忆调整 AI 难度',
                '联网查词时，在本机根据复习等级和查词频率选择“简单英语”或“学术英语”指令。'
                '只附加难度要求，不会附加次数、复习记录或论文名。暂停记录时停用。',parent=self.win):
            self.adapt.set(False)
            return
        try:
            config=server.settings()
            config.setdefault('desktop',{})['adjust_level']=state
            server.save_settings(config)
        except OSError:
            self.adapt.set(not state)
            self.status.set('无法保存偏好。')
            return
        self.status.set('已启用难度适配，仅在开启查词记忆时生效。' if state else '已恢复默认讲解难度。')

    def choose(self,due):
        self.due=due
        self.query.set('')

    def current(self):
        index=self.listbox.curselection()
        return self.entries[index[0]] if index else None

    def fill(self):
        self.place_hint()
        self.entries=learning.rows(self.query.get().strip(),self.due,limit=None)
        self.listbox.delete(0,'end')
        due=sum(row['is_due'] for row in self.entries)
        self.all_btn.configure(text='全部词汇' if self.due else f'全部词汇 {len(self.entries)}',
            fg=appearance.color(self.app,OLIVE if self.due else WINE))
        self.due_btn.configure(text='今日复习 '+str(due),fg=appearance.color(self.app,WINE if self.due else OLIVE))
        for item in self.entries:
            self.listbox.insert('end',f"  {item['word']}     ·  {item['count']} 次")
        if self.entries:
            self.listbox.selection_set(0)
        self.status.set('按回忆情况选择等级，自动安排下次复习。' if self.due else
                        '仅保存在本机。清空记忆不会删除查询历史、生词或笔记。')
        self.select()

    def select(self,show=False):
        item=self.current()
        self.text.configure(state='normal')
        self.text.delete('1.0','end')
        def line(value,tag=''):
            self.text.insert('end',value+'\n',tag)
        for widget in self.controls.winfo_children():
            widget.pack_forget()
        for widget in (self.forget_btn,self.export_btn):
            widget.configure(state='normal' if item else 'disabled')
        if not item:
            line('暂无匹配' if self.query.get() else '今天已复习完' if self.due else '尚无查词记忆','title')
            line('换个关键词，或返回全部词汇。' if self.query.get() or self.due else
                 '开启「记录查词」后，查过的单词会出现在这里。','meta')
        else:
            word=item['word']
            line(word,'title')
            line(f"查过 {item['count']} 次   ·   复习 {item['reviews']} 次   ·   "+
                 ('今日待复习' if item['is_due'] else '下次 '+item['due']),'meta')
            if self.due and not show:
                line('先回忆它的英文含义，再查看释义。','meta')
                self.reveal.pack(side='left')
            else:
                try:
                    meaning,example,source=definition(item)
                except ValueError:
                    meaning=example=source=''
                line(meaning or '本机词库缺少释义，请参考论文或笔记。')
                if example:
                    line(example,'example')
                if source:
                    line(source,'meta')
                if self.due:
                    for widget in self.grades:
                        widget.pack(side='left',padx=(0,7))
                line('最近查词  '+item['last_seen']+'    ·    '+academic.MODES.get(item['field'],'自动识别'),'meta')
            for name,hits in item['paper_counts'].items():
                line(f'{name}   × {hits}','example')
            relatives=learning.related(word)
            if relatives and (show or not self.due):
                line('同篇或同领域    '+'  ·  '.join(relatives),'meta')
        self.text.configure(state='disabled')
        self.text.yview_moveto(0)

    def answer(self):
        self.select(True)

    def rate(self,rating):
        item=self.current()
        if not item or not self.due:
            return
        updated=learning.review(item['word'],rating)
        self.fill()
        if updated:
            self.status.set(f"{item['word']}   ·   下次复习 {updated['due']}")

    def forget(self):
        item=self.current()
        if item and messagebox.askyesno('忘记此词','移除这个词的记忆和复习安排？查询历史与收藏不变。',parent=self.win):
            learning.forget(item['word'])
            self.fill()

    def clear(self):
        if messagebox.askyesno('清空记忆','删除全部查词记忆、论文关联和复习安排？此操作无法撤销。查询历史与收藏不变。',parent=self.win):
            learning.clear()
            self.fill()

    def export(self):
        path=filedialog.asksaveasfilename(parent=self.win,title='导出当前列表的英文词卡',
                 initialfile='PaperWords-Anki.txt',defaultextension='.txt',filetypes=[('Anki 文本','*.txt')])
        if not path:
            return
        rows=self.entries[:]
        self.export_btn.configure(state='disabled')
        self.status.set('正在导出本地词典释义与例句…')
        def done(count):
            if not self.win.winfo_exists():
                return
            self.export_btn.configure(state='normal')
            self.status.set(f'已导出 {count} 条，跳过 {len(rows)-count} 条无本地释义的词。'
                            if isinstance(count,int) else '导出失败，请检查目标位置。')
        self.app.worker(lambda:export_cards(rows,path),done)
