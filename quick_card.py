"""The first level of the native B reader. Rendering here never fetches data."""
import re
import tkinter as tk
from tkinter import ttk

import appearance
import answer_style
from reading_panel import PAPER, INK, OLIVE, WINE, RULE


def _metadata(detail):
    """Split the dictionary's part, pronunciation and optional usage label."""
    fields = [item.strip() for item in detail.split('    ') if item.strip()]
    pronunciation = next((item for item in fields if
                          re.search(r'[/ˈˌəɪʊæɑɔʃθðŋʒɜ]',item)), '')
    if pronunciation:
        fields.remove(pronunciation)
    return pronunciation, '  ·  '.join(fields)


def type_size(app, size):
    return -round(size * getattr(app,'reader_scale',1.0))


def reading_actions(app, row):
    speak=app.action(row,'朗读',getattr(app,'speak_word',None),color=OLIVE,size=13)
    pin=app.action(row,'固定',getattr(app,'toggle_pin',None),color=OLIVE,size=13)
    if hasattr(app,'speak_word'):
        speak.pack(side='left',padx=(0,11))
    if hasattr(app,'toggle_pin'):
        pin.pack(side='left',padx=(0,11))
    return speak,pin


def pin_state(app, button):
    on=getattr(app,'pinned',False)
    button.configure(text='已固定' if on else '固定',fg=appearance.color(app,WINE if on else OLIVE))


def bind_actions(widget, speak, pin):
    def invoke(button):
        button.invoke()
        return 'break'
    widget.bind('<Alt-s>',lambda e:invoke(speak))
    widget.bind('<Alt-p>',lambda e:invoke(pin))


def _extra_action(app):
    # Keep the middle slot free for one contextual action, even at the minimum width.
    pending=bool(getattr(app,'wps',None) and app.wps.pending)
    choice=app.card_wps if pending else app.card_back if app.original_word else app.card_note
    for item in (app.card_wps,app.card_back,app.card_note):
        if item is choice:
            if not item.winfo_manager():
                item.pack(side='left')
        else:
            item.pack_forget()


def refresh(app):
    """Apply preference changes without interrupting text selection or generation."""
    card=app.short
    gap=getattr(app,'line_gap',0)
    card.configure(font=('Georgia',type_size(app,18)),spacing2=4+gap,spacing3=3+gap)
    for tag,size in [('lead',39),('phrase',28)]:
        card.tag_configure(tag,font=('Baskerville Old Face',type_size(app,size)))
    card.tag_configure('pron',font=('Georgia',type_size(app,16)))
    card.tag_configure('detail',font=('Georgia',type_size(app,15),'italic'))
    answer_style.configure(app,card,compact=True)
    pin_state(app,app.card_pin)
    _extra_action(app)
    if hasattr(app,'detail'):
        app.detail.refresh()
    if hasattr(app,'fit_card'):
        app.fit_card()


def build_card(app):
    wrap=app.card=tk.Frame(app.root,bg=PAPER,padx=20,pady=10)
    tk.Frame(wrap,height=2,bg=WINE).pack(fill='x',pady=(2,2))
    tk.Frame(wrap,height=1,bg=WINE).pack(fill='x')
    controls=tk.Frame(wrap,bg=PAPER)
    controls.pack(side='bottom',fill='x',pady=(4,0))
    app.action(controls,'看语境',app.show_context,'arrow',WINE,13,True,True).pack(side='right')
    app.card_speak,app.card_pin=reading_actions(app,controls)
    app.card_back=app.action(controls,'仅查原词',app.revert_term,color=WINE,size=12)
    app.card_wps=app.action(controls,'关联 WPS',lambda:app.wps.open(),color=WINE,size=12)
    app.card_note=app.label(controls,'',fg=OLIVE,font=('Microsoft YaHei UI',-12),padx=0)
    tk.Frame(wrap,height=1,bg=RULE).pack(side='bottom',fill='x')

    body=tk.Frame(wrap,bg=PAPER)
    body.pack(fill='both',expand=True,pady=(7,5))
    t=app.short=tk.Text(body,bg=PAPER,fg=INK,width=1,height=1,bd=0,highlightthickness=0,
                        relief='flat',wrap='word',selectbackground='#e5d6d7',
                        selectforeground=INK,takefocus=True)
    t.pack(fill='both',expand=True)
    bar=ttk.Scrollbar(body,command=t.yview)
    star=app.card_star=app.action(body,'☆ 收藏',app.save_word,color=OLIVE,size=13)
    def scroll(first,last):
        bar.set(first,last)
        if float(first)<=0:
            if not star.winfo_manager():
                star.place(in_=t,relx=1,anchor='ne',y=1)
        else:
            # Scrolling the entry must never cover the next line with the star.
            star.place_forget()
        if float(first)<=0 and float(last)>=1:
            bar.pack_forget()
        elif not bar.winfo_manager():
            bar.pack(side='right',fill='y',padx=(6,0),before=t)
    t.configure(yscrollcommand=scroll)
    for tag in ('lead','phrase'):
        t.tag_configure(tag,foreground=WINE,rmargin=74,spacing3=4)
    t.tag_configure('pron',foreground=INK,spacing3=10)
    t.tag_configure('detail',foreground=OLIVE,spacing3=10)
    t.tag_raise('sel')
    t.configure(state='disabled')
    bind_actions(t,app.card_speak,app.card_pin)
    t.bind('<Return>',lambda e:app.show_context())
    t.bind('<Double-Button-1>',lambda e:app.show_context())
    refresh(app)


def card_text(app,word,detail,gloss,source='PaperWords'):
    t=app.short
    t.configure(state='normal')
    t.delete('1.0','end')
    head='lead' if len(word)*getattr(app,'reader_scale',1.0)<14 else 'phrase'
    t.insert('end',word+'\n',head)
    pronunciation,usage=_metadata(detail)
    if pronunciation:
        t.insert('end',pronunciation+('    ' if usage else '\n'),'pron')
    if usage:
        t.insert('end',usage+'\n','detail')
    if 'AI 生成' in source:
        answer_style.insert(t,gloss,word)
    else:
        t.insert('end',gloss)
    t.configure(state='disabled')
    t.yview_moveto(0)
    note='核对 OCR' if app.ocr else '核对原句' if app.review else ''
    if not note and ('DeepSeek' in source or 'AI 生成' in source):
        note='AI 生成'
    app.card_note.configure(text=note)
    _extra_action(app)
    app.fit_card()
