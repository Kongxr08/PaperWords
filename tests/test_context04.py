"""Second-level reading card, using synthetic text and an isolated Tk window."""
import sys
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import context_card


class TextTests(unittest.TestCase):
    def test_line_wrap_and_word_boundaries(self):
        self.assertEqual(context_card._key('The mem-\nbrane.'), context_card._key('The membrane'))
        self.assertEqual(context_card._highlight('cell').findall('Cell cells cellulose β cell'), ['Cell','cell'])
        self.assertTrue(context_card._highlight('linear regression').search('LINEAR  regression'))
        self.assertTrue(context_card._highlight('C++').search('C++ is used.'))


@unittest.skipUnless(sys.platform=='win32','Windows Tk')
class CardTests(unittest.TestCase):
    def setUp(self):
        root=tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.addCleanup(root.update_idletasks)
        self.sentence='The cell membrane is intact.'
        self.hits=[{'source':'第 2 页','text':'We identified a new cell type.'},
                   {'source':'第 1 页','text':'The cell  mem-\nbrane is intact.'}]
        blocks=[{'kind':'definition','text':'A basic unit of life.'},
                {'kind':'example','text':'The cell divided.'}]
        self.app=app=SimpleNamespace(
            root=root,details=True,pending=False,ocr=True,ai_busy=False,term_answer='',
            topic=lambda:('cell',self.sentence,'auto','offline'),
            latest={'entries':[{'source':'Test dictionary','senses':[{'blocks':blocks}]}],
                    'ranked':'生命科学'},
            paper_version=1,paper_text='paper',paper_index=Mock(),
            worker=lambda f,cb:cb(f()),open_ask=Mock(),save_word=Mock(),expand=Mock(),
            action=lambda p,title,cmd,*args,**kw:tk.Button(p,text=title,command=cmd),
            label=lambda p,title,**kw:tk.Label(p,text=title,**kw))
        app.paper_index.search.return_value=self.hits
        self.card=context_card.ContextCard(app)
        self.card.load()

    def test_selection_keeps_link_without_repeating_passage(self):
        text=self.card.text.get('1.0','end')
        self.assertIn('OCR 请核对',text)
        self.assertIn('生命科学  ·  Test dictionary',text)
        self.assertIn(self.sentence,text)
        self.assertNotIn('mem-',text)
        self.assertNotIn('The cell divided.',text)
        self.assertLess(text.index('第 1 页'), text.index('第 2 页'))
        with patch.object(context_card.paper_view,'source_page') as show:
            self.card.open_source(0)
            show.assert_called_once_with(self.app,self.hits[1],1)
            self.app.paper_version+=1
            self.card.open_source(1)
            show.assert_called_once()
        self.card.render()
        self.assertFalse(self.card.text.tag_ranges('ref'))

    def test_fallback_example_and_ai_attribution(self):
        self.sentence=''
        self.app.paper_index=None
        self.app.term_answer='A basic unit of life.'
        self.card.load()
        text=self.card.text.get('1.0','end')
        self.assertEqual(text.count('A basic unit of life.'),1)
        self.assertIn('Test dictionary',text)
        self.assertIn('The cell divided.',text)
        self.app.term_answer='We use this word for a living unit.'
        self.card.render()
        self.assertIn('DeepSeek 生成',self.card.text.get('1.0','end'))

    def test_one_extracted_sentence_inside_longer_selection(self):
        self.sentence='Our test ended. The cell membrane is intact. We let it rest.'
        self.card.load()
        text=self.card.text.get('1.0','end')
        self.assertNotIn('mem-',text)
        self.assertIn('第 1 页',text)
