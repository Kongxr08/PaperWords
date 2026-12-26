from pathlib import Path
import sys, tempfile, unittest, json, time
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'.'))
import server,offline

class Offline(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old=server.DATA
        self.addCleanup(setattr,server,'DATA',old)
        server.DATA=Path(self.tmp.name)
        server.init_data()

    def test_no_network(self):
        with patch('urllib.request.urlopen',side_effect=AssertionError('network')) as request:
            result=server.lookup_word(' empirical ')
            self.assertEqual(result['dictionary'],'offline')
            self.assertEqual({e['source'] for e in result['entries']},set(offline.SOURCES))
            self.assertTrue(result['entries'][0]['pronunciation'])
            self.assertIn('example',[b['kind'] for b in result['entries'][0]['senses'][0]['blocks']])
            for word in ('analysis','regression','ablation study','heteroscedasticity','hypotheses','INFER','machine learning','studies','empirical,'):
                self.assertTrue(server.lookup_word(word)['entries'],word)
            self.assertIn('hypothesis',[e['word'] for e in server.lookup_word('hypotheses')['entries']])
            self.assertTrue(any(b['kind']=='synonyms' for e in server.lookup_word('quick')['entries'] for s in e['senses'] for b in s['blocks']))
            self.assertFalse(server.lookup_word('zzzyyxxyzzxyzzy')['entries'])
            request.assert_not_called()
        with server.database() as db:
            self.assertEqual(db.execute("SELECT count FROM history WHERE word='hypotheses'").fetchone()[0],2)
            self.assertFalse(db.execute("SELECT 1 FROM history WHERE word='zzzyyxxyzzxyzzy'").fetchall())

    def test_upgrade(self):
        cfg={'keys':{'learners':'synthetic'},'dictionary':'learners','deepseek':{'key':'synthetic'}}
        (server.DATA/'settings.json').write_text(json.dumps(cfg))
        with patch('server.fetch_word') as fetch:
            self.assertEqual(server.lookup_word('test')['dictionary'],'offline')
            fetch.assert_not_called()
            self.assertEqual(server.settings()['keys'],cfg['keys'])
            server.save_settings(cfg)
            fetch.return_value={'entries':[],'suggestions':[]}
            self.assertIn('韦氏未收录',server.lookup_word('empirical')['notice'])
            fetch.assert_called_once()
            self.assertEqual(server.settings()['deepseek'],cfg['deepseek'])

    def test_index_boundaries(self):
        for n in (0,len(offline.index()[0])//2,len(offline.index()[0])-1):
            for k in list(offline.block(n))[::60]:
                self.assertTrue(offline.records(k))

