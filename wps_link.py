"""WPS PDF identity, user-confirmed local links, and local sentence matching."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
from functools import lru_cache
import ntpath
import os
from pathlib import Path
import re
import stat
import subprocess
import base64

import paper_index
import server


_WPS = {'wps.exe','wpspdf.exe','wpsoffice.exe'}
_TITLE = re.compile(r'^\s*\*?\s*(.+\.pdf)\s*\*?\s*(?:[-–—|]\s*WPS(?:\b|[\u4e00-\u9fff]).*)?$', re.I)


def _title(title):
    """No I/O. A filename in a caption is not a verified location."""
    match = _TITLE.fullmatch(title)
    if not match:
        return None
    value = match[1].strip()
    path = ntpath.normpath(value) if re.match(r'^[A-Za-z]:[\\/]',value) else ''
    name = ntpath.basename(value)
    if (not name or name.lower()=='.pdf' or re.search(r'[<>:"\\|?*\x00-\x1f]',name)
            or ('/' in value and not path) or (not path and '\\' in value)):
        return None
    return name,path


@lru_cache(maxsize=1)
def _api():
    user = ctypes.WinDLL('user32',use_last_error=True)
    kernel = ctypes.WinDLL('kernel32',use_last_error=True)
    hw,number,handle = wintypes.HWND,wintypes.DWORD,wintypes.HANDLE
    for fn,ret,args in [
        (user.GetForegroundWindow,hw,[]),
        (user.GetWindowThreadProcessId,number,[hw,ctypes.POINTER(number)]),
        (user.GetWindowTextW,ctypes.c_int,[hw,wintypes.LPWSTR,ctypes.c_int]),
        (user.IsWindowVisible,wintypes.BOOL,[hw]),
        (user.EnumChildWindows,wintypes.BOOL,[hw,_child_proc(),wintypes.LPARAM]),
        (kernel.OpenProcess,handle,[number,wintypes.BOOL,number]),
        (kernel.QueryFullProcessImageNameW,wintypes.BOOL,
         [handle,number,wintypes.LPWSTR,ctypes.POINTER(number)]),
        (kernel.CloseHandle,wintypes.BOOL,[handle]),
        (kernel.GetDriveTypeW,wintypes.UINT,[wintypes.LPCWSTR]),
    ]:
        fn.argtypes,fn.restype=args,ret
    return user,kernel


@lru_cache(maxsize=1)
def _child_proc():
    return ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)


def _pdf_view(user,window,pid,name):
    """Identify the visible PDF view in an already verified WPS parent."""
    views=[]
    expected=name.lower()+' - wps pdf'
    title=ctypes.create_unicode_buffer(2048)
    owner=wintypes.DWORD()

    @_child_proc()
    def visit(child,_):
        if (user.IsWindowVisible(child)
                and user.GetWindowThreadProcessId(child,ctypes.byref(owner))
                and owner.value==pid and user.GetWindowTextW(child,title,len(title))
                and title.value.lower()==expected):
            views.append(child)
        return True

    user.EnumChildWindows(window,visit,0)
    return views[0] if len(views)==1 else None


def active_pdf(hwnd=None):
    """Inspect only the foreground window or the supplied selection owner."""
    if os.name!='nt':
        return None
    try:
        user,kernel=_api()
        window=user.GetForegroundWindow() if hwnd is None else int(hwnd)
        pid=wintypes.DWORD()
        if not window or not user.GetWindowThreadProcessId(window,ctypes.byref(pid)):
            return None
        handle=kernel.OpenProcess(0x1000,False,pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            exe=ctypes.create_unicode_buffer(1024)
            size=wintypes.DWORD(len(exe))
            if not kernel.QueryFullProcessImageNameW(handle,0,exe,ctypes.byref(size)):
                return None
            if ntpath.basename(exe.value).lower() not in _WPS:
                return None
        finally:
            kernel.CloseHandle(handle)
        title=ctypes.create_unicode_buffer(2048)
        n=user.GetWindowTextW(window,title,len(title))
        if n<=0 or n==len(title)-1:
            return None
        identity=_title(title.value)
        if not identity or (hwnd is None and user.GetForegroundWindow()!=window):
            return None
        owner=wintypes.DWORD()
        if not user.GetWindowThreadProcessId(window,ctypes.byref(owner)) or pid.value!=owner.value:
            return None
        name,path=identity
        doc=dict(name=name,path=path,hwnd=window,pid=pid.value)
        if not path:
            view=_pdf_view(user,window,pid.value,name)
            if view:
                doc['view']=view
        return doc
    except (OSError,ValueError,TypeError,OverflowError,AttributeError,ctypes.ArgumentError):
        return None


def enrich(doc):
    """Worker-only. Try the selected tab's own accessibility metadata once."""
    if not doc or active_pdf()!=doc:
        return None
    if doc['path']:
        return doc.copy()
    found=''
    try:
        helper=Path(__file__).with_name('SmartSelect.exe')
        result=subprocess.run([str(helper),'--wps-path',str(doc['hwnd'])],timeout=2,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode==0 and 0<len(result.stdout)<8192:
            raw=base64.b64decode(result.stdout.strip(),validate=True).decode('utf8')
            identity=_title(raw)
            if identity and identity[0].lower()==doc['name'].lower():
                found=identity[1]
    except (ValueError,OSError,subprocess.SubprocessError):
        pass
    return dict(doc,path=found) if active_pdf()==doc else None


def _canonical(path):
    # Do not resolve relative paths against the process working directory.
    raw=os.fspath(path)
    if (not raw or not os.path.isabs(raw) or '\x00' in raw
            or not raw.lower().endswith('.pdf') or '..' in Path(raw).parts):
        raise ValueError('请选择本机的 PDF 文件。')
    if os.name=='nt' and (not re.match(r'^[A-Za-z]:[\\/]',raw)
                          or ':' in raw[2:] or Path(raw).is_reserved()):
        raise ValueError('仅支持本地磁盘上的 PDF。')
    return os.path.normpath(raw)


def _stamp(filename):
    path=Path(filename)
    if os.name=='nt' and _api()[1].GetDriveTypeW(path.anchor) not in (2,3):
        raise ValueError('请将 PDF 保存到本地磁盘，再确认关联。')
    # A junction replacing an approved folder must not redirect automatic reads.
    for parent in [*reversed(path.parents),path]:
        item=parent.lstat()
        if (stat.S_ISLNK(item.st_mode) or
                getattr(item,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError('请选择本地 PDF 原文件，不能使用链接或重定向路径。')
    if not stat.S_ISREG(item.st_mode) or not 0<item.st_size<=100*1024**2:
        raise ValueError('需要不超过 100 MB 的非空 PDF。')
    return f'{item.st_dev}:{item.st_ino}:{item.st_size}:{item.st_mtime_ns}'


@contextmanager
def _connection():
    with server.database() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS wps_links(
            key TEXT PRIMARY KEY, path TEXT NOT NULL, name TEXT NOT NULL,
            name_key TEXT NOT NULL, stamp TEXT NOT NULL, page INTEGER NOT NULL DEFAULT 0,
            word TEXT NOT NULL DEFAULT '', question TEXT NOT NULL DEFAULT '',
            updated TEXT NOT NULL)''')
        yield db


def _find(db,where='',args=()):
    rows=db.execute('SELECT path,name,stamp,page,word,question,updated FROM wps_links '+where,args)
    return [dict(zip(('path','name','stamp','page','word','question','updated'),row)) for row in rows]


def recent(limit=12):
    with _connection() as db:
        return _find(db,'ORDER BY updated DESC LIMIT ?', (max(0,min(int(limit),200)),))


def resolve(doc):
    """Only an exact approved local path with unmodified identity may auto-load."""
    def result(status,record=None,items=()):
        return dict(status=status,record=record,candidates=list(items))
    if not doc or not doc.get('name'):
        return result('new')
    with _connection() as db:
        candidates=_find(db,'WHERE name_key=? ORDER BY updated DESC',(doc['name'].lower(),))
    if not candidates:
        return result('new')
    if not doc.get('path'):
        if len(candidates)>1:
            return result('ambiguous',items=candidates)
        return result('confirm',candidates[0],candidates)
    try:
        path=_canonical(doc['path'])
    except ValueError:
        return result('new')
    for entry in candidates:
        if os.path.normcase(entry['path'])!=os.path.normcase(path):
            continue
        try:
            status='linked' if _stamp(path)==entry['stamp'] else 'changed'
        except (ValueError,OSError):
            status='missing'
        return result(status,entry,[entry])
    return result('new')


def confirm(doc,path):
    """Called only after explicit approval. Revision changes discard old offsets."""
    path=_canonical(path)
    name=Path(path).name
    key=os.path.normcase(path)
    if (not doc or name.lower()!=doc.get('name','').lower() or
            doc.get('path') and os.path.normcase(_canonical(doc['path']))!=key):
        raise ValueError('文件与当前 WPS 文档不符，请重新选择。')
    try:
        stamp=_stamp(path)
    except OSError:
        raise ValueError('无法读取本地 PDF，请确认文件位置。') from None
    with _connection() as db:
        db.execute('''INSERT INTO wps_links(key,path,name,name_key,stamp,updated)
            VALUES (?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET
            page=CASE WHEN stamp=excluded.stamp THEN page ELSE 0 END,
            word=CASE WHEN stamp=excluded.stamp THEN word ELSE '' END,
            question=CASE WHEN stamp=excluded.stamp THEN question ELSE '' END,
            stamp=excluded.stamp,updated=excluded.updated''',
            (key,path,name,name.lower(),stamp,datetime.now(timezone.utc).isoformat()))
        return _find(db,'WHERE key=?',(key,))[0]


def remember(path,*,page=None,word=None,question=None):
    """Save a cursor only for a confirmed link. Never retain the paper or answer."""
    key=os.path.normcase(_canonical(path))
    page=min(500,max(0,int(page))) if page is not None else None
    word=' '.join(word.split())[:100] if word is not None else None
    question=' '.join(question.split())[:400] if question is not None else None
    with _connection() as db:
        db.execute('''UPDATE wps_links SET page=COALESCE(?,page),word=COALESCE(?,word),
                   question=COALESCE(?,question),updated=? WHERE key=?''',
                   (page,word,question,datetime.now(timezone.utc).isoformat(),key))
        rows=_find(db,'WHERE key=?',(key,))
        return rows[0] if rows else None


def forget(path):
    key=os.path.normcase(_canonical(path))
    with _connection() as db:
        return bool(db.execute('DELETE FROM wps_links WHERE key=?',(key,)).rowcount)


_BREAK = re.compile(r'(?<=[.!?])\s+(?=[A-Z0-9“"])')
_ABBR = re.compile(r'\b(?:e\.g|i\.e|et al|fig|eq|ref|dr|vs|prof|no)\.$',re.I)
_TOKEN = re.compile(r'[a-z0-9]+',re.I)


def _paragraphs(index):
    """Reassemble the length-bounded fragments of each PDF paragraph."""
    rows=[]
    for row in index._rows:
        if row.role=='引用':
            continue
        if rows and (row.page,row.paragraph)==(rows[-1][0].page,rows[-1][0].paragraph):
            rows[-1][1].append(row.text)
        else:
            rows.append((row,[row.text]))
    return [(first,' '.join(parts)) for first,parts in rows]


def _sentences(para):
    start=0
    for gap in _BREAK.finditer(para):
        if not _ABBR.search(para[max(start,gap.start()-14):gap.start()]):
            yield para[start:gap.start()]
            start=gap.end()
    yield para[start:]


def _overlap(prefix, suffix, before, after):
    """Measure support immediately adjacent to the selection, not topic similarity."""
    def same(a,b):
        for i,(x,y) in enumerate(zip(a,b)):
            if x!=y:
                return i
        return min(len(a),len(b))
    left=_TOKEN.findall(before[-180:].lower())[::-1]
    right=_TOKEN.findall(after[:180].lower())
    return same(prefix,left)+same(suffix,right)


def locate(index,word,context='',*,page=0):
    """Return one supported source location, or None if the selection is ambiguous.

    The caller shows neighboring passages locally. Do not add them to a model
    request, or treat an inferred sentence as an approved user selection.
    """
    if not index or not word or len(word)>1500:
        return None
    needle=paper_index._normal(word).strip()
    if not re.search('[a-zA-Z]',needle):
        return None
    pattern=re.compile(r'(?<![a-z0-9])'+re.escape(needle)+r'(?![a-z0-9])',re.I)
    clue=paper_index._normal((context or '')[:3000].lstrip('\x01').replace('\x00',needle))
    anchors=[]
    for found in pattern.finditer(clue):
        left=_TOKEN.findall(clue[:found.start()].lower())[::-1][:12]
        right=_TOKEN.findall(clue[found.end():].lower())[:12]
        if left or right:
            anchors.append((left,right))
        if len(anchors)>=4:
            break
    paragraphs=_paragraphs(index)
    best=None
    rank=None
    tie=False
    for i,(row,para) in enumerate(paragraphs):
        if not pattern.search(para):
            continue
        for sentence in _sentences(para):
            score=-1
            offset=0
            for match in pattern.finditer(sentence):
                support=max((_overlap(l,r,sentence[max(0,match.start()-180):match.start()],
                    sentence[match.end():match.end()+180]) for l,r in anchors),default=0)
                if support>score:
                    score,offset=support,match.start()
                if not anchors:
                    break
            if score<0 or (anchors and not score):
                continue
            current=(score,row.page==page)
            if rank is None or current>rank:
                rank=current
                best=i,sentence,offset
                tie=False
            elif current==rank:
                tie=True
                if not anchors and not page:
                    return None
    if not best or tie:
        return None
    i,sentence,offset=best
    row,para=paragraphs[i]
    # Long OCR fragments with no sentence breaks must not overflow the editor.
    if len(sentence)>1500:
        return None
    before=paragraphs[i-1][1] if i else ''
    after=paragraphs[i+1][1] if i+1<len(paragraphs) else ''
    hit=row.hit(sentence,'原词',offset)
    hit.update(sentence=sentence,before=before[-600:],after=after[:600])
    return hit
