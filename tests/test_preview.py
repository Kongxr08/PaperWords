"""Exercise the actual Tk controller without global shortcuts, input or live credentials."""
from pathlib import Path
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desktop
import reading
import server


class SelectionTests(unittest.TestCase):
    def test_ocr_term_and_review(self):
        item=reading.prepare('regression','\x01We fitted a linear \0 to the data.')
        self.assertEqual(item.word, 'linear regression')
        self.assertEqual(item.sentence, 'We fitted a linear regression to the data.')
        self.assertEqual(item.original, 'regression')
        self.assertTrue(item.ocr and item.review)
        self.assertFalse(reading.automatic('agent',item.word,item.sentence,{},review=True))
        self.assertFalse(reading.automatic('agent','neural network',item.sentence,{}))
        self.assertEqual(reading.prepare('regression', 'We fit linear \0.',expand=False).word,'regression')

    def test_full_selection(self):
        s=reading.prepare('We conduct an ablation study to evaluate our model.')
        self.assertEqual(s.word, 'ablation study')
        self.assertTrue(s.review)
        self.assertFalse(reading.prepare('This is an ordinary sentence.').word)
        self.assertTrue(reading.prepare('Results vary.').review)

    def test_conversation_revisions(self):
        c=reading.Conversation()
        for n in range(5):
            rev, _=c.start('first')
            self.assertTrue(c.finish(rev,str(n),{'text':'answer','tools':[]}))
        rev,history=c.start('first')
        self.assertEqual([q for q,_ in history],['1','2','3','4'])
        self.assertEqual(c.start('other')[1],[])
        self.assertFalse(c.finish(rev,'late',{'text':'ignored','tools':[]}))


@unittest.skipUnless(sys.platform=='win32','Windows desktop only')
class PreviewTests(unittest.TestCase):
    def setUp(self):
        path=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(server,'DATA',path))
        server.init_data()
        self.key='local-synthetic-preview-key'
        server.save_settings({'dictionary':'offline','deepseek':{'key':self.key}})
        self.enterContext(patch.object(desktop.Companion,'monitor_stable'))
        self.enterContext(patch.object(desktop.Companion,'register_hotkey',return_value=True))
        self.send=self.enterContext(patch.object(desktop.reader_agent,'answer',
                               return_value={'text':'Synthetic response.','tools':['rank_senses']}))
        self.fetch=self.enterContext(patch.object(server,'fetch_word',side_effect=AssertionError('online')))
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.root.update_idletasks)
        self.c=desktop.Companion(self.root,MagicMock(),None)
        self.c.worker=lambda run,done:done(run())

    def test_dpapi(self):
        self.assertNotIn(self.key,(server.DATA/'settings.json').read_text('utf-8'))
        self.assertEqual(server.settings()['deepseek']['key'], self.key)

    def test_settings_without_key(self):
        server.save_settings({'dictionary':'offline'})
        self.c.select_route('agent')
        win=self.c.preferences
        self.assertTrue(win.winfo_exists())
        wrap=win.winfo_children()[0]
        tabs=next(w for w in wrap.winfo_children() if isinstance(w,desktop.ttk.Notebook))
        self.assertEqual(tabs.index('current'),1)
        ai=tabs.nametowidget(tabs.select())
        modes=next(w for w in ai.winfo_children() if isinstance(w,desktop.ttk.Combobox))
        self.assertEqual(modes.current(),2)
        self.assertTrue(any(isinstance(w,tk.Button) and w.cget('text')=='保存设置'
                            for w in wrap.winfo_children()))
        self.assertEqual(self.c.route,'offline')
        self.send.assert_not_called()

    def test_settings_selection_persists_without_auto_sending(self):
        self.c.open_settings(show_ai=True, requested='agent')
        wrap=self.c.preferences.winfo_children()[0]
        save=next(w for w in wrap.winfo_children() if isinstance(w,tk.Button)
                  and w.cget('text')=='保存设置')
        with patch.object(self.c,'start_badge'):
            save.invoke()
        self.assertEqual(self.c.route,'agent')
        self.assertEqual(server.settings()['reading'],'agent')
        self.assertEqual(server.settings()['deepseek']['key'],self.key)
        self.assertEqual(self.c.ask_bar.winfo_manager(),'pack')
        self.send.assert_not_called()

    def test_offline_with_online_dictionary_preference_and_word_undo(self):
        server.save_settings({'dictionary':'learners','keys':{'learners':'test'}})
        c=self.c
        c.use_selection('ablation','An \0 study was performed.')
        self.assertEqual(c.word.get(),'ablation study')
        self.assertIn('ablation study',c.short.get('1.0','end'))
        c.revert_term()
        self.assertEqual(c.word.get(),'ablation')
        self.assertIn('ablation study',c.context.get('1.0','end'))
        self.send.assert_not_called()
        self.fetch.assert_not_called()

    def test_discipline_change_never_sends_or_counts_another_lookup(self):
        c=self.c
        c.use_selection('empirical', 'We used \0 data.')
        config = server.settings()
        config.update(dictionary='learners',keys={'learners':'test'})
        server.save_settings(config)
        c.apply_route('agent')
        c.choose_mode('stats')
        self.assertEqual(c.latest['dictionary'],'offline')
        self.assertEqual(c.source.cget('text'),'Offline')
        with server.database() as db:
            self.assertEqual(db.execute('SELECT count FROM history').fetchall(),[(1,)])
        self.send.assert_not_called()
        self.fetch.assert_not_called()

    def test_hotkey_discards_result_if_foreground_changed(self):
        c=self.c
        c.apply_route('agent')
        c.win.GetForegroundWindow.side_effect=[123,456]
        with patch.object(desktop,'capture_selection',return_value={'text':'empirical'}), \
             patch.object(c,'show') as show:
            c.capture()
        self.assertFalse(c.capturing)
        show.assert_not_called()
        self.send.assert_not_called()
        self.assertEqual(c.word.get(),'')

    def test_hotkey_unfocused_fallback_requires_review(self):
        c=self.c
        c.apply_route('agent')
        c.win.GetForegroundWindow.return_value=123
        with patch.object(desktop.subprocess,'run',return_value=MagicMock(
                stdout='{"text":"empirical","review":true}')), patch.object(c,'show'):
            c.capture()
        self.assertTrue(c.review)
        self.assertEqual(c.word.get(),'empirical')
        self.send.assert_not_called()
        c.explain()
        self.send.assert_called_once()

    def test_manual_and_auto(self):
        c=self.c
        c.apply_route('smart')
        c.use_selection('apple')
        self.send.assert_not_called()
        c.use_selection('3D Gaussian splatting')
        self.assertEqual(self.send.call_count,1)
        self.assertIn('Synthetic response',c.short.get('1.0','end'))
        c.apply_route('agent')
        c.use_selection('empirical','We used \0 data.')
        self.assertEqual(self.send.call_count,2)
        c.question.set('Explain simply.')
        c.ask()
        self.assertEqual(self.send.call_args.args[:3],('empirical','We used empirical data.','Explain simply.'))
        self.assertEqual(self.send.call_args.args[3],[('','Synthetic response.')])
        self.assertIn('义项排序',c.output.get('1.0','end'))
        c.clear_chat()
        self.assertNotIn('Synthetic response',c.output.get('1.0','end'))
        self.assertIn('empirical',c.output.get('1.0','end'))
        c.use_selection('empirical','\x01We used \0 data.')
        self.assertEqual(self.send.call_count,3)
        c.explain()
        self.assertEqual(self.send.call_count,4)
        c.context.insert('end',' Revised.')
        c.context_changed(None)
        self.assertFalse(c.chat.turns)

    def test_late_answer_after_mode_change(self):
        c=self.c
        c.apply_route('agent')
        c.use_selection('empirical')
        tasks=[]
        c.worker=lambda run,done:tasks.append((run,done))
        c.ask('Example?')
        c.apply_route('offline')
        self.assertTrue(tasks)
        tasks[0][1]({'text':'STALE','tools':[]})
        self.assertFalse(c.ai_busy)
        self.assertNotIn('STALE',c.output.get('1.0','end'))

    def test_guard_badge_while_stable_active(self):
        self.c.stable=True
        with patch.object(desktop.subprocess,'Popen') as launch:
            self.c.start_badge()
            launch.assert_not_called()
