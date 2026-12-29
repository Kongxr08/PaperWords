"""Only synthetic data in an isolated profile. No reader UI, files or network."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import learning
import server


class MemoryTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(server, 'DATA', Path(folder)))
        self.today = date(2028, 2, 28)
        self.clock = self.enterContext(patch.object(learning, '_today', return_value=self.today))
        # Model an existing 0.2 profile, before the first call to initialize().
        with server.database() as db:
            db.execute('''CREATE TABLE history (word TEXT, dictionary TEXT, searched_at TEXT,
                          count INTEGER, PRIMARY KEY(word,dictionary))''')

    def test_old_profile_migration_per_database(self):
        source = [('linear regression', 'offline', '2027-07-01T12:00:00', 3),
                  ('Linear  regression', 'learners', '2027-07-03T12:00:00', 5),
                  ('Another word.', 'offline', 'not a timestamp', 8),
                  ('test', 'offline', 'not a timestamp', 1)]
        with server.database() as db:
            db.executemany('INSERT INTO history VALUES (?,?,?,?)', source)
        learning.initialize()
        learning.initialize()
        old = learning.summary('LINEAR REGRESSION')
        self.assertEqual(old['count'], 8)
        self.assertEqual((old['first_seen'],old['last_seen']), ('2027-07-01','2027-07-03'))
        self.assertTrue(old['is_due'])
        self.assertEqual(learning.summary('test')['first_seen'], '2028-02-28')
        self.assertEqual(len(learning.rows()), 2)
        with server.database() as db:
            self.assertEqual(db.execute('SELECT * FROM history ORDER BY rowid').fetchall(),source)
            db.execute("UPDATE history SET count=count+1 WHERE dictionary='learners'")
        self.assertEqual(learning.record('linear regression')['count'],9)
        with tempfile.TemporaryDirectory() as other, patch.object(server,'DATA',Path(other)):
            server.init_data()
            self.assertEqual(learning.rows(),[])
        self.assertEqual(learning.summary('linear regression')['count'],9)

    def test_term_validation_and_no_paths(self):
        for invalid in [None, '', 4, '123', '这是一句话', 'A full sentence.', 'word\nsentence',
                        'How does this work?', 'private@domain.test', r'C:\private\name.pdf',
                        'one two three four five six seven eight', 'z'*101, 'sk-'+'x'*32]:
            self.assertIsNone(learning.record(invalid))
        self.assertEqual(learning.rows(),[])
        for valid in ['β-cell', '3D Gaussian Splatting', "Bayes’ theorem", 'C++', 'U.S.', 'naïve']:
            self.assertIsNotNone(learning.record(valid))
        item = learning.record('opacity', 'untrusted sentence', r'C:\private\Example.pdf')
        self.assertEqual((item['field'],item['papers']),('auto',['Example.pdf']))
        learning.record('opacity', 'cs', 'first line\ntext of paper')
        self.assertEqual(learning.summary('opacity')['papers'], ['Example.pdf'])
        with server.database() as db:
            stored = '\n'.join(db.iterdump())
        self.assertNotIn('private',stored)
        self.assertNotIn('untrusted',stored)
        self.assertNotIn('text of paper',stored)

    def test_group_papers_and_aliases(self):
        learning.record('self‑attention','计算机科学','Journal A.pdf')
        self.clock.return_value = self.today+timedelta(days=1)
        learning.record('Self-attention','auto','JOURNAL A.PDF')
        learning.record('self-attention','auto','论文 B.pdf')
        learning.record('self-attention')
        item = learning.summary('self–attention')
        self.assertEqual(item['count'],4)
        self.assertEqual(item['field'],'cs')
        self.assertEqual(item['last_seen'],'2028-02-29')
        self.assertEqual(item['first_seen'],'2028-02-28')
        self.assertEqual(item['paper_counts'],{'Journal A.pdf':2,'论文 B.pdf':1})
        self.assertEqual(learning.rows('journal a',limit=1),[item])
        self.assertEqual(learning.rows('论文'),[item])
        self.assertEqual(learning.rows('%'),[])
        self.assertEqual(learning.rows(limit=0),[])
        self.assertEqual(learning.rows(limit=None),[item])

    def test_dates_and_spacing(self):
        for rating, days in [('again',1),('hard',2),('good',4),('easy',7)]:
            learning.record(rating)
            item=learning.review(rating,rating)
            self.assertEqual(item['reviews'],1)
            self.assertEqual(item['rating'],rating)
            self.assertEqual(item['interval'],days)
            self.assertEqual(item['due'],(self.today+timedelta(days=days)).isoformat())
            self.assertEqual(item['count'],1)
            self.assertFalse(item['is_due'])
        self.assertEqual(learning.rows(due_only=True),[])
        self.clock.return_value = date(2028,2,29)
        self.assertEqual([item['word'] for item in learning.rows(due_only=True)],['again'])
        self.clock.return_value = date(2028,3,3)
        self.assertEqual(learning.review('good','good')['interval'],8)
        self.assertFalse(learning.record('good')['is_due'])
        self.assertEqual(learning.review('good','again')['interval'],1)
        with self.assertRaises(ValueError):
            learning.review('good','invalid')
        self.assertIsNone(learning.review('absent','again'))
        self.clock.return_value = date(2028,12,31)
        self.assertEqual(learning.review('again','again')['due'],'2029-01-01')

    def test_forget_clear_restart_and_new_lookup(self):
        with server.database() as db:
            db.execute("INSERT INTO history VALUES ('prior','offline','2026-02-28',3)")
        server.init_data()
        learning.record('prior','stats','Paper')
        server.favorite('prior','A saved sentence.',save=True)
        self.assertTrue(learning.forget('Prior'))
        self.assertFalse(learning.forget('Prior'))
        learning.initialize()
        self.assertIsNone(learning.summary('prior'))
        fresh = learning.record('Prior')
        self.assertEqual((fresh['count'],fresh['papers']), (1,[]))
        learning.record('bias','stats','Paper')
        self.assertEqual(learning.clear(),2)
        server.init_data()
        self.assertEqual(learning.rows(),[])
        self.assertEqual(len(server.favorites()),1)
        with server.database() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM history').fetchone(),(1,))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM learning_sources').fetchone(),(0,))

    def test_related_ranking(self):
        learning.record('attention','cs','One')
        learning.record('attention','cs','Two')
        learning.record('encoder','cs','One')
        learning.record('feature','cs')
        learning.record('covariance','stats','One')
        learning.record('covariance','stats','Two')
        learning.record('cell','bio')
        self.assertEqual(learning.related('attention'),['covariance','encoder','feature'])
        self.assertEqual(learning.related('attention',limit=1),['covariance'])
        self.assertEqual(learning.related('unknown'),[])
        learning.record('red')
        learning.record('blue')
        self.assertEqual(learning.related('blue'),[])

    def test_concurrent_initialize_and_record(self):
        with server.database() as db:
            db.execute("INSERT INTO history VALUES ('word','offline','2026-02-28',10)")
        def write(_):
            learning.initialize()
            return learning.record('word','cs','Test')['count']
        with ThreadPoolExecutor(max_workers=6) as pool:
            counts=list(pool.map(write,range(18)))
        self.assertEqual(sorted(counts),list(range(11,29)))
        self.assertEqual(learning.summary('word')['paper_counts'],{'Test':18})


if __name__ == '__main__':
    unittest.main()
