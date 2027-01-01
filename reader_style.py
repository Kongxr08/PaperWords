"""User-controlled reading typography, speech and non-blocking card dismissal."""
import ctypes
from pathlib import Path
import re
import subprocess
import tkinter as tk
from tkinter import ttk

import answer_style
from reading_panel import PAPER, OLIVE

CHOICES = (
    ('text_size','正文字号', ('标准','较大','大'), (100,110,120)),
    ('line_gap','行间距', ('紧凑','标准','宽松'), (0,2,4)),
    ('opacity','卡片不透明度', ('100%','96%','92%','88%'), (100,96,92,88)),
    ('dismiss_ms','移出后收起', ('不自动收起','1 秒','2 秒','4 秒'), (0,1000,2000,4000)),
)
DEFAULTS = dict(text_size=100,line_gap=2,opacity=100,dismiss_ms=0)


def values(prefs):
    options={key:prefs[key] if prefs.get(key) in opts else DEFAULTS[key]
             for key,_,_,opts in CHOICES}
    if 'opacity' not in prefs and prefs.get('glass'):
        options['opacity']=96
    return options


def font_scale(prefs, dpi):
    factor=max(1,min(1.24,1+(dpi/96-1)*.45))
    return min(1.4,round(factor*values(prefs)['text_size']/100,2))


def dpi_of(root):
    try:
        user=ctypes.windll.user32
        return user.GetDpiForWindow(ctypes.c_void_p(root.winfo_id())) or 96
    except (OSError, AttributeError, tk.TclError):
        return 96


def options(app, panel, prefs):
    initial=values(prefs)
    fields={}
    for key,caption,labels,opts in CHOICES:
        row=tk.Frame(panel,bg=PAPER)
        row.pack(fill='x',pady=3)
        app.label(row,caption,fg=OLIVE,font=('Microsoft YaHei UI',-14)).pack(side='left')
        widget=ttk.Combobox(row,width=15,values=labels,state='readonly')
        widget.current(opts.index(initial[key]))
        widget.pack(side='right')
        fields[key]=(widget,opts)
    return lambda:{key:opts[widget.current()] for key,(widget,opts) in fields.items()}


def style(app,prefs):
    opts=values(prefs)
    app.reader_options=opts
    app.reader_scale=font_scale(opts,dpi_of(app.root))
    app.line_gap=opts['line_gap']
    app.opacity=opts['opacity']/100
    app.dismiss_ms=opts['dismiss_ms']
    if not hasattr(app,'output'):
        return
    scale=app.reader_scale
    for tag,size,weight in [('body',20,''),('example',17,'italic'),('pron',16,'')]:
        app.output.tag_configure(tag,font=('Georgia',-round(size*scale),weight),
                                  spacing2=3+app.line_gap,spacing3=6+app.line_gap*2)
    answer_style.configure(app,app.output)
    answer_style.caption(app)
    app.context.configure(font=('Georgia',-round(17*scale)),spacing2=3+app.line_gap)
    app.context.tag_configure('match',font=('Georgia',-round(17*scale),'bold'))
    app.schedule_examples()


def sizes(app,details,pixels):
    scale=app.reader_scale
    w=(454 if details else 392)+round(148*(scale-1))
    extra=round(42*(scale-1))
    if details:
        return w, min(560+extra,max(306+extra,pixels+130+extra))
    return w, min(364+extra,max(203+extra,pixels+83+extra))


def pronounce(word,check=False):
    word=' '.join(word.split())
    if not re.search('[a-zA-Z]',word) or len(word)>100:
        return '请先选择一个英文单词或短语。'
    try:
        command=[str(Path(__file__).with_name('Speak.exe'))]
        if check:
            command.append('--check')
        result=subprocess.run(command,
            input=(word+'\n').encode('utf8'),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,timeout=18)
        if result.returncode==0:
            return ''
        if result.returncode==3:
            return '请先在 Windows 中安装英语语音包。'
    except (OSError, subprocess.TimeoutExpired):
        pass
    return '未检测到可用英语语音，请检查 Windows 语音包。' if check else '本机朗读不可用，请检查音频设备或英语语音包。'


class Dismiss:
    """Do not start the timer until the pointer actually visits the card."""
    def __init__(self,app):
        self.app=app
        self.entered=False
        self.job=None
        app.root.bind('<Enter>',self.enter,add='+')
        app.root.bind('<Leave>',self.leave,add='+')

    def cancel(self):
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job=None

    def reset(self):
        self.cancel()
        self.entered=False

    def enter(self,event=None):
        if self.app.compact:
            self.entered=True
        self.cancel()

    def leave(self,event=None):
        app=self.app
        self.cancel()
        if app.compact and self.entered and not app.pinned and app.dismiss_ms:
            self.job=app.root.after(app.dismiss_ms,self.check)

    def check(self):
        self.job=None
        app=self.app
        r=app.root
        if not app.compact or app.pinned or not app.dismiss_ms or not r.winfo_ismapped() or r.grab_current():
            return
        x,y=r.winfo_pointerxy()
        if r.winfo_rootx()-10<=x<=r.winfo_rootx()+r.winfo_width()+10 and (
                r.winfo_rooty()-38<=y<=r.winfo_rooty()+r.winfo_height()+10):
            return
        if app.ai_busy or app.pending or app.speaking:
            self.leave()
            return
        app.hide()
