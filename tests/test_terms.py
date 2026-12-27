"""Exercise the local recognition path with the actual bundled dictionary."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import offline
import terms


class TermsTest(unittest.TestCase):
    def test_pdf_wrapping_and_hyphens(self):
        self.assertEqual(terms.normalize(
            '  Convolu-\r\n  tional\u00a0neural\nnet\u00ad\nworks \u200band ﬁelds. '),
            'Convolutional neural networks and fields.')
        self.assertEqual(terms.normalize('self-\nsupervised  multi‑head  5²  β'),
                         'self-supervised multi-head 5² β')
        self.assertEqual(terms.normalize('real-\ntime signal-to-noise ratios'), 'real-time signal-to-noise ratios')

    def test_phrase_in_context(self):
        for selection, text, expected in [
            ('ablation', 'We ran an ablation study.', 'ablation study'),
            ('study', 'The Ablation Study evaluates performance.', 'Ablation Study'),
            ('regression', 'Fit multiple linear regression to the data.', 'multiple linear regression'),
            ('neural network', 'A Convolutional Neural Network (CNN).', 'Convolutional Neural Network'),
            ('networks', 'We train convolutional neural networks.', 'convolutional neural networks'),
            ('Gaussian', 'We optimize 3D Gaussian\nSplatting.', '3D Gaussian Splatting'),
            ('radiance', 'We train neural radiance fields.', 'neural radiance fields'),
            ('learning', 'Apply self-\nsupervised learning.', 'self-supervised learning'),
            ('activation', 'Consider this activation function.', 'activation function'),
            ('network', 'We train a feed-forward neural network.', 'feed-forward neural network'),
            ('attention', 'A multi-head self-attention layer.', 'multi-head self-attention'),
            ('polymerase', 'Using the polymerase chain reaction.', 'polymerase chain reaction'),
        ]:
            with self.subTest(text=text):
                self.assertEqual(terms.detect(selection, text), expected)

    def test_expansion_is_opt_in_and_contiguous(self):
        for selection, sentence in [
            ('study', ''), ('study', 'A detailed study of the phenomenon.'),
            ('learning', 'We model deep. Learning starts here.'),
            ('regress', 'Measure linear regression.'),
            ('regression', 'Measure linear, regression.'),
            ('regression', 'Compare linear regression and logistic regression.'),
            ('word', 'Consider a simple neural network.'),
            ('time', 'We had a good time.'),
            ('linear regression', 'The linear regression was accurate.'),
            ('of', 'Their field of view.'), ('', 'we fit linear regression'),
        ]:
            with self.subTest(selection=selection, sentence=sentence):
                self.assertEqual(terms.detect(selection, sentence), '')

    def test_whole_sentence(self):
        self.assertEqual(terms.from_sentence('We conduct an ablation study to evaluate each component.'),
                         'ablation study')
        self.assertEqual(terms.from_sentence('Neural radiance fields (NeRFs) for novel view synthesis.'),
                         'Neural radiance fields')
        self.assertEqual(terms.from_sentence('We compare NeRF to the baseline.'), 'NeRF')
        self.assertEqual(terms.from_sentence('We observed an increase in sales.'), '')
        self.assertEqual(terms.from_sentence('She ate an apple.'), '')

    def test_smart_escalation(self):
        for word, sentence in [
            ('3D Gaussian splatting', ''), ('3DGS', ''), ('multi-view stereo', ''),
            ('NeRF', 'We trained a NeRF from images.'),
            ('regression', 'The authors fit regression to the dataset.'),
            ('attention', 'The transformer uses attention for prediction.'),
            ('self-supervised', ''),
        ]:
            with self.subTest(word=word):
                self.assertTrue(terms.needs_help(word, sentence, offline.lookup(word)))

    def test_smart_stays_local(self):
        for word, sentence in [
            ('apple', 'Each sample contained an apple.'),
            ('empirical', 'Regression models need empirical data.'),
            ('empircal', ''), ('heteroscedasticty', ''), ('neurall network', ''),
            ('gradient decent', ''), ('attention', 'Pay attention to the road.'),
            ('regression', 'Another program was trained.'),
            ('ablation study', 'We conducted an ablation study.'),
            ('linear regression', 'Fit linear regression to a dataset.'),
            ('1234', ''), ('', ''), ('https://example.org/', ''),
        ]:
            with self.subTest(word=word):
                self.assertFalse(terms.needs_help(word, sentence, offline.lookup(word)))
        self.assertFalse(terms.needs_help('3D Gaussian splatting', '', None))

    def test_unavailable_dictionary(self):
        with patch('offline.records', side_effect=OSError), patch(
                'urllib.request.urlopen', side_effect=AssertionError('no network')):
            self.assertEqual(terms.detect('regression', 'A linear regression.'), 'linear regression')
            self.assertEqual(terms.normalize('low-\nrank'), 'low-rank')
            self.assertFalse(terms.needs_help('word', '', {'entries': [], 'suggestions': []}))
