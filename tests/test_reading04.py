"""Integration tests with temporary data, isolated Tk and a simulated model."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import appearance
import desktop
import paper_view
import reader_ui
import reading_panel
import server
from paper_index import PaperIndex


PAPER = ('Abstract\nWe propose a seasonal forecasting model called WaveRidge.\f'
         '1. Introduction\nThe main goal is accurate forecasting in small devices.\f'
         '2. Related work\nEarlier methods required expensive sensors.\f'
         '3. Methods\nWe fitted WaveRidge using data from six devices.\f'
         '4. Results\nWaveRidge improved accuracy by nine points over the baseline.\f'
         '5. Limitations\nOnly one region was tested for WaveRidge.\f'
         'Discussion\nPortability may depend on the available sensors.')


class LayoutTests(unittest.TestCase):
    def test_fit_and_edges(self):
        self.assertLess(reader_ui.card_size(False,84)[1],reader_ui.card_size(False,560)[1])
        for screen, point in [((-1680,0,0,900),(-30,825)),((0,0,1024,680),(945,620))]:
            for dims in [(550,740),(454,506),(392,200)]:
                w,h,x,y=reader_ui.bounds(point,screen,*dims,dims[0]<500)
                self.assertTrue(screen[0]<=x<x+w<=screen[2])
                self.assertTrue(screen[1]<=y<y+h<=screen[3]-34)

    def test_validation_question(self):
        index=PaperIndex(PAPER)
        for q in ('How did the authors validate their results?', '作者是如何验证的？'):
            self.assertTrue({4,5} <= {h['page'] for h in index.deep_search(q)})


@unittest.skipUnless(sys.platform=='win32','Windows Tk')
class IntegratedTests(unittest.TestCase):
    def setUp(self):
        temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server,'DATA',temp))
        server.init_data()
        server.save_settings({'dictionary':'offline','deepseek':{'key':'synthetic-test-04'}})
        self.enterContext(patch.object(desktop.Companion,'register_hotkey',return_value=True))
        self.enterContext(patch.object(desktop.Companion,'monitor_stable'))
        self.enterContext(patch.object(reader_ui,'motion',return_value=False))
        self.chat=self.enterContext(patch.object(desktop.reader_agent,'answer',
            return_value={'text':'Accuracy improved [第 5 页 · 第 1 段].','tools':['search_paper']}))
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.update_idletasks)
        self.c=c=desktop.Companion(self.root,MagicMock(),None)
        c.worker=lambda run,done:done(run())
        c.apply_route('agent')
        paper_view.attach(c,PAPER,'local-only.txt',PaperIndex(PAPER))

    def test_excluded_lines_do_not_reach_agent_and_nothing_sends_on_search(self):
        p=reading_panel.open_tool(self.c,'paper')
        self.assertGreater(len(p.hits),3)
        p.excluded={0,1}
        p.preview()
        self.assertNotIn(p.hits[0]['text'],str(p.submission))
        self.assertNotIn(p.hits[1]['text'],str(p.submission))
        self.chat.assert_not_called()
        p.send()
        self.assertEqual(len(self.c.source_links),len(p.hits)-2)
        self.assertNotIn(p.hits[0]['text'],str(self.chat.call_args))
        self.assertNotIn('local-only',str(self.chat.call_args))
        self.assertTrue(self.c.paper_followup)
        self.assertFalse(self.c.chat.turns)
        self.assertIn('找原文', self.c.send_btn.cget('text'))

    def test_followup_preview_and_different_paper_with_same_name(self):
        c=self.c
        p=reading_panel.open_tool(c,'paper')
        p.preset('What were the main findings for WaveRidge?')
        p.send()
        c.question.set('What about its limitations?')
        with patch.object(reading_panel,'open_tool',wraps=reading_panel.open_tool) as opened:
            c.ask()
            opened.assert_called_once_with(c,'paper')
        self.assertEqual(self.chat.call_count,1)
        win=c.root.grab_current()
        self.assertIn('论文',win.title())
        win.destroy()
        for query in ['What about its limitations?', 'How was WaveRidge tested?']:
            p=reading_panel.open_tool(c,'paper')
            p.preset(query)
            self.assertTrue(p.hits)
            self.assertEqual(list(p.history),c.paper_turns)
            self.assertIn('本篇最近',p.info.get())
            p.send()
        self.assertEqual(self.chat.call_count,3)
        self.assertEqual(len(c.paper_turns),2)
        self.assertNotIn('main findings',str(c.paper_turns))
        paper_view.attach(c,'New paper','local-only.txt',PaperIndex('New paper'))
        self.assertEqual(c.paper_turns,[])
        self.assertFalse(c.paper_followup)
        self.assertNotIn('追问本篇',c.ask_hint.cget('text'))

    def test_all_excluded_and_stale_submission(self):
        c=self.c
        p=reading_panel.open_tool(c,'paper')
        p.excluded=set(range(len(p.hits)))
        p.preview()
        self.assertFalse(p.submission)
        self.assertEqual(p.main.cget('state'),'disabled')
        p.send()
        p.preset('What are the limitations?')
        paper_view.attach(c)
        p.send()
        self.chat.assert_not_called()
        p.close()

    def test_warning_reset_and_privacy(self):
        c=self.c
        self.chat.return_value={'text':'Impossible [第 82 页 · 第 4 段].','tools':['search_paper']}
        p=reading_panel.open_tool(c,'paper')
        p.send()
        self.assertIn('无法核对',c.output.get('1.0','end'))
        p=reading_panel.open_tool(c,'paper')
        p.fresh()
        self.assertFalse(c.paper_turns)
        self.assertFalse(p.submission['resources']['paper_history'])
        p.close()
        c.use_selection('empirical')
        self.assertNotIn('Impossible',str(self.chat.call_args))
        self.assertFalse(c.paper_followup)

    def test_drawer_history_does_not_send(self):
        c=self.c
        with server.database() as db:
            db.execute('INSERT INTO history VALUES (?,?,?,1)',('empirical','offline','2025-01-01'))
        appearance.apply(c,True)
        c.drawer.open()
        self.assertIsNotNone(c.drawer.panel)
        self.assertNotEqual(c.drawer.content.cget('background'),desktop.PAPER)
        c.drawer.close()
        c.drawer.history()
        box=next(w for w in c.drawer.content.winfo_children() if isinstance(w,tk.Listbox))
        self.assertEqual(box.get(0),'empirical')
        c.drawer.close()
        c.use_selection('empirical',saved=True)
        self.assertEqual(c.word.get(),'empirical')
        self.chat.assert_not_called()
        self.assertFalse(c.root.grab_current())
