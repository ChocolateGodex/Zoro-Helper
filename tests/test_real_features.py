import asyncio
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from telegram.error import BadRequest
import main


class FeatureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'data.sqlite3'
        self.db=main.Database(self.path);self.z=main.Zoro(self.db,1)
        self.tg=SimpleNamespace(id=999,get_chat_member=AsyncMock(),ban_chat_member=AsyncMock(),unban_chat_member=AsyncMock(),send_message=AsyncMock())
    def tearDown(self):
        self.db.db.close();self.tmp.cleanup()
    def update(self,cmd,uid=1,reply=None,chat=-1):
        user=SimpleNamespace(id=uid,is_bot=False,full_name=f'Pirate {uid}')
        message=SimpleNamespace(text=cmd,reply_text=AsyncMock(),reply_to_message=reply,chat_id=chat)
        return SimpleNamespace(effective_user=user,effective_message=message,effective_chat=SimpleNamespace(id=chat,type='supergroup',title='Crew'))

    def test_bank_moves_are_atomic_and_isolated(self):
        self.db.player(-1,1,'One');self.db.award(-1,1,coins=500)
        self.assertTrue(self.db.bank_move(-1,1,300,True))
        self.assertEqual(self.db.player(-1,1,'One')['coins'],200)
        self.assertEqual(self.db.bank_balance(-1,1),300)
        self.assertFalse(self.db.bank_move(-1,1,201,True))
        self.assertFalse(self.db.bank_move(-1,1,301,False))
        self.assertTrue(self.db.bank_move(-1,1,100,False))
        self.assertEqual(self.db.bank_balance(-1,1),200)
        self.assertEqual(self.db.bank_balance(-2,1),0)
        self.assertEqual(self.db.player(-1,1,'One')['coins'],300)

    async def test_bank_commands_reject_invalid_amounts(self):
        self.db.player(-1,1,'Pirate 1');self.db.award(-1,1,coins=300)
        u=self.update('/deposit 100'); await self.z.pirate(u,SimpleNamespace(args=['100']))
        self.assertEqual(self.db.bank_balance(-1,1),100)
        u=self.update('/withdraw all');await self.z.pirate(u,SimpleNamespace(args=['all']))
        self.assertEqual(self.db.bank_balance(-1,1),0)
        u=self.update('/deposit -1');await self.z.pirate(u,SimpleNamespace(args=['-1']))
        self.assertEqual(self.db.player(-1,1,'Pirate 1')['coins'],300)

    def test_quest_requires_three_new_hunts_and_claims_once(self):
        self.db.player(-1,1,'One'); self.db.award(-1,1,hunts=10)
        day='2026-01-01'; self.db.quest(-1,1,day)
        self.db.award(-1,1,hunts=2);self.assertFalse(self.db.claim_quest(-1,1,day))
        self.db.award(-1,1,hunts=1);self.assertTrue(self.db.claim_quest(-1,1,day))
        self.assertFalse(self.db.claim_quest(-1,1,day))
        p=self.db.player(-1,1,'One');self.assertEqual((p['coins'],p['bounty'],p['xp']),(300,100,30))
        self.assertEqual(self.db.quest(-1,1,'2026-01-02')['start_hunts'],13)

    async def test_reminders_bounded_private_and_cancel(self):
        u=self.update('/remindme 10m water');await self.z.reminders(u,SimpleNamespace(args=['10m','water']))
        rows=self.db.reminder_list(-1,1);self.assertEqual(len(rows),1);rid=rows[0]['id']
        self.assertFalse(self.db.cancel_reminder(-1,2,rid))
        self.assertFalse(self.db.cancel_reminder(-2,1,rid))
        u=self.update('/cancelreminder '+str(rid));await self.z.reminders(u,SimpleNamespace(args=[str(rid)]))
        self.assertEqual(len(self.db.reminder_list(-1,1)),0)
        for _ in range(5): self.db.add_reminder(-1,1,'One','hello',time.time()+60)
        with self.assertRaises(ValueError): self.db.add_reminder(-1,1,'One','sixth',time.time()+60)

    async def test_reminders_deliver_once_or_mark_failed(self):
        good=self.db.add_reminder(-1,1,'One','hello',100)
        bad=self.db.add_reminder(-1,1,'One','failure',100)
        async def send(**kw):
            if 'failure' in kw['text']: raise BadRequest('blocked')
        self.tg.send_message.side_effect=send
        with patch('main.asyncio.sleep',new=AsyncMock()):
            await self.z.process_reminders(self.tg,now=101)
            await self.z.process_reminders(self.tg,now=102)
        self.assertEqual(self.tg.send_message.await_count,2)
        rows=self.db.reminder_list(-1,1);self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['id'],rows[0]['status']),(bad,'failed'))
        self.assertNotIn(good,[r['id'] for r in rows])

    async def test_security_controls_and_confirmation(self):
        self.tg.get_chat_member.return_value=SimpleNamespace(status='administrator')
        u=self.update('/setcaptcha on');await self.z.security_tools(u,SimpleNamespace(bot=self.tg,args=['on']))
        self.assertEqual(self.db.get(-1,'captcha'),'1')
        self.db.save_text('notes',-1,'hello','there')
        u=self.update('/clearallnotes');await self.z.security_tools(u,SimpleNamespace(bot=self.tg,args=[]))
        self.assertEqual(len(self.db.texts('notes',-1)),1)
        await self.z.security_tools(u,SimpleNamespace(bot=self.tg,args=['confirm']))
        self.assertEqual(len(self.db.texts('notes',-1)),0)
        self.tg.get_chat_member.return_value=SimpleNamespace(status='member')
        u=self.update('/setcaptcha off',uid=2);await self.z.security_tools(u,SimpleNamespace(bot=self.tg,args=['off']))
        self.assertEqual(self.db.get(-1,'captcha'),'1')

    async def test_modlog_records_successful_ban(self):
        async def get_member(chat,uid):
            return SimpleNamespace(status='administrator',can_restrict_members=True) if uid==1 else SimpleNamespace(status='member')
        self.tg.get_chat_member.side_effect=get_member
        u=self.update('/ban',reply=SimpleNamespace(from_user=SimpleNamespace(id=2)))
        await self.z.moderation(u,SimpleNamespace(bot=self.tg,args=[]))
        rows=self.db.modlog(-1);self.assertEqual((rows[0]['actor_id'],rows[0]['target_id'],rows[0]['action']),(1,2,'ban'))
        self.assertEqual(self.db.modlog(-2),[])

    async def test_tictactoe_requires_accept_and_turns_then_awards_once(self):
        target=SimpleNamespace(id=2,is_bot=False,full_name='Pirate 2')
        u=self.update('/tictactoe',reply=SimpleNamespace(from_user=target))
        await self.z.pirate(u,SimpleNamespace(args=[]));nonce=next(iter(self.z.games))
        q=SimpleNamespace(data=f'ttt:{nonce}:accept',from_user=SimpleNamespace(id=3,full_name='Other'),answer=AsyncMock(),edit_message_text=AsyncMock(),message=u.effective_message)
        update=SimpleNamespace(callback_query=q,effective_chat=u.effective_chat)
        await self.z.callbacks(update,SimpleNamespace());self.assertEqual(self.z.games[nonce]['phase'],'invite')
        q.from_user=target;await self.z.callbacks(update,SimpleNamespace());self.assertEqual(self.z.games[nonce]['phase'],'playing')
        players={1:u.effective_user,2:target}
        for uid,cell in [(1,0),(2,3),(1,1),(2,4),(1,2)]:
            q.from_user=players[uid];q.data=f'ttt:{nonce}:{cell}';await self.z.callbacks(update,SimpleNamespace())
        self.assertNotIn(nonce,self.z.games)
        self.assertEqual(self.db.player(-1,1,'Pirate 1')['coins'],50)
        await self.z.callbacks(update,SimpleNamespace());self.assertEqual(self.db.player(-1,1,'Pirate 1')['coins'],50)


    async def test_tictactoe_out_of_turn_and_expiry(self):
        target=SimpleNamespace(id=2,is_bot=False,full_name='Pirate 2')
        u=self.update('/tictactoe',reply=SimpleNamespace(from_user=target))
        await self.z.pirate(u,SimpleNamespace(args=[]));nonce=next(iter(self.z.games))
        q=SimpleNamespace(data=f'ttt:{nonce}:accept',from_user=target,answer=AsyncMock(),edit_message_text=AsyncMock(),message=u.effective_message)
        update=SimpleNamespace(callback_query=q,effective_chat=u.effective_chat)
        await self.z.callbacks(update,SimpleNamespace())
        q.data=f'ttt:{nonce}:0';await self.z.callbacks(update,SimpleNamespace())
        self.assertEqual(self.z.games[nonce]['board'],['']*9)
        self.z.games[nonce]['expires']=0
        q.from_user=u.effective_user;await self.z.callbacks(update,SimpleNamespace())
        self.assertNotIn(nonce,self.z.games)
        self.assertEqual(self.db.player(-1,1,'Pirate 1')['coins'],0)

    def test_restart_marks_interrupted_sends_failed_and_preserves_banks(self):
        self.db.player(-1,1,'One');self.db.award(-1,1,coins=100)
        self.db.bank_move(-1,1,100,True)
        rid=self.db.add_reminder(-1,1,'One','test',100);self.assertTrue(self.db.claim_reminder(rid))
        self.db.db.close();self.db=main.Database(self.path)
        self.assertEqual(self.db.bank_balance(-1,1),100)
        self.assertEqual(self.db.reminder_list(-1,1)[0]['status'],'failed')
        self.assertFalse(self.db.claim_reminder(rid))

    async def test_new_quizzes_have_correct_bound_choices(self):
        for cmd in ('onepiecequiz','scramble'):
            u=self.update('/'+cmd);await self.z.pirate(u,SimpleNamespace(args=[]))
            nonce=next(n for n,v in self.z.games.items() if v['kind']==cmd)
            session=self.z.games[nonce]
            q=SimpleNamespace(data=f'game:{nonce}:{session["answer"]}',from_user=u.effective_user,answer=AsyncMock(),edit_message_text=AsyncMock(),message=u.effective_message)
            update=SimpleNamespace(callback_query=q,effective_chat=u.effective_chat)
            await self.z.callbacks(update,SimpleNamespace())
            self.assertNotIn(nonce,self.z.games)
        self.assertEqual(self.db.player(-1,1,'Pirate 1')['coins'],80)

    def test_new_commands_documented_in_private_guide(self):
        guide='\n'.join(self.z.guide(x) for x in ('setup','notes','greetings','hunt','games'))
        for cmd in ('security','setantiflood','setantiraid','setcaptcha','modlog','clearmodlog','resetrules','resetwelcome','resetgoodbye','clearallnotes','clearallfilters','clearblocklist','remindme','reminders','cancelreminder','bank','deposit','withdraw','networth','banktop','quest','claimquest','shield','pvpstatus','cooldowns','tictactoe','onepiecequiz','scramble'):
            self.assertIn('/'+cmd,guide)

if __name__=='__main__': unittest.main()
