"""Reversible book colours and non-blocking accents for the native reader."""
import ctypes
import struct
import sys
import tkinter as tk
from tkinter import ttk
import zlib


# Keep the light palette as the source of truth for existing B-layout widgets.
_NIGHT = {
    '#356147': '#a7cfa9',
    '#8b611f': '#edc67f',
    '#983d44': '#ffa9a0',
    '#f6f4ef': '#152721',  # paper
    '#fffefa': '#1f362e',  # inset sheets
    '#282823': '#f4eddb',  # ink
    '#693c46': '#eac487',  # titles, rules and active text
    '#626b57': '#b7cda8',  # examples
    '#817c70': '#a3b3a6',
    '#615d53': '#c3c9ba',
    '#dedbd2': '#455f53',
    '#d0c8ba': '#51685c',
    '#e5d6d7': '#683447',  # selection
    '#ece8df': '#2c443a',
    '#e3ddd2': '#395748',
    '#eeebe3': '#1b3029',
    '#ac9a9b': '#b7a09f',
    '#798965': '#83976e',  # briar stems and leaves
    '#87986e': '#96ae7d',
    '#abb68d': '#b9cda1',
}
_SURFACES = {'#693c46': '#7d3448', '#57313b': '#953d55'}
_DAY = {night: day for palette in (_NIGHT, _SURFACES) for day, night in palette.items()}
_CLASSIC = {'background', 'foreground', 'activebackground', 'activeforeground',
            'disabledbackground', 'disabledforeground', 'selectbackground',
            'selectforeground', 'highlightbackground', 'highlightcolor',
            'insertbackground', 'selectcolor', 'readonlybackground'}


def color(companion, value, *, surface=False):
    """Translate dynamic hover, focus and saved-state changes into the current palette."""
    if not getattr(companion, 'dark', False):
        return _DAY.get(value, value)
    if surface and value in _SURFACES:
        return _SURFACES[value]
    return _NIGHT.get(value, value)


def _icon(root, original, tint):
    """Tint only the small action icons, preserving antialiasing and alpha."""
    width, height = original.width(), original.height()
    # Tk 8.6 exposes colour but only boolean transparency. Composite onto black
    # and white to recover the exact alpha without loading an image library.
    def composite(bg):
        image = tk.PhotoImage(master=root, width=width, height=height)
        image.put(bg, to=(0, 0, width, height))
        root.tk.call(str(image), 'copy', str(original))
        data = root.tk.call(str(image), 'data', '-format', 'ppm')
        return data.split(b'\n', 3)[3][::3]

    rgb = bytes.fromhex(tint[1:])
    rows = bytearray()
    for i, (low, high) in enumerate(zip(composite('black'), composite('white'))):
        if i % width == 0:
            rows.append(0)
        rows.extend(rgb)
        rows.append(255 - high + low)

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    header = struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)
    png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
           chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
    return tk.PhotoImage(master=root, data=png, format='png')


def _styles(c):
    style = ttk.Style(c.root)
    paper, sheet, ink, wine, olive, rule, hover = (
        color(c, x) for x in ('#f6f4ef', '#fffefa', '#282823', '#693c46', '#626b57', '#dedbd2', '#ece8df'))
    style.configure('Vertical.TScrollbar', background=rule if c.dark else '#dad5c9',
                    troughcolor=paper, bordercolor=paper, lightcolor=paper, darkcolor=paper,
                    arrowcolor=olive, borderwidth=0, arrowsize=10)
    style.map('Vertical.TScrollbar', background=[('active', olive)])
    style.configure('TNotebook', background=paper, bordercolor=rule, lightcolor=paper, darkcolor=paper)
    style.configure('TNotebook.Tab', bordercolor=rule, darkcolor=rule, focuscolor=wine)
    style.map('TNotebook.Tab', background=[('selected', paper), ('active', hover), ('!selected', sheet)],
              foreground=[('selected', wine), ('!selected', ink)], lightcolor=[('selected', wine), ('!selected', rule)])
    style.configure('TCombobox', fieldbackground=sheet, background=hover, foreground=ink,
                    bordercolor=rule, lightcolor=rule, darkcolor=rule, arrowcolor=olive)
    style.map('TCombobox', background=[('active', rule)], fieldbackground=[('readonly', sheet)],
              foreground=[('readonly', ink)], selectbackground=[('readonly', sheet)],
              selectforeground=[('readonly', ink)], bordercolor=[('focus', olive)])
    for option, value in [('background', sheet), ('foreground', ink), ('selectBackground', hover),
                          ('selectForeground', wine)]:
        c.root.option_add('*TCombobox*Listbox.' + option, value)


def _classic(c, w):
    keys = set(w.keys())
    saved = getattr(w, '_day_colours', {})
    changed = {}
    for key in keys & _CLASSIC:
        current = str(w.cget(key))
        if not c.dark:
            before, night = saved.get(key, (None, None))
            target = before if current == night else color(c, current)
        else:
            surface = isinstance(w, (tk.Button, tk.Menu)) and key.endswith('background')
            target = color(c, current, surface=surface)
            if current.startswith('System'):
                fallback = {'selectbackground': '#e5d6d7', 'activebackground': '#ece8df',
                            'disabledforeground': '#817c70', 'insertbackground': '#693c46',
                            'highlightcolor': '#626b57'}
                target = color(c, fallback.get(key, '#f6f4ef' if key.endswith('background') else '#282823'))
            if isinstance(w, tk.Menu) and key == 'activeforeground':
                target = '#fffaf1'
            if current != target:
                saved[key] = (current, target)
        if current != target:
            changed[key] = target
    w._day_colours = saved if c.dark else {}
    if 'image' in keys:
        image = c._icon_swaps.get(str(w.cget('image')))
        if image:
            changed['image'] = image
    if changed:
        w.configure(**changed)
    if isinstance(w, tk.Text):
        for tag in w.tag_names():
            if tag == 'sel':
                continue
            for key in ('foreground', 'background'):
                current = str(w.tag_cget(tag, key))
                target = color(c, current)
                if target != current:
                    w.tag_configure(tag, **{key: target})
    if isinstance(w, tk.Canvas):
        for item in w.find_all():
            if w.type(item) in ('line', 'polygon'):
                value = w.itemcget(item, 'fill')
                w.itemconfigure(item, fill=color(c, value))


def _frame(win):
    """Request native dark title bars and transient acrylic where Windows supports them."""
    if sys.platform != 'win32' or not win.winfo_ismapped():
        return
    try:
        parent = ctypes.windll.user32.GetParent
        parent.argtypes, parent.restype = [ctypes.c_void_p], ctypes.c_void_p
        handle = ctypes.c_void_p(parent(win.winfo_id()) or win.winfo_id())
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        def set_int(attribute, value):
            data = ctypes.c_int(value)
            return set_attr(handle, attribute, ctypes.byref(data), ctypes.sizeof(data))
        if set_int(20, getattr(win,'_pw_dark',False)):  # DWMWA_USE_IMMERSIVE_DARK_MODE
            set_int(19, getattr(win,'_pw_dark',False))
        # Let DWM own the window edge, corner radius and shadow. Unsupported
        # attributes are ignored by older Windows versions.
        set_int(2, 2)  # DWMWA_NCRENDERING_POLICY, DWMNCRP_ENABLED
        set_int(33, 2) # DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND
        set_int(34, 0x535f45 if getattr(win,'_pw_dark',False) else 0xcbd2d9)
        # DWMWA_SYSTEMBACKDROP_TYPE / DWMSBT_TRANSIENTWINDOW on Windows 11.
        set_int(38, 3 if getattr(win, '_pw_glass', False) else 0)
    except (OSError, AttributeError):
        pass


def paint(companion, widget):
    """Apply current colours to a freshly created panel, menu or window."""
    if not hasattr(companion, '_icon_swaps'):
        return
    if isinstance(widget, (tk.Tk, tk.Toplevel)):
        if not hasattr(widget, '_pw_map_binding'):
            widget._pw_map_binding = widget.bind(
                '<Map>', lambda e: _frame(widget) if e.widget is widget else None, add='+')
        widget._pw_dark = companion.dark
        _frame(widget)
    if not isinstance(widget, ttk.Widget):
        _classic(companion, widget)
    for child in widget.winfo_children():
        paint(companion, child)


def apply(companion, dark):
    """Change the whole reader in place, including hidden panels and live text tags."""
    c = companion
    c.dark = bool(dark)
    if c.dark and not hasattr(c, '_night_icons'):
        c._night_icons = {
            name: _icon(c.root, image, color(c, '#693c46' if name in ('arrow', 'spark', 'out') else '#626b57'))
            for name, image in getattr(c, 'icons', {}).items() if name != 'logo'
        }
    pairs = [(c.icons[k], v) for k, v in getattr(c, '_night_icons', {}).items()]
    c._icon_swaps = {str(day): night for day, night in pairs} if c.dark else {
        str(night): day for day, night in pairs}
    _styles(c)
    paint(c, c.root)


def glass(companion, enabled):
    """Only the compact view gets a translucent substrate. Expand to full opacity."""
    companion.glass_enabled = bool(enabled)
    root = companion.root
    active = companion.glass_enabled and companion.compact
    alpha=getattr(companion,'opacity',1.0) if companion.compact else 1.0
    if active:
        alpha=min(alpha,.955)
    root._pw_glass = active
    root._pw_dark = getattr(companion, 'dark', False)
    try:
        # Tk draws opaque content. A slight uniform tint also works without DWM.
        root.attributes('-alpha', alpha)
    except tk.TclError:
        pass
    _frame(root)


def bookmark(companion):
    """Drop a tiny ribbon beside the saved button, outside its hit area."""
    c = companion
    previous = getattr(c, '_ribbon', None)
    if previous is not None:
        c.root.after_cancel(previous[1])
        previous[0].destroy()
    button = c.detail.star if getattr(c,'details',False) else c.card_star if c.compact else c.star
    ribbon = tk.Canvas(button.master, width=8, height=17, highlightthickness=0,
                       bg=button.master.cget('background'), bd=0, takefocus=False)
    ribbon.place(in_=button, x=-4, rely=.5, anchor='e')
    ribbon.create_polygon(0, 0, 8, 0, 8, 16, 4, 12, 0, 16, fill=color(c, '#693c46'))
    ribbon.create_line(2, 3, 6, 3, fill=color(c, '#fffefa'))
    steps = iter([(-12, 24), (5, 24), (5, 24), (3, 35), (-1, 390), (-4, 28), (-6, 28), (-7, 28)])
    def frame():
        step = next(steps, None)
        if step is None:
            ribbon.destroy()
            c._ribbon = None
            return
        dy, delay = step
        ribbon.move('all', 0, dy)
        c._ribbon = (ribbon, c.root.after(delay, frame))
    frame()


def align(companion, window):
    """Keep a new reading dialog centred on its parent, within the same work area."""
    root = companion.root
    if not root.winfo_ismapped():
        return
    window.update_idletasks()
    width = max(window.winfo_reqwidth(), window.winfo_width())
    height = max(window.winfo_reqheight(), window.winfo_height())
    x = root.winfo_rootx() + (root.winfo_width() - width)//2
    y = root.winfo_rooty() + (root.winfo_height() - height)//2
    if sys.platform == 'win32':
        from ctypes import wintypes
        class Monitor(ctypes.Structure):
            _fields_ = [('size',wintypes.DWORD),('screen',wintypes.RECT),
                        ('work',wintypes.RECT),('flags',wintypes.DWORD)]
        info = Monitor()
        info.size = ctypes.sizeof(info)
        point = wintypes.POINT(root.winfo_rootx(),root.winfo_rooty())
        handle = companion.win.MonitorFromPoint(point, 2)
        if companion.win.GetMonitorInfoW(handle, ctypes.byref(info)) and info.work.right>info.work.left:
            x = max(info.work.left, min(x,info.work.right-width-4))
            y = max(info.work.top, min(y,info.work.bottom-height-36))
    window.geometry(f'+{x}+{y}')
