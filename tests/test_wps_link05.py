"""WPS integration contract tests. No live windows, saved documents or API keys."""
import base64
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
import wps_link as link
from paper_index import PaperIndex


class IdentityTests(unittest.TestCase):
    def test_titles(self):
        for caption in ('Review 2024.pdf - WPS Office', '*Review 2024.pdf',
                        'Review 2024.pdf* — WPS PDF', 'Review 2024.pdf'):
            self.assertEqual(link._title(caption),('Review 2024.pdf',''))
        self.assertEqual(link._title(r'D:\论文\试验.PDF - WPS'),
                         ('试验.PDF',r'D:\论文\试验.PDF'))
        for invalid in ('x.pdf.exe','x.pdf - Editor','untitled','论文.docx - WPS',
                        'https://example.invalid/x.pdf',r'\\host\file.pdf'):
            self.assertIsNone(link._title(invalid))

    @unittest.skipUnless(sys.platform=='win32','Windows')
    def test_only_one_visible_same_process_document_view(self):
        user=Mock()
        user.EnumChildWindows.side_effect=lambda h,visit,p:[visit(child,p) for child in range(1,5)]
        user.GetWindowThreadProcessId.side_effect=lambda h,p:setattr(p._obj,'value',22 if h!=2 else 24) or 1
        user.IsWindowVisible.side_effect=lambda h:h!=3
        user.GetWindowTextW.side_effect=lambda h,b,n:setattr(b,'value',
            'test.pdf - WPS PDF' if h!=4 else 'another.pdf - WPS PDF') or 1
        self.assertEqual(link._pdf_view(user,10,22,'test.pdf'),1)
        user.IsWindowVisible.side_effect=None
        user.IsWindowVisible.return_value=True
        self.assertIsNone(link._pdf_view(user,10,22,'test.pdf'))

    @unittest.skipUnless(sys.platform=='win32','Windows')
    def test_foreground_only_and_known_selection_owner(self):
        user,kernel=Mock(),Mock()
        user.GetForegroundWindow.return_value=300
        def pid(window,out):
            out._obj.value=22
            return 17
        user.GetWindowThreadProcessId.side_effect=pid
        def process(handle,flags,buffer,size):
            buffer.value=r'D:\Apps\WPS.exe'
            return True
        kernel.QueryFullProcessImageNameW.side_effect=process
        def title(window,buffer,size):
            buffer.value='demo.pdf - WPS Office'
            return len(buffer.value)
        user.GetWindowTextW.side_effect=title
        with patch.object(link,'_api',return_value=(user,kernel)):
            self.assertEqual(link.active_pdf(),dict(name='demo.pdf',path='',hwnd=300,pid=22))
            self.assertEqual(link.active_pdf(301)['hwnd'],301)
            user.GetWindowTextW.reset_mock()
            kernel.QueryFullProcessImageNameW.side_effect=lambda h,f,b,s:setattr(b,'value','abc.exe') or True
            self.assertIsNone(link.active_pdf())
            user.GetWindowTextW.assert_not_called()
            self.assertEqual(kernel.CloseHandle.call_count,3)

    def test_enrich_requires_selected_tab_and_stable_foreground(self):
        doc=dict(name='abc.pdf',path='',hwnd=17,pid=18)
        def fake(path):
            return SimpleNamespace(returncode=0,stdout=base64.b64encode(path.encode('utf8')))
        with patch.object(link,'active_pdf',return_value=doc) as active, \
                patch.object(link.subprocess,'run') as helper:
            helper.return_value=fake(r'D:\new\another.pdf')
            self.assertEqual(link.enrich(doc),doc)
            helper.return_value=fake(r'D:\new\abc.pdf')
            self.assertEqual(link.enrich(doc)['path'],r'D:\new\abc.pdf')
            self.assertEqual(doc['path'],'')
            active.side_effect=[doc,None]
            self.assertIsNone(link.enrich(doc))


class ProgressTests(unittest.TestCase):
    def setUp(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server,'DATA',folder/'profile'))
        server.init_data()
        self.a=folder/'demo.pdf'
        self.b=folder/'other'/'demo.pdf'
        self.b.parent.mkdir()
        for path in (self.a,self.b):
            path.write_bytes(b'%PDF-1.7\n')
        self.doc=dict(name=self.a.name,path='',pid=5,hwnd=23)
        self.full=dict(self.doc,path=str(self.a))

    def test_no_guessing_even_when_there_is_only_one_basename_match(self):
        with patch.object(link,'_stamp',side_effect=AssertionError('unapproved file')):
            self.assertEqual(link.resolve(self.full)['status'],'new')
        self.assertIsNone(link.remember(self.a,page=4))
        self.assertFalse(link.recent())
        entry=link.confirm(self.doc,self.a)
        self.assertEqual(entry['path'],str(self.a))
        self.assertEqual(link.resolve(self.doc)['status'],'confirm')
        self.assertEqual(link.resolve(self.full)['status'],'linked')
        self.assertEqual(link.resolve(dict(self.doc,path=str(self.b)))['status'],'new')
        link.confirm(self.doc,self.b)
        self.assertEqual(link.resolve(self.doc)['status'],'ambiguous')
        self.assertEqual(len(link.resolve(self.doc)['candidates']),2)
        self.assertEqual(link.resolve(self.full)['record']['path'],str(self.a))

    def test_changed_missing_and_forget(self):
        link.confirm(self.doc,self.a)
        link.remember(self.a,page=4,word='empirical')
        link.remember(self.a,question='What method?')
        item=link.confirm(self.full,self.a)
        self.assertEqual((item['page'],item['word'],item['question']),(4,'empirical','What method?'))
        self.a.write_bytes(b'%PDF-1.7\nrevised\n')
        self.assertEqual(link.resolve(self.full)['status'],'changed')
        self.assertEqual(link.confirm(self.doc,self.a)['page'],0)
        self.assertEqual(link.recent()[0]['question'],'')
        self.a.unlink()
        self.assertEqual(link.resolve(self.full)['status'],'missing')
        self.assertTrue(link.forget(self.a))
        self.assertFalse(link.recent())
        self.assertIsNone(link.remember(self.a,word='gone'))

    def test_mismatch_and_nonlocal_rejected(self):
        for path in (self.b,'demo.pdf','demo.txt',r'\\host\share\demo.pdf'):
            with self.assertRaises(ValueError):
                link.confirm(self.full,path)
        with self.assertRaises(ValueError):
            link.confirm(dict(self.doc,name='other.pdf'),self.a)
        self.assertFalse(link.recent())


class PassageTests(unittest.TestCase):
    def setUp(self):
        self.idx=PaperIndex('Introduction\nPrior work addressed sample quality.\n\n'
            'We used empirical data. The model failed in winter.\n\n'
            'These findings are sensitive to noise.\f'
            'Results\nAn empirical result upholds the null hypothesis.\f'
            'References\nA paper on empirical evidence.')

    def test_context_and_adjacent_paragraphs(self):
        hit=link.locate(self.idx,'empirical','\x01We used \0 data.')
        self.assertEqual(hit['sentence'],'We used empirical data.')
        self.assertIn('Prior work',hit['before'])
        self.assertIn('findings',hit['after'])
        self.assertEqual((hit['page'],hit['paragraph']),(1,2))
        self.assertEqual(link.locate(self.idx,'empirical',page=2)['page'],2)
        self.assertIsNone(link.locate(self.idx,'empirical'))
        self.assertIsNone(link.locate(self.idx,'noise','Our noise survey.'))
        self.assertIsNone(link.locate(self.idx,'impulse'))
        self.assertIsNone(link.locate(self.idx,'evidence'))

    def test_phrase_matching_ocr_wrap_and_abbreviations(self):
        idx=PaperIndex('As shown in Fig. 3, linear regres-\nsion fit the data. '
                       'A regressionist disagreed.')
        hit=link.locate(idx,'linear regression')
        self.assertEqual(hit['sentence'],'As shown in Fig. 3, linear regression fit the data.')
        self.assertEqual(link.locate(idx,'regression')['sentence'],hit['sentence'])
        self.assertIsNone(link.locate(idx,'gress'))
        self.assertIsNone(link.locate(idx,''))
