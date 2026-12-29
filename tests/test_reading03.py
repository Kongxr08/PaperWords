"""Exercise paper, review and all three reading levels without accessing a real profile."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock,patch
import tkinter as tk
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import desktop
import appearance
import learning
import memory_panel
import paper_view
import reading_panel
import server
from paper_index import PaperIndex

PAPER = ('Abstract\nWe aim to estimate sample sizes through empirical observations.\n\n'
         'A convolutional neural network (CNN) predicts measurements.\f'
         '2. Methods\nWe fitted a linear regression using the training dataset.\f'
         'Results\nOur classifier achieved an accuracy of 83 percent.\f'
         'Limitations\nWe only tested one city, so further evidence is needed.')


class IndexTests(unittest.TestCase):
    def test_overview_and_questions(self):
        index=PaperIndex(PAPER)
        self.assertEqual(index.page_count,4)
        self.assertEqual({1,2},{h['page'] for h in index.overview() if h['page']<3})
        for label,page in [('What methods did the authors use?',2),('主要发现是什么？',3),
                           ('这项研究有哪些局限？',4),('What were the main findings?',3),
                           ('What are the limitations?',4),('研究方法是什么？',2)]:
            with self.subTest(query=label):
                self.assertEqual(index.search(label)[0]['page'],page)
        self.assertFalse(index.search('zzzxyzzz'))

    def test_related_terms_aliases_synonyms_and_page_boundaries(self):
        doc=PaperIndex('A convolutional neural network (CNN) is used.\f'
                       'The convolutional neural network maps images.\f'
                       'The procedure reduced computation times.')
        self.assertIn(2,[row['page'] for row in doc.search('CNN')])
        self.assertEqual(doc.search('decrease')[0]['page'],3)
        self.assertTrue(doc.related('CNN'))
        page='A well-known procedure. A linear regres-\nsion explains the observations.'
        hit=PaperIndex(page).search('regression')[0]
        a,b=paper_view.locate(page,hit)
        self.assertIn('regres-',page[a:b])
        self.assertEqual(PaperIndex('Nothing.\f\fRegression.').search('regression')[0]['page'],3)

    def test_bounds(self):
        for item in PaperIndex(('Some evidence for an approach. '*3000)+' Conclusion.').search('approach'):
            self.assertLessEqual(len(item['text']),320)
            self.assertLessEqual(len(item['source']),110)
            self.assertLessEqual(len(item['passage']),920)


@unittest.skipUnless(sys.platform=='win32','Windows only')
class ReaderTests(unittest.TestCase):
    def setUp(self):
        temp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server,'DATA',temp))
        server.init_data()
        server.save_settings({'dictionary':'offline','deepseek':{'key':'test-synthetic-secret'}})
        self.enterContext(patch.object(desktop.Companion,'register_hotkey',return_value=True))
        self.enterContext(patch.object(desktop.Companion,'monitor_stable'))
        self.send=self.enterContext(patch.object(desktop.reader_agent,'answer',
                     return_value={'text':'Synthetic answer','tools':['search_paper']}))
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.update_idletasks)
        self.c=desktop.Companion(self.root,MagicMock(),None)
        self.c.worker=lambda run,cb:cb(run())
        self.enterContext(patch.object(self.root,'deiconify'))
        self.enterContext(patch.object(self.root,'focus_force'))
        def monitor(handle,info):
            info._obj.rcWork.right=1920
            info._obj.rcWork.bottom=1080
            return 1
        self.c.win.GetMonitorInfoW.side_effect=monitor

    def attach(self):
        paper_view.attach(self.c,PAPER,'sample.pdf',PaperIndex(PAPER))

    def test_card_progression_and_return(self):
        self.attach()
        c=self.c
        c.use_selection('empirical','We examined \0 evidence.',near=(110,202))
        self.assertTrue(c.compact and not c.details)
        c.show_context()
        self.assertTrue(c.details)
        text=c.detail.text.get('1.0','end')
        self.assertIn('We examined empirical evidence.',text)
        self.assertIn('第 1 页',text)
        c.detail.back()
        self.assertFalse(c.details)
        c.show_context()
        c.expand()
        self.assertFalse(c.compact or c.details)
        self.assertEqual(learning.summary('empirical')['count'],1)
        self.assertFalse(learning.summary('empirical')['papers'])
        c.minimize_reading()
        c.use_selection('cell',near=(126,201))
        c.show_context()
        self.assertNotIn('empirical evidence',c.detail.text.get('1.0','end'))
        self.send.assert_not_called()

    def test_local_memory_and_export(self):
        self.attach()
        c=self.c
        c.remember_paper=True
        c.use_selection('empirical')
        c.use_selection('empirical')
        c.choose_mode('stats')
        c.use_selection('empirical',saved=True)
        item=learning.summary('empirical')
        self.assertEqual(item['paper_counts'],{'sample.pdf':2})
        self.assertEqual(item['count'],2)
        panel=c.memory()
        panel.choose(True)
        self.assertNotIn('experience',panel.text.get('1.0','end'))
        panel.answer()
        self.assertIn('experience',panel.text.get('1.0','end'))
        panel.rate('good')
        self.assertFalse(panel.entries)
        self.assertEqual(learning.summary('empirical')['count'],2)
        panel.choose(False)
        target=server.DATA/'anki.txt'
        self.assertEqual(memory_panel.export_cards(panel.entries,target),1)
        self.assertNotIn('sample.pdf',target.read_text('utf8'))
        panel.enabled.set(False)
        panel.toggle()
        panel.close()
        c.use_selection('empirical')
        self.assertEqual(learning.summary('empirical')['count'],2)
        self.assertFalse(c.remember_paper or server.settings()['desktop']['memory'])
        self.send.assert_not_called()

    def test_adaptation_is_local_and_opt_in(self):
        c=self.c
        self.attach()
        c.remember_paper=True
        c.apply_route('agent')
        c.use_selection('empirical')
        learning.review('empirical','hard')
        c.use_selection('empirical')
        self.assertEqual(self.send.call_args.args[2],'')
        config=server.settings()
        config['desktop']={'adjust_level':True}
        server.save_settings(config)
        c.use_selection('empirical')
        self.assertIn('simple English',self.send.call_args.args[2])
        self.assertNotIn('sample.pdf',str(self.send.call_args))
        self.assertNotIn('paper_counts',str(self.send.call_args))

    def test_clickable_approved_evidence_and_removal(self):
        self.attach()
        c=self.c
        c.apply_route('agent')
        p=reading_panel.open_tool(c,'paper')
        p.preset('这项研究有哪些局限？')
        self.assertEqual(p.hits[0]['page'],4)
        self.send.assert_not_called()
        p.send()
        self.assertTrue(c.source_links)
        self.assertIn('第 4 页',c.output.get('1.0','end'))
        self.assertTrue(c.output.tag_ranges('citation'))
        self.assertNotIn('sample.pdf',str(self.send.call_args))
        self.assertNotIn('neural network',str(self.send.call_args))
        version,hit=c.source_links[0]
        paper_view.attach(c)
        self.assertIsNone(paper_view.source_page(c,hit,version))
        self.assertFalse(c.chat.turns)

    def test_no_stale_approval(self):
        self.attach()
        self.c.apply_route('agent')
        p=reading_panel.open_tool(self.c,'paper')
        wait=[]
        self.c.worker=lambda f,done:wait.append((f,done))
        p.preset('What methods did the authors use?')
        p.query.set('other')
        f,done=wait.pop()
        done(f())
        self.assertFalse(p.submission)
        p.unload()
        self.assertFalse(self.c.paper_text or self.c.paper_index)
        self.send.assert_not_called()
        p.close()

    def test_independent_answer_does_not_replace_current_definition(self):
        c=self.c
        self.attach()
        c.use_selection('empirical')
        c.apply_route('agent')
        p=reading_panel.open_tool(c,'paper')
        p.overview()
        p.store_name.set(True)
        p.record_source()
        self.assertIn('DeepSeek',p.info.get())
        p.send()
        self.assertIn('Synthetic answer',c.last_answer)
        c.minimize_reading()
        c.show_context()
        self.assertNotIn('Synthetic answer',c.detail.text.get('1.0','end'))

    def test_slow_lookup_error_shows_in_context(self):
        c=self.c
        waiting=[]
        c.worker=lambda fn,cb:waiting.append(cb)
        c.use_selection('empirical',near=(100,100))
        c.show_context()
        waiting[0](ValueError('Local dictionary unavailable.'))
        text=c.detail.text.get('1.0','end')
        self.assertIn('Local dictionary unavailable.',text)
        self.assertNotIn('正在查词',text)

    def test_dark_widgets(self):
        c=self.c
        appearance.apply(c,True)
        self.attach()
        p=reading_panel.open_tool(c,'paper')
        self.assertNotEqual(p.out.cget('background'),desktop.PAPER)
        self.assertEqual(p.main.cget('state'),'disabled')
        p.close()
        panel=c.memory()
        self.assertNotEqual(panel.text.cget('background'),desktop.PAPER)
        panel.close()
