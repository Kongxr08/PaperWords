"""Synthetic, offline sentence checks against only the approved excerpts."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import evidence


HITS=[
    dict(source='第 1 页 · 第 2 段 · Results',
         text='Accuracy improved by 3.5 percentage points, with precision 91.2%.'),
    dict(source='第 2 页 · 第 3 段 · Methods',text='Delay fell to 220 milliseconds.'),
    dict(source='第 3 页 · 第 4 段',text='The difference was not statistically significant (p > 0.05).'),
    dict(source='第 4 页 · 第 5 段',text='The intervention did not improve accuracy.'),
    dict(source='第 5 页 · 第 6 段',text='We observed an association between exposure and outcome.'),
]


class EvidenceTests(unittest.TestCase):
    def row(self,claim,refs='[第 1 页 · 第 2 段]'):
        rows=evidence.analyze(claim+' '+refs,HITS)
        self.assertEqual(len(rows),1,rows)
        return rows[0]

    def rejected(self,claim,refs='[第 1 页 · 第 2 段]'):
        result=self.row(claim,refs)
        self.assertEqual(result['kind'],'insufficient',result)
        self.assertTrue(result['warning'],result)
        return result

    def test_exact_quotation_and_local_classification(self):
        result=self.row('[Original Text] “'+HITS[0]['text']+'”','[第 1 页 · 第 2 段 · Results]')
        self.assertEqual(result,dict(kind='quote',indices=[0],text='“'+HITS[0]['text']+'”',warning=''))
        self.rejected('[原文依据] "Accuracy improved by 8 percentage points."')
        self.rejected('[AI 解读] 文中明确表示“the design is robust”。')
        self.assertEqual(self.row('[证据不足] 仍需更多数据。','')['kind'],'insufficient')

    def test_indices_require_actual_page_paragraph_and_section(self):
        for ref in ['', '[第 1 页]', '[第 1 页 · 第 3 段]', '[第 2 页 · 第 2 段]',
                    '[第 1 页 · 第 2 段 · Introduction]']:
            with self.subTest(reference=ref):
                self.assertEqual(self.rejected(HITS[0]['text'],ref)['indices'],[])
        part=self.rejected('Accuracy improved.', '[第 1 页 · 第 2 段][第 88 页 · 第 4 段]')
        self.assertEqual(part['indices'],[0])
        self.assertIn('88',part['warning'])

    def test_bilingual_claims_and_multiple_sources(self):
        rows=evidence.analyze(
            '[AI 解读] 准确率提高了3.5个百分点。[第 1 页 · 第 2 段 · Results] '
            '[Interpretation] Delay decreased to 220 ms. [p. 2, para 3]\n'
            '[AI 解读] 准确率提高与延迟降低同时发生。[第 1 页 · 第 2 段][第 2 页 · 第 3 段]',HITS)
        self.assertEqual([r['kind'] for r in rows],['inference']*3)
        self.assertEqual([r['indices'] for r in rows],[[0],[1],[0,1]])
        self.assertFalse(any(r['warning'] for r in rows))

    def test_numbers_units_percentages_and_swapped_metrics(self):
        for text in ['准确率提升了3.5%。','准确率提高了91.2%。','精确率为91.3%。','精确率为91.2。']:
            with self.subTest(text=text):
                self.rejected('[AI 解读] '+text)
        self.rejected('[Interpretation] Delay was 220 seconds.','[page 2, paragraph 3]')
        self.rejected('[AI 解读] p < 0.05。','[第 3 页 · 第 4 段]')
        self.assertEqual(self.row('[AI 解读] 精确率为91.20%。')['kind'],'inference')

    def test_direction_negation_and_significance(self):
        for text in ['准确率下降。','准确率并未提升。','Accuracy did not improve.',
                     'Accuracy never improved.']:
            with self.subTest(text=text):
                self.rejected(text)
        self.rejected('The difference was significant.', '[第 3 页 · 第 4 段]')
        self.rejected('[原文依据] “statistically significant”','[第 3 页 · 第 4 段]')
        self.rejected('The intervention improved accuracy.', '[第 4 页 · 第 5 段]')
        self.rejected('Exposure causes the outcome.', '[第 5 页 · 第 6 段]')
        self.assertEqual(self.row('[AI 解读] 干预未能提高准确率。','[第 4 页 · 第 5 段]')['kind'],'inference')

    def test_another_approved_but_uncited_source_cannot_supply_number(self):
        self.rejected('[Interpretation] Delay was 220 ms.')
        self.rejected('[Original Text] "Delay fell to 220 milliseconds."')
        self.rejected('Antarctic geology predicts earthquake frequency.')

    def test_non_factual_responses(self):
        self.assertEqual(evidence.analyze('',HITS),[])
        self.assertEqual(self.row('[Insufficient Evidence] Unknown.', '')['kind'],'insufficient')
        self.assertEqual(self.row('No reference.', '')['indices'],[])


if __name__=='__main__':
    unittest.main()
