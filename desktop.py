"""Windows reading companion. Standard library only; explicit selection capture."""
import academic
import base64
import sqlite3
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.request
import webbrowser

import server
import reader_agent
import appearance
import answer_style
import reader_ui
import reader_style
import quick_card
import evidence_view
import wps_reader
import reading_panel
import context_card
import paper_view
import memory_panel
import learning
import reading
from reading import selected_sentence

TITLE = 'PaperWords · Agent 0.5.1'

PAPER, INK, WINE, OLIVE, RULE = '#f6f4ef', '#282823', '#693c46', '#626b57', '#dedbd2'
SHEET, MUTED = '#fffefa', '#817c70'
ROOT = Path(__file__).resolve().parent
HOTKEYS = {'Ctrl + Alt + Shift + D': (0x4007, ord('D')),
           'Ctrl + Alt + Shift + Q': (0x4007, ord('Q')),
           'Ctrl + Alt + Shift + Space': (0x4007, 0x20)}


def briar_border(parent):
    """Keep the two branches in the outer margins as the window resizes."""
    canvas = tk.Canvas(parent, bg=PAPER, highlightthickness=0, bd=0, takefocus=False)
    canvas.place(relx=1, rely=1, anchor='se', width=335, height=304)
    stem, sage, light = '#798965', '#87986e', '#abb68d'

    # Local coordinates measure distance from the lower-right corner.
    def points(coords, vertical=False):
        return [v for a, b in coords for v in
                ((335-b, 304-a) if vertical else (335-a, 304-b))]

    def sprig(path, leaves, thorns, vertical=False):
        canvas.create_line(*points(path, vertical), fill=stem, width=1.6,
                           smooth='raw', splinesteps=28, capstyle='round')
        for x, y, length, rise in leaves:
            def at(u, v):
                return (x + u * length - v * rise, y + u * rise + v * length)
            # Two tapered halves leave a fine central vein.
            for side, color in ((1, sage), (-1, light)):
                curve = [at(0, 0), at(.32, .28*side), at(.66, .16*side),
                         at(1, 0), at(.6, .03), at(.32, -.03), at(0, 0)]
                canvas.create_polygon(*points(curve, vertical), smooth='raw',
                                      splinesteps=18, fill=color, outline='')
        for x, y, rise in thorns:
            hook = [(x-4, y), (x, y), (x+3, y+rise*.5), (x+5, y+rise),
                    (x+4, y+rise*.36), (x+4, y+1), (x+7, y)]
            canvas.create_polygon(*points(hook, vertical), smooth='raw', fill=stem)

    sprig([(15, 30), (15, 3), (55, 14), (78, 16),
           (115, 20), (137, 5), (176, 13),
           (215, 22), (238, 9), (275, 14), (288, 16), (300, 17), (309, 13)],
          [(28, 14, 22, 12), (53, 14, 25, -9), (91, 17, 20, 9),
           (144, 11, 18, -7), (173, 13, 23, 12), (223, 15, 17, -10),
           (271, 14, 18, 9), (303, 15, 19, -6)],
          [(71, 15, 8), (112, 16, -9), (159, 11, 7), (203, 16, -8), (250, 13, 8)])
    sprig([(30, 15), (58, 15), (68, 22), (102, 14),
           (144, 4), (162, 22), (199, 15), (233, 8), (248, 20), (278, 14)],
          [(34, 15, 22, -10), (54, 17, 18, 10), (93, 16, 24, -11),
           (136, 11, 24, 12), (179, 17, 14, 10), (212, 13, 22, -8),
           (244, 15, 17, 9), (273, 15, 20, -6)],
          [(77, 18, -8), (113, 12, 8), (164, 15, -9), (193, 16, 8), (236, 14, -8)], True)


def capture_selection(hwnd):
    result = subprocess.run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
        '-File', str(ROOT / 'selection.ps1'), '-WindowHandle', str(hwnd)],
        capture_output=True, encoding='utf-8', errors='replace', timeout=6,
        creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        value = json.loads(result.stdout.lstrip('\ufeff'))
        return {'text': str(value.get('text', '')), 'context': str(value.get('context', ''))[:1500],
                'review': bool(value.get('review'))}
    except (ValueError, AttributeError):
        return {'text': '', 'context': ''}


class Companion:
    def __init__(self, root, user32, event):
        self.root, self.win, self.event = root, user32, event
        self.jobs = queue.Queue()
        self.generation = 0
        self.capturing = False
        self.ai_busy = False
        self.last_target = 0
        self.preferences = None
        self.server = None
        self.badge = None
        self.hotkey_name = server.settings().get('desktop', {}).get('hotkey', 'Ctrl + Alt + Shift + D')
        self.root.title(TITLE)
        self.chat = reading.Conversation()
        self.route = server.settings().get('reading', 'offline')
        if self.route not in reading.MODES or not server.settings().get('deepseek', {}).get('key'):
            self.route = 'offline'
        self.compact = self.details = False
        self.paper_turns = []
        self.paper_followup = False
        self._card_job = self._resize_job = None
        self._card_anchor = None
        self.drawer = reader_ui.Drawer(self)
        self.paper_version = 0
        self.paper_index = None
        self.remember_paper = False
        self.memory_enabled = server.settings().get('desktop',{}).get('memory',True)
        self.memory_row = None
        self.source_links = []
        self.review = False
        self.ocr = False
        self.original_word = ''
        self.latest = None
        self.pending = False
        self.bound_context = None
        self.presenting = False
        self.base_geometry = '550x740'
        self.stable = False
        self.root.configure(bg=PAPER)
        self.root.geometry('550x740')
        self.root.minsize(510, 640)
        self.root.attributes('-topmost', True)
        self.root.protocol('WM_DELETE_WINDOW', self.hide)
        self.root.bind('<Escape>', lambda e: self.drawer.close() if self.drawer.panel is not None else self.hide())
        self.root.bind('<Control-m>', lambda e:self.drawer.open())
        self.root.option_add('*Font', ('Microsoft YaHei UI', 10))
        self.root.option_add('*Background', PAPER)
        self.root.option_add('*Foreground', INK)
        self.paper_text = self.paper_name = self.last_answer = self.term_answer = ''
        self.dark = self.glass_enabled = False
        prefs = server.settings().get('desktop', {})
        self.paper_nearby=None
        self.pinned=self.speaking=False
        self.wps=wps_reader.WpsReader(self,prefs.get('wps',True))
        self.dismiss=reader_style.Dismiss(self)
        reader_style.style(self,prefs)
        self.build()
        reader_style.style(self,prefs)
        self.wps.refresh()
        self.root.after(700,self.wps.tick)
        appearance.apply(self, bool(prefs.get('dark')))
        self.glass_enabled = bool(prefs.get('glass'))
        if self.hotkey_name not in HOTKEYS or not self.register_hotkey(self.hotkey_name):
            for alternative in HOTKEYS:
                if alternative != self.hotkey_name and self.register_hotkey(alternative):
                    self.hotkey_name = alternative
                    self.shortcut.set(alternative)
                    self.status.set('默认快捷键被占用，已改用 '+alternative+'。')
                    break
            else:
                self.status.set('启动环境限制了全局快捷键。请退出后从桌面快捷方式启动。' if self.hotkey_error == 5 else '快捷键被其他软件占用，请在“设置”中更换。')
        self.monitor_stable(initial=True)
        self.root.after(80, self.poll)
        self.root.after_idle(self.entry.focus_set)
        self.root.bind('<Map>',self.on_map,add='+')

    def on_map(self,event):
        if event.widget is self.root and self.compact:
            self.fit_card()

    def label(self, parent, text, **options):
        options.setdefault('fg', INK)
        return tk.Label(parent, text=text, bg=PAPER, **options)

    def button(self, parent, text, command, primary=False):
        base = WINE if primary else '#ece8df'
        hover = '#57313b' if primary else '#e3ddd2'
        button = tk.Button(parent, text=text, command=command, relief='flat', bd=0,
            bg=base, fg='#fffaf1' if primary else '#615d53',
            activebackground=hover, activeforeground='white' if primary else INK,
            font=('Microsoft YaHei UI', 9), padx=13, pady=8, cursor='hand2',
            highlightthickness=1, highlightbackground=base, highlightcolor=WINE,
            disabledforeground='#ac9a9b')
        button.bind('<Enter>', lambda e: button.configure(bg=appearance.color(self, hover, surface=True)) if button['state'] != 'disabled' else None)
        button.bind('<Leave>', lambda e: button.configure(bg=appearance.color(self, base, surface=True)))
        return button

    def action(self, parent, title, command, glyph=None, color=WINE, size=14, bold=False, trailing=False):
        options = {}
        if glyph:
            options['image'] = self.icons[glyph]
            options['compound'] = 'right' if trailing else 'left'
            title = title + '  ' if trailing else '  ' + title
        button = tk.Button(parent, text=title, command=command, bg=PAPER, fg=color,
            activebackground='#ece8df', activeforeground=WINE, disabledforeground=MUTED,
            bd=0, relief='flat', cursor='hand2', padx=1, pady=4,
            font=('Microsoft YaHei UI', -size, 'bold' if bold else 'normal'),
            highlightthickness=1, highlightcolor=OLIVE, highlightbackground=PAPER, **options)
        button.bind('<Enter>', lambda e: button.configure(bg=appearance.color(self, '#ece8df')) if button['state'] != 'disabled' else None)
        button.bind('<Leave>', lambda e: button.configure(bg=appearance.color(self, PAPER)))
        return button

    def heading(self, parent, number, caption):
        row = tk.Frame(parent, bg=PAPER)
        self.label(row, number, font=('Georgia', -20, 'italic'), fg=WINE, padx=0, pady=0).pack(side='left')
        self.label(row, caption, font=('Microsoft YaHei UI', -15, 'bold'), padx=0, pady=0).place(x=45, rely=.5, anchor='w')
        return row

    def build(self):
        self.mode=server.settings().get('academic','auto')
        self.last_result=False
        self.star_job=None
        style = ttk.Style(self.root)
        style.theme_use('clam')
        style.configure('Vertical.TScrollbar', background='#dad5c9', troughcolor=PAPER,
            borderwidth=0, arrowsize=10, arrowcolor='#827d70')
        style.configure('TCombobox', fieldbackground=SHEET, background='#ece8df',
            foreground=INK, padding=8, bordercolor=RULE, arrowcolor=MUTED)
        style.map('TCombobox', fieldbackground=[('readonly', SHEET)],
            selectbackground=[('readonly', SHEET)], selectforeground=[('readonly', INK)])
        self.icons = {name: tk.PhotoImage(master=self.root, file=str(ROOT / 'art' / (name + '.png')))
                      for name in ('logo', 'arrow', 'clip', 'collapse', 'spark', 'out', 'sliders')}
        briar_border(self.root)
        shell = self.shell = tk.Frame(self.root, bg=PAPER)
        shell.pack(fill='both', expand=True, padx=(26, 32), pady=(19, 33))
        head = tk.Frame(shell, bg=PAPER)
        head.pack(fill='x')
        self.brand_icon = self.icons['logo']
        tk.Label(head, image=self.brand_icon, bg=PAPER, bd=0, highlightthickness=0,
                 padx=0, pady=0).pack(side='left', padx=(0, 12))
        self.label(head, 'PaperWords', font=('Baskerville Old Face', -32), padx=0, pady=0).pack(side='left')
        self.action(head, '收起', self.hide, 'collapse', '#615d53', 13, trailing=True).pack(side='right')
        self.drawer_btn = self.action(head, '目录  ≡', self.drawer.open, color=WINE, size=14)
        self.drawer_btn.pack(side='right',padx=(0,16))
        self.route_button = self.action(head, reading.MODES[self.route]+' ▾', self.route_menu, color=OLIVE)
        self.route_button.pack(side='right', padx=(0,12))
        tk.Frame(shell, height=2, bg=WINE).pack(fill='x', pady=(15, 2))
        tk.Frame(shell, height=1, bg=WINE).pack(fill='x')

        query = self.heading(shell, '01', '查询单词')
        query.pack(fill='x', pady=(9, 5))
        self.action(query, '读取复制内容', self.read_clipboard, 'clip', OLIVE).pack(side='right')
        self.mode_button=self.action(query,self.mode_text(),self.mode_menu,color=WINE,size=13)
        self.mode_button.place(x=121,rely=.5,anchor='w')
        line = tk.Frame(shell, bg=PAPER)
        line.pack(fill='x', padx=(45, 0))
        self.action(line, '查词', self.lookup, 'arrow', WINE, 15, True, True).pack(side='right', padx=(6, 4))
        self.word = tk.StringVar()
        self.entry = tk.Entry(line, textvariable=self.word, width=1, font=('Georgia', -25),
            bg=PAPER, fg=INK, relief='flat', bd=0, insertbackground=WINE,
            selectbackground='#e5d6d7', selectforeground=INK, highlightthickness=0)
        self.entry.pack(side='left', fill='x', expand=True, ipady=6)
        self.entry.bind('<Return>', lambda e: self.lookup())
        self.search_hint = self.hint(self.entry, '输入英文单词或短语', 15)
        underline = tk.Frame(shell, height=2, bg=WINE)
        underline.pack(fill='x', padx=(45, 0), pady=(4, 0))
        self.entry.bind('<FocusIn>', lambda e: underline.configure(bg=appearance.color(self, OLIVE)), add='+')
        self.entry.bind('<FocusOut>', lambda e: underline.configure(bg=appearance.color(self, WINE)), add='+')
        self.status = tk.StringVar()
        self.status_label = tk.Label(shell, textvariable=self.status, fg=OLIVE, bg=PAPER, anchor='w',
            justify='left', font=('Microsoft YaHei UI', -12), padx=0, pady=0, wraplength=440)
        self.status_label.pack(fill='x', padx=(45, 0), pady=(4, 6))
        self.status_label.bind('<Configure>', self.wrap_status)

        foot = tk.Frame(shell, bg=PAPER)
        foot.pack(side='bottom', fill='x', pady=(9, 0))
        self.action(foot, '完整词典', self.open_web, 'out', WINE, 14, True, True).pack(side='left')
        self.action(foot, '退出', self.quit, color='#615d53').pack(side='right')
        tk.Frame(foot, width=1, height=15, bg='#d0c8ba').pack(side='right', padx=12)
        self.action(foot, '生词本', self.notebook,color=OLIVE).pack(side='right')
        self.shortcut = tk.StringVar(value=self.hotkey_name)
        tk.Label(foot, textvariable=self.shortcut, fg='#615d53', bg=PAPER,
                 font=('Segoe UI', -13), padx=0, pady=0).pack(fill='x', expand=True)
        tk.Frame(shell, height=1, bg='#d0c8ba').pack(side='bottom', fill='x')

        original = tk.Frame(shell, bg=PAPER)
        original.pack(side='bottom', fill='x', pady=(0, 13))
        tk.Frame(original, height=1, bg='#d0c8ba').pack(fill='x')
        third = self.heading(original, '03', '论文原句')
        third.pack(fill='x', pady=(10, 7))
        self.ai_button = self.action(third, 'AI 语境解释', self.explain, 'spark', WINE, 14)
        self.ai_button.pack(side='right')
        self.paper_button = self.action(third, '读论文', lambda:reading_panel.open_tool(self,'paper'), color=WINE,size=13)
        self.paper_button.place(x=125, rely=.5, anchor='w')
        self.wps_button=self.action(third,'WPS',self.wps.open,color=OLIVE,size=13)
        self.clear_btn = self.action(third, '清空', self.clear_conversation, color=OLIVE, size=13)
        self.context = tk.Text(original, height=2, width=1, wrap='word', font=('Georgia', -17),
            bg=PAPER, fg=INK, relief='flat', bd=0, padx=0, pady=0, spacing2=5, spacing3=4,
            insertbackground=WINE, selectbackground='#e5d6d7', selectforeground=INK, highlightthickness=0)
        self.context.pack(fill='x', padx=(45, 0))
        self.context.tag_configure('match', foreground=WINE, font=('Georgia', -17, 'bold'))
        self.context.tag_raise('sel')
        self.context_hint = self.hint(self.context, '粘贴论文原句，或划词时自动带入', 14)
        self.context.bind('<<Modified>>', self.context_changed)
        self.word.trace_add('write', self.word_changed)
        self.word.trace_add('write', lambda *args: self.refresh_context())
        self.notice = self.label(original, '', fg=OLIVE, font=('Microsoft YaHei UI', -12),
                                 anchor='w', padx=0, pady=0)
        self.notice.pack(fill='x', padx=(45, 0), pady=(3, 0))
        self.ask_bar = tk.Frame(original, bg=PAPER)
        self.question = tk.StringVar()
        self.send_btn = self.action(self.ask_bar, '发送', self.ask, 'arrow', WINE, 14, True, True)
        self.send_btn.pack(side='right')
        self.prompt_btn = self.action(self.ask_bar, '提问 ▾', self.prompts, color=OLIVE, size=13)
        self.prompt_btn.pack(side='left', padx=(0,8))
        self.ask_entry = tk.Entry(self.ask_bar, textvariable=self.question,
            bg=SHEET, fg=INK, relief='flat', bd=0, insertbackground=WINE,
            highlightcolor=OLIVE, highlightbackground=RULE, highlightthickness=1,
            font=('Microsoft YaHei UI',-14), width=1)
        self.ask_entry.pack(side='left', fill='x', expand=True, ipady=6, padx=(0,9))
        self.ask_entry.bind('<Return>', lambda e: self.ask())
        self.ask_hint = self.hint(self.ask_entry, '围绕当前词和原句提问', 13)
        self.ask_hint.configure(bg=SHEET)
        self.question.trace_add('write',lambda *a:self.refresh_context())

        result = self.heading(shell, '02', '英文释义')
        result.pack(fill='x', pady=(0, 11))
        self.star=self.action(result,'☆ 收藏',self.save_word,color=OLIVE,size=14)
        self.star.place(x=121,rely=.5,anchor='w')
        self.speak_btn=self.action(result,'朗读',self.speak_word,color=WINE,size=13)
        self.speak_btn.place(x=197,rely=.5,anchor='w')
        self.entry.bind('<Alt-s>',lambda e:self.speak_word())
        self.undo_term = self.action(result, '仅查原词', self.revert_term, color=WINE, size=13)
        self.mini = self.action(result, '小卡片', self.minimize_reading, color=OLIVE, size=13)
        self.mini.pack(side='right',padx=(8,0))
        self.root.bind('<FocusIn>',self.sync_star,add='+')
        self.source = self.label(result, self.preferred_source(), fg='#615d53',
                                 font=('Georgia', -14, 'italic'), padx=0, pady=0)
        self.source.pack(side='right')
        body = tk.Frame(shell, bg=PAPER)
        body.pack(fill='both', expand=True, padx=(45, 0), pady=(0, 12))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.output = tk.Text(body, height=1, width=1, wrap='word', relief='flat', bd=0,
            bg=PAPER, fg=INK, font=('Georgia', -18), padx=0, pady=0, spacing2=4, spacing3=8,
            selectbackground='#e5d6d7', selectforeground=INK, cursor='xterm', highlightthickness=0)
        self.scroll = ttk.Scrollbar(body, command=self.output.yview)
        self.output.grid(row=0, column=0, sticky='nsew')
        self.scroll.grid(row=0, column=1, sticky='ns', padx=(6, 0))
        self.example_marks = []
        self.mark_pending = False
        self.output.configure(yscrollcommand=self.scroll_output)
        self.output.bind('<Configure>', self.schedule_examples)
        self.output.bind('<Map>',self.align_answer)
        for name, options in {
            'head': {'font': ('Baskerville Old Face', -54), 'foreground': WINE, 'spacing3': 3},
            'longhead': {'font': ('Baskerville Old Face', -37), 'foreground': WINE, 'spacing3': 4},
            'part': {'font': ('Georgia', -17, 'italic'), 'foreground': OLIVE, 'offset': 9, 'spacing3': 3},
            'pron': {'font': ('Georgia', -16), 'foreground': '#615d53', 'spacing3': 18},
            'meta': {'font': ('Microsoft YaHei UI', -14), 'foreground': '#615d53', 'spacing3': 12, 'spacing2': 6},
            'example': {'font': ('Georgia', -17, 'italic'), 'foreground': OLIVE,
                        'lmargin1': 63, 'lmargin2': 63, 'spacing2': 5, 'spacing3': 12},
            'body': {'font': ('Georgia', -20), 'spacing2': 5, 'spacing3': 18},
            'sense': {'font': ('Segoe UI', -14, 'bold'), 'foreground': WINE, 'spacing1': 4, 'spacing3': 5},
            'credit': {'font': ('Georgia', -14, 'italic'), 'foreground': OLIVE, 'spacing1': 4, 'spacing3': 5},
        }.items():
            self.output.tag_configure(name, **options)
        self.output.tag_configure('citation',foreground=WINE,font=('Microsoft YaHei UI',-13),underline=True,spacing3=6)
        self.output.tag_bind('citation','<Enter>',lambda e:self.output.configure(cursor='hand2'))
        self.output.tag_bind('citation','<Leave>',lambda e:self.output.configure(cursor='xterm'))
        self.output.tag_bind('citation','<Button-1>',self.open_citation)
        self.build_card()
        self.detail=context_card.ContextCard(self)
        self.refresh_route()
        self.write([('Words, in focus.\n', 'longhead'),
                    ('输入单词按 Enter，或在论文里选词后点击 PW 图标。\n', 'meta'),
                    ('在「读论文」中提问，或打开「目录」复习生词。', 'meta')])
        self.refresh_context()

    def build_card(self):
        quick_card.build_card(self)

    def card_text(self,word,detail,gloss,source='PaperWords'):
        quick_card.card_text(self,word,detail,gloss,source)

    def toggle_pin(self):
        self.pinned=not self.pinned
        self.dismiss.cancel()
        quick_card.refresh(self)
        if self.compact:
            title='语境' if self.details else '快速释义'
            self.root.title('PaperWords · '+title+('  /  已固定' if self.pinned else ''))

    def speak_word(self):
        word=self.word.get().strip()
        if self.speaking:
            return
        if not word:
            self.status.set('请先输入英文单词或短语。')
            return
        self.speaking=True
        buttons=(self.speak_btn,self.card_speak,self.detail.speak)
        for b in buttons:
            b.configure(text='朗读中',state='disabled')
        def done(result):
            self.speaking=False
            for b in buttons:
                b.configure(text='朗读',state='normal')
            if result and self.word.get().strip()==word:
                self.status.set(result if isinstance(result,str) else '英语朗读暂不可用。')
                if self.compact:
                    self.root.title('PaperWords · 英语朗读不可用，请检查语音包')
        self.worker(lambda:reader_style.pronounce(word),done)

    def fit_card(self):
        if not self.compact or not self._card_anchor:
            return
        if self._card_job is not None:
            self.root.after_cancel(self._card_job)
        def fit():
            self._card_job=None
            if not self.compact or not self._card_anchor or not self.root.winfo_ismapped():
                return
            text=self.detail.text if self.details else self.short
            if not text.winfo_ismapped() or text.winfo_width()<120:
                return
            pixels=int(text.tk.call(text._w,'count','-update','-ypixels','1.0','end'))
            if not pixels:
                return
            w,h=reader_style.sizes(self,self.details,pixels)
            # Only resize a freshly opened card. Respect an explicit manual resize.
            if abs(self.root.winfo_width()-self._card_width)>4:
                return
            if abs(self.root.winfo_height()-h)>2:
                self.position(self._card_anchor,w,h,animate=True,keep_x=True)
        self._card_job=self.root.after(150 if self._resize_job else 65,fit)

    def anchor(self):
        return self.root.winfo_rootx()-18,self.root.winfo_rooty()-76

    def show_context(self):
        self.show(self.anchor(),compact=True,details=True)

    def expand(self):
        self.show(self.anchor())

    def open_citation(self,event):
        where=self.output.index(f'@{event.x},{event.y}')
        ranges=self.output.tag_ranges('citation')
        for i,(start,end) in enumerate(zip(ranges[::2],ranges[1::2])):
            if i<len(self.source_links) and self.output.compare(start,'<=',where) and self.output.compare(where,'<',end):
                version,hit=self.source_links[i]
                paper_view.source_page(self,hit,version)
                return 'break'

    def memory(self,word=''):
        if not self.root.grab_current():
            return memory_panel.MemoryPanel(self,word)

    def refresh_memory(self):
        word=self.word.get().strip()
        self.memory_row=learning.summary(word) if word and self.memory_enabled else None
        if self.details:
            self.detail.render(preserve=True)
        elif self.latest:
            self.restore_card()

    def remember(self,word,field):
        if not self.memory_enabled:
            return None
        paper=''
        if self.paper_text and self.remember_paper:
            # A document match is required even when the user has opted in.
            if re.search(r'(?<!\w)' + r'\s+'.join(map(re.escape,word.split()))+r'(?!\w)', self.paper_text,re.I):
                paper=self.paper_name
        return learning.record(word,field,paper)


    def open_ask(self):
        if self.paper_followup:
            self.paper_prompt(False)
        self.expand()
        if self.route=='offline':
            self.open_settings(show_ai=True,requested='smart')
        else:
            self.ask_entry.focus_set()

    def minimize_reading(self):
        if not self.latest and not self.term_answer:
            self.status.set('查词后可切换到小卡片。')
            return
        if self.term_answer and not (self.latest and self.latest.get('entries')):
            self.card_text(self.word.get() or 'Sentence','DeepSeek',self.term_answer,'AI 生成')
        else:
            src, detail, gloss = reading.brief(self.latest)
            self.card_text(self.word.get(),detail,gloss,src)
        self.show(self.anchor(),compact=True)

    def preferred_source(self):
        return 'Offline' if self.route=='offline' or server.settings()['dictionary']=='offline' else 'Merriam-Webster'

    def wrap_status(self, event):
        width = max(200, event.width - 2)
        if self.status_label.winfo_pixels(self.status_label.cget('wraplength')) != width:
            self.status_label.configure(wraplength=width)

    def hint(self, field, text, size):
        label = self.label(field, text, font=('Microsoft YaHei UI', -size), fg=MUTED,
                           padx=0, pady=0, cursor='xterm')
        label.bind('<Button-1>', lambda event: field.focus_set())
        field.bind('<FocusIn>', lambda event: label.place_forget())
        field.bind('<FocusOut>', lambda event: self.refresh_context())
        return label

    def context_changed(self, event):
        if self.context.edit_modified():
            self.context.edit_modified(False)
            now = self.context.get('1.0','end-1c').strip()
            if self.bound_context is not None and now != self.bound_context:
                self.bound_context = None
                self.generation += 1
                self.pending = False
                self.clear_chat()
                self.paper_nearby=None
                self.wps.selection=None
                self.status.set('原句已修改。重新查词可更新义项排序。')
            self.sync_star()
            self.refresh_context()

    def refresh_context(self):
        word = self.word.get().strip()
        sentence = self.context.get('1.0', 'end-1c')
        for field, hint, value in ((self.entry, self.search_hint, self.word.get()),
                                   (self.ask_entry, self.ask_hint, self.question.get()),
                                   (self.context, self.context_hint, sentence)):
            if not value and self.root.focus_get() != field:
                hint.place(x=5 if field is self.ask_entry else 0, rely=0 if field is self.context else .5, anchor='nw' if field is self.context else 'w')
            else:
                hint.place_forget()
        self.context.tag_remove('match', '1.0', 'end')
        if word and len(word) <= 100 and len(sentence) <= 1500:
            for match in re.finditer(r'(?<!\w)' + re.escape(word) + r'(?!\w)', sentence, re.I):
                self.context.tag_add('match', '1.0+%dc' % match.start(), '1.0+%dc' % match.end())

    def scroll_output(self, start, end):
        self.scroll.set(start, end)
        if float(start) <= 0 and float(end) >= 1:
            self.scroll.grid_remove()
        else:
            self.scroll.grid()
        self.schedule_examples()

    def schedule_examples(self, event=None):
        if not self.mark_pending:
            self.mark_pending = True
            self.output.after_idle(self.draw_examples)

    def draw_examples(self):
        # The text stays selectable. Align each margin note with its wrapped example.
        self.mark_pending = False
        text = self.output
        if self.first_source:
            previous = text.tag_prevrange('credit', '@0,36')
            current = text.get(*previous).strip() if previous else self.first_source
            current = current.replace('Simple English Wiktionary', 'Simple Wiktionary')
            if self.source.cget('text') != current:
                self.source.configure(text=current if not self.original_word or self.root.winfo_width()>=570 else 'Offline')
        for note, bar in self.example_marks:
            note.place_forget()
            bar.place_forget()
        visible = 0
        ranges = text.tag_ranges('example')
        for start, end in zip(ranges[::2], ranges[1::2]):
            if text.compare(end, '<=', '@0,0') or text.compare(start, '>', '@0,%d' % text.winfo_height()):
                continue
            first = text.dlineinfo(start)
            last = text.dlineinfo(str(end) + '-1c')
            top = first[1] if first else 0
            bottom = last[1] + last[3] - 12 if last else text.winfo_height()
            if bottom <= top:
                continue
            if visible == len(self.example_marks):
                note = self.label(text, '例句', fg=OLIVE, font=('Microsoft YaHei UI', -13, 'bold'), padx=0, pady=0)
                bar = tk.Frame(text, bg='#87986e')
                for widget in (note, bar):
                    appearance.paint(self, widget)
                    widget.bind('<MouseWheel>', lambda e: text.event_generate('<MouseWheel>', delta=e.delta))
                self.example_marks.append((note, bar))
            note, bar = self.example_marks[visible]
            if first:
                note.place(x=0, y=top+1)
            bar.place(x=44, y=top, width=2, height=bottom-top)
            visible += 1


    def word_changed(self, *args):
        self.paper_nearby=None
        if hasattr(self,"wps"):
            self.wps.selection=None
        self.last_result=False
        self.memory_row=None
        if hasattr(self,'chat'):
            self.latest = None
            self.pending = False
            self.clear_chat()
            if not self.presenting:
                self.original_word = ''
                self.undo_term.place_forget()
                if self.bound_context and self.context.get('1.0','end-1c').strip()==self.bound_context:
                    self.context.delete('1.0','end')
                self.bound_context = None
                if not self.context.get('1.0','end-1c').strip():
                    self.review = self.ocr = False
                self.refresh_route()
        self.sync_star()
        self.generation += 1

    def align_answer(self,event=None):
        if getattr(self,'align_revision',None)==self.chat.revision and self.output.winfo_ismapped():
            self.align_revision=None
            if 'new_explanation' in self.output.mark_names():
                answer_style.align(self.output)

    def write(self, blocks, append=False):
        self.first_source = None
        self.output.configure(state='normal')
        if not append:
            evidence_view.reset(self)
            self.source_links.clear()
            self.source.configure(text=self.preferred_source())
            self.output.delete('1.0', 'end')
        else:
            provider = self.source.cget('text').split('  /  ')[0]
            self.source.configure(text=('Merriam-Webster' if provider == 'Merriam-Webster' else 'Offline')+'  /  DeepSeek')
            self.output.tag_remove('answer_end','1.0','end')
            self.output.insert('end','\n',())
            self.output.mark_set('new_explanation', 'end-1c')
            self.output.mark_gravity('new_explanation', 'left')
        for i, (text, tag) in enumerate(blocks):
            if i == len(blocks) - 1:
                text = text.rstrip('\n')
            if tag == 'head' and len(text.strip()) > 12:
                tag = 'longhead'
            if append and i==2 and len(blocks[0][0])>48:
                self.output.mark_set('new_explanation','end-1c')
            self.output.insert('end', text, tag)
        self.output.configure(state='disabled')
        if append:
            self.output.yview('new_explanation')
            # Reflow once after the vertical scrollbar changes the available width.
            self.align_revision=self.chat.revision
            self.output.after_idle(self.align_answer)
        else:
            self.output.yview_moveto(0)
        self.schedule_examples()

    def monitor_stable(self, initial=False):
        # The stable and preview badges would otherwise compete for one click.
        kernel = ctypes.windll.kernel32
        kernel.OpenMutexW.argtypes = [wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR]
        kernel.OpenMutexW.restype = wintypes.HANDLE
        handle = kernel.OpenMutexW(0x00100000,False,r'Local\PaperWordsDesktopV1')
        if handle:
            kernel.CloseHandle(wintypes.HANDLE(handle))
        if initial or bool(handle) != self.stable:
            self.stable = bool(handle)
            if self.stable:
                self.stop_badge()
                self.status.set('稳定版正在运行。请在稳定版点「退出」，预览版将自动接管划词。')
            elif server.settings().get('desktop',{}).get('smart',True):
                if not initial:
                    self.status.set('预览版已接管划词。')
                self.start_badge()
        self.root.after(1800,self.monitor_stable)

    def start_badge(self):
        if self.stable or self.badge is not None:
            return
        try:
            child = subprocess.Popen([str(ROOT/'SmartSelect.exe'), str(os.getpid())],
                creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self.status.set('智能划词无法启动，仍可使用快捷键查词。')
            return
        self.badge = child
        def listen():
            try:
                for raw in child.stdout:
                    try:
                        x,y,term,sentence = raw.rstrip(b'\r\n').split(b'\t')
                        decode = lambda v: base64.b64decode(v).decode('utf-8')
                        event = (child,(int(x),int(y)),decode(term),decode(sentence))
                    except (ValueError, UnicodeError):
                        continue
                    self.jobs.put((self.badge_click,event))
            finally:
                self.jobs.put((self.badge_closed,child))
        threading.Thread(target=listen,daemon=True).start()

    def badge_closed(self, child):
        if child is self.badge:
            self.badge = None
            self.status.set('智能划词已停止，仍可使用快捷键查词。')

    def stop_badge(self):
        child,self.badge = self.badge,None
        if child is not None:
            try:
                child.stdin.close()
                child.wait(timeout=.7)
            except subprocess.TimeoutExpired:
                child.terminate()
            except OSError:
                pass

    def badge_click(self, event):
        child, point, term, context = event
        if child is not self.badge or self.root.grab_current():
            return
        if term and re.search('[a-zA-Z]',term):
            self.use_selection(term,context,near=point,wps=self.wps.selection_owner())
        else:
            self.show(point)
            self.word.set('')
            self.context.delete('1.0','end')
            self.write([('未读取到英文选词\n','head'),('请重新选择可复制的英文单词。扫描件需要先识别文字。','meta')])
            self.status.set('未查询。也可复制单词后点「读取复制内容」。')

    def mode_text(self):
        return ('学术 · 自动' if self.mode=='auto' else academic.MODES[self.mode])+' ▾'

    def choose_mode(self, mode):
        config=server.settings()
        config['academic']=mode
        try:
            server.save_settings(config)
        except OSError:
            self.status.set('未能保存学术模式。')
            return
        self.mode=mode
        self.mode_button.configure(text=self.mode_text())
        if self.word.get().strip() and self.last_result:
            self.lookup(auto=False)

    def mode_menu(self):
        if hasattr(self,'mode_choices'):
            self.mode_choices.destroy()
        menu=tk.Menu(self.root,tearoff=False,bg=PAPER,fg=INK,activebackground=WINE,
                     activeforeground=SHEET,font=('Microsoft YaHei UI',10))
        self.mode_choices=menu
        for key,label in academic.MODES.items():
            menu.add_command(label=('✓  ' if key==self.mode else '    ')+label,
                             command=lambda k=key:self.choose_mode(k))
        appearance.paint(self, menu)
        b=self.mode_button
        try:
            menu.tk_popup(b.winfo_rootx(), b.winfo_rooty()+b.winfo_height())
        finally:
            menu.grab_release()

    def sync_star(self,*args):
        if not hasattr(self,'star'):
            return
        if self.star_job:
            self.root.after_cancel(self.star_job)
        self.star_job=self.root.after(110,self.update_star)

    def update_star(self):
        self.star_job=None
        try:
            saved=server.favorite(self.word.get(),self.context.get('1.0','end-1c'))
        except (ValueError,OSError,sqlite3.Error):
            saved=None
        self.detail.star.configure(text='★ 已收藏' if saved else '☆ 收藏', fg=appearance.color(self, WINE if saved else OLIVE))
        self.card_star.configure(text='★ 已收藏' if saved else '☆ 收藏', fg=appearance.color(self, WINE if saved else OLIVE))
        self.star.configure(text='★ 已收藏' if saved else '☆ 收藏',
                            fg=appearance.color(self, WINE if saved else OLIVE))

    def save_word(self):
        word=self.word.get()
        sentence=self.context.get('1.0','end-1c').strip()
        try:
            item=server.favorite(word,sentence)
            if item:
                server.remove_favorite(item)
                self.status.set('已取消这条收藏。')
            else:
                server.favorite(word,sentence,save=True)
                appearance.bookmark(self)
                self.status.set('已收藏单词和原句。' if sentence else '已加入生词本。')
            self.update_star()
        except ValueError as exc:
            self.status.set(str(exc))
        except sqlite3.Error:
            self.status.set('无法保存，请稍后再试。')

    def notebook(self):
        win=tk.Toplevel(self.root,bg=PAPER)
        win.title('PaperWords · 生词本')
        win.transient(self.root)
        win.attributes('-topmost',True)
        win.geometry('490x534')
        win.minsize(380,435)
        win.grab_set()
        frame=tk.Frame(win,bg=PAPER,padx=24,pady=18)
        frame.pack(fill='both',expand=True)
        header=tk.Frame(frame,bg=PAPER)
        header.pack(fill='x')
        self.label(header,'Wordbook',font=('Baskerville Old Face',-35),fg=WINE).pack(side='left')
        count=self.label(header,'',fg=OLIVE,font=('Microsoft YaHei UI',-14))
        count.pack(side='right')
        tk.Frame(frame,height=2,bg=WINE).pack(fill='x',pady=(6,12))
        self.label(frame,'搜索单词或论文原句',fg=OLIVE,font=('Microsoft YaHei UI',-13)).pack(anchor='w')
        search=tk.StringVar()
        field=tk.Entry(frame,textvariable=search,bg=SHEET,relief='flat',bd=5,font=('Georgia',-17))
        field.pack(fill='x',pady=(4,10))
        controls=tk.Frame(frame,bg=PAPER)
        controls.pack(side='bottom',fill='x',pady=(12,0))
        preview=tk.Text(frame,wrap='word',height=4,bg=PAPER,fg=INK,relief='flat',
                        font=('Georgia',-16),spacing2=4,bd=0,highlightthickness=0)
        preview.pack(side='bottom',fill='x',pady=(10,0))
        tk.Frame(frame,height=1,bg=RULE).pack(side='bottom',fill='x',pady=(12,0))
        scroll=ttk.Scrollbar(frame)
        scroll.pack(side='right',fill='y')
        box=tk.Listbox(frame,activestyle='none',bg=PAPER,fg=INK,relief='flat',highlightthickness=0,
                       selectforeground=WINE,selectbackground='#e5d6d7',font=('Georgia',-19),
                       exportselection=False,yscrollcommand=scroll.set)
        box.pack(fill='both',expand=True)
        scroll.configure(command=box.yview)
        rows=[]
        def selected():
            return rows[box.curselection()[0]] if box.curselection() else None
        def show(event=None):
            item=selected()
            preview.configure(state='normal')
            preview.delete('1.0','end')
            preview.insert('1.0',(item['context'] or '这条收藏没有原句。') if item else
                ('没有匹配的收藏。' if search.get() else '在「英文释义」旁点击 ☆ 收藏，单词和原句会保存在这里。'))
            preview.configure(state='disabled')
            for b in (open_btn,delete_btn):
                b.configure(state='normal' if item else 'disabled')
        def fill(*args):
            query=search.get().strip().casefold()
            rows[:]=[r for r in server.favorites() if query in (r['word']+' '+r['context']).casefold()]
            count.configure(text='生词本  ·  '+str(len(rows)))
            box.delete(0,'end')
            for r in rows:
                box.insert('end',r['word'])
            if rows:
                box.selection_set(0)
            show()
        def restore(event=None):
            row=selected()
            if row:
                win.destroy()
                self.use_selection(row['word'],row['context'],saved=True)
        def remove():
            row=selected()
            if row and messagebox.askyesno('移除收藏','从生词本移除这条收藏和原句？',parent=win):
                server.remove_favorite(row['id'])
                fill()
                self.sync_star()
        delete_btn=self.action(controls,'移除收藏',remove,color=OLIVE)
        delete_btn.pack(side='left')
        open_btn=self.button(controls,'查看释义与原句',restore,True)
        open_btn.pack(side='right')
        search.trace_add('write',fill)
        box.bind('<<ListboxSelect>>',show)
        box.bind('<Double-Button-1>',restore)
        win.bind('<Return>',restore)
        win.bind('<Escape>',lambda e:win.destroy())
        fill()
        appearance.paint(self, win)
        field.focus_set()



    def register_hotkey(self, name):
        result = bool(self.win.RegisterHotKey(None, 1, *HOTKEYS[name]))
        self.hotkey_error = ctypes.get_last_error() if not result else 0
        return result

    def poll(self):
        msg = wintypes.MSG()
        while self.win.PeekMessageW(ctypes.byref(msg), None, 0x312, 0x312, 1):
            if msg.wParam == 1:
                self.capture()
        if ctypes.windll.kernel32.WaitForSingleObject(self.event, 0) == 0:
            self.show()
        try:
            while True:
                callback, value = self.jobs.get_nowait()
                callback(value)
        except queue.Empty:
            pass
        self.root.after(80, self.poll)

    def worker(self, fn, done):
        def run():
            try:
                result = fn()
            except Exception as exc:
                result = exc
            self.jobs.put((done, result))
        threading.Thread(target=run, daemon=True).start()

    def stop_resize(self):
        if self._resize_job is not None:
            self.root.after_cancel(self._resize_job)
            self._resize_job=None

    def position(self, near, width, height, *, animate=False, keep_x=False):
        class MonitorInfo(ctypes.Structure):
            _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT),
                        ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]
        info=MonitorInfo()
        info.cbSize=ctypes.sizeof(info)
        monitor=self.win.MonitorFromPoint(wintypes.POINT(*near),2)
        self.win.GetMonitorInfoW(monitor,ctypes.byref(info))
        r=info.rcWork
        work=(r.left,r.top,r.right,r.bottom)
        if r.right<=r.left or r.bottom<=r.top:
            work=(0,0,self.root.winfo_screenwidth(),self.root.winfo_screenheight())
        w,h,x,y=reader_ui.bounds(near,work,width,height,self.compact)
        start=(self.root.winfo_width(),self.root.winfo_height(),self.root.winfo_x(),self.root.winfo_y())
        if keep_x:
            x=start[2]
        self._card_width=w
        self.stop_resize()
        end=(w,h,x,y)
        # Preserve negative coordinates for monitors on the left of the primary display.
        def draw(rect):
            self.root.geometry('%dx%d+%d+%d'%rect)
        if animate and reader_ui.motion() and self.root.winfo_ismapped() and abs(start[3]-y)<280:
            frames=iter((.30,.56,.75,.89,.97,1))
            def step():
                k=next(frames)
                draw(tuple(round(a+(b-a)*k) for a,b in zip(start,end)))
                self._resize_job=self.root.after(16,step) if k<1 else None
            step()
        else:
            draw(end)

    def show(self, near=None, compact=False, details=False):
        self.dismiss.reset()
        if self.pinned and self.compact and compact and self.root.winfo_ismapped():
            near=self.anchor()
        self.drawer.close()
        self.stop_resize()
        transition=self.compact and (not compact or self.details!=details)

        if details:
            compact=True
        if compact!=self.compact or details!=self.details:
            if not self.compact:
                self.base_geometry = self.root.geometry()
            for panel in (self.shell,self.card,self.detail.frame):
                panel.pack_forget()
            self.compact,self.details=compact,details
            if compact:
                self.root.minsize(378 if details else 340,280 if details else 182)
                self.root.title(('PaperWords · 语境' if details else 'PaperWords · 快速释义')+
                                ('  /  已固定' if self.pinned else ''))
                (self.detail.frame if details else self.card).pack(fill='both',expand=True)
                if details:
                    self.detail.load()
            else:
                self.root.title(TITLE)
                self.root.minsize(510,640)
                self.shell.pack(fill='both', expand=True, padx=(26,32), pady=(19,33))
                if not near:
                    self.root.geometry(self.base_geometry)
        self._card_anchor=near if compact else None
        if near:
            if compact:
                w,h=reader_style.sizes(self,details,246 if details else 158)
            else:
                dims=re.match(r'(\d+)x(\d+)', self.base_geometry)
                w,h=map(int,dims.groups()) if dims else (550,740)
            self.position(near,w,h,animate=transition)
        if compact:
            self.fit_card()
        self.root.deiconify()
        appearance.glass(self, self.glass_enabled)
        self.root.lift()
        self.root.focus_force()
        if compact:
            (self.detail.text if details else self.short).focus_set()

    def hide(self):
        self.dismiss.reset()
        self.drawer.close()
        self.stop_resize()
        self.generation += 1
        self.pending = False
        self.stop_answer()
        self.root.withdraw()

    def capture(self):
        if self.capturing or self.root.grab_current():
            return
        hwnd = self.win.GetForegroundWindow()
        if not hwnd:
            return
        pid = wintypes.DWORD()
        self.win.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            self.show()
            self.entry.focus_set()
            return
        self.last_target = hwnd
        point = wintypes.POINT()
        self.win.GetCursorPos(ctypes.byref(point))
        near = (point.x, point.y)
        self.capturing = True
        self.pending = False
        self.generation += 1
        ticket = self.generation
        def done(result):
            self.capturing = False
            if ticket != self.generation or self.win.GetForegroundWindow() != hwnd:
                return
            if isinstance(result, Exception) or not result.get('text'):
                self.show(near)
                self.word.set('')
                self.write([('未读取到选中文字\n', 'head'),
                    ('请确认已选中英文文本。此阅读器可能不支持直接取词；可先 Ctrl+C 复制，再点“读取复制内容”。扫描图片需要先识别文字。', 'meta')])
                self.status.set('未查询，也未读取剪贴板。')
                return
            self.use_selection(result['text'], result.get('context', ''), near=near,
                               review=result.get('review', False),wps=self.wps.selection_owner(hwnd))
        self.worker(lambda: capture_selection(hwnd), done)

    def use_selection(self, text, context='', *, near=None, saved=False, review=False, wps=False):
        if wps and (self.wps.record or self.wps.busy):
            review=True
        prefs = server.settings().get('desktop', {})
        sel = reading.prepare(text, context, expand=not saved and prefs.get('phrases', True))
        if saved:
            sel = reading.Selection(text, context, review=True)
        self.presenting = True
        try:
            self.word.set(sel.word)
            self.context.delete('1.0', 'end')
            self.context.insert('1.0', sel.sentence)
            self.bound_context = sel.sentence.strip()
            self.original_word = sel.original
            self.review, self.ocr = sel.review or review, sel.ocr
        finally:
            self.presenting = False
        if sel.original:
            self.undo_term.place(x=242,rely=.5,anchor='w')
        else:
            self.undo_term.place_forget()
        self.refresh_route()
        if not sel.word or not re.search('[a-zA-Z]', sel.word):
            self.show(near)
            self.write([('已保留原句\n', 'longhead'), ('请在上方输入要解释的单词。原句可编辑。', 'meta')])
            self.bound_context = None
            self.status.set('可在「目录」中拆解整句，或输入要查询的单词。')
            self.entry.focus_set()
            return
        if near:
            self.show(near, compact=prefs.get('card', True))
        self.lookup(auto=not saved)
        if wps:
            self.wps.recover(sel.word,sel.sentence)

    def revert_term(self):
        if not self.original_word:
            return
        self.presenting = True
        self.word.set(self.original_word)
        self.presenting = False
        self.original_word = ''
        self.undo_term.place_forget()
        self.lookup()

    def read_clipboard(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self.status.set('剪贴板没有文字，请先复制单词。')
            return
        self.use_selection(text)

    def lookup(self, *, auto=True):
        word = self.word.get().strip()
        if not word or len(word) > 100 or not re.search('[a-zA-Z]', word):
            self.status.set('请输入不超过 100 字符的英文单词或短语。')
            return
        self.generation += 1
        ticket = self.generation
        context=self.context.get('1.0','end-1c').strip()[:1500] if hasattr(self,'context') else ''
        self.status.set('正在查词…')
        if hasattr(self, 'chat'):
            self.clear_chat()
            self.bound_context = self.context.get('1.0','end-1c').strip()
            self.pending = True
            self.latest = None
            self.lookup_error = ''
            self.card_text(word, '', '正在查词…')
        self.write([(word+'\n', 'head')])
        def done(result):
            if ticket != self.generation:
                return
            self.pending = False
            if isinstance(result, Exception):
                self.status.set(str(result))
                self.lookup_error = str(result)
                self.card_text(word,'',str(result))
                if self.details:
                    self.detail.render()
                return
            self.latest = result
            self.last_result=True
            actual_mode=server.settings().get('academic','auto')
            if self.mode!=actual_mode:
                self.mode=actual_mode
                self.mode_button.configure(text=self.mode_text())
            blocks = []
            local = result.get('dictionary') == 'offline'
            entries = result['entries']
            if local:
                # Keep one entry from each source close to the top in the small window.
                first = {}
                for entry in entries:
                    first.setdefault(entry['source'], entry)
                entries = list(first.values()) + [e for e in entries if e is not first[e['source']]]
            limit = 5 if local else 2
            for entry in entries[:limit]:
                if blocks:
                    blocks.append(('\n', 'meta'))
                    if local:
                        blocks.append((entry['source']+'\n', 'credit'))
                blocks.append((entry['word'], 'head'))
                if entry['part']:
                    blocks.append(('   '+entry['part'], 'part'))
                blocks.append(('\n', 'part' if entry['part'] else 'head'))
                pronunciation = entry['pronunciation'].strip()
                if pronunciation:
                    if result.get('dictionary') == 'learners':
                        pronunciation = '/' + pronunciation.strip('/') + '/'
                    blocks.append((pronunciation+'\n', 'pron'))
                senses = entry['senses']
                if local and len(senses) > 3 and self.mode=='auto' and not result.get('ranked'):
                    # Reserve room for specialist senses that otherwise fall below the cutoff.
                    technical = [s for s in senses if s['label'] and s['label'] not in
                                 ('obsolete','rare','informal','archaic','dated','slang','vulgar')]
                    senses = [senses[0]] + [s for s in technical if s is not senses[0]] + [
                        s for s in senses[1:] if s not in technical]
                for sense in senses[:3]:
                    if sense['number'] or sense['label']:
                        blocks.append((sense['number']+' '+sense['label']+'\n', 'sense'))
                    has_example = False
                    parts = sense['blocks']
                    if local:
                        examples = [b for b in parts if b['kind']=='example']
                        shortest = min(examples, key=lambda b: len(b['text']), default=None)
                        parts = [b for b in parts if b['kind']!='example' or b is shortest]
                    for block in parts:
                        tag = {'example':'example','synonyms':'meta'}.get(block['kind'],'body')
                        blocks.append((block['text']+'\n', tag))
                        has_example |= block['kind']=='example'
                    if not has_example and not local:
                        blocks.append(('No example supplied for this sense.\n', 'meta'))
            if not blocks:
                blocks = [('未找到词条\n', 'head'),
                    (('建议：'+', '.join(result['suggestions'][:8]) if result['suggestions'] else '检查拼写，或按需使用 AI 解释。')+'\n', 'meta')]
            elif local or len(entries) > limit or any(len(e['senses']) > 3 for e in entries[:limit]):
                blocks.append(('在完整词典中查看全部释义、例句与来源。', 'meta'))
            self.write(blocks)
            self.source.configure(text='Offline' if local else 'Merriam-Webster')
            if local:
                self.first_source = entries[0]['source'] if entries else 'Offline'
            ranked=result.get('ranked')
            caption=('优先显示 · '+ranked) if ranked and ranked!='学术优先' else ('学术释义优先' if ranked else '')
            source, detail, gloss = reading.brief(result)
            try:
                if auto and (result.get('entries') or not result.get('suggestions') or
                             reading.terms.needs_help(word,context,result)):
                    self.memory_row=self.remember(word,ranked or self.mode)
                else:
                    self.memory_row=learning.summary(word) if self.memory_enabled else None
            except sqlite3.Error:
                self.memory_row=None
            self.card_text(word,detail,gloss,source)
            if self.details:
                self.detail.render()
            self.status.set(result.get('notice') or caption or ('已识别完整术语，可切回原词。' if self.original_word else ''))
            if self.memory_row and self.memory_row['count']>1 and not result.get('notice'):
                self.status.set('   ·   '.join(filter(None,[caption, f"已查 {self.memory_row['count']} 次",
                                f"来自 {len(self.memory_row['papers'])} 篇论文" if self.memory_row['papers'] else ''])))
            if self.review:
                self.status.set('请核对 OCR 行文片段，确认后再点 AI 语境解释。' if self.ocr else '已保留原句。请核对后再使用 AI 语境解释。')
            if auto and reading.automatic(self.route,word,self.bound_context,result,review=self.review):
                self.ask('', automatic=True)
        # Changing a preference only re-ranks locally, even with both providers configured.
        local_only = not auto or getattr(self,'route','offline')=='offline' or getattr(self,'review',False)
        provider = 'offline' if local_only else None
        self.worker(lambda: server.lookup_word(word,dictionary=provider,context=context,record=auto), done)

    def menu(self, anchor, choices):
        if hasattr(self,'action_choices'):
            self.action_choices.destroy()
        self.action_choices = menu = tk.Menu(self.root,tearoff=False,bg=SHEET,fg=INK,
                       activebackground=WINE,activeforeground=SHEET,font=('Microsoft YaHei UI',10))
        for label, callback in choices:
            menu.add_command(label=label, command=callback)
        try:
            appearance.paint(self, menu)
            menu.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty()+anchor.winfo_height())
        finally:
            menu.grab_release()

    def route_menu(self):
        labels = {'offline':'离线 · 仅本地词库', 'smart':'智能 · 疑难词使用 AI', 'agent':'Agent · 每次查词使用 AI'}
        self.menu(self.route_button, [(('✓  ' if k==self.route else '    ')+label,
                   lambda k=k:self.select_route(k)) for k,label in labels.items()])

    def select_route(self, route):
        if route==self.route:
            return
        config = server.settings()
        if route!='offline':
            if not config.get('deepseek',{}).get('key'):
                self.open_settings(show_ai=True,requested=route)
                return
            if not messagebox.askokcancel('启用'+reading.MODES[route]+'模式',
                    reading.NOTES[route]+'\n\n'+reading.DISCLOSURE, parent=self.root):
                return
        config['reading']=route
        try:
            server.save_settings(config)
        except OSError:
            self.status.set('无法保存阅读模式。')
            return
        self.apply_route(route)

    def apply_route(self, route):
        self.generation += 1
        self.pending = False
        self.clear_chat()
        self.route = route
        self.refresh_route()
        self.status.set('已切换到'+reading.MODES[route]+'模式。')

    def refresh_route(self):
        self.route_button.configure(text=reading.MODES[self.route]+' ▾')
        if self.route=='offline':
            self.ask_bar.pack_forget()
        elif not self.ask_bar.winfo_manager():
            self.ask_bar.pack(fill='x', padx=(45,0), pady=(8,0))
        self.notice.configure(text=('本机 OCR · 请核对片段，点击 AI 后才会发送。' if self.ocr
            else '原句已保留，仅手动使用 AI 时发送。' if self.review else reading.NOTES[self.route]))

    def paper_prompt(self, enabled):
        if not enabled and not self.paper_followup:
            return
        self.paper_followup = bool(enabled and self.paper_turns and self.paper_index)
        if self.paper_followup:
            self.prompt_btn.configure(text='回到查词',command=lambda:self.paper_prompt(False))
            self.ask_hint.configure(text='追问本篇论文，先预览原文')
            self.send_btn.configure(text='找原文  ')
            title=self.paper_name if len(self.paper_name)<33 else self.paper_name[:28]+'…'
            self.notice.configure(text='本篇追问  ·  '+title,wraplength=390)
        else:
            self.prompt_btn.configure(text='提问 ▾',command=self.prompts)
            self.ask_hint.configure(text='围绕当前词和原句提问')
            self.notice.configure(wraplength=0)
            self.send_btn.configure(text='发送  ')
            self.refresh_route()
        self.question.set('')

    def preview_followup(self):
        question=self.question.get().strip()
        if not question or len(question)>400:
            self.status.set('请输入本篇追问，最多 400 字。')
            return
        panel=reading_panel.open_tool(self,'paper')
        if panel:
            panel.preset(question)

    def prompts(self):
        options = [('简单英语解释','Explain it in simpler English.'),
                   ('给出学术例句','Give an original academic example and explain it.'),
                   ('中文辅助','请结合语境用中文解释这个术语。'),
                   ('分析原句','Use analyze_sentence. Identify the main clause, modifiers and logical links. Paraphrase in plain English.'),
                   ('整理笔记草稿','请把释义和原句整理成简要双语阅读笔记，区分原文和推断。不保存内容。')]
        self.menu(self.prompt_btn, [(label, lambda q=q:self.fill_question(q)) for label,q in options])

    def fill_question(self, question):
        self.question.set(question)
        self.ask_entry.focus_set()
        self.ask_entry.icursor('end')

    def explain(self):
        if self.ai_busy:
            self.stop_answer()
            self.status.set('已停止等待本次解释。')
        else:
            self.ask('')

    def stop_answer(self, cancel=True):
        self.discard_draft()
        if cancel and self.ai_busy:
            self.restore_card()
        if cancel:
            self.chat.revision += 1
        self.ai_busy = False
        self.ai_button.configure(text='  AI 语境解释')
        self.send_btn.configure(state='normal')

    def clear_conversation(self):
        self.paper_turns.clear()
        self.clear_chat()
        self.status.set('已清空查词和本篇论文的追问上下文。')

    def clear_chat(self):
        self.stop_answer()
        self.chat.reset()
        if self.paper_followup:
            self.paper_prompt(False)
        self.last_answer = self.term_answer = ''
        self.source_links.clear()
        evidence_view.reset(self)
        self.clear_btn.pack_forget()
        self.question.set('')
        if 'conversation' in self.output.mark_names():
            self.output.configure(state='normal')
            self.output.delete('conversation','end')
            self.output.mark_unset('conversation')
            self.output.configure(state='disabled')
            self.first_source = self.original_source
            self.source.configure(text=self.original_source or self.preferred_source())
            self.output.yview_moveto(0)

    def topic(self):
        return (self.word.get().strip(),self.context.get('1.0','end-1c').strip(),self.mode,self.route)

    def begin_answer(self):
        if 'conversation' not in self.output.mark_names():
            self.original_source = self.first_source
            self.output.mark_set('conversation', 'end-1c')
            self.output.mark_gravity('conversation', 'left')
        self.clear_btn.pack(side='right', padx=8)

    def discard_draft(self):
        if 'draft' not in self.output.mark_names():
            return
        self.output.configure(state='normal')
        self.output.delete('draft','end')
        self.output.mark_unset('draft')
        self.output.configure(state='disabled')

    def ask(self, question=None, *, automatic=False, request=None):
        if self.ai_busy or self.pending:
            self.status.set('请等待当前查询完成。')
            return
        if self.paper_followup and question is None and request is None:
            return self.preview_followup()
        if self.route=='offline' or not server.settings().get('deepseek',{}).get('key'):
            self.open_settings(show_ai=True, requested='smart')
            return
        word, context, field, route = topic = self.topic()
        independent = request is not None
        paper = independent and 'paper_turn' in request
        if paper and request['links'][0]!=self.paper_version:
            self.status.set('论文已切换，请重新查找原文。')
            return
        if self.paper_followup and not paper:
            self.paper_prompt(False)
        if independent:
            word, context = request['word'], request['context']
        if not word and re.search('[a-zA-Z]', context):
            word = 'Sentence analysis'
            if question == '':
                question = 'Use analyze_sentence to identify the main clause and explain this sentence in plain English.'
        if not re.search('[a-zA-Z]',word) or len(word)>100 or len(context)>1500:
            self.status.set('请输入英文词或短语，最多 100 字符。原句最多 1500 字符。')
            return
        typed = question is None
        if typed:
            question = self.question.get().strip()
            if not question or len(question)>600:
                self.status.set('请填写 1 至 600 字符的问题。')
                return
        if self.chat.topic and self.chat.topic != topic:
            self.clear_chat()
        if not self.latest and not self.chat.turns and not self.last_answer:
            self.write([((topic[0] or word)+'\n','head')])
        self.bound_context = topic[1]
        revision, history = self.chat.start(topic)
        self.ai_busy = True
        self.ai_button.configure(text='  停止生成')
        self.send_btn.configure(state='disabled')
        self.status.set('DeepSeek 正在分析…')
        if self.details:
            self.detail.render(preserve=True)
        if self.compact:
            self.card_note.configure(text='' if self.original_word else 'AI 分析中')
        heading = request['title'] if independent else question or ('In context' if context else 'Meaning')
        def current():
            return self.ai_busy and revision==self.chat.revision and topic==self.topic()

        def stream(chunk):
            # This callback is drained by poll() on Tk's UI thread only.
            if not current():
                return
            if 'draft' not in self.output.mark_names():
                self.begin_answer()
                self.output.mark_set('draft', 'end-1c')
                self.output.mark_gravity('draft', 'left')
                self.write([(heading+'    ',answer_style.heading(heading)),('DeepSeek · 正在生成\n','ai_source')], append=True)
                self.status.set('正在生成，可随时停止。')
                if not independent and not (self.latest and self.latest['entries']):
                    self.card_text(word, 'In context' if context else 'Meaning', '', 'DeepSeek · 正在生成')
            widgets=[(self.output,'answer')]
            if not independent and not (self.latest and self.latest['entries']):
                widgets.append((self.short,'answer'))
            for widget, tag in widgets:
                follow = widget.yview()[1]>.985
                widget.configure(state='normal')
                widget.insert('end',chunk,tag)
                widget.configure(state='disabled')
                if follow:
                    widget.see('end-1c')

        def done(result):
            if not current():
                return
            self.stop_answer(cancel=False)
            if isinstance(result, Exception):
                error = str(result) if isinstance(result, ValueError) else 'DeepSeek 暂时不可用。'
                self.status.set(error)
                self.restore_card()
                self.card_note.configure(text='' if self.original_word else 'AI 不可用')
                return
            if paper and request['links'][0]!=self.paper_version:
                self.status.set('论文已切换，已忽略先前的回答。')
                return
            # Paper and vocabulary conversations are independent.
            if not independent:
                self.term_answer=result['text']
                self.chat.finish(revision, question, result)
            if typed and self.question.get().strip()==question:
                self.question.set('')
            self.begin_answer()
            names = {'lookup_dictionary':'本地查词','rank_senses':'义项排序',
                     'compare_terms':'术语对比','analyze_sentence':'长难句分析',
                     'search_paper':'论文检索','search_notes':'生词与笔记检索'}
            used = '、'.join(dict.fromkeys(names[t] for t in result['tools'] if t in names))
            parts = [(heading+'    ',answer_style.heading(heading)),
                     ('AI 生成'+('  ·  '+used if used else '')+'\n','ai_source')]
            if not paper:
                parts.extend(answer_style.blocks(result['text'],'' if independent else word))
            sources = result.get('sources', [])
            if independent and request.get('links'):
                version,hits=request['links']
                if paper:
                    earlier,asked=request['paper_turn']
                    self.paper_turns=[*earlier,(asked,result['text'][:1200])][-2:]
                    self.paper_prompt(True)
                    self.wps.remember(question=asked)
                    parts.extend(evidence_view.blocks(self,result,version,hits))
                    parts.append(('本次提供的原文  ·  点击页段核对\n','meta'))
                for hit in hits:
                    self.source_links.append((version,hit))
                    parts.extend([(hit['source']+'  ↗','citation'),('\n','meta')])
            elif sources:
                parts.append(('\n参考  ·  '+'  /  '.join(sources),'credit'))
            self.last_subject = (word, context)
            self.last_answer = result['text'] + ('\n\n参考  ·  '+'  /  '.join(sources) if sources else '')
            self.write(parts, append=True)
            self.status.set('下方可追问本篇论文。按 Enter 先预览相关原文。' if paper else
                            '本次工具回答不加入后续对话。可在「目录」中保存笔记。' if independent
                            else '可继续追问。对话只保留在本次窗口内。')
            if independent or (self.latest and self.latest.get('entries')):
                self.restore_card()
            else:
                self.card_text(word,'',result['text'],'DeepSeek · AI 生成')
            if self.details:
                self.detail.render(preserve=True)
            if not self.compact and not automatic:
                self.ask_entry.focus_set()
        resources = request.get('resources',{}) if independent else {}
        prompt=question
        if (not independent and not question and self.memory_enabled and self.memory_row
                and server.settings().get('desktop',{}).get('adjust_level')):
            prompt=learning.explanation_style(self.memory_row)
        self.worker(lambda: reader_agent.answer(word,context,prompt,[] if independent else history,
                         mode=route,field=field,resources=resources,
                         on_delta=lambda chunk:self.jobs.put((stream,chunk)),
                         cancelled=lambda: self.chat.revision!=revision), done)

    def restore_card(self):
        if self.latest:
            source, detail, gloss = reading.brief(self.latest)
            self.card_text(self.word.get(),detail,gloss,source)
        else:
            self.card_text(self.word.get() or 'Sentence', '', '暂无词典释义。')
        if self.details:
            self.detail.render(preserve=True)

    def open_web(self):
        self.status.set('正在打开完整词典…')
        def open_server():
            if getattr(sys, 'frozen', False):
                if not self.server:
                    self.server = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
                    threading.Thread(target=self.server.serve_forever, daemon=True).start()
                url = f'http://127.0.0.1:{self.server.server_port}/'
                if not webbrowser.open(url):
                    return '请在浏览器中打开 ' + url
                return '完整词典已打开。'
            url = 'http://127.0.0.1:8765/'
            try:
                with urllib.request.urlopen(url, timeout=2) as response:
                    if b'PaperWords' not in response.read(10000):
                        raise ValueError('8765 端口被其他程序占用。')
            except (OSError, urllib.error.URLError):
                try:
                    self.server = server.ThreadingHTTPServer(('127.0.0.1', 8765), server.Handler)
                    threading.Thread(target=self.server.serve_forever, daemon=True).start()
                except OSError:
                    raise ValueError('8765 端口不可用，请关闭占用程序后重试。') from None
            webbrowser.open(url)
            return '完整词典已打开。'
        self.worker(open_server, lambda value: self.status.set(str(value)))

    def open_settings(self, show_ai=False, requested=None):
        if self.preferences and self.preferences.winfo_exists():
            self.preferences.lift()
            return
        win = self.preferences = tk.Toplevel(self.root)
        win.title('PaperWords · 设置')
        win.configure(bg=PAPER)
        win.resizable(True, True)
        win.transient(self.root)
        win.attributes('-topmost', True)
        win.grab_set()
        wrap = tk.Frame(win, bg=PAPER, padx=24, pady=18)
        wrap.pack(fill='both', expand=True)
        current = server.settings()
        self.label(wrap, 'Preferences',
                   font=('Baskerville Old Face', 24), anchor='w', fg=WINE).pack(fill='x')
        self.label(wrap, '离线查词无需密钥。韦氏词典与 DeepSeek 为可选联网功能。',
                   font=('Microsoft YaHei UI', 9), fg=MUTED, anchor='w').pack(fill='x', pady=(3, 14))
        tabs = ttk.Notebook(wrap)
        tabs.pack(fill='x')
        general = tk.Frame(tabs, bg=PAPER, padx=16, pady=12)
        ai = tk.Frame(tabs, bg=PAPER, padx=16, pady=12)
        tabs.add(general, text='  词典与快捷键  ')
        tabs.add(ai, text='  DeepSeek  ')
        reading_tab=tk.Frame(tabs,bg=PAPER,padx=16,pady=12)
        tabs.add(reading_tab,text='  划词与学术  ')
        smart=tk.BooleanVar(value=current.get('desktop',{}).get('smart',True))
        tk.Checkbutton(reading_tab,text='智能划词',variable=smart,fg=WINE,bg=PAPER,
                       activebackground=PAPER,selectcolor=SHEET).pack(anchor='w')
        self.label(reading_tab,'拖选或双击单词，点击 PW 图标查词。收起浮窗后仍可用。WPS PDF 中点击图标会复制选词到剪贴板，支持本机 OCR 时会尝试读取当前行，识别结果请先核对。',
                   wraplength=335,justify='left',fg=OLIVE).pack(anchor='w',pady=(4,15))
        card=tk.BooleanVar(value=current.get('desktop',{}).get('card',True))
        phrases=tk.BooleanVar(value=current.get('desktop',{}).get('phrases',True))
        for title,var in (('划词后先显示快速释义卡片',card), ('识别专业短语并优先查询完整术语',phrases)):
            tk.Checkbutton(reading_tab,text=title,variable=var,fg=WINE,bg=PAPER,
                           activebackground=PAPER,selectcolor=SHEET).pack(anchor='w')
        wps_on=tk.BooleanVar(value=self.wps.enabled)
        tk.Checkbutton(reading_tab,text='识别 WPS 的 PDF，仅载入已确认的本地文件',variable=wps_on,
                       fg=WINE,bg=PAPER,activebackground=PAPER,selectcolor=SHEET).pack(anchor='w')
        self.label(reading_tab,'学术模式',fg=WINE).pack(anchor='w')
        discipline=ttk.Combobox(reading_tab,values=list(academic.MODES.values()),state='readonly')
        discipline.set(academic.MODES[current.get('academic','auto')])
        discipline.pack(fill='x',pady=(4,6))
        self.label(reading_tab,'自动模式根据学科标签和原句在本机排序。也可指定学科，或选普通模式恢复词库顺序。',
                   wraplength=335,justify='left',fg=OLIVE).pack(anchor='w')
        looks = tk.Frame(tabs, bg=PAPER, padx=16, pady=12)
        tabs.add(looks, text='  外观  ')
        original_dark = self.dark
        dark = tk.BooleanVar(value=self.dark)
        glass = tk.BooleanVar(value=self.glass_enabled)
        self.label(looks, 'Reading light', font=('Baskerville Old Face', -30), fg=WINE).pack(anchor='w',pady=(0,12))
        for label, variable, help_text in (
                ('夜间阅读', dark, '墨绿纸面、象牙白正文与暖金标题。可即时预览。'),
                ('小卡片毛玻璃', glass, '仅在小卡片启用。效果取决于 Windows 的透明效果和系统版本。')):
            tk.Checkbutton(looks, text=label, variable=variable, fg=WINE, bg=PAPER,
                           command=(lambda:appearance.apply(self, dark.get())) if variable is dark else None,
                           activebackground=PAPER, selectcolor=SHEET).pack(anchor='w')
            self.label(looks, help_text, fg=OLIVE, wraplength=342, justify='left',
                       font=('Microsoft YaHei UI',-12)).pack(anchor='w',pady=(1,5))
        read_options=reader_style.options(self,looks,current.get('desktop',{}))
        voice_row=tk.Frame(looks,bg=PAPER)
        voice_row.pack(fill='x',pady=(4,0))
        voice_note=self.label(voice_row,'优先使用已安装的英式英语语音。',fg=OLIVE,font=('Microsoft YaHei UI',-12),anchor='w',justify='left',wraplength=265)
        def check_voice():
            voice_btn.configure(state='disabled')
            voice_note.configure(text='正在本机合成一条静音样本…')
            def complete(result):
                if win.winfo_exists():
                    voice_btn.configure(state='normal')
                    voice_note.configure(text=result if isinstance(result,str) and result else (
                        '语音检测失败。' if isinstance(result,Exception) else '本机已成功合成英语语音。'))
            self.worker(lambda:reader_style.pronounce('empirical',check=True),complete)
        voice_btn=self.action(voice_row,'检测朗读',check_voice,size=13)
        voice_btn.pack(side='left')
        voice_note.pack(side='left',padx=10)
        info = tk.Frame(tabs, bg=PAPER, padx=16, pady=12)
        tabs.add(info, text='  词库来源  ')
        credits = tk.Text(info, width=44, height=11, wrap='word', bg=PAPER, relief='flat', bd=0,
                          font=('Microsoft YaHei UI', 9), spacing3=4)
        bar = ttk.Scrollbar(info, command=credits.yview)
        credits.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        credits.pack(fill='both', expand=True)
        credits.insert('1.0', (ROOT / 'Sources.txt').read_text(encoding='utf-8'))
        credits.configure(state='disabled')
        if show_ai:
            tabs.select(ai)
        dictionaries = {'offline': 'Offline · 离线综合词典',
                        'learners': 'Learner’s Dictionary · 学习者词典',
                        'collegiate': 'Collegiate Dictionary · 大学词典'}
        self.label(general, '网页版及联网模式使用的词典（离线模式浮窗仅查本地）', anchor='w').pack(fill='x')
        dictionary = ttk.Combobox(general, values=list(dictionaries.values()), state='readonly', width=38)
        dictionary.set(dictionaries[current['dictionary']])
        dictionary.pack(fill='x', pady=(4, 10))
        self.label(general, '韦氏 API Key（留空保留已保存值）', anchor='w').pack(fill='x')
        mw_key = tk.Entry(general, show='•', bg=SHEET, relief='flat', bd=0, highlightthickness=1,
                          highlightbackground=RULE, highlightcolor=WINE, insertbackground=WINE)
        mw_key.pack(fill='x', ipady=6, pady=(4, 3))
        key_info = tk.Frame(general, bg=PAPER)
        key_info.pack(fill='x')
        key_hint = self.label(key_info, '', fg=OLIVE, font=('Microsoft YaHei UI', 9))
        key_hint.pack(side='left')
        def dictionary_changed(event=None):
            mw_key.configure(state='normal')
            mw_key.delete(0, 'end')
            chosen = server.DICTIONARIES[dictionary.current()]
            if chosen == 'offline':
                mw_key.configure(state='disabled', disabledbackground=appearance.color(self, '#eeebe3'))
                key_hint.configure(text='已内置三部词库，无需联网。')
                register.pack_forget()
                return
            register.pack(side='right')
            key_hint.configure(text='已保存 Key' if current.get('keys', {}).get(chosen) else '尚未设置此词典的 Key')
        dictionary.bind('<<ComboboxSelected>>', dictionary_changed)
        register = tk.Button(key_info, text='申请韦氏密钥 ↗', command=lambda: webbrowser.open('https://dictionaryapi.com/register/index'),
                  bg=PAPER, fg=WINE, relief='flat', bd=0, cursor='hand2', font=('Microsoft YaHei UI', 9))
        dictionary_changed()
        self.label(general, '全局查词快捷键', anchor='w').pack(fill='x', pady=(12, 0))
        hotkey = ttk.Combobox(general, values=list(HOTKEYS), state='readonly')
        hotkey.set(self.hotkey_name)
        hotkey.pack(fill='x', pady=(4, 5))
        config = current.get('deepseek', {})
        route_labels = ['离线 · 仅本地查词','智能 · 疑难词自动请求 AI','Agent · 每次查词自动请求 AI']
        route_box=ttk.Combobox(ai, values=route_labels, state='readonly')
        route_box.current(list(reading.MODES).index(requested or self.route))
        route_box.pack(fill='x',pady=(0,6))
        self.label(ai, reading.DISCLOSURE, justify='left', anchor='w', wraplength=380,
                   font=('Microsoft YaHei UI', 9), fg=OLIVE).pack(fill='x', pady=(0,10))
        self.label(ai, 'DeepSeek API Key（留空保留已保存值）', anchor='w').pack(fill='x')
        key = tk.Entry(ai, show='•', bg=SHEET, relief='flat', bd=0, highlightthickness=1, highlightbackground=RULE, highlightcolor=WINE, insertbackground=WINE)
        key.pack(fill='x', ipady=7, pady=(6, 6))
        connection = tk.Frame(ai, bg=PAPER)
        connection.pack(fill='x')
        check_text = tk.StringVar(value='已保存 Key' if config.get('key') else '尚未设置 Key')
        def test_connection():
            token = key.get().strip() or config.get('key', '')
            name = model.get().strip()
            if not token or forget_key.get():
                check_text.set('请先填写 Key。')
                return
            check_btn.configure(state='disabled')
            check_text.set('正在验证模型列表…')
            def checked(result):
                if not win.winfo_exists():
                    return
                check_btn.configure(state='normal')
                if token != (key.get().strip() or config.get('key','')) or name!=model.get().strip():
                    check_text.set('输入已更改，请重新测试。')
                    return
                check_text.set(str(result) if isinstance(result,(str,ValueError)) else '连接失败，请重试。')
            self.worker(lambda:reader_agent.probe(token, name), checked)
        check_btn = self.action(connection,'测试连接',test_connection, color=WINE, size=13)
        check_btn.pack(side='right')
        tk.Label(connection, textvariable=check_text, anchor='w', wraplength=296, justify='left',
                 font=('Microsoft YaHei UI', 9), fg=OLIVE, bg=PAPER).pack(side='left', fill='x', expand=True)
        self.label(ai, '模型名称', anchor='w').pack(fill='x', pady=(12, 4))
        model = tk.Entry(ai, bg=SHEET, relief='flat', bd=0, highlightthickness=1, highlightbackground=RULE, highlightcolor=WINE)
        model.insert(0, config.get('model', 'deepseek-flash'))
        model.pack(fill='x', ipady=5)
        forget_key=tk.BooleanVar(value=False)
        tk.Checkbutton(ai,text='移除本机 DeepSeek 密钥并切回离线',variable=forget_key,
                       fg=WINE,bg=PAPER,activebackground=PAPER,selectcolor=SHEET).pack(anchor='w',pady=(8,0))
        self.label(wrap, '密钥由当前 Windows 账户加密保存，预览版与稳定版设置独立。', font=('Microsoft YaHei UI', 9), fg=MUTED, anchor='w').pack(fill='x', pady=(10, 0))
        error = tk.StringVar()
        tk.Label(wrap, textvariable=error, fg=WINE, bg=PAPER, wraplength=420).pack(fill='x')
        def save():
            chosen = hotkey.get()
            selected_dict = server.DICTIONARIES[dictionary.current()]
            entered_key = mw_key.get().strip()
            if entered_key and not re.fullmatch(r'[a-zA-Z0-9-]{16,128}', entered_key):
                tabs.select(general)
                error.set('韦氏 Key 格式不正确，请复制完整密钥。')
                return
            if not re.fullmatch(r'[a-zA-Z0-9._-]{1,80}', model.get().strip()):
                tabs.select(ai)
                error.set('请输入有效模型名称。')
                return
            if key.get() and not re.fullmatch(r'[A-Za-z0-9_-]{16,256}', key.get().strip()):
                tabs.select(ai)
                error.set('Key 格式不正确，请复制完整密钥。')
                return
            route = 'offline' if forget_key.get() else list(reading.MODES)[route_box.current()]
            if route!='offline' and not (config.get('key') or key.get().strip()):
                tabs.select(ai)
                error.set('请填写 DeepSeek API Key 或选择离线模式。')
                key.focus_set()
                return
            old = self.hotkey_name
            if chosen != old:
                self.win.UnregisterHotKey(None, 1)
                if not self.register_hotkey(chosen):
                    self.register_hotkey(old)
                    error.set('这个快捷键已被占用，请换一个。')
                    return
            value = server.settings()
            value['dictionary'] = selected_dict
            value.setdefault('desktop',{})['smart']=smart.get()
            value['desktop'].update(card=card.get(),phrases=phrases.get(),dark=dark.get(),glass=glass.get(),
                                    wps=wps_on.get(),**read_options())
            value['reading']=route
            value['academic']=list(academic.MODES)[discipline.current()]
            if entered_key:
                value.setdefault('keys', {})[selected_dict] = entered_key
            value.setdefault('desktop', {})['hotkey'] = chosen
            value.setdefault('deepseek', {})['model'] = model.get().strip()
            if forget_key.get():
                value['deepseek'].pop('key',None)
            elif key.get().strip():
                value['deepseek']['key'] = key.get().strip()
            try:
                server.save_settings(value)
            except OSError:
                if chosen != old:
                    self.win.UnregisterHotKey(None, 1)
                    self.register_hotkey(old)
                error.set('设置保存失败，请检查 data 目录权限。')
                return
            self.hotkey_name = chosen
            changed=self.mode!=value['academic']
            self.mode=value['academic']
            self.mode_button.configure(text=self.mode_text())
            self.shortcut.set(chosen)
            if self.route != route or forget_key.get() or key.get().strip():
                self.apply_route(route)
            if not self.word.get():
                self.source.configure(text=self.preferred_source())
            mw_key.delete(0, 'end')
            key.delete(0, 'end')
            win.destroy()
            self.wps.enable(wps_on.get())
            reader_style.style(self,value['desktop'])
            quick_card.refresh(self)
            appearance.apply(self, dark.get())
            appearance.glass(self, glass.get())
            if smart.get():
                self.start_badge()
            else:
                self.stop_badge()
            if changed and self.last_result and self.word.get().strip():
                self.lookup(auto=False)
        self.button(wrap, '保存设置', save, True).pack(side='right', pady=6)
        def cancel_settings(event=None):
            win.destroy()
            if self.dark != original_dark:
                appearance.apply(self, original_dark)
        self.button(wrap, '取消', cancel_settings).pack(side='right', padx=8, pady=6)
        win.bind('<Escape>', cancel_settings)
        win.protocol('WM_DELETE_WINDOW', cancel_settings)
        appearance.paint(self, win)
        win.update_idletasks()
        win.minsize(win.winfo_reqwidth(), win.winfo_reqheight())
        appearance.align(self, win)

    def quit(self):
        self.stop_answer()
        self.stop_badge()
        self.win.UnregisterHotKey(None, 1)
        self.root.destroy()


def main():
    if sys.platform != 'win32':
        raise SystemExit('This companion requires Windows. Use server.py elsewhere.')
    kernel, user = ctypes.WinDLL('kernel32', use_last_error=True), ctypes.WinDLL('user32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CreateEventW.restype = wintypes.HANDLE
    kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.SetEvent.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    mutex = kernel.CreateMutexW(None, False, 'Local\\PaperWordsAgentPreviewV1')
    duplicate = ctypes.get_last_error() == 183
    event = kernel.CreateEventW(None, False, False, 'Local\\PaperWordsAgentShowPreviewV1')
    if duplicate:
        kernel.SetEvent(event)
        kernel.CloseHandle(event)
        kernel.CloseHandle(mutex)
        return
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user.MonitorFromPoint.restype = wintypes.HANDLE
    user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    try:
        user.SetProcessDPIAware()
        server.init_data()
        (server.DATA / 'desktop-status.txt').write_text('Starting desktop companion\nPython: '+sys.executable, encoding='utf-8')
        root = tk.Tk()
        if server.APP_ICON.is_file():
            try:
                root.iconbitmap(default=str(server.APP_ICON))
            except tk.TclError:
                pass  # Keep the system icon if Windows cannot load the file.
        app = Companion(root, user, event)
        (server.DATA / 'desktop-status.txt').write_text('Running\nPython: '+sys.executable+'\nHotkey: '+app.hotkey_name+'\nHotkey error: '+str(app.hotkey_error), encoding='utf-8')
        root.mainloop()
    finally:
        user.UnregisterHotKey(None, 1)
        kernel.CloseHandle(event)
        kernel.CloseHandle(mutex)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not log credentials or provider request objects.
        import traceback
        try:
            server.DATA.mkdir(parents=True, exist_ok=True)
            (server.DATA / 'desktop-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        except OSError:
            pass
        messagebox.showerror('PaperWords 启动失败', '无法启动划词浮窗：'+type(exc).__name__+'\n请检查本机数据目录是否可写。\n'+str(server.DATA))
        raise
