"""Native compact card tests. All content and interaction handlers are synthetic."""
import sys
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import context_card
import quick_card


class MetadataTests(unittest.TestCase):
    def test_pronunciation_first_without_inventing_missing_fields(self):
        self.assertEqual(quick_card._metadata('noun    /sel/    biology'),('/sel/','noun  ·  biology'))
        self.assertEqual(quick_card._metadata('ˈevɪdəns'),('ˈevɪdəns',''))
        self.assertEqual(quick_card._metadata('verb'),('','verb'))
        self.assertEqual(quick_card._metadata(''),('',''))


@unittest.skipUnless(sys.platform=='win32','Windows Tk')
class NativeCards(unittest.TestCase):
    def setUp(self):
        self.root=root=tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.addCleanup(root.update_idletasks)
        self.sentence='We found empirical evidence.'
        self.near={'source':'第 3 页 · 第 2 段','before':'First paragraph.','sentence':self.sentence,
                   'after':'Last paragraph.'}
        self.app=app=SimpleNamespace(
            root=root,details=True,pending=False,ocr=False,ai_busy=False,term_answer='',
            topic=lambda:('empirical',self.sentence,'auto','offline'),latest=None,review=False,
            original_word='',paper_version=1,paper_text='synthetic',paper_index=None,paper_nearby=self.near,
            pinned=False,reader_scale=1,line_gap=0,wps=SimpleNamespace(pending=False,open=Mock()),
            action=lambda p,title,cmd,*args,**kw:tk.Button(p,text=title,command=cmd),
            label=lambda p,title,**kw:tk.Label(p,text=title,**kw),
            open_ask=Mock(),save_word=Mock(),expand=Mock(),speak_word=Mock(),toggle_pin=Mock(),
            show_context=Mock(),revert_term=Mock(),fit_card=Mock())
        quick_card.build_card(app)
        app.detail=context_card.ContextCard(app)
        app.detail.load()

    def test_controls_and_live_type(self):
        a=self.app
        quick_card.card_text(a,'empirical','adjective    /ɪmˈpɪrɪkəl/','Based on observation.')
        body=a.short.get('1.0','end')
        self.assertLess(body.index('/ɪm'),body.index('adjective'))
        self.assertIn('Based on observation.',body)
        for button in (a.card_speak,a.card_pin,a.detail.speak,a.detail.pin):
            button.invoke()
        self.assertEqual(a.speak_word.call_count,2)
        self.assertEqual(a.toggle_pin.call_count,2)
        a.reader_scale=1.4
        a.line_gap=4
        a.pinned=True
        quick_card.refresh(a)
        self.assertEqual(a.card_pin.cget('text'),'已固定')
        self.assertEqual(a.detail.pin.cget('text'),'已固定')
        self.assertEqual(int(a.short.cget('spacing2')),8)
        self.assertEqual(int(a.detail.text.cget('spacing2')),8)
        self.assertIn('-25',str(a.short.cget('font')))
        self.assertEqual(a.short.get('1.0','end'),body)

    def test_wps_slot_does_not_cover_word_switch(self):
        a=self.app
        a.original_word='empirical'
        a.wps.pending=True
        quick_card.card_text(a,'empirical evidence','noun','Based on observation.')
        self.assertEqual(a.card_wps.winfo_manager(),'pack')
        self.assertFalse(a.card_back.winfo_manager())
        a.card_wps.invoke()
        a.wps.open.assert_called_once_with()
        a.wps.pending=False
        quick_card.refresh(a)
        self.assertFalse(a.card_wps.winfo_manager())
        self.assertEqual(a.card_back.winfo_manager(),'pack')

    def test_adjacent_text_reading_order_no_duplicate_or_cross_paper_reuse(self):
        a=self.app
        def body():
            return a.detail.text.get('1.0','end')
        self.assertIn('展开前后文',body())
        self.assertNotIn('First paragraph.',body())
        a.detail.toggle_nearby()
        self.assertLess(body().index('First paragraph.'),body().index(self.sentence))
        self.assertLess(body().index(self.sentence),body().index('Last paragraph.'))
        self.assertEqual(body().count(self.sentence),1)
        self.assertEqual(a.detail.links[0]['page'],3)
        self.assertEqual(a.topic()[1],self.sentence)
        a.detail.toggle_nearby()
        self.assertNotIn('Last paragraph.',body())
        a.paper_version+=1
        a.detail.render()
        self.assertNotIn('前后文',body())
        self.assertFalse(a.detail.links)

    def test_recovered_sentence_is_local_only(self):
        a=self.app
        recovered=self.sentence
        self.sentence=''
        a.detail.load()
        self.assertIn(recovered,a.detail.text.get('1.0','end'))
        self.assertEqual(a.topic()[1],'')
        a.open_ask.assert_not_called()
        a.paper_nearby=dict(self.near,sentence='Unrelated stale word.')
        a.detail.render()
        self.assertFalse(a.detail.text.tag_ranges('fold'))
        self.assertFalse(a.detail.links)
