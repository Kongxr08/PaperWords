from pathlib import Path
import sys, tempfile, unittest, json
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.'))
import server,academic,offline
class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr,server,'DATA',server.DATA)
        server.DATA=Path(temp.name)
        server.init_data()

    def test_selection_boundaries(self):
        from desktop import selected_sentence
        a='We fitted a linear regression with two independent variables.'
        b='A regression in the software caused a bug after the update.'
        for sep in (' ', '\r\n\r\n'):
            self.assertEqual(selected_sentence('regression',(a+sep+b).replace('regression','\0',1)),a)
            self.assertEqual(selected_sentence('regression',a+sep+b.replace('regression','\0')),b)
        self.assertEqual(selected_sentence('regression','Smith et al. studied \0 in software. Another study.'),'Smith et al. studied regression in software.')
    def test_page_controls(self):
        import re
        html=(server.ROOT/'index.html').read_text('utf-8')
        self.assertFalse(set(re.findall(r"\$\('(\w+)'\)",html))-set(re.findall(r'id="(\w+)"',html)))
        self.assertEqual(html.count('<details'),html.count('</details>'))
    def test_context(self):
        with patch('urllib.request.urlopen',side_effect=AssertionError('network')):
            for context,expected in [('We fitted a linear regression with two independent variables.', 'association'),
                                      ('A regression in the software caused a bug after the update.', 'bug'),
                                      ('Childhood trauma and psychological regression.', 'psychotherapeutic'),
                                      ('The clinical trial found tumor regression.', 'cellular mass')]:
                r=server.lookup_word('regression',context=context)
                self.assertIn(expected,r['entries'][0]['senses'][0]['blocks'][0]['text'])
        self.assertEqual(server.favorites(),[])
        with server.database() as db:
            self.assertEqual(db.execute('SELECT word,count FROM history').fetchall(),[('regression',4)])

    def test_rank_preserves_senses(self):
        def senses(rows):
            return sorted(json.dumps(s) for e in rows for s in e['senses'])
        original=offline.lookup('regression')['entries']
        for mode in academic.MODES:
            rows=offline.lookup('regression')['entries']
            academic.prioritize(rows,'regression','a software bug',mode)
            self.assertEqual(senses(rows),senses(original))
            if mode=='off':self.assertEqual(rows,original)
            if mode=='stats':self.assertEqual(rows[0]['senses'][0]['label'],'statistics')
    def test_sentences(self):
        a=server.favorite('Study','A study.',True)
        self.assertEqual(server.favorite('study','A study.',True),a)
        b=server.favorite('study','New study.',True)
        self.assertNotEqual(a,b)
        server.init_data()
        self.assertEqual(len(server.favorites()),2)
        server.remove_favorite(a)
        self.assertEqual(server.favorites()[0]['context'],'New study.')
        for w,c in [('',''),('123',''),('study','x'*1501)]:
            with self.assertRaises(ValueError): server.favorite(w,c,True)
    def test_online_only_sends_term(self):
        server.save_settings(dict(dictionary='learners',keys={'learners':'demo'}))
        with patch('server.fetch_word',return_value={'entries':[],'suggestions':[]}) as send:
            server.lookup_word('study',context='Private sentence.')
            send.assert_called_once_with('study','learners','demo')

