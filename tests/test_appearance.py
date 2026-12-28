"""Hidden Tk instances only. No desktop hooks, account data or network resources."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import appearance


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop only')
class AppearanceTests(unittest.TestCase):
    def setUp(self):
        r = self.root = tk.Tk()
        r.withdraw()
        self.addCleanup(r.destroy)
        r.configure(bg='#f6f4ef')
        ttk.Style(r).theme_use('clam')
        self.reader = SimpleNamespace(root=r, compact=False, icons={
            name: tk.PhotoImage(master=r, file=str(ROOT/'art'/(name+'.png')))
            for name in ('arrow', 'logo')})
        for name in ('star', 'card_star'):
            button = tk.Button(r, bg='#f6f4ef', fg='#626b57', image=self.reader.icons['arrow'])
            setattr(self.reader, name, button)
        appearance.apply(self.reader, False)

    def test_switch_back_and_forth_keeps_text_art_and_tags(self):
        c = self.reader
        text = tk.Text(self.root, fg='#282823', bg='#f6f4ef')
        text.tag_configure('head', foreground='#693c46')
        text.insert('end', 'word', 'head')
        text.configure(state='disabled')
        canvas = tk.Canvas(self.root, bg='#f6f4ef')
        stem = canvas.create_line(0, 3, 3, 4, fill='#798965')
        for _ in range(2):
            appearance.apply(c, True)
            self.assertEqual(text['background'], '#152721')
            self.assertEqual(text.tag_cget('head', 'foreground'), '#eac487')
            self.assertEqual(text.get('1.0', 'end-1c'), 'word')
            self.assertEqual(text['state'], 'disabled')
            self.assertEqual(canvas.itemcget(stem, 'fill'), '#83976e')
            self.assertNotIn('logo', c._night_icons)
            night = c._night_icons['arrow']
            self.assertEqual(c.star['image'], str(night))
            self.assertTrue(night.transparency_get(0, 0))
            self.assertTrue(any(not night.transparency_get(x, y)
                                for y in range(night.height()) for x in range(night.width())))
            c.star.configure(fg=appearance.color(c, '#693c46'))
            appearance.apply(c, False)
            self.assertEqual(c.star['foreground'], '#693c46')
            self.assertEqual(c.star['image'], str(c.icons['arrow']))
            self.assertEqual(canvas.itemcget(stem, 'fill'), '#798965')
            self.assertEqual(text.tag_cget('head', 'foreground'), '#693c46')

    def test_dynamic_sheet_menu_and_combobox(self):
        c = self.reader
        appearance.apply(c, True)
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        box = ttk.Combobox(dialog, state='readonly')
        button = tk.Button(dialog, bg='#693c46', fg='#fffaf1')
        item = tk.Menu(dialog, activeforeground='#fffefa', activebackground='#693c46')
        appearance.paint(c, dialog)
        self.assertEqual(str(item['activeforeground']), '#fffaf1')
        self.assertEqual(button['background'], appearance.color(c, '#693c46', surface=True))
        style = ttk.Style(dialog)
        self.assertEqual(style.lookup(box.winfo_class(), 'foreground', ('readonly',)), '#f4eddb')
        appearance.apply(c, False)
        self.assertEqual(button['background'], '#693c46')
        self.assertEqual(str(item['activeforeground']), '#fffefa')
        self.assertEqual(style.lookup(box.winfo_class(), 'foreground', ('readonly',)), '#282823')

    def test_translucency_is_compact_only(self):
        c = self.reader
        appearance.glass(c, True)
        self.assertEqual(self.root.attributes('-alpha'), 1.0)
        c.compact = True
        appearance.glass(c, True)
        self.assertLess(self.root.attributes('-alpha'), 1.0)
        self.assertGreater(self.root.attributes('-alpha'), .94)
        c.compact = False
        appearance.glass(c, True)
        self.assertEqual(self.root.attributes('-alpha'), 1.0)

    def test_bookmark_restarts_and_cleans_up_without_replacing_button(self):
        c = self.reader
        calls = []
        c.card_star.configure(command=lambda: calls.append(1))
        with patch.object(self.root, 'after', side_effect=lambda ms, callback: callback), \
             patch.object(self.root, 'after_cancel') as cancel:
            appearance.bookmark(c)
            first, callback = c._ribbon
            c.compact = True
            appearance.bookmark(c)
            cancel.assert_called_once_with(callback)
            self.assertFalse(first.winfo_exists())
            c.card_star.invoke()
            self.assertEqual(calls, [1])
            for _ in range(12):
                if c._ribbon is None:
                    break
                c._ribbon[1]()
            self.assertIsNone(c._ribbon)
