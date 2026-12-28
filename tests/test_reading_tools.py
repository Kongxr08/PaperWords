"""Exercise offline evidence, permissions, and per-lookup preview isolation."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reading_tools as tools


def search(query, resources, name='search_paper'):
    return tools.execute(name, {'query': query}, 'attention', '', 'auto', resources)


def offered(resources):
    return {entry['function']['name']: entry['function']['parameters'] for entry in tools.schemas(resources)}


class ReadingToolsTests(unittest.TestCase):
    def test_schemas_and_permissions(self):
        base = {'compare_terms', 'analyze_sentence'}
        for resources in [None, {}, {'paper': '  ', 'notes': [{}]}, {'paper': 42, 'notes': False}]:
            self.assertEqual(set(offered(resources)), base)
            for name in ['search_paper', 'search_notes', 'write_notes']:
                self.assertIn('error', search('attention', resources, name))
        schemas = offered({'paper': 'attention', 'notes': [{'word': 'data'}]})
        self.assertEqual(set(schemas), base | {'search_paper', 'search_notes'})
        for schema in schemas.values():
            self.assertFalse(schema['additionalProperties'])
            self.assertEqual(set(schema['properties']), set(schema['required']))

    def test_compare_offline(self):
        args = ('compare_terms', {'other': 'correlation'}, 'regression', '', 'stats')
        pair = tools.execute(*args)
        self.assertEqual([r['term'] for r in pair['terms']], ['regression', 'correlation'])
        self.assertIn('dependent variable', pair['terms'][0]['definition'])
        for row in pair['terms']:
            self.assertIn(row['source'], pair['sources'])
            self.assertIn(row['source'], tools.local_text(*args))
        self.assertIn('未收录', tools.local_text('compare_terms', {'other': 'zzzzqqrrr'}, 'empirical', '', 'auto'))
        with patch.object(tools.offline, 'lookup', side_effect=ValueError('sensitive')):
            result = tools.local_text(*args)
            self.assertIn('词库', result)
            self.assertNotIn('sensitive', result)

    def test_args(self):
        with patch.object(tools.offline, 'lookup', side_effect=AssertionError('lookup')):
            for args in [None, {}, ['other'], {'other': 'same', 'extra': 'x'}, {'other': 'empirical'},
                         {'other': '../history'}, {'other': 'x'*101}, {'other': 3}, {'other': '123'}]:
                self.assertIn('error', tools.execute('compare_terms', args, 'Empirical', '', 'auto'))
            self.assertIn('error', tools.execute('analyze_sentence', {'path': 'other'}, '', 'We study.', 'auto'))

    def test_sentence_structure(self):
        sentence = ('Although the sample was small (n = 11, p = 0.01), '
                    'we observed that performance improved because the data varied.')
        result = tools.execute('analyze_sentence', {}, 'observed', sentence, 'auto')
        self.assertEqual(' '.join(part['text'] for part in result['parts']), sentence)
        self.assertEqual([part['cue'] for part in result['parts']],
                         ['contrast', 'phrase', 'relative or content clause', 'cause'])
        self.assertTrue(result['sources'])
        self.assertIn('Contrast', tools.local_text('analyze_sentence', {}, '', sentence, 'auto'))
        for text in ['', '!', '文', 'a'*1501]:
            self.assertIn('error', tools.execute('analyze_sentence', {}, '', text, 'auto'))

    def test_search_bounds_and_literal_matching(self):
        first = 'We studied spatial attention.'
        data = {'paper': 'Inattention is distinct.\fIntro.\n\nNot shared. ' + first + ' Private.\n\n'
                + first + '\fAttention again.\f' + 'prefix '*60 + 'attention ' + 'suffix '*60
                + '\fattention fourth.'}
        results = search('attention', data)
        self.assertEqual(len(results['matches']), 3)
        self.assertEqual(results['matches'][0]['text'], first)
        self.assertIn('第 2 页 · 第 2 段', results['sources'][0])
        self.assertLessEqual(len(results['matches'][2]['text']), 330)
        self.assertNotIn('Private', str(results))
        self.assertNotIn('fourth', str(results))
        for query in ['', 'x', 'the', '.*', 'x'*101, '[A-Z]', 'https://example.org']:
            self.assertIn('error', search(query, data))
        self.assertEqual(search('missing', data), {'matches': [], 'sources': []})
        self.assertIn('未找到', tools.local_text('search_paper', {'query': 'missing'}, '', '', 'auto', data))

    def test_pdf_discretionary_breaks_and_repeated_hits(self):
        data = {'paper': 'We fit regres-\r\nsion models.\nPrivate.\nRegression is useful.'}
        result = search('regression', data)
        self.assertEqual([hit['text'] for hit in result['matches']],
                         ['We fit regression models.', 'Regression is useful.'])
        self.assertEqual(len(result['sources']), 1)

    def test_notebook_only_relevant_fields(self):
        notes = [{'word': 'context', 'context': 'We measured attention.', 'note': 'Private.'},
                 {'word': 'attention', 'note': '注意力机制。', 'context': 'Unrelated.', 'other': 'Secret.'},
                 {'word': 'novel', 'note': 'Not relevant.'}]
        resources = {'notes': notes}
        original = copy.deepcopy(resources)
        result = search('attention', resources, 'search_notes')
        self.assertIn('注意力机制', result['matches'][0]['text'])
        self.assertEqual(len(result['matches']), 2)
        for term in ['Private', 'Secret', 'Unrelated', 'relevant']:
            self.assertNotIn(term, str(result))
        self.assertIn('注意力', str(search('注意力', resources, 'search_notes')))
        self.assertEqual(original, resources)

    def test_preview_is_a_strict_allowlist(self):
        source = {'paper': 'Attention is helpful. Private.\fAttention is selective.'}
        result = search('attention', source)
        approved = {'search_paper': {'query': 'attention', 'result': result}}
        data = {'approved': approved, 'paper': 'Private.', 'notes': [{'word': 'attention'}]}
        spec = offered(data)
        self.assertNotIn('search_notes', spec)
        self.assertNotIn('helpful', str(spec))
        self.assertEqual(spec['search_paper']['properties']['query']['enum'], ['attention'])
        self.assertEqual(search('attention', data), result)
        self.assertIn('error', search('Private', data))
        self.assertIn('error', search('attention', data, 'search_notes'))
        # Ignore fields not included in the visible excerpt or location.
        result['private'] = 'never return'
        result['matches'][0]['id'] = 'never return'
        result['sources'].append('never return')
        self.assertNotIn('never return', str(search('attention', data)))
        result['matches'].append({'source': 'fake', 'text': 'x'*5000})
        self.assertNotIn('search_paper', offered(data))
        self.assertIn('error', search('attention', data))

    def test_no_implicit_access_to_raw_data(self):
        for selection in [None, {}, {'search_paper': None}, {'search_paper': {'query': 'test', 'result': {}}}]:
            data = {'paper': 'test', 'approved': selection}
            self.assertNotIn('search_paper', offered(data))
            self.assertIn('error', search('test', data))


if __name__ == '__main__':
    unittest.main()
