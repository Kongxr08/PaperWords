"""Regression tests for the online path using synthetic, in-memory transports only."""
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reader_agent as agent


def stream(*deltas, reason='stop'):
    events = [b': keep-alive', b'']
    for delta in deltas:
        obj = {'choices': [{'index': 0, 'delta': delta, 'finish_reason': None}]}
        events.append(b'data: '+json.dumps(obj, ensure_ascii=False).encode('utf-8'))
    if reason:
        obj = {'choices': [{'delta': {}, 'finish_reason': reason}], 'usage': {'completion_tokens': 4}}
        events.append(b'data: '+json.dumps(obj).encode('utf-8'))
        events.append(b'data: [DONE]')
    return io.BytesIO(b'\r\n\r\n'.join(events))


def call(name, args='{}', idx=0):
    return {'tool_calls': [{'index': idx, 'type': 'function', 'id': 'call_'+str(idx),
                            'function': {'name': name, 'arguments': args}}]}


class StreamingTests(unittest.TestCase):
    def setUp(self):
        self.key = 'test-only-credential'
        self.config = self.enterContext(patch.object(agent.server, 'settings',
            return_value={'deepseek': {'key': self.key}}))
        self.opener = self.enterContext(patch.object(agent.urllib.request, 'build_opener'))
        self.open = self.opener.return_value.open
        self.chunks = []

    def ask(self, **kwargs):
        return agent.answer('empirical', 'We used empirical evidence.', 'Explain.', [],
                            mode='agent', on_delta=self.chunks.append, **kwargs)

    def payload(self, n):
        request = self.open.call_args_list[n].args[0]
        self.assertNotIn(self.key.encode(), request.data)
        self.assertEqual(request.full_url, 'https://api.deepseek.com/chat/completions')
        return json.loads(request.data)

    def test_incremental_text_and_heartbeat(self):
        self.open.return_value = stream({'role': 'assistant'}, {'reasoning_content': 'internal'},
                                        {'content': '依据'}, {'content': ' observation.'})
        self.assertEqual(self.ask()['text'], '依据 observation.')
        self.assertTrue(self.payload(0)['stream'])
        self.assertEqual(self.chunks, ['依据', ' observation.'])

    def test_parallel_fragmented_tools(self):
        first = call('lookup_', '{"term":')
        first['tool_calls'].extend(call('rank_senses', '{', 1)['tool_calls'])
        tail = {'tool_calls': [
            {'index': 1, 'function': {'arguments': '}'}},
            {'index': 0, 'function': {'name': 'dictionary', 'arguments': '"empirical"}'}}]}
        self.open.side_effect = [stream(first, tail, reason='tool_calls'),
                                 stream({'content': 'Observed.'})]
        answer = self.ask()
        self.assertEqual(answer['tools'], ['lookup_dictionary', 'rank_senses'])
        self.assertTrue(any('Wiktionary' in s for s in answer['sources']))
        self.assertEqual(self.chunks, ['Observed.'])
        msg, a, b = self.payload(1)['messages'][-3:]
        self.assertEqual(msg['tool_calls'][0]['function']['arguments'], '{"term":"empirical"}')
        self.assertEqual([a['tool_call_id'], b['tool_call_id']], ['call_0', 'call_1'])

    def test_scoped_tools_only_and_source_cap(self):
        extra = MagicMock()
        extra.schemas.return_value = [agent._tool('search_paper', 'Find matching excerpts.',
                                                   {'query': {'type': 'string'}})]
        extra.execute.return_value = {'text': 'permitted excerpt',
                                      'sources': ['1', '1']+[str(i) for i in range(2, 12)]}
        resources = {'paper': 'private full text'}
        with patch.dict(sys.modules, {'reading_tools': extra}):
            self.open.return_value = stream(call('search_notes'), reason='tool_calls')
            with self.assertRaisesRegex(ValueError, '工具'):
                self.ask(resources=resources)
            extra.execute.assert_not_called()
            self.open.side_effect = [
                stream(call('search_paper', '{"query":"data"}'), reason='tool_calls'),
                stream({'content': 'Answer.'})]
            result = self.ask(resources=resources)
        extra.execute.assert_called_once_with('search_paper', {'query': 'data'}, 'empirical',
                                              'We used empirical evidence.', 'auto', {})
        self.assertEqual(result['sources'], [str(n) for n in range(1, 9)])
        self.assertIn('permitted excerpt', str(self.payload(2)))
        for i in range(3):
            self.assertNotIn(resources['paper'], str(self.payload(i)))

    def test_cancel_before_next_fragment(self):
        raw = stream({'content': 'a'}, {'content': 'b'})
        self.open.return_value = raw
        with self.assertRaisesRegex(ValueError, '取消'):
            self.ask(cancelled=lambda: bool(self.chunks))
        self.assertEqual(self.chunks, ['a'])
        self.assertTrue(raw.closed)
        self.assertEqual(self.open.call_count, 1)

    def test_search_uses_only_approved_excerpts(self):
        resources = {'approved': {'search_paper': {
            'query': 'empirical',
            'result': {'matches': [{'source': 'Paper p. 3', 'text': 'Approved excerpt.'}],
                       'unused': 'Not shared.'}}}}
        self.open.side_effect = [
            stream({'content': 'Unverified.'}, call('search_paper', '{"query":"empirical"}'),
                   reason='tool_calls'),
            stream({'content': 'Explanation.'})]
        result = self.ask(resources=resources)
        first, last = self.payload(0), self.payload(1)
        self.assertEqual(first['tool_choice'], {'type':'function', 'function':{'name':'search_paper'}})
        self.assertEqual(last['tool_choice'], 'auto')
        self.assertEqual(self.chunks, ['Explanation.'])
        names = {t['function']['name'] for t in first['tools']}
        self.assertIn('analyze_sentence', names)
        self.assertIn('compare_terms', names)
        self.assertIn('search_paper', names)
        self.assertNotIn('search_notes', names)
        self.assertNotIn('Approved excerpt.', str(first))
        self.assertNotIn('Not shared.', str(last))
        self.assertIn('Approved excerpt.', last['messages'][-1]['content'])
        self.assertEqual(result['sources'], ['Paper p. 3'])
        self.assertEqual(result['tools'], ['search_paper'])

    def test_no_display_until_approved_search_is_grounded(self):
        resources = {'approved': {'search_notes': {
            'query': 'empirical',
            'result': {'matches': [{'source': 'My notes', 'text': 'Example.'}]}}}}
        for i, raw in enumerate((
                stream({'content': 'Made up citation.'}),
                stream({'content': 'Unverified.'}, call('rank_senses'), reason='tool_calls'),
                stream(call('search_notes', '{"query":"unrelated"}'), reason='tool_calls'))):
            self.open.return_value = raw
            with self.assertRaisesRegex(ValueError, '检索'):
                self.ask(resources=resources)
            self.assertEqual(self.chunks, [])
            self.assertEqual(self.open.call_count, i+1)
            self.assertEqual(self.payload(i)['tool_choice']['function']['name'], 'search_notes')

    def test_nonstream_approved_search_cannot_be_skipped(self):
        resources = {'approved': {'search_paper': {
            'query': 'empirical',
            'result': {'matches': [{'source': 'Paper', 'text': 'Example.'}]}}}}
        self.open.return_value = io.BytesIO(
            b'{"choices":[{"message":{"content":"Unsupported."},"finish_reason":"stop"}]}')
        with self.assertRaisesRegex(ValueError, '检索'):
            agent.answer('empirical', '', '', [], mode='smart', resources=resources)
        self.assertEqual(self.open.call_count, 1)

    def test_invalid_approval_cannot_fall_back_to_chat(self):
        for invalid in ('wrong', {'search_paper': {'query':'x'}}, {'other':{}}):
            with self.assertRaisesRegex(ValueError, '核对'):
                self.ask(resources={'approved': invalid})
        self.open.assert_not_called()

    def test_unreviewed_local_inputs_are_not_exposed_as_search_tools(self):
        raw = {'paper': 'Secret paper. Empirical data.',
               'notes': [{'word': 'empirical', 'note': 'Secret note.'}]}
        for i, name in enumerate(('search_paper', 'search_notes')):
            self.open.return_value = stream(call(name, '{"query":"empirical"}'), reason='tool_calls')
            with self.assertRaisesRegex(ValueError, '工具'):
                self.ask(resources=raw)
            payload = self.payload(i)
            self.assertNotIn('Secret', str(payload))
            self.assertNotIn(name, {t['function']['name'] for t in payload['tools']})

    def test_stream_deadline(self):
        self.open.return_value = stream({'content': 'late'})
        with patch.object(agent.time, 'monotonic', side_effect=[0, 0, 0, 0, 46]):
            with self.assertRaisesRegex(ValueError, '超时'):
                self.ask()
        self.assertEqual(self.chunks, [])

    def test_malformed_streams_never_become_a_completed_answer(self):
        for raw in (stream({'content': 'partial'}, reason=None),
                    stream(call('unknown'), reason='tool_calls'),
                    stream(call('lookup_dictionary', 'x'*513), reason='tool_calls'),
                    stream({'content': 'cut short'}, reason='length'),
                    io.BytesIO(b'data: [DONE]'),
                    io.BytesIO(b'data: {"error":"test-only-credential"}'),
                    io.BytesIO(b'data: '+b'x'*65536)):
            self.open.return_value = raw
            with self.assertRaises(ValueError) as caught:
                self.ask()
            self.assertNotIn(self.key, str(caught.exception))
            self.assertTrue(raw.closed)

    def test_probe_is_get_only_and_never_reads_settings(self):
        raw = b'{"object":"list","data":[{"id":"deepseek-flash"}]}'
        self.open.side_effect = [io.BytesIO(raw), io.BytesIO(raw), HTTPError('url', 401, self.key, {}, None)]
        self.assertIn('连接成功', agent.probe(self.key, 'deepseek-flash'))
        with self.assertRaisesRegex(ValueError, '未找到'):
            agent.probe(self.key, 'unlisted')
        with self.assertRaisesRegex(ValueError, 'Key') as caught:
            agent.probe(self.key, 'deepseek-flash')
        self.assertNotIn(self.key, str(caught.exception))
        for req in self.open.call_args_list:
            request = req.args[0]
            self.assertEqual(request.get_method(), 'GET')
            self.assertEqual(request.full_url, 'https://api.deepseek.com/models')
            self.assertIsNone(request.data)
        self.config.assert_not_called()
        self.assertIsInstance(self.opener.call_args.args[0], agent._NoRedirect)


if __name__ == '__main__':
    unittest.main()
