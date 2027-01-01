"""AI reading typography. All examples are local fixtures."""
from pathlib import Path
import sys
import unittest
import tkinter as tk
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import answer_style


def focus(parts):
    return ''.join(s for s,tag in parts if tag.startswith(('answer_lead','answer_key'))).strip()


class AnswerStyleTests(unittest.TestCase):
    def test_single_focus_and_exact_term(self):
        parts=answer_style.blocks('A **cell** is the unit of life. Cells are small.','cell')
        self.assertEqual(focus(parts),'A cell is the unit of life.')
        self.assertIn(('cell','answer_key'),parts)
        self.assertNotIn('**',''.join(s for s,_ in parts))
        self.assertNotIn(('Cell','answer_term'),parts)

    def test_explicit_meaning_beats_metadata(self):
        parts=answer_style.blocks('**Part of speech:** verb\n**Meaning:** To make weaker.\nExample: noise.')
        self.assertEqual(focus(parts),'To make weaker.')
        self.assertEqual(focus(answer_style.blocks('Attenuate is a verb. It means to weaken.')),'It means to weaken.')

    def test_cjk_has_real_sentence_breaks_and_mixed_type(self):
        parts=answer_style.blocks('这里的**bias**指系统性偏差。它会影响估计值。','bias')
        self.assertEqual(focus(parts),'这里的bias指系统性偏差。')
        self.assertIn(('bias','answer_key_zh'),parts)
        self.assertIn(('它会影响估计值。','answer_zh'),parts)

    def test_technical_punctuation_and_formulas(self):
        first='Fig. 2 shows e.g. 2.5% gain for x**2, not x**3.'
        self.assertEqual(focus(answer_style.blocks(first+' Verify the result.')),first)
        self.assertIn(('C++','answer_key'),answer_style.blocks('C++ is a programming language.','C++'))

    def test_avoid_whole_paragraph_and_example_as_heading(self):
        self.assertFalse(focus(answer_style.blocks('No punctuation '*30)))
        self.assertFalse(focus(answer_style.blocks('Example: She opened the book.')))
        self.assertEqual(answer_style.paper_tag('文本',False),'answer_zh')

    @unittest.skipUnless(sys.platform=='win32','Windows Tk')
    def test_balance_checks_each_paragraph_without_inserting_characters(self):
        root=tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes('-alpha',0)
        text=tk.Text(root,width=1,height=1,bd=0,padx=0,highlightthickness=0,wrap='word')
        text.pack(fill='both',expand=True)
        answer_style.configure(SimpleNamespace(),text)
        phrase='词义'*11
        body=phrase+'。\n第二段的解释。'
        text.insert('end',body,'answer_zh')
        width=text.tk.call('font','measure',text.tag_cget('answer_zh','font'),phrase)
        root.geometry(f'{int(width)+2}x220')
        root.update()
        self.assertTrue(text.winfo_ismapped())
        self.assertEqual(text.get('1.end display linestart','1.end'),'。')
        answer_style.balance(text,'1.0')
        root.update_idletasks()
        self.assertEqual(text.get('1.0','end-1c'),body)
        self.assertGreater(len(text.get('1.end display linestart','1.end')),1)
