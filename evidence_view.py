"""Sentence-level evidence links in the main B window."""
import tkinter as tk

import appearance
import evidence
import paper_view
import reader_agent
from reading_panel import OLIVE


KINDS = {
    'quote': ('原文依据', '#356147'),
    'inference': ('AI 解读', '#8b611f'),
    'insufficient': ('证据不足', '#983d44'),
}


def reset(app):
    for tag in getattr(app,'claim_tags',()):
        app.output.tag_delete(tag)
    for callback in getattr(app,'claim_callbacks',()):
        app.output.deletecommand(callback)
    app.claim_tags=[]
    app.claim_callbacks=[]


def follow(app,version,refs,event=None):
    if not refs:
        return
    if len(refs)==1 or not event or app.paper_version!=version:
        paper_view.source_page(app,refs[0],version)
        return
    menu=tk.Menu(app.root,tearoff=False)
    for n,hit in enumerate(refs,1):
        menu.add_command(label=f"{n}    {hit['source']}",
                         command=lambda h=hit:paper_view.source_page(app,h,version))
    appearance.paint(app,menu)
    try:
        menu.tk_popup(event.x_root,event.y_root)
    finally:
        menu.grab_release()
        menu.destroy()


def enter(event):
    event.widget.configure(cursor='hand2')


def leave(event):
    event.widget.configure(cursor='xterm')


def blocks(app,result,version,hits):
    """Labels come from local checks, never directly from a generated prefix."""
    text=result['text']
    output=app.output
    scale=app.reader_scale
    if not hasattr(app,'claim_tags'):
        reset(app)
    parts=[]
    for row in evidence.analyze(text,hits):
        kind=row['kind']
        label,colour=KINDS[kind]
        label_tag='proof_'+kind
        output.tag_configure(label_tag,foreground=appearance.color(app,colour),
            font=('Microsoft YaHei UI',-13,'bold'),spacing1=8,spacing3=4)
        refs=[hits[n] for n in row['indices'] if 0<=n<len(hits)]
        parts.append((label+'\n',label_tag))
        tag='answer'
        if refs:
            tag='claim_'+str(len(app.claim_tags))
            app.claim_tags.append(tag)
            output.tag_configure(tag,font=('Georgia',-round(18*scale)),
                                 spacing2=3+app.line_gap,spacing3=4)
        parts.append((row['text']+'\n',tag))
        if refs:
            label_id=tag+'_source'
            app.claim_tags.append(label_id)
            output.tag_configure(label_id,font=('Microsoft YaHei UI',-13),
                                 foreground=appearance.color(app,OLIVE),underline=True,spacing3=6)
            for name in (tag,label_id):
                app.claim_callbacks.extend((
                    output.tag_bind(name,'<Enter>',enter),
                    output.tag_bind(name,'<Leave>',leave),
                    output.tag_bind(name,'<Button-1>',lambda e,links=refs:follow(app,version,links,e))))
            parts.append(('   /   '.join(dict.fromkeys(r['source'] for r in refs))+'  ↗\n',label_id))
        if row['warning']:
            parts.append((row['warning']+'\n','meta'))
    if not parts:
        parts=[(text+'\n','answer')]
    warning=result.get('citation_warning') or reader_agent.citation_warning(text,hits)
    if warning:
        parts.append((warning+'\n','sense'))
    parts.append(('页段与数字仅作本地比对，请点击带出处的句子核对原意。\n','meta'))
    return parts
