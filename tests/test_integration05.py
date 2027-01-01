"""Desktop integration checks with isolated local data and no live services."""
import sys
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import appearance
import desktop
import evidence_view
import paper_view
from paper_index import PaperIndex
import reader_style
import reading_panel
import server
import wps_link

PAPER='Methods\nPrior estimates used two sensors.\n\nWe sampled empirical data.\n\nOnly one device remained.\fResults\nThe accuracy was 82%.'


class StyleTests(unittest.TestCase):
    def test_styles_and_scale(self):
        self.assertEqual(reader_style.values({'opacity':1,'line_gap':55}),reader_style.DEFAULTS)
        self.assertEqual(reader_style.font_scale({},96),1)
        self.assertGreater(reader_style.font_scale({},192),1)
        self.assertLessEqual(reader_style.font_scale({'text_size':120},384),1.4)

    def test_speech_plain_text(self):
        with patch.object(reader_style.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as send:
            self.assertEqual(reader_style.pronounce('academic  <example>',check=True),'')
            self.assertNotIn('example',str(send.call_args.args[0]))
            self.assertEqual(send.call_args.kwargs['input'],b'academic <example>\n')
            self.assertIn('--check',send.call_args.args[0])
            self.assertTrue(reader_style.pronounce('123'))
            send.assert_called_once()

    def test_exit_timer(self):
        app=MagicMock(compact=True,pinned=False,dismiss_ms=1000,ai_busy=False,pending=False,speaking=False)
        app.root.grab_current.return_value=None
        app.root.winfo_pointerxy.return_value=(1000,200)
        app.root.winfo_rootx.return_value=10
        app.root.winfo_width.return_value=340
        dismiss=reader_style.Dismiss(app)
        dismiss.leave()
        app.root.after.assert_not_called()
        dismiss.enter()
        dismiss.leave()
        app.root.after.assert_called_once()
        app.pinned=True
        dismiss.check()
        app.hide.assert_not_called()
        app.pinned=False
        dismiss.check()
        app.hide.assert_called_once()


@unittest.skipUnless(sys.platform=='win32','Windows desktop')
class CompanionTests(unittest.TestCase):
    def setUp(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server,'DATA',folder))
        server.init_data()
        server.save_settings({'dictionary':'offline','deepseek':{'key':'synthetic-test-05'}})
        self.enterContext(patch.object(desktop.Companion,'register_hotkey',return_value=True))
        self.enterContext(patch.object(desktop.Companion,'monitor_stable'))
        self.enterContext(patch.object(wps_link,'enrich',side_effect=lambda d:d))
        self.enterContext(patch.object(desktop.wps_reader.library,
                                     'load_document',return_value=PAPER))
        self.send=self.enterContext(patch.object(desktop.reader_agent,'answer'))
        root=self.root=tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.addCleanup(root.update_idletasks)
        self.c=c=desktop.Companion(root,MagicMock(),None)
        c.worker=lambda f,done:done(f())
        c.apply_route('agent')
        pdf=folder/'paper.pdf'
        pdf.write_bytes(b'%PDF-1.7\n')
        self.doc=dict(path=str(pdf),name=pdf.name,hwnd=1,pid=2)

    def test_no_load_without_confirmation_and_resume(self):
        c=self.c
        c.wps.observe(self.doc)
        self.assertTrue(c.wps.pending)
        self.assertFalse(c.paper_text)
        c.wps.load(wps_link.confirm(self.doc,self.doc['path']))
        c.use_selection('empirical',wps=True)
        self.assertEqual(c.paper_nearby['before'],'Prior estimates used two sensors.')
        self.assertEqual(c.topic()[1],'We sampled empirical data.')
        self.assertTrue(c.review)
        self.assertNotIn('Only one',c.topic()[1])
        self.send.assert_not_called()
        c.wps.remember(question='What was the outcome?')
        c.wps.observe(dict(self.doc,name='new.pdf',path=''))
        self.assertFalse(c.paper_text or c.paper_nearby or c.paper_turns)
        self.assertFalse(c.topic()[1] or c.bound_context or c.chat.turns)
        c.wps.observe(self.doc)
        self.assertEqual(c.wps.record['page'],1)
        self.assertEqual(c.wps.record['question'],'What was the outcome?')
        p=reading_panel.open_tool(c,'paper')
        self.assertTrue(p.resume_btn.winfo_manager())
        p.recall_question()
        self.assertEqual(p.query.get(),'What was the outcome?')
        p.close()
        self.send.assert_not_called()

    def test_return_to_confirmed_view_and_reopen(self):
        c=self.c
        doc=dict(self.doc,path='',view=41)
        c.wps.observe(doc)
        c.wps.load(wps_link.confirm(doc,self.doc['path']))
        c.wps.observe(dict(doc,name='other.pdf',view=42))
        self.assertFalse(c.paper_text)
        c.wps.observe(doc)
        self.assertEqual(c.paper_text,PAPER)
        c.wps.observe(dict(doc,view=43))
        self.assertFalse(c.paper_text)
        dialog=c.wps.open()
        self.assertEqual(dialog.path,self.doc['path'])
        with patch.object(wps_link,'active_pdf',return_value=doc):
            dialog.bind()
        self.assertFalse(c.paper_text)
        dialog.win.destroy()
        self.send.assert_not_called()

    def test_no_reuse_across_shared_views_or_replaced_files(self):
        c=self.c
        doc=dict(self.doc,path='',view=42)
        rec=wps_link.confirm(doc,self.doc['path'])
        for view in (42,41):
            c.wps.observe(doc)
            c.wps.load(rec)
            c.wps.observe(dict(doc,name='other.pdf',view=view))
            if view!=42:
                Path(rec['path']).write_bytes(b'%PDF-1.7\nchanged')
            c.wps.observe(doc)
            self.assertFalse(c.paper_text)
            self.assertTrue(c.wps.pending)
        self.send.assert_not_called()

    def test_ambiguous_name_never_prefilled_or_restored(self):
        c=self.c
        doc=dict(self.doc,path='',view=42)
        c.wps.observe(doc)
        c.wps.load(wps_link.confirm(doc,self.doc['path']))
        other=Path(self.doc['path']).parent/'other'/doc['name']
        other.parent.mkdir()
        other.write_bytes(b'%PDF-1.7\n')
        wps_link.confirm(doc,str(other))
        c.wps.observe(dict(doc,name='other.pdf',view=44))
        c.wps.observe(doc)
        self.assertFalse(c.paper_text)
        dialog=c.wps.open()
        self.assertFalse(dialog.path)
        dialog.win.destroy()
        self.send.assert_not_called()

    def test_keep_hand_edited_sentence_on_switch(self):
        c=self.c
        c.wps.observe(self.doc)
        c.wps.load(wps_link.confirm(self.doc,self.doc['path']))
        c.use_selection('empirical',wps=True)
        c.context.delete('1.0','end')
        c.context.insert('1.0','My own sentence.')
        c.wps.observe(dict(self.doc,name='other.pdf',path=''))
        self.assertEqual(c.topic()[1],'My own sentence.')
        self.send.assert_not_called()

    def test_switch_during_paper_stream(self):
        c=self.c
        paper_view.attach(c,PAPER,'test.pdf',PaperIndex(PAPER))
        panel=reading_panel.open_tool(c,'paper')
        panel.preset('What were the main findings?')
        wait=[]
        c.worker=lambda f,d:wait.append((f,d))
        panel.send()
        self.assertTrue(c.ai_busy)
        run,done=wait.pop()
        self.send.return_value={'tools':['search_paper'],'text':'stale'}
        result=run()
        paper_view.attach(c,'Other text','other.pdf',PaperIndex('Other text'))
        self.assertFalse(c.ai_busy)
        self.assertTrue(self.send.call_args.kwargs['cancelled']())
        done(result)
        self.assertFalse(c.paper_turns or c.last_answer)
        self.assertNotIn('stale',c.output.get('1.0','end'))

    def test_switch_during_background_load(self):
        c=self.c
        rec=wps_link.confirm(self.doc,self.doc['path'])
        wait=[]
        c.worker=lambda f,d:wait.append((f,d))
        c.wps.load(rec)
        paper_view.attach(c,'Replacement','new.txt',PaperIndex('Replacement'))
        run,done=wait.pop()
        done(run())
        self.assertEqual(c.paper_name,'new.txt')
        self.assertIsNone(c.wps.record)

    def test_evidence_rendering_and_cleanup(self):
        c=self.c
        paper_view.attach(c,PAPER,'test.pdf',PaperIndex(PAPER))
        panel=reading_panel.open_tool(c,'paper')
        panel.preset('What were the main findings?')
        self.send.return_value={'tools':['search_paper'],'text':
            '[原文依据] "The accuracy was 82%." [第 2 页 · 第 1 段]\n'
            '[AI 解读] Accuracy may vary. [第 2 页 · 第 1 段]\n'
            '[AI 解读] The accuracy was 93%. [第 2 页 · 第 1 段]'}
        panel.send()
        body=c.output.get('1.0','end')
        for label in ('原文依据','AI 解读','证据不足'):
            self.assertIn(label,body)
        self.assertTrue(c.output.tag_ranges('claim_0'))
        self.assertIn('answer_lead',c.output.tag_names(c.output.search('Accuracy may vary','1.0')))
        self.assertNotIn('answer_lead',c.output.tag_names(c.output.search('93%','1.0')))
        self.assertEqual(c.output.tag_cget('claim_0','font'),'')
        with patch.object(paper_view,'source_page') as show:
            evidence_view.follow(c,c.paper_version,[panel.hits[0]])
            show.assert_called_once()
        c.clear_conversation()
        self.assertFalse(c.claim_tags or c.claim_callbacks)
        self.assertNotIn('claim_0',c.output.tag_names())

    def test_ai_scale_palette_and_history(self):
        c=self.c
        c.word.set('attenuate')
        original='To **attenuate** is to weaken. This use is technical.'
        self.send.return_value={'text':original,'tools':[]}
        c.ask('')
        c.details=True
        c.detail.load()
        for t in (c.output,c.short,c.detail.text):
            self.assertTrue(t.tag_ranges('answer_key'))
            self.assertTrue(t.tag_ranges('answer_lead'))
            self.assertNotIn('**',t.get('1.0','end'))
        self.assertEqual(c.chat.turns[0][1],original)
        self.assertEqual(c.last_answer,original)
        before=c.output.tag_cget('answer_lead','font')
        reader_style.style(c,{'text_size':120})
        self.assertNotEqual(before,c.output.tag_cget('answer_lead','font'))
        appearance.apply(c,True)
        self.assertEqual(c.output.tag_cget('answer_lead','foreground'),'#eac487')
        self.assertEqual(c.short.tag_cget('answer_key','foreground'),'#a7cfa9')
        appearance.apply(c,False)
        self.assertEqual(c.detail.text.tag_cget('answer_lead','foreground'),'#693c46')
        c.clear_chat()
        self.assertFalse(c.output.tag_ranges('answer_lead'))

    def test_followup_targets_latest_answer(self):
        c=self.c
        c.word.set('signal')
        self.send.return_value={'text':'First reply. More.','tools':[]}
        c.ask('')
        self.send.return_value={'text':'Next reply. Details.','tools':[]}
        c.ask('A very long follow-up question about signal strength and acquisition.')
        start=c.output.index('new_explanation')
        self.assertEqual(c.output.get(start,start+' lineend'),'Next reply.')
        self.assertTrue(c.output.compare(start,'>','answer_lead.first'))

    def test_pinning_and_opacity(self):
        c=self.c
        c.compact=True
        c.toggle_pin()
        self.assertIn('固定',c.card_pin.cget('text'))
        self.assertTrue(c.pinned)
        c.toggle_pin()
        self.assertFalse(c.pinned)
        reader_style.style(c,{'opacity':88})
        appearance.glass(c,False)
        self.assertAlmostEqual(self.root.attributes('-alpha'),.88,places=2)
        c.compact=False
        appearance.glass(c,False)
        self.assertEqual(self.root.attributes('-alpha'),1)
