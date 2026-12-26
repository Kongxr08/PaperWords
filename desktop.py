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


def selected_sentence(word, context):
    """Pick the sentence around this occurrence, even when the term repeats."""
    before, marker, after = context.partition('\0')
    if not marker:
        return context
    if '\0' in after:
        return ''
    before, word, after = (s.replace('\r\n','\n').replace('\r','\n') for s in (before,word,after))
    text = before+word+after
    start, end = len(before), len(before)+len(word)
    left, right = 0, len(text)
    for sep in re.finditer(r'(?:\n[ \t]*\n+|(?<=[.?!])\s+)', text):
        if re.search(r'\b(?:e\.g|i\.e|et al|fig|eq|ref|dr|vs|prof)\.$',text[:sep.start()],re.I):
            continue
        if sep.end() <= start:
            left = sep.end()
        elif sep.start() >= end:
            right = sep.start()
            break
    return ' '.join(text[left:right].split())


def capture_selection(hwnd):
    result = subprocess.run(['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive',
        '-File', str(ROOT / 'selection.ps1'), '-WindowHandle', str(hwnd)],
        capture_output=True, encoding='utf-8', errors='replace', timeout=6,
        creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        value = json.loads(result.stdout.lstrip('\ufeff'))
        return {'text': str(value.get('text', '')), 'context': str(value.get('context', ''))[:1500]}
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
        self.root.title('PaperWords · 划词词典')
        self.root.configure(bg=PAPER)
        self.root.geometry('550x740')
        self.root.minsize(440, 640)
        self.root.attributes('-topmost', True)
        self.root.protocol('WM_DELETE_WINDOW', self.hide)
        self.root.bind('<Escape>', lambda e: self.hide())
        self.root.option_add('*Font', ('Microsoft YaHei UI', 10))
        self.root.option_add('*Background', PAPER)
        self.root.option_add('*Foreground', INK)
        self.build()
        if self.hotkey_name not in HOTKEYS or not self.register_hotkey(self.hotkey_name):
            for alternative in HOTKEYS:
                if alternative != self.hotkey_name and self.register_hotkey(alternative):
                    self.hotkey_name = alternative
                    self.shortcut.set(alternative)
                    self.status.set('默认快捷键被占用，已改用 '+alternative+'。')
                    break
            else:
                self.status.set('启动环境限制了全局快捷键。请退出后从桌面快捷方式启动。' if self.hotkey_error == 5 else '快捷键被其他软件占用，请在“设置”中更换。')
        if server.settings().get('desktop',{}).get('smart',True):
            self.start_badge()
        self.root.after(80, self.poll)
        self.root.after_idle(self.entry.focus_set)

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
        button.bind('<Enter>', lambda e: button.configure(bg=hover) if button['state'] != 'disabled' else None)
        button.bind('<Leave>', lambda e: button.configure(bg=base))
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
        button.bind('<Enter>', lambda e: button.configure(bg='#ece8df') if button['state'] != 'disabled' else None)
        button.bind('<Leave>', lambda e: button.configure(bg=PAPER))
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
        shell = tk.Frame(self.root, bg=PAPER)
        shell.pack(fill='both', expand=True, padx=(26, 32), pady=(19, 33))
        head = tk.Frame(shell, bg=PAPER)
        head.pack(fill='x')
        self.brand_icon = self.icons['logo']
        tk.Label(head, image=self.brand_icon, bg=PAPER, bd=0, highlightthickness=0,
                 padx=0, pady=0).pack(side='left', padx=(0, 12))
        self.label(head, 'PaperWords', font=('Baskerville Old Face', -32), padx=0, pady=0).pack(side='left')
        self.action(head, '收起', self.hide, 'collapse', '#615d53', 13, trailing=True).pack(side='right')
        self.action(head,'生词本',self.notebook,color=WINE,size=14).pack(side='right',padx=(0,12))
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
        self.entry.bind('<FocusIn>', lambda e: underline.configure(bg=OLIVE), add='+')
        self.entry.bind('<FocusOut>', lambda e: underline.configure(bg=WINE), add='+')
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
        self.action(foot, '设置', self.open_settings, 'sliders', '#615d53').pack(side='right')
        self.shortcut = tk.StringVar(value=self.hotkey_name)
        tk.Label(foot, textvariable=self.shortcut, fg='#615d53', bg=PAPER,
                 font=('Segoe UI', -13), padx=0, pady=0).pack(fill='x', expand=True)
        tk.Frame(shell, height=1, bg='#d0c8ba').pack(side='bottom', fill='x')

        original = tk.Frame(shell, bg=PAPER)
        original.pack(side='bottom', fill='x', pady=(0, 19))
        tk.Frame(original, height=1, bg='#d0c8ba').pack(fill='x')
        third = self.heading(original, '03', '论文原句')
        third.pack(fill='x', pady=(18, 10))
        self.ai_button = self.action(third, 'AI 语境解释', self.explain, 'spark', WINE, 15)
        self.ai_button.pack(side='right')
        self.context = tk.Text(original, height=3, width=1, wrap='word', font=('Georgia', -17),
            bg=PAPER, fg=INK, relief='flat', bd=0, padx=0, pady=0, spacing2=5, spacing3=4,
            insertbackground=WINE, selectbackground='#e5d6d7', selectforeground=INK, highlightthickness=0)
        self.context.pack(fill='x', padx=(45, 0))
        self.context.tag_configure('match', foreground=WINE, font=('Georgia', -17, 'bold'))
        self.context.tag_raise('sel')
        self.context_hint = self.hint(self.context, '粘贴论文原句，或划词时自动带入', 14)
        self.context.bind('<<Modified>>', self.context_changed)
        self.word.trace_add('write', self.word_changed)
        self.word.trace_add('write', lambda *args: self.refresh_context())
        self.label(original, '仅在点击 AI 解释时发送原句', fg='#615d53', font=('Microsoft YaHei UI', -13),
                   anchor='w', padx=0, pady=0).pack(fill='x', padx=(45, 0), pady=(6, 0))

        result = self.heading(shell, '02', '英文释义')
        result.pack(fill='x', pady=(0, 11))
        self.star=self.action(result,'☆ 收藏',self.save_word,color=OLIVE,size=14)
        self.star.place(x=121,rely=.5,anchor='w')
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
            'ai': {'font': ('Georgia', -22, 'italic'), 'foreground': WINE, 'spacing1': 8, 'spacing3': 10},
        }.items():
            self.output.tag_configure(name, **options)
        self.write([('Words, in focus.\n', 'longhead'),
                    ('输入单词按 Enter，或在论文里选词后点击 PW 图标。\n', 'meta'),
                    ('学术模式在本机优先排列专业释义。点 ☆ 可连同原句一起收藏。', 'meta')])
        self.refresh_context()

    def preferred_source(self):
        return 'Offline' if server.settings()['dictionary'] == 'offline' else 'Merriam-Webster'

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
            self.sync_star()
            self.refresh_context()

    def refresh_context(self):
        word = self.word.get().strip()
        sentence = self.context.get('1.0', 'end-1c')
        for field, hint, value in ((self.entry, self.search_hint, self.word.get()),
                                   (self.context, self.context_hint, sentence)):
            if not value and self.root.focus_get() != field:
                hint.place(x=0, rely=.5 if field is self.entry else 0, anchor='w' if field is self.entry else 'nw')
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
                self.source.configure(text=current)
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
                    widget.bind('<MouseWheel>', lambda e: text.event_generate('<MouseWheel>', delta=e.delta))
                self.example_marks.append((note, bar))
            note, bar = self.example_marks[visible]
            if first:
                note.place(x=0, y=top+1)
            bar.place(x=44, y=top, width=2, height=bottom-top)
            visible += 1


    def word_changed(self, *args):
        self.last_result=False
        self.sync_star()
        self.generation += 1

    def write(self, blocks, append=False):
        self.first_source = None
        self.output.configure(state='normal')
        if not append:
            self.source.configure(text=self.preferred_source())
            self.output.delete('1.0', 'end')
        else:
            provider = self.source.cget('text').split('  /  ')[0]
            self.source.configure(text=('Merriam-Webster' if provider == 'Merriam-Webster' else 'Offline')+'  /  DeepSeek')
            self.output.mark_set('new_explanation', 'end-1c')
            self.output.mark_gravity('new_explanation', 'left')
        for i, (text, tag) in enumerate(blocks):
            if i == len(blocks) - 1:
                text = text.rstrip('\n')
            if tag == 'head' and len(text.strip()) > 12:
                tag = 'longhead'
            self.output.insert('end', text, tag)
        self.output.configure(state='disabled')
        if append:
            self.output.yview('new_explanation')
        else:
            self.output.yview_moveto(0)
        self.schedule_examples()

    def start_badge(self):
        if self.badge is not None:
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
        self.show(point)
        if term and re.search('[a-zA-Z]',term):
            self.use_selection(term,context)
        else:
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
            self.lookup()

    def mode_menu(self):
        if hasattr(self,'mode_choices'):
            self.mode_choices.destroy()
        menu=tk.Menu(self.root,tearoff=False,bg=PAPER,fg=INK,activebackground=WINE,
                     activeforeground=SHEET,font=('Microsoft YaHei UI',10))
        self.mode_choices=menu
        for key,label in academic.MODES.items():
            menu.add_command(label=('✓  ' if key==self.mode else '    ')+label,
                             command=lambda k=key:self.choose_mode(k))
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
        self.star.configure(text='★ 已收藏' if saved else '☆ 收藏',
                            fg=WINE if saved else OLIVE)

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
                self.use_selection(row['word'],row['context'])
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

    def show(self, near=None):
        if near:
            point = wintypes.POINT(*near)
            class MonitorInfo(ctypes.Structure):
                _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT),
                            ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]
            info = MonitorInfo()
            info.cbSize = ctypes.sizeof(info)
            monitor = self.win.MonitorFromPoint(point, 2)
            self.win.GetMonitorInfoW(monitor, ctypes.byref(info))
            r = info.rcWork
            width, height = min(550, r.right-r.left-24), min(740, r.bottom-r.top-24)
            x = max(r.left, min(near[0]+18, r.right-width))
            y = max(r.top, min(near[1]+18, r.bottom-height))
            self.root.geometry(f'{width}x{height}{x:+d}{y:+d}')
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide(self):
        self.generation += 1
        self.root.withdraw()

    def capture(self):
        if self.capturing:
            return
        hwnd = self.win.GetForegroundWindow()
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
        self.generation += 1
        ticket = self.generation
        def done(result):
            self.capturing = False
            if ticket != self.generation:
                return
            self.show(near)
            if isinstance(result, Exception) or not result.get('text'):
                self.word.set('')
                self.write([('未读取到选中文字\n', 'head'),
                    ('请确认已选中英文文本。此阅读器可能不支持直接取词；可先 Ctrl+C 复制，再点“读取复制内容”。扫描图片需要先识别文字。', 'meta')])
                self.status.set('未查询，也未读取剪贴板。')
                return
            self.use_selection(result['text'], result.get('context', ''))
        self.worker(lambda: capture_selection(hwnd), done)

    def use_selection(self, text, context=''):
        context = selected_sentence(text, context)
        text = ' '.join(text.split())
        if len(text) > 100:
            self.word.set('')
            self.context.delete('1.0', 'end')
            self.context.insert('1.0', text[:1500])
            self.write([('已保留原句\n', 'head'), ('选中文字超过 100 字符。请在上方输入要解释的单词；下方已保留原句，可按需修改。', 'meta')])
            self.status.set('请选中单词或短语；整句可填入上下文。')
            return
        self.word.set(text)
        self.context.delete('1.0', 'end')
        if context and context.strip() != text:
            self.context.insert('1.0', context[:1500])
        self.lookup()

    def read_clipboard(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self.status.set('剪贴板没有文字，请先复制单词。')
            return
        self.use_selection(text)

    def lookup(self):
        word = self.word.get().strip()
        if not word or len(word) > 100 or not re.search('[a-zA-Z]', word):
            self.status.set('请输入不超过 100 字符的英文单词或短语。')
            return
        self.generation += 1
        ticket = self.generation
        context=self.context.get('1.0','end-1c').strip()[:1500] if hasattr(self,'context') else ''
        self.status.set('正在查词…')
        self.write([(word+'\n', 'head')])
        def done(result):
            if ticket != self.generation:
                return
            if isinstance(result, Exception):
                self.status.set(str(result))
                return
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
            if local:
                self.first_source = entries[0]['source'] if entries else 'Offline'
            ranked=result.get('ranked')
            caption=('优先显示 · '+ranked) if ranked and ranked!='学术优先' else ('学术释义优先' if ranked else '')
            self.status.set(result.get('notice') or caption)
        self.worker(lambda: server.lookup_word(word,context=context), done)

    def explain(self):
        if self.ai_busy:
            return
        if not server.settings().get('deepseek', {}).get('key'):
            self.status.set('请先填写 DeepSeek API Key。')
            self.open_settings(show_ai=True)
            return
        word, context = self.word.get().strip(), self.context.get('1.0', 'end-1c').strip()
        if not word or len(word)>100 or len(context)>1500:
            self.status.set('单词最多 100 字符；上下文最多 1500 字符。')
            return
        self.generation += 1
        ticket = self.generation
        self.ai_busy = True
        self.ai_button.configure(state='disabled')
        self.status.set('DeepSeek 正在解释…仅发送当前单词和下方原句。')
        def done(result):
            self.ai_busy = False
            self.ai_button.configure(state='normal')
            if ticket != self.generation:
                return
            if isinstance(result, Exception):
                self.status.set(str(result))
                return
            self.write([('\nDeepSeek · AI explanation\n', 'ai'), (result+'\n', 'body'),
                ('AI 生成解释与例句，请结合论文判断。', 'meta')], append=True)
            self.status.set('已生成语境解释。' if context else '未提供上下文；显示通用解释。')
        self.worker(lambda: server.explain_word(word, context), done)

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

    def open_settings(self, show_ai=False):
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
        reading=tk.Frame(tabs,bg=PAPER,padx=16,pady=12)
        tabs.add(reading,text='  划词与学术  ')
        smart=tk.BooleanVar(value=current.get('desktop',{}).get('smart',True))
        tk.Checkbutton(reading,text='智能划词',variable=smart,fg=WINE,bg=PAPER,
                       activebackground=PAPER,selectcolor=SHEET).pack(anchor='w')
        self.label(reading,'拖选或双击单词，点击 PW 图标查词。收起浮窗后仍可用。WPS PDF 中点击图标会复制选词到剪贴板，原句需手动填写。',
                   wraplength=335,justify='left',fg=OLIVE).pack(anchor='w',pady=(4,15))
        self.label(reading,'学术模式',fg=WINE).pack(anchor='w')
        discipline=ttk.Combobox(reading,values=list(academic.MODES.values()),state='readonly')
        discipline.set(academic.MODES[current.get('academic','auto')])
        discipline.pack(fill='x',pady=(4,6))
        self.label(reading,'自动模式根据学科标签和原句在本机排序。也可指定学科，或选普通模式恢复词库顺序。',
                   wraplength=335,justify='left',fg=OLIVE).pack(anchor='w')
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
        self.label(general, '默认词典', anchor='w').pack(fill='x')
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
                mw_key.configure(state='disabled', disabledbackground='#eeebe3')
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
        self.label(ai, 'DeepSeek API Key（留空保留已保存值）', anchor='w').pack(fill='x')
        key = tk.Entry(ai, show='•', bg=SHEET, relief='flat', bd=0, highlightthickness=1, highlightbackground=RULE, highlightcolor=WINE, insertbackground=WINE)
        key.pack(fill='x', ipady=7, pady=(6, 6))
        self.label(ai, '已保存 Key' if config.get('key') else '尚未设置 Key', anchor='w', fg=OLIVE).pack(fill='x')
        self.label(ai, '模型名称', anchor='w').pack(fill='x', pady=(12, 4))
        model = tk.Entry(ai, bg=SHEET, relief='flat', bd=0, highlightthickness=1, highlightbackground=RULE, highlightcolor=WINE)
        model.insert(0, config.get('model', 'deepseek-flash'))
        model.pack(fill='x', ipady=5)
        self.label(ai, '仅点击“AI 语境解释”时才向 DeepSeek 发送单词和原句。', justify='left', anchor='w', wraplength=390, font=('Microsoft YaHei UI', 9), fg=MUTED).pack(fill='x', pady=12)
        self.label(wrap, '密钥以明文保存在本机，请勿分享 settings.json。', font=('Microsoft YaHei UI', 9), fg=MUTED, anchor='w').pack(fill='x', pady=(10, 0))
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
            value['academic']=list(academic.MODES)[discipline.current()]
            if entered_key:
                value.setdefault('keys', {})[selected_dict] = entered_key
            value.setdefault('desktop', {})['hotkey'] = chosen
            value.setdefault('deepseek', {})['model'] = model.get().strip()
            if key.get().strip():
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
            self.status.set('已选择离线词库。' if selected_dict == 'offline' else
                            '设置已保存。' if value.get('keys', {}).get(selected_dict) else '未配置韦氏密钥，将使用离线词库。')
            if not self.word.get():
                self.source.configure(text=self.preferred_source())
            mw_key.delete(0, 'end')
            key.delete(0, 'end')
            win.destroy()
            if smart.get():
                self.start_badge()
            else:
                self.stop_badge()
            if changed and self.last_result and self.word.get().strip():
                self.lookup()
        self.button(wrap, '保存设置', save, True).pack(side='right', pady=6)
        self.button(wrap, '取消', win.destroy).pack(side='right', padx=8, pady=6)
        win.bind('<Escape>', lambda event: win.destroy())
        win.update_idletasks()
        win.minsize(win.winfo_reqwidth(), win.winfo_reqheight())

    def quit(self):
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
    mutex = kernel.CreateMutexW(None, False, 'Local\\PaperWordsDesktopV1')
    duplicate = ctypes.get_last_error() == 183
    event = kernel.CreateEventW(None, False, False, 'Local\\PaperWordsShowV1')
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
