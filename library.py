"""Local, user-selected paper text and editable reading notes. No network access."""
from datetime import datetime, timezone
from pathlib import Path
import threading

import server

_PDF_LOCK = threading.Lock()  # PDFium can process only one document at a time.
MAX_CHARS = 2_000_000


def load_document(path):
    path = Path(path)
    if path.suffix.lower() not in ('.pdf', '.txt'):
        raise ValueError('请选择 PDF 或 UTF-8 文本。')
    try:
        if path.stat().st_size > 100 * 1024**2:
            raise ValueError('文件超过 100 MB，请选择章节或粘贴节选。')
        if path.suffix.lower() == '.txt':
            with path.open(encoding='utf-8-sig') as f:
                text = f.read(MAX_CHARS + 1)
        else:
            with _PDF_LOCK:
                text = _pdf_text(path)
    except (UnicodeError, OSError):
        raise ValueError('无法读取文件，请检查文件权限或文本编码。') from None
    return checked_text(text)


def checked_text(text):
    if len(text) > MAX_CHARS:
        raise ValueError('文本超过 200 万字符，请选取一部分。')
    if not text.strip():
        raise ValueError('没有可检索的文字。扫描件请先识别文字。')
    return text.replace('\0', ' ')


def _pdf_text(path):
    import pypdfium2 as pdf
    pages, size = [], 0
    try:
        doc = pdf.PdfDocument(path)
        try:
            if len(doc) > 500:
                raise ValueError('PDF 超过 500 页，请选择章节或粘贴节选。')
            for i in range(len(doc)):
                page = doc[i]
                try:
                    layer = page.get_textpage()
                    try:
                        text = layer.get_text_bounded().replace('\r\n','\n').replace('\f','\n')
                    finally:
                        layer.close()
                finally:
                    page.close()
                size += len(text)
                if size > MAX_CHARS:
                    raise ValueError('PDF 文字过多，请选择章节或粘贴节选。')
                pages.append(text)
        finally:
            doc.close()
    except pdf.PdfiumError:
        raise ValueError('PDF 无法解析，可能已加密。可粘贴可读的文字片段。') from None
    return '\f'.join(pages)


def _table(db):
    db.execute('''CREATE TABLE IF NOT EXISTS reading_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, word TEXT NOT NULL, context TEXT NOT NULL,
        note TEXT NOT NULL, saved_at TEXT NOT NULL)''')


def save_note(word, context, note):
    word, context, note = word.strip(), context.strip(), note.strip()
    if not word or len(word)>100 or len(context)>1500 or not note or len(note)>8000:
        raise ValueError('标题 1–100 字，原句最多 1500 字，笔记 1–8000 字。')
    with server.database() as db:
        _table(db)
        return db.execute('INSERT INTO reading_notes(word,context,note,saved_at) VALUES (?,?,?,?)',
                          (word, context, note, datetime.now(timezone.utc).isoformat())).lastrowid


def notes():
    with server.database() as db:
        _table(db)
        return [dict(zip(('id','word','context','note','saved'), row)) for row in
                db.execute('SELECT id,word,context,note,saved_at FROM reading_notes ORDER BY id DESC')]


def delete_note(ident):
    with server.database() as db:
        _table(db)
        db.execute('DELETE FROM reading_notes WHERE id=?', (ident,))


def entries():
    return [*notes(), *({**row, 'note': ''} for row in server.favorites())]
