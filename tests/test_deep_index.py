"""Offline regression tests for the two-pass paper index."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from paper_index import PaperIndex


PAPER = (
    'Abstract—We propose a compact detector called WaveRidge for seasonal forecasting.\f'
    'I. INTRODUCTION\nThe goal is accurate seasonal forecasting on a small device.\f'
    'II. Related Work\nPrevious algorithms impose substantial memory requirements.\f'
    '3. Materials & Methods\n3.1.2 Feature Alignment\n'
    'The WaveRidge detector exploits a new feature called DeltaArc.\f'
    '4. Results\nDeltaArc improved accuracy by nine points over the baseline.\f'
    '5. Discussion\nThe gain was most pronounced in warmer climates.\f'
    '6. Study limitations\nWaveRidge was tested only in coastal regions.\f'
    '7. Conclusions\nThe detector works with a limited memory budget.\f'
    'References\nWaveRidge and DeltaArc: extraterrestrial science. 2003.'
)


class DeepIndexTests(unittest.TestCase):
    def setUp(self):
        self.index=PaperIndex(PAPER)

    def test_headings_and_overview(self):
        self.assertEqual(self.index.sections(),[
            'Abstract','INTRODUCTION','Related Work','Materials & Methods','Feature Alignment',
            'Results','Discussion','Study limitations','Conclusions'])
        hits=self.index.deep_overview()
        self.assertEqual([h['page'] for h in hits],list(range(1,9)))
        self.assertEqual(hits[0]['text'],'We propose a compact detector called WaveRidge for seasonal forecasting.')
        self.assertEqual(self.index.deep_search('研究方法是什么？')[0]['section'],'Feature Alignment')
        self.assertEqual(self.index.deep_search('这篇论文有哪些局限？')[0]['page'],7)
        self.assertEqual(self.index.deep_search('What were the main findings?')[0]['page'],5)
        self.assertEqual(self.index.deep_search('这篇论文讲了什么？'),hits)
        self.assertEqual(self.index.deep_search('What is this study about?'),hits)
        self.assertIn(5,[h['page'] for h in self.index.deep_search(
            'What evidence supports the central claim?')])

    def test_cross_section_comparison_and_labels(self):
        for question in ('What is the main innovation of this paper compared with previous studies?',
                         '和已有研究相比，这篇论文有哪些创新？'):
            with self.subTest(query=question):
                hits=self.index.deep_search(question)
                self.assertGreater(len(hits),3)
                self.assertTrue({3,4,5} <= {h['page'] for h in hits})
                self.assertNotIn(9,[h['page'] for h in hits])
                for h in hits:
                    self.assertIn(h['text'],PAPER.split('\f')[h['page']-1])
                    self.assertLessEqual(len(h['text']),320)
                    self.assertLessEqual(len(h['source']),110)
                    self.assertEqual(set(h),set(self.index.search('WaveRidge')[0]))

    def test_second_pass_uses_a_named_bridge_not_in_the_query(self):
        hits=self.index.deep_search('What were the main findings for WaveRidge?')
        self.assertTrue(any(h['page']==5 and 'DeltaArc' in h['text'] for h in hits))
        self.assertFalse(any(h['page']==9 for h in hits))

    def test_follow_up_uses_previous_topic_until_question_changes(self):
        index=PaperIndex('Study limitations\nLimeBay failed in arid regions.\n\n'
                         'WaveRidge failed during summer.')
        first=index.deep_search('What about its limitations?',previous='How does WaveRidge work?')
        self.assertEqual(len(first),1)
        self.assertIn('WaveRidge',first[0]['text'])
        new=index.deep_search('What are the limitations of LimeBay?',previous='How does WaveRidge work?')
        self.assertEqual(len(new),1)
        self.assertIn('LimeBay',new[0]['text'])

    def test_empty_unrelated_noisy_and_duplicate_results(self):
        for q in ('', '   ', 'NoSuchTopic', 'What were the findings for NoSuchTopic?', 'extraterrestrial'):
            self.assertFalse(self.index.deep_search(q))
        self.assertFalse(self.index.deep_search('WaveRidge',limit=0))
        self.assertFalse(self.index.deep_overview(limit=0))
        self.assertFalse(PaperIndex('References\nWaveRidge.').deep_overview())
        index=PaperIndex(('Methods\nWaveRidge detected input noise.\n\n')*10)
        self.assertEqual(len(index.deep_search('WaveRidge')),1)
        self.assertEqual(len(index.deep_overview()),1)
        self.assertEqual(len(index.deep_search('研究方法是什么？',limit=1)),1)


if __name__=='__main__':
    unittest.main()
