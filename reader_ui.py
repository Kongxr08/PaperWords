"""Reading navigation and small-window layout for the Windows companion."""
import ctypes
from contextlib import suppress
import sqlite3
import tkinter as tk
from tkinter import ttk

import appearance
import server
from reading_panel import PAPER, WINE, INK, OLIVE, RULE, open_tool


def motion():
    enabled = ctypes.c_int()
    try:
        # SPI_GETCLIENTAREAANIMATION honors the Windows accessibility preference.
        return bool(ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, ctypes.byref(enabled), 0) and enabled.value)
    except (AttributeError, OSError):
        return False


def bounds(near, work, width, height, compact):
    left, top, right, bottom = work
    w = max(1, min(width, right-left-18))
    h = max(1, min(height, bottom-top-54))
    x = max(left+3, min(near[0]+18, right-w-8))
    y = near[1]+46
    if compact and y+h+40 > bottom:
        y = near[1]-h-86
    y = max(top, min(y, bottom-h-42))
    return w, h, x, y


def card_size(details, pixels):
    if details:
        return 454, min(506, max(306, pixels+128))
    return 392, min(332, max(194, pixels+78))


class Drawer:
    """A single keyboard-accessible overlay in the B window, with local history."""
    def __init__(self, app):
        self.app = app
        self.panel = None
        self.job = None

    def close(self):
        if self.panel is None:
            return
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job = None
        self.panel.grab_release()
        self.panel.destroy()
        self.panel = None
        with suppress(tk.TclError):
            self.app.drawer_btn.focus_set()

    def go(self, action):
        self.close()
        action()

    def open(self):
        app = self.app
        if self.panel is not None:
            self.close()
            return
        if app.root.grab_current() or app.compact:
            return
        self.panel = panel = tk.Frame(app.root, bg=RULE, width=274)
        panel.place(relx=1, anchor='ne', relheight=1, width=274)
        content = self.content = tk.Frame(panel, bg=PAPER, padx=23, pady=18)
        content.pack(fill='both', expand=True, padx=(1,0))
        head = tk.Frame(content, bg=PAPER)
        head.pack(fill='x')
        app.label(head, 'Contents', fg=WINE, font=('Baskerville Old Face',-29)).pack(side='left')
        close = app.action(head,'关闭',self.close,color=OLIVE,size=13)
        close.pack(side='right')
        tk.Frame(content, bg=WINE, height=2).pack(fill='x', pady=(11,2))
        tk.Frame(content, bg=WINE, height=1).pack(fill='x')

        def group(title, items):
            app.label(content,title,fg=OLIVE,font=('Microsoft YaHei UI',-12,'bold')).pack(
                anchor='w',pady=(15,5))
            for label,action in items:
                b=app.action(content,label,lambda fn=action:self.go(fn),color=INK,size=15)
                b.configure(anchor='w',pady=6,padx=3)
                b.pack(fill='x')
        group('我的阅读',[('查询历史',self.history),('个人记忆',app.memory),('生词本',app.notebook),
                        ('WPS 论文关联',app.wps.open)])
        tk.Frame(content,bg=RULE,height=1).pack(fill='x',pady=(9,0))
        group('阅读工具',[(label,lambda k=kind:open_tool(app,k)) for kind,label in
            [('paper','论文导读与问答'),('sentence','长难句分析'),('compare','术语对比'),
             ('library','生词与笔记检索'),('note','撰写阅读笔记')]])
        tk.Frame(content,bg=RULE,height=1).pack(fill='x',pady=(9,8))
        app.action(content,'设置',lambda:self.go(app.open_settings),'sliders',WINE).pack(anchor='w')
        def outside(event):
            if not (0 <= event.x < panel.winfo_width() and 0 <= event.y < panel.winfo_height()):
                self.close()
        panel.bind('<ButtonPress-1>',outside)
        panel.grab_set()
        appearance.paint(app,panel)
        close.focus_set()
        if motion():
            steps=iter((86,48,23,9,2,0))
            def slide():
                x=next(steps)
                panel.place_configure(x=x)
                self.job=app.root.after(16,slide) if x else None
            slide()

    def history(self):
        app=self.app
        self.open()
        if self.panel is None:
            return
        for child in self.content.winfo_children():
            child.destroy()
        frame=self.content
        head=tk.Frame(frame,bg=PAPER)
        head.pack(fill='x')
        app.action(head,'‹  目录',lambda:self.go(self.open),color=OLIVE).pack(side='left')
        app.action(head,'关闭',self.close,color=OLIVE).pack(side='right')
        app.label(frame,'查询历史',fg=WINE,font=('Microsoft YaHei UI',-17,'bold')).pack(anchor='w',pady=12)
        try:
            with server.database() as db:
                rows=db.execute('SELECT word FROM history GROUP BY word ORDER BY MAX(searched_at) DESC LIMIT 200').fetchall()
        except sqlite3.Error:
            rows=None
        if not rows:
            app.label(frame,'暂无记录。' if rows==[] else '未能读取历史。',fg=OLIVE).pack(anchor='w')
        else:
            app.label(frame,'双击或按 Enter 在本机重查',fg=OLIVE,font=('Microsoft YaHei UI',-13)).pack(anchor='w',pady=(0,8))
            scroll=ttk.Scrollbar(frame)
            scroll.pack(side='right',fill='y')
            box=tk.Listbox(frame,activestyle='none',bg=PAPER,fg=INK,relief='flat',bd=0,
                highlightthickness=0,selectforeground=WINE,selectbackground='#e5d6d7',
                exportselection=False,font=('Georgia',-18),yscrollcommand=scroll.set)
            scroll.configure(command=box.yview)
            box.pack(fill='both',expand=True)
            for word, in rows:
                box.insert('end',word)
            def select(event):
                if box.curselection():
                    word=box.get(box.curselection()[0])
                    self.go(lambda:app.use_selection(word,saved=True))
            box.bind('<Double-Button-1>',select)
            box.bind('<Return>',select)
            box.selection_set(0)
            box.focus_set()
        appearance.paint(app,frame)
