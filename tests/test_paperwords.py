import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / 'server.py'
import sys
sys.path.insert(0, str(path.parent))
spec = importlib.util.spec_from_file_location('paperwords', path)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

# Synthetic data in the official response structure, not real dictionary entries.
FIRST = {'sn': '1', 'dt': [['text', '{bc}a synthetic check'], ['vis', [{'t': 'Run a {it}test{/it}.'}]]], 'sdsense': {'dt': [['text', '{bc}a second sense']]}}
SECOND = {'dt': [['text', '{bc}{a_link|trial}'], ['vis', [{'t': 'A separate example.'}]]]}
PHRASE = {'drp': 'test phrase', 'def': [{'sseq': [[['sense', {'dt': [['text', '{bc}a phrase definition']]}]]]}]}
FIXTURE = [{'meta': {'id': 'test'}, 'hwi': {'hw': 'test'}, 'fl': 'noun', 'def': [{'sseq': [[['sense', FIRST]], [['pseq', [['sense', SECOND]]]]]}], 'dros': [PHRASE]}]

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        app.DATA = Path(cls.temp.name)
        app.init_data()
        cls.server = app.ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
        cls.url = 'http://127.0.0.1:' + str(cls.server.server_port)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def request(self, path, data=None, token=True):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['X-PaperWords-Token'] = app.TOKEN
        req = urllib.request.Request(self.url + path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(req) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_parser_nested_examples_and_phrases(self):
        entry = app.normalize(FIXTURE)['entries'][0]
        self.assertEqual(len(entry['senses']), 3)
        self.assertEqual(entry['senses'][0]['blocks'][1]['text'], 'Run a test.')
        self.assertEqual(entry['senses'][2]['blocks'][1]['text'], 'A separate example.')
        self.assertEqual(entry['phrases'][0]['word'], 'test phrase')
        self.assertEqual(app.normalize(['trial'])['suggestions'], ['trial'])
        self.assertEqual(app.normalize([{'shortdef': ['fallback']}])['entries'][0]['senses'][0]['blocks'][0]['text'], 'fallback')
        self.assertEqual(app.normalize([])['entries'], [])

    def test_http_workflow(self):
        self.assertEqual(self.request('/api/settings', {'dictionary': 'learners'}, token=False)[0], 403)
        local = self.request('/api/lookup', {'word': 'test'})[1]
        self.assertEqual(local['dictionary'], 'offline')
        self.assertTrue(local['entries'])
        self.request('/api/history/clear', {})
        fake_key = 'synthetic-key-123456789'
        self.assertEqual(self.request('/api/settings', {'dictionary': 'learners', 'key': fake_key})[0], 200)
        with patch.object(app, 'fetch_word', return_value=app.normalize(FIXTURE)):
            for _ in range(2):
                self.assertEqual(self.request('/api/lookup', {'word': 'test'})[0], 200)
        app.init_data()  # Reopening storage must preserve history.
        state = self.request('/api/state')[1]
        self.assertNotIn(fake_key, json.dumps(state))
        self.assertEqual(state['history'][0]['count'], 2)
        with patch.object(app, 'fetch_word', return_value=app.normalize(['test'])):
            self.assertEqual(self.request('/api/lookup', {'word': 'xtszttzzqx'})[1]['suggestions'], ['test'])
        self.assertTrue(self.request('/api/state')[1]['history'])
        self.assertEqual(self.request('/api/lookup', {'word': ''})[0], 400)
        with patch.object(app, 'fetch_word', side_effect=ValueError('network failure')):
            fallback = self.request('/api/lookup', {'word': 'test'})[1]
            self.assertEqual(fallback['dictionary'], 'offline')
            self.assertIn('network failure', fallback['notice'])
        self.request('/api/settings', {'dictionary': 'collegiate'})
        local = self.request('/api/lookup', {'word': 'test'})[1]
        self.assertEqual(local['dictionary'], 'offline')
        self.assertTrue(local['entries'])
        self.request('/api/history/clear', {})
        self.request('/api/history/clear', {})
        self.assertEqual(self.request('/api/state')[1]['history'], [])

    def test_web_wordbook(self):
        self.assertEqual(self.request('/api/mode', {'mode':'invalid'})[0],400)
        self.assertEqual(self.request('/api/mode', {'mode':'auto'})[0],200)
        self.assertEqual(self.request('/api/favorites', {}, token=False)[0],403)
        item={'word':'regression','context':'A regression in the software caused a bug.'}
        result=self.request('/api/lookup',dict(item,dictionary='offline'))[1]
        self.assertIn('bug',result['entries'][0]['senses'][0]['blocks'][0]['text'])
        code,items=self.request('/api/favorites',dict(item,action='add'))
        self.assertEqual(code,200)
        self.assertEqual(items[0]['context'],item['context'])
        self.request('/api/history/clear',{})
        self.assertEqual(self.request('/api/favorites',{})[1],items)
        self.assertEqual(self.request('/api/favorites',{'action':'remove','id':items[0]['id']}),(200,[]))

if __name__ == '__main__':
    unittest.main(verbosity=2)

