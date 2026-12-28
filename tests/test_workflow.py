"""Exercise 0.2 using temporary notes, virtual responses, and no global hotkeys."""
import sys
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import appearance
import desktop
import library
import reading_panel
import server


class FileTests(unittest.TestCase):
    def test_text_loading(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'paper.txt'
            path.write_text('One.\fTwo.',encoding='utf-8-sig')
            self.assertEqual(library.load_document(path),'One.\fTwo.')
            with self.assertRaises(ValueError):
                library.load_document(path.with_suffix('.ini'))
            path.write_text(' ',encoding='utf-8')
            with self.assertRaises(ValueError):
                library.load_document(path)

    def test_pdfium(self):
        # A local one-page file with selectable text. No network or external files.
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'sample.pdf'
            stream = b'BT /F 14 Tf 22 310 Td (Sample linear regression.) Tj ET'
            objects = [b'<</Type/Catalog/Pages 2 0 R>>',b'<</Type/Pages/Kids[3 0 R]/Count 1>>',
                       b'<</Type/Page/MediaBox[0 0 420 420]/Parent 2 0 R/Resources<</Font<</F 4 0 R>>>>/Contents 5 0 R>>',
                       b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>',
                       b'<</Length %d>>\nstream\n'%len(stream)+stream+b'\nendstream']
            data = b'%PDF-1.4\n'
            xref = b'xref\n0 6\n0000000000 65535 f \n'
            for i,obj in enumerate(objects,1):
                xref+=b'%010d 00000 n \n'%len(data)
                data+=b'%d 0 obj\n'%i+obj+b'\nendobj\n'
            path.write_bytes(data+xref+b'trailer\n<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF'%len(data))
            self.assertIn('linear regression',library.load_document(path))


@unittest.skipUnless(sys.platform=='win32','Windows Tk only')
class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(server,'DATA',Path(self.enterContext(tempfile.TemporaryDirectory()))))
        server.init_data()
        server.save_settings({'dictionary':'offline','deepseek':{'key':'synthetic-test-key'}})
        self.enterContext(patch.object(desktop.Companion,'monitor_stable'))
        self.enterContext(patch.object(desktop.Companion,'register_hotkey',return_value=True))
        self.send=self.enterContext(patch.object(desktop.reader_agent,'answer',
                             return_value={'text':'Example response.','tools':['rank_senses']}))
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.update_idletasks)
        self.c=desktop.Companion(self.root, MagicMock(), None)
        self.c.worker=lambda fn,cb:cb(fn())

    def panel(self,kind):
        return reading_panel.open_tool(self.c,kind)

    def test_tools_and_note_confirmation(self):
        c=self.c
        c.use_selection('empirical', 'We used \0 evidence because the result was uncertain.')
        for dark in (True,False):
            appearance.apply(c,dark)
            p=self.panel('sentence')
            self.assertIn('because', p.out.get('1.0','end').lower())
            self.assertEqual(p.main.cget('state'),'disabled')
            p.close()
            p=self.panel('compare')
            p.other.set('theoretical')
            p.run()
            self.assertIn('theoretical',p.out.get('1.0','end'))
            p.close()
        p=self.panel('note')
        self.assertEqual(library.notes(),[])
        p.editor.insert('end',' Note detail.')
        p.save()
        self.assertEqual(library.notes()[0]['word'],'empirical')
        p=self.panel('library')
        self.assertIn('empirical',p.out.get('1.0','end'))
        p.browse()
        self.assertIn('Note detail',p.out.get('1.0','end'))
        with patch.object(reading_panel.messagebox,'askyesno',return_value=True):
            p.remove_note()
        self.assertEqual(library.notes(),[])
        p.close()
        self.send.assert_not_called()

    def test_approved_search_and_note(self):
        c=self.c
        c.use_selection('empirical','A separate \0 sentence.')
        c.apply_route('agent')
        c.paper_text = 'An empirical observation.\fUnrelated private data.'
        p=self.panel('paper')
        p.query.set('observation')
        self.assertIsNone(p.submission)
        p.run()
        self.assertIn('observation',p.out.get('1.0','end'))
        self.send.assert_not_called()
        p.main.invoke()
        self.assertEqual(self.send.call_args.args[1],'')
        self.assertNotIn('private',str(self.send.call_args))
        self.assertIn('approved',self.send.call_args.kwargs['resources'])
        self.assertFalse(c.chat.turns)
        p=self.panel('note')
        self.assertIn('Example response',p.editor.get('1.0','end'))
        self.assertEqual(p.query.get(),'observation')
        p.close()
        self.assertFalse(library.notes())
        c.ask('Explain the current word')
        self.assertEqual(self.send.call_args.args[3],[])
        self.assertEqual(self.send.call_args.kwargs['resources'],{})

    def test_stream_draft_replaced_or_cancelled(self):
        c=self.c
        c.use_selection('evidence')
        c.apply_route('agent')
        def pending(*a,**kw):
            kw['on_delta']('Draft text')
            cb,chunk=c.jobs.get_nowait()
            cb(chunk)
            self.assertIn('Draft text',c.output.get('1.0','end'))
            return {'text':'Final text', 'tools':[], 'sources':['Paper 1']}
        self.send.side_effect=pending
        c.ask('What?')
        result=c.output.get('1.0','end')
        self.assertNotIn('Draft text',result)
        self.assertEqual(result.count('Final text'),1)
        self.assertIn('Paper 1',result)
        delayed=[]
        c.worker=lambda run,cb:delayed.append((run,cb))
        c.ask('Again?')
        run,cb=delayed.pop()
        response=run()
        c.explain()
        cb(response)
        self.assertNotIn('Draft text',c.output.get('1.0','end'))
        self.assertEqual(len(c.chat.turns),1)
        c.clear_chat()
        self.assertNotIn('Final text',c.output.get('1.0','end'))
        self.assertIn('evidence',c.output.get('1.0','end'))

    def test_retrieved_sentence_without_headword(self):
        c=self.c
        c.apply_route('agent')
        c.use_selection('This sentence has no technical expressions.')
        self.send.assert_not_called()
        c.explain()
        self.assertEqual(self.send.call_args.args[1],'This sentence has no technical expressions.')

    def test_connection_check_is_manual(self):
        c=self.c
        with patch.object(desktop.reader_agent,'probe',return_value='Connected') as probe:
            c.open_settings(show_ai=True)
            tabs=next(w for w in c.preferences.winfo_children()[0].winfo_children()
                      if isinstance(w,desktop.ttk.Notebook))
            ai=tabs.nametowidget(tabs.select())
            probe.assert_not_called()
            button=next(b for w in ai.winfo_children() for b in w.winfo_children()
                        if isinstance(b,tk.Button) and b.cget('text')=='测试连接')
            button.invoke()
            probe.assert_called_once_with('synthetic-test-key','deepseek-flash')
            self.send.assert_not_called()

    def test_preview_dark_cancel_preserves_light_and_chat(self):
        c=self.c
        c.use_selection('empirical')
        c.apply_route('agent')
        c.ask('Why?')
        c.open_settings()
        wrap=c.preferences.winfo_children()[0]
        tabs=next(w for w in wrap.winfo_children() if isinstance(w,desktop.ttk.Notebook))
        looks=tabs.nametowidget(tabs.tabs()[3])
        dark=next(w for w in looks.winfo_children() if isinstance(w,tk.Checkbutton) and w.cget('text')=='夜间阅读')
        dark.invoke()
        self.assertTrue(c.dark)
        self.assertEqual(c.entry.cget('foreground'),'#f4eddb')
        next(w for w in wrap.winfo_children() if isinstance(w,tk.Button) and w.cget('text')=='取消').invoke()
        self.assertFalse(c.dark)
        self.assertEqual(len(c.chat.turns),1)
        self.assertNotIn('dark', server.settings().get('desktop',{}))
