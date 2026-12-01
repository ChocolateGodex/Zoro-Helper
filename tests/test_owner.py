import asyncio
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram.error import RetryAfter
from main import Database, Zoro


class OwnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.tmp.name)/'db.sqlite3'); self.z=Zoro(self.db,owner_id=1)
    def tearDown(self): self.db.db.close(); self.tmp.cleanup()

    def test_stats_and_group_ad_consent(self):
        self.db.track_group(-101,'Alpha','active',time.time()); self.db.track_group(-102,'Beta','left',time.time())
        self.db.track_group(-103,'Unknown','unknown',0)
        self.assertEqual(self.db.ad_groups(),[])
        self.db.set(-101,'allow_ads','1'); self.db.set(-102,'allow_ads','1'); self.db.set(-103,'allow_ads','1')
        self.assertEqual(self.db.ad_groups(),[-101])
        self.db.private_user(7,'Reader'); self.assertEqual(self.db.subscribers(),[])
        self.db.set_subscription(7,True); st=self.db.stats()
        self.assertEqual(st['known_groups'],3); self.assertEqual(st['ad_groups'],1); self.assertEqual(st['subscribers'],1)
        self.db.set_subscription(7,False); self.assertEqual(self.db.subscribers(),[])

    def test_legacy_groups_are_recovered_as_unknown(self):
        p=Path(self.tmp.name)/'legacy.sqlite3'; conn=sqlite3.connect(p)
        conn.execute('CREATE TABLE settings(chat_id INTEGER NOT NULL,key TEXT NOT NULL,value TEXT NOT NULL,PRIMARY KEY(chat_id,key))')
        conn.execute("INSERT INTO settings VALUES (-77,'rules','old rules')"); conn.commit(); conn.close()
        other=Database(p)
        self.assertEqual(other.group(-77)['status'],'unknown')
        self.assertEqual(other.get(-77,'rules'),'old rules')
        self.assertEqual(other.ad_groups(),[]); other.db.close()

    async def test_non_owner_cannot_access_panel_or_confirm(self):
        q=SimpleNamespace(data='owner:confirm',from_user=SimpleNamespace(id=2),answer=AsyncMock(),message=SimpleNamespace(reply_text=AsyncMock()))
        update=SimpleNamespace(callback_query=q,effective_user=SimpleNamespace(id=2),effective_chat=SimpleNamespace(type='private'))
        await self.z.owner_action(update,SimpleNamespace(bot=SimpleNamespace()))
        self.assertTrue(q.answer.call_args.kwargs['show_alert']); self.assertIsNone(self.z.broadcast_task)
        update.effective_user.id=1; update.effective_chat.type='group'
        await self.z.owner_action(update,SimpleNamespace(bot=SimpleNamespace()))
        self.assertTrue(q.answer.call_args.kwargs['show_alert'])

    async def test_group_broadcast_rechecks_opt_in(self):
        self.db.track_group(-101,'Alpha','active',time.time()); self.db.track_group(-102,'Beta','active',time.time())
        self.db.set(-101,'allow_ads','1'); self.db.set(-102,'allow_ads','1')
        calls=[]
        async def send_message(**kw):
            calls.append(kw['chat_id'])
            if kw['chat_id']==-101: self.db.set(-102,'allow_ads','0')
        bot=SimpleNamespace(send_message=AsyncMock(side_effect=send_message))
        self.z.wait_or_stop=AsyncMock(return_value=False)
        await self.z.run_broadcast(bot,'groups','Announcement',[-101,-102])
        self.assertEqual(calls,[-101,1])  # second group opted out; owner receives status
        self.assertIn('1 sent',self.z.broadcast_status); self.assertIn('1 skipped',self.z.broadcast_status)

    async def test_private_broadcast_respects_unsubscribe(self):
        for uid in (7,8): self.db.private_user(uid,str(uid)); self.db.set_subscription(uid,True)
        calls=[]
        async def send_message(**kw):
            calls.append(kw['chat_id'])
            if kw['chat_id']==7: self.db.set_subscription(8,False)
        self.z.wait_or_stop=AsyncMock(return_value=False)
        await self.z.run_broadcast(SimpleNamespace(send_message=AsyncMock(side_effect=send_message)),'users','Hello',[7,8])
        self.assertEqual(calls,[7,1]); self.assertIn('1 skipped',self.z.broadcast_status)

    async def test_retry_after_is_respected(self):
        self.db.private_user(7,'Reader'); self.db.set_subscription(7,True)
        calls=[]
        async def send_message(**kw):
            calls.append(kw['chat_id'])
            if calls==[7]: raise RetryAfter(2)
        self.z.wait_or_stop=AsyncMock(return_value=False)
        await self.z.run_broadcast(SimpleNamespace(send_message=AsyncMock(side_effect=send_message)),'users','Hello',[7])
        self.assertEqual(calls,[7,7,1]); self.z.wait_or_stop.assert_awaited_once_with(3.0)
        self.assertIn('1 sent',self.z.broadcast_status)

    async def test_multiple_rate_limits_are_each_respected(self):
        self.db.private_user(7,'Reader'); self.db.set_subscription(7,True)
        calls=[]
        async def send_message(**kw):
            calls.append(kw['chat_id'])
            if len(calls)<=2: raise RetryAfter(2)
        self.z.wait_or_stop=AsyncMock(return_value=False)
        await self.z.run_broadcast(SimpleNamespace(send_message=AsyncMock(side_effect=send_message)),'users','Hello',[7])
        self.assertEqual(calls,[7,7,7,1])
        self.assertEqual(self.z.wait_or_stop.await_count,2)

    async def test_stop_prevents_remaining_sends(self):
        for uid in (7,8): self.db.private_user(uid,str(uid)); self.db.set_subscription(uid,True)
        calls=[]
        async def send_message(**kw):
            calls.append(kw['chat_id'])
            if kw['chat_id']==7: self.z.broadcast_stop.set()
        bot=SimpleNamespace(send_message=AsyncMock(side_effect=send_message))
        await self.z.run_broadcast(bot,'users','Hello',[7,8])
        self.assertEqual(calls,[7,1]); self.assertIn('Stopped',self.z.broadcast_status)

    async def test_membership_tracking_and_private_subscription(self):
        c=SimpleNamespace(id=-500,title='Crew',type='supergroup')
        update=SimpleNamespace(effective_chat=c,effective_message=None,effective_user=None)
        await self.z.track_group_update(update,SimpleNamespace())
        self.assertEqual(self.db.group(-500)['status'],'active')
        change=SimpleNamespace(chat=c,new_chat_member=SimpleNamespace(status='left'))
        await self.z.bot_membership(SimpleNamespace(my_chat_member=change),SimpleNamespace())
        self.assertEqual(self.db.group(-500)['status'],'left')
        user=SimpleNamespace(id=7,full_name='Reader')
        q=SimpleNamespace(data='sub:on',from_user=user,answer=AsyncMock(),message=SimpleNamespace(reply_text=AsyncMock()))
        await self.z.callbacks(SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(type='private')),SimpleNamespace())
        self.assertTrue(self.db.subscription(7))
        q.data='sub:off'; await self.z.callbacks(SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(type='private')),SimpleNamespace())
        self.assertFalse(self.db.subscription(7))

    async def test_compose_preview_and_confirm(self):
        self.db.private_user(7,'Reader'); self.db.set_subscription(7,True)
        msg=SimpleNamespace(reply_text=AsyncMock())
        q=SimpleNamespace(data='owner:compose:users',from_user=SimpleNamespace(id=1),answer=AsyncMock(),message=msg)
        update=SimpleNamespace(callback_query=q,effective_user=SimpleNamespace(id=1),effective_chat=SimpleNamespace(type='private'))
        bot=SimpleNamespace(send_message=AsyncMock()); ctx=SimpleNamespace(bot=bot)
        await self.z.owner_action(update,ctx)
        update.effective_message=SimpleNamespace(text='Crew news!',reply_text=AsyncMock())
        await self.z.owner_text(update,ctx)
        self.assertEqual(self.z.owner_state['phase'],'confirm')
        q.data='owner:confirm'; await self.z.owner_action(update,ctx)
        await self.z.broadcast_task
        self.assertEqual(bot.send_message.call_args_list[0].kwargs['chat_id'],7)
        self.assertEqual(bot.send_message.call_args_list[0].kwargs['text'],'Crew news!')

if __name__=='__main__': unittest.main()
