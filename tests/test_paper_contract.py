"""Offline checks of the exact requests sent for approved paper excerpts."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reader_agent as agent


def reply(delta, reason='stop'):
    event = {'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}]}
    return io.BytesIO(b'data: ' + json.dumps(event).encode() + b'\n\ndata: [DONE]\n\n')


def invoke(query, name='search_paper', index=0):
    return {'index': index, 'id': 'sample_' + str(index), 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps({'query': query})}}


class PaperContractTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(agent.server, 'settings', return_value={
            'deepseek': {'key': 'synthetic-session-only'}}))
        opener = self.enterContext(patch.object(agent.urllib.request, 'build_opener'))
        self.open = opener.return_value.open
        self.hits = [{'source': f'第 {i} 页 · 第 1 段', 'text': f'Reviewed result {i}.',
                      'passage': 'PRIVATE passage', 'filename': 'PRIVATE document',
                      'kind': 'PRIVATE local ranking', 'page': i} for i in range(1, 4)]
        self.deltas = []

    def ask(self, request):
        return agent.answer(request['word'], 'PRIVATE selection', request['question'],
                            [('PRIVATE question', 'PRIVATE answer')], mode='agent',
                            resources=request['resources'], on_delta=self.deltas.append)

    def payloads(self):
        return [json.loads(call.args[0].data) for call in self.open.call_args_list]

    def test_all_tasks_send_only_approved_snippets(self):
        for task, query in [('question', '这些现象的原因是什么？' * 20),
                            ('overview', ''), ('term', 'observation')]:
            with self.subTest(task=task):
                self.open.reset_mock()
                self.deltas.clear()
                hits = [row.copy() for row in self.hits]
                request = agent.paper_request(query, hits, task=task)
                self.assertNotIn('PRIVATE', str(request))
                self.assertEqual(request['question'], query)
                if task == 'term':
                    self.assertEqual(request['word'], query)
                hits[0]['text'] = 'PRIVATE mutation'
                resources = request['resources']
                resources.update(paper='PRIVATE whole paper', notes=['PRIVATE notes'])
                reference = resources['approved']['search_paper']['query']
                self.open.side_effect = [
                    reply({'content': 'Ungrounded.', 'tool_calls': [invoke(reference)]}, 'tool_calls'),
                    reply({'content': 'The result [第 1 页 · 第 1 段].'})]
                result = self.ask(request)
                first, last = self.payloads()
                self.assertNotIn('PRIVATE', str([first, last]))
                self.assertNotIn('Reviewed result', str(first))
                self.assertEqual(json.loads(first['messages'][-1]['content'])['question'], query)
                self.assertEqual(first['tool_choice']['function']['name'], 'search_paper')
                self.assertEqual([t['function']['name'] for t in first['tools']], ['search_paper'])
                self.assertEqual(last['tool_choice'], 'none')
                self.assertEqual(last['messages'][-1]['role'], 'tool')
                matches = json.loads(last['messages'][-1]['content'])['matches']
                self.assertEqual(matches, [{k: row[k] for k in ('text','source')} for row in self.hits])
                self.assertEqual(result['sources'], [row['source'] for row in self.hits])
                self.assertEqual(result['tools'], ['search_paper'])
                self.assertEqual(self.deltas, [result['text']])

    def test_bad_previews_do_not_start_chat(self):
        for hits in ([], self.hits*2, [{'source': 'p. 2'}],
                     [{'source': '', 'text': 'Unlabelled.'}],
                     [{'source': 'p. 3', 'text': 'x'*321}]):
            with self.assertRaises(ValueError):
                agent.paper_request('What happened?', hits)
        self.assertRaises(ValueError, agent.paper_request, 'x'*401, self.hits)
        req = agent.paper_request('', self.hits, task='overview')
        req['resources']['approved']['search_paper']['result']['matches'].clear()
        with self.assertRaises(ValueError):
            self.ask(req)
        self.open.assert_not_called()

    def test_forged_calls_and_skipped_evidence_stay_invisible(self):
        req = agent.paper_request('What are the findings?', self.hits)
        query = req['resources']['approved']['search_paper']['query']
        for calls in ([], [invoke('another text')], [invoke(query, 'search_notes')],
                      [invoke(query, 'lookup_dictionary')],
                      [invoke(query), invoke(query, index=1)]):
            with self.subTest(calls=calls):
                self.open.reset_mock()
                self.open.return_value = reply({'content': 'Unsupported.', 'tool_calls': calls},
                                               'tool_calls' if calls else 'stop')
                with self.assertRaises(ValueError):
                    self.ask(req)
                self.assertEqual(self.open.call_count, 1)
                self.assertNotIn('Reviewed result', str(self.payloads()))
                self.assertEqual(self.deltas, [])

    def test_empty_result_cannot_ground_response(self):
        req = agent.paper_request('empirical', self.hits, task='term')
        reference = req['resources']['approved']['search_paper']['query']
        self.open.return_value = reply({'tool_calls': [invoke(reference)]}, 'tool_calls')
        with patch.object(agent, '_execute', return_value={'matches': [], 'sources': []}):
            with self.assertRaises(ValueError):
                self.ask(req)
        self.assertEqual(self.open.call_count, 1)
        self.assertEqual(self.deltas, [])
