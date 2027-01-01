"""WPS foreground tracking, explicit local PDF association and resume UI."""
import os
import sqlite3
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import appearance
import library
import paper_view
from paper_index import PaperIndex
import quick_card
import reading_panel
from reading_panel import PAPER, WINE, OLIVE, INK, RULE
import wps_link


def _id(doc):
    if doc:
        return doc['pid'],doc['hwnd'],doc['name'].lower(),os.path.normcase(doc['path']),doc.get('view')


def _read(record):
    path=record['path']
    # Recheck the file on either side of the read. WPS may save a new revision.
    if wps_link.resolve(record)['status']!='linked':
        raise ValueError('文件状态有变化，请重新确认关联。')
    text=library.load_document(path)
    if wps_link.resolve(record)['status']!='linked':
        raise ValueError('读取期间文件有变化，请重新确认。')
    return text,PaperIndex(text)


class WpsReader:
    def __init__(self,app,enabled):
        self.app=app
        self.enabled=enabled
        self.doc=self.record=None
        self.key=None
        self.views={}
        self.pending=False
        self.busy=False
        self.serial=0
        self.selection=None
        self.checked=0
        self.suspended=False

    def refresh(self):
        a=self.app
        a.wps_button.configure(text='关联 WPS' if self.pending else 'WPS 已关联' if self.record else 'WPS')
        if self.enabled:
            a.wps_button.place(x=200,rely=.5,anchor='w')
        else:
            a.wps_button.place_forget()
        if a.compact:
            quick_card.refresh(a)

    def forget_active(self):
        """Manual paper selection/removal supersedes any asynchronous WPS load."""
        self.serial+=1
        if self.selection:
            a=self.app
            # Never carry a previous article's selection into a new AI request.
            if a.bound_context is not None and a.topic()[1]==a.bound_context:
                a.bound_context=None
                a.context.delete('1.0','end')
                a.review=a.ocr=False
                a.refresh_route()
            a.generation+=1
            a.pending=False
            a.clear_chat()
            a.paper_nearby=None
            a.restore_card()
            a.status.set('已结束上一篇论文的划词上下文。')
        self.record=None
        self.selection=None
        self.busy=self.pending=False
        self.suspended=True
        self.refresh()

    def enable(self,on):
        if self.enabled==on:
            return
        self.enabled=on
        if self.record:
            paper_view.attach(self.app)
        self.forget_active()
        self.doc=self.key=None
        self.views.clear()
        self.refresh()

    def tick(self):
        app=self.app
        try:
            if self.enabled and not app.root.grab_current() and not app.capturing:
                doc=wps_link.active_pdf()
                if doc:
                    self.observe(doc)
        finally:
            app.root.after(700,self.tick)

    def observe(self,doc):
        key=_id(doc)
        same=key==self.key
        if same and (self.suspended or self.busy or time.monotonic()-self.checked<16):
            return
        app=self.app
        if not same:
            if key[-1]:
                # Some WPS versions reuse a single view across multiple tabs.
                for old in list(self.views):
                    if old[:2]==key[:2] and old[-1]==key[-1] and old!=key:
                        del self.views[old]
            if self.record:
                paper_view.attach(app)
            elif self.selection:
                self.forget_active()
            self.doc=doc
            self.key=key
            self.pending=True
            self.selection=None
            self.suspended=False
            self.refresh()
        self.serial+=1
        ticket=self.serial
        self.checked=time.monotonic()
        self.busy=True
        verified=self.views.get(key)
        if same and self.record:
            verified=self.record['path'],self.record['stamp']
        def inspect():
            enriched=wps_link.enrich(doc)
            if not enriched:
                return None
            state=wps_link.resolve(enriched)
            if not enriched['path'] and state['status']=='confirm' and verified:
                candidate=state['record']
                if (candidate['path'],candidate['stamp'])==verified:
                    state=wps_link.resolve(candidate)
            return enriched,state
        def done(result):
            if ticket!=self.serial:
                return
            self.busy=False
            if not result or isinstance(result,Exception):
                if not result:
                    self.checked=0
                return
            self.doc,state=result
            existing=self.record
            if state['status']=='linked':
                rec=state['record']
                if existing and existing['path']==rec['path'] and existing['stamp']==rec['stamp']:
                    return
                if not app.root.grab_current():
                    self.load(rec)
                else:
                    self.checked=0
            else:
                self.views.pop(key,None)
                if existing:
                    paper_view.attach(app)
                    self.suspended=False
                self.pending=True
                self.refresh()
        app.worker(inspect,done)

    def load(self,rec,manual=False):
        a=self.app
        if self.record:
            paper_view.attach(a)
        self.serial+=1
        ticket=self.serial
        self.busy=True
        self.pending=False
        self.suspended=False
        self.refresh()
        def done(result):
            if ticket!=self.serial:
                return
            self.busy=False
            if isinstance(result,Exception):
                self.pending=True
                self.suspended=True
                self.refresh()
                a.status.set(str(result) if isinstance(result,ValueError) else '读取失败，请重新关联 WPS 论文。')
                return
            if a.root.grab_current() and not manual:
                self.checked=0
                return
            text,index=result
            paper_view.attach(a,text,rec['name'],index,linked=True)
            self.record=rec
            if self.key and self.key[-1]:
                self.views[self.key]=(rec['path'],rec['stamp'])
                if len(self.views)>64:
                    del self.views[next(iter(self.views))]
            self.refresh()
            resume=f"  ·  上次查看第 {rec['page']} 页" if rec['page'] else ''
            a.status.set('已关联 '+rec['name'][:36]+resume)
            if self.selection:
                self.recover(*self.selection)
            if manual and not a.compact and not a.ai_busy and not a.pending:
                reading_panel.open_tool(a,'paper')
        a.worker(lambda:_read(rec),done)

    def selection_owner(self,hwnd=None):
        if not self.enabled:
            return False
        doc=wps_link.active_pdf(hwnd)
        if doc:
            self.observe(doc)
        elif self.record or self.busy or self.pending:
            # A selection from another reader must not inherit the WPS document.
            if self.record:
                paper_view.attach(self.app)
            else:
                self.forget_active()
            self.key=None
        return bool(doc)

    def recover(self,word,clue):
        a=self.app
        self.selection=(word,clue)
        if not self.record or not word or word!=a.word.get().strip():
            return
        version,topic,index=a.paper_version,a.topic(),a.paper_index
        def done(hit):
            if (not hit or isinstance(hit,Exception) or a.paper_version!=version
                    or a.topic()!=topic or self.selection!=(word,clue)):
                return
            a.paper_nearby=hit
            self.remember(page=hit['page'],word=word)
            if not a.ai_busy and not a.chat.turns and not a.last_answer:
                a.review=True
                if not topic[1] or a.ocr:
                    a.bound_context=hit['sentence']
                    a.context.delete('1.0','end')
                    a.context.insert('1.0',hit['sentence'])
                    a.ocr=False
                    a.refresh_route()
                a.notice.configure(text='已定位 '+hit['source']+'。核对后可手动使用 AI。')
            if a.details:
                a.detail.load()
        a.worker(lambda:wps_link.locate(index,word,clue),done)

    def remember(self,**changes):
        if self.record:
            try:
                self.record=wps_link.remember(self.record['path'],**changes) or self.record
            except (ValueError,OSError,sqlite3.Error):
                self.app.status.set('本次阅读进度未保存。')

    def open(self):
        if not self.app.root.grab_current():
            return LinkDialog(self)


class LinkDialog:
    def __init__(self,owner):
        self.owner=owner
        app=owner.app
        self.doc=owner.doc
        self.path=''
        win=self.win=tk.Toplevel(app.root,bg=PAPER)
        win.title('PaperWords · WPS 论文')
        win.transient(app.root)
        win.attributes('-topmost',True)
        win.geometry('516x540')
        win.minsize(445,475)
        win.grab_set()
        win.bind('<Escape>',lambda e:win.destroy())
        body=tk.Frame(win,bg=PAPER,padx=24,pady=18)
        body.pack(fill='both',expand=True)
        def row():
            frame=tk.Frame(body,bg=PAPER)
            frame.pack(fill='x')
            return frame
        head=row()
        app.label(head,'Reading in WPS',font=('Baskerville Old Face',-29),fg=WINE).pack(side='left')
        app.action(head,'关闭',win.destroy,color=OLIVE).pack(side='right')
        tk.Frame(body,bg=WINE,height=2).pack(fill='x',pady=(9,12))
        title='请先在 WPS 中打开 PDF，再返回这里。'
        if not owner.enabled:
            title='请先在「设置 → 划词与学术」开启 WPS 联动。'
        elif self.doc:
            title='当前文档   '+self.doc['name']
        app.label(body,title,fg=INK,anchor='w',wraplength=391,justify='left').pack(fill='x')
        self.detail=tk.StringVar()
        tk.Label(body,textvariable=self.detail,bg=PAPER,fg=OLIVE,font=('Microsoft YaHei UI',-13),
                 wraplength=390,anchor='w',justify='left').pack(fill='x',pady=(6,8))
        actions=row()
        self.pick=app.action(actions,'选择对应 PDF',self.choose)
        self.pick.pack(side='left')
        self.confirm=app.button(actions,'确认关联',self.bind,True)
        self.confirm.pack(side='right')
        self.confirm.configure(state='disabled')
        if not self.doc or not owner.enabled:
            self.pick.configure(state='disabled')
        elif self.doc['path']:
            self.choose_path(self.doc['path'])
        else:
            self.suggest()
        app.label(body,'确认后可自动载入此文件。本机记录路径、最近页码、词和问题。可在下方解除关联并删除进度。',
                  fg=OLIVE,font=('Microsoft YaHei UI',-13),wraplength=390,justify='left').pack(anchor='w',pady=(9,12))
        tk.Frame(body,bg=RULE,height=1).pack(fill='x')
        controls=row()
        app.label(controls,'已关联的论文',fg=WINE).pack(side='left')
        app.action(controls,'解除关联',self.remove,color=OLIVE,size=13).pack(side='right')
        app.action(controls,'继续阅读',self.resume,size=13).pack(side='right',padx=10)
        self.note=app.label(body,'',fg=OLIVE,anchor='w',font=('Microsoft YaHei UI',-12))
        self.note.pack(side='bottom',fill='x',pady=(8,0))
        bar=ttk.Scrollbar(body)
        bar.pack(side='right',fill='y')
        self.list=tk.Listbox(body,activestyle='none',bg=PAPER,fg=INK,relief='flat',bd=0,
            selectforeground=WINE,selectbackground='#e5d6d7',font=('Microsoft YaHei UI',-14),
            highlightthickness=0,exportselection=False,yscrollcommand=bar.set)
        bar.configure(command=self.list.yview)
        self.list.pack(fill='both',expand=True)
        self.list.bind('<<ListboxSelect>>',self.describe)
        self.list.bind('<Double-Button-1>',self.resume)
        self.list.bind('<Return>',self.resume)
        self.populate()
        appearance.paint(app,win)
        appearance.align(app,win)

    def suggest(self):
        try:
            state=wps_link.resolve(self.doc)
        except sqlite3.Error:
            state={}
        if state.get('status')=='confirm':
            self.choose_path(state['record']['path'],'上次关联的同名文件，请核对路径后重新确认')
        else:
            self.detail.set('WPS 只提供了文件名。请选择与当前文档一致的本机文件。')

    def choose_path(self,path,label='请核对文件位置'):
        self.path=path
        self.detail.set(label+'\n'+path)
        self.confirm.configure(state='normal')

    def choose(self):
        file=filedialog.askopenfilename(parent=self.win,title='选择当前 WPS 论文',
            initialfile=self.doc['name'],filetypes=[('PDF','*.pdf')])
        if file:
            self.choose_path(file)

    def bind(self):
        if not self.doc or not self.path:
            return
        current=wps_link.active_pdf(self.doc['hwnd'])
        if (not current or current['name'].lower()!=self.doc['name'].lower()
                or current['pid']!=self.doc['pid'] or current.get('view')!=self.doc.get('view')
                or current['path'] and os.path.normcase(current['path'])!=os.path.normcase(self.path)):
            self.detail.set('WPS 已切换文档。请关闭此窗口，重新选择。')
            return
        try:
            rec=wps_link.confirm(self.doc,self.path)
        except (ValueError,OSError,sqlite3.Error) as exc:
            self.detail.set(str(exc) if isinstance(exc,ValueError) else '无法关联此 PDF。')
            return
        self.win.destroy()
        self.owner.key=_id(current)
        self.owner.load(rec,manual=True)

    def populate(self):
        self.list.delete(0,'end')
        try:
            self.items=wps_link.recent(limit=200)
        except sqlite3.Error:
            self.items=[]
        for record in self.items:
            self.list.insert('end',record['name'])
        self.note.configure(text='选中文件查看路径与进度。' if self.items else '尚未关联论文。')

    def item(self):
        if self.list.curselection():
            return self.items[self.list.curselection()[0]]

    def describe(self,event=None):
        rec=self.item()
        if rec:
            tail='  ·  '.join(filter(None,[f"第 {rec['page']} 页" if rec['page'] else '',rec['word'],rec['question']]))
            self.note.configure(text=rec['path']+'\n'+tail[:46])

    def resume(self,event=None):
        rec=self.item()
        if rec and self.owner.enabled:
            self.win.destroy()
            self.owner.key=None
            self.owner.selection=None
            self.owner.load(rec,manual=True)

    def remove(self):
        rec=self.item()
        if rec and messagebox.askyesno('解除关联','删除本机关联和阅读进度？PDF 原件不受影响。\n'+rec['path'],parent=self.win):
            wps_link.forget(rec['path'])
            for key,verified in list(self.owner.views.items()):
                if verified[0]==rec['path']:
                    del self.owner.views[key]
            if self.doc and not self.doc['path'] and self.path==rec['path']:
                self.path=''
                self.confirm.configure(state='disabled')
                self.suggest()
            if self.owner.record and self.owner.record['path']==rec['path']:
                paper_view.attach(self.owner.app)
            self.populate()
