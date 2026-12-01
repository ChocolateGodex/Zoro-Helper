import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram.error import BadRequest
from database import Database
from main import Zoro, parse_duration, target_from
import game


class ZoroTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.temp.name)/'db.sqlite3'); self.z=Zoro(self.db)

    def tearDown(self): self.db.db.close(); self.temp.cleanup()

    def test_group_isolation(self):
        self.db.set(1,'rules','Crew 1'); self.db.set(2,'rules','Crew 2')
        self.assertEqual(self.db.get(1,'rules'),'Crew 1')
        self.db.player(1,7,'Luffy'); self.db.player(2,7,'Luffy')
        self.db.award(1,7,coins=100,bounty=50)
        self.assertEqual(self.db.player(2,7,'Luffy')['coins'],0)
        self.db.warn(1,7,1); self.assertEqual(self.db.warnings(2,7),0)

    def test_daily_and_hunt_cooldown(self):
        t=2_000_000
        self.assertIn('+300',game.daily(self.db,1,10,'Zoro',now=t))
        self.assertIn('returns in',game.daily(self.db,1,10,'Zoro',now=t+1))
        with patch('game.random.random',return_value=0.1):
            self.assertIn('defeated',game.hunt(self.db,1,10,'Zoro',now=t))
        self.assertIn('resting',game.hunt(self.db,1,10,'Zoro',now=t+1))
        self.assertEqual(self.db.player(1,10,'Zoro')['hunts'],1)

    def test_shop_transactions(self):
        self.db.player(1,7,'Pirate'); self.db.award(1,7,coins=300)
        self.assertTrue(self.db.buy(1,7,'sword',300))
        self.assertFalse(self.db.buy(1,7,'sword',300))
        self.assertEqual(self.db.player(1,7,'Pirate')['coins'],0)
        self.assertEqual(self.db.inventory(1,7)[0]['quantity'],1)

    def test_transfer_is_atomic(self):
        self.db.player(1,7,'A'); self.db.player(1,8,'B'); self.db.award(1,7,coins=100)
        self.assertTrue(self.db.transfer(1,7,8,50))
        self.assertFalse(self.db.transfer(1,7,8,51))
        with self.assertRaises(ValueError): self.db.transfer(1,7,999,10)
        self.assertEqual(self.db.player(1,7,'A')['coins'],50)
        self.assertEqual(self.db.player(1,8,'B')['coins'],50)

    def test_parse_and_notes(self):
        self.assertEqual(parse_duration('2h'),7200)
        for invalid in ('0m','2w','-1h','1000d'):
            with self.assertRaises(ValueError): parse_duration(invalid)
        self.db.save_text('notes',1,'map','Find the island')
        self.assertEqual(self.db.texts('notes',1)[0]['text'],'Find the island')
        self.assertEqual(len(self.db.texts('notes',2)),0)

    async def test_admin_permissions(self):
        bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=SimpleNamespace(status='administrator',can_restrict_members=False)))
        self.assertTrue(await self.z.admin(bot,1,8))
        self.assertFalse(await self.z.admin(bot,1,8,'can_restrict_members'))
        bot.get_chat_member.return_value=SimpleNamespace(status='creator')
        self.assertTrue(await self.z.admin(bot,1,8,'can_restrict_members'))
        bot.get_chat_member.side_effect=BadRequest('test')
        self.assertFalse(await self.z.admin(bot,1,8))
        self.assertTrue(await self.z.is_privileged(bot,1,8))  # Don't delete when role lookup fails.

    async def test_warn_limit_bans_and_resets(self):
        msg=SimpleNamespace(text='/warn spam',reply_to_message=SimpleNamespace(from_user=SimpleNamespace(id=15)),reply_text=AsyncMock())
        update=SimpleNamespace(effective_message=msg,effective_chat=SimpleNamespace(id=-1,type='supergroup'),effective_user=SimpleNamespace(id=10))
        async def member(chat,uid):
            return SimpleNamespace(status='administrator',can_restrict_members=True) if uid==10 else SimpleNamespace(status='member')
        bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(side_effect=member),ban_chat_member=AsyncMock())
        context=SimpleNamespace(bot=bot,args=['spam'])
        self.db.set(-1,'warn_limit','2')
        await self.z.moderation(update,context); self.assertEqual(self.db.warnings(-1,15),1)
        await self.z.moderation(update,context); self.assertEqual(self.db.warnings(-1,15),0)
        bot.ban_chat_member.assert_awaited_once_with(-1,15)

    async def test_non_admin_cannot_toggle_settings(self):
        q=SimpleNamespace(data='set:captcha',from_user=SimpleNamespace(id=3),answer=AsyncMock(),edit_message_reply_markup=AsyncMock())
        update=SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        context=SimpleNamespace(bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member'))))
        await self.z.callbacks(update,context)
        self.assertEqual(self.db.get(-1,'captcha','0'),'0')
        self.assertTrue(q.answer.call_args.kwargs['show_alert'])

    async def test_captcha_only_target_can_verify(self):
        self.db.set_captcha(-1,22,'abcd',5,time.time()+120)
        q=SimpleNamespace(data='cap:22:abcd:5',from_user=SimpleNamespace(id=99),answer=AsyncMock())
        update=SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        context=SimpleNamespace(bot=SimpleNamespace())
        await self.z.callbacks(update,context)
        self.assertIsNotNone(self.db.captcha(-1,22)); self.assertTrue(q.answer.call_args.kwargs['show_alert'])

    async def test_captcha_success_restores_group_defaults(self):
        self.db.set_captcha(-1,22,'abcd',5,time.time()+120)
        q=SimpleNamespace(data='cap:22:abcd:5',from_user=SimpleNamespace(id=22),answer=AsyncMock(),edit_message_text=AsyncMock())
        update=SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        perms=object()
        bot=SimpleNamespace(get_chat=AsyncMock(return_value=SimpleNamespace(permissions=perms)),restrict_chat_member=AsyncMock())
        await self.z.callbacks(update,SimpleNamespace(bot=bot))
        self.assertIsNone(self.db.captcha(-1,22))
        bot.restrict_chat_member.assert_awaited_once_with(-1,22,perms)

    async def test_captcha_restore_failure_keeps_pending(self):
        self.db.set_captcha(-1,22,'abcd',5,time.time()+120)
        q=SimpleNamespace(data='cap:22:abcd:5',from_user=SimpleNamespace(id=22),answer=AsyncMock(),edit_message_text=AsyncMock())
        update=SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        bot=SimpleNamespace(get_chat=AsyncMock(return_value=SimpleNamespace(permissions=object())),restrict_chat_member=AsyncMock(side_effect=BadRequest('forbidden')))
        await self.z.callbacks(update,SimpleNamespace(bot=bot))
        self.assertIsNotNone(self.db.captcha(-1,22))
        self.assertTrue(q.answer.call_args.kwargs['show_alert'])

    async def test_captcha_expiry_and_manual_unmute(self):
        self.db.set_captcha(-1,22,'a',5,time.time()-1)
        bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=SimpleNamespace(status='restricted')),ban_chat_member=AsyncMock(),unban_chat_member=AsyncMock(),send_message=AsyncMock())
        await self.z.captcha_expire(SimpleNamespace(bot=bot))
        self.assertIsNone(self.db.captcha(-1,22)); bot.ban_chat_member.assert_awaited_once(); bot.unban_chat_member.assert_awaited_once()
        self.db.set_captcha(-1,23,'b',5,time.time()-1)
        bot.get_chat_member.return_value=SimpleNamespace(status='member'); bot.ban_chat_member.reset_mock()
        await self.z.captcha_expire(SimpleNamespace(bot=bot))
        bot.ban_chat_member.assert_not_awaited()

    async def test_shop_button_user_bound(self):
        self.db.player(-1,22,'Pirate'); self.db.award(-1,22,coins=1000)
        q=SimpleNamespace(data='buy:22:sword',from_user=SimpleNamespace(id=33),answer=AsyncMock())
        update=SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        await self.z.callbacks(update,SimpleNamespace(bot=SimpleNamespace()))
        self.assertEqual(self.db.player(-1,22,'Pirate')['coins'],1000)
        self.assertEqual(len(self.db.inventory(-1,22)),0)

    async def test_duel_requires_target_and_pays_once(self):
        self.db.player(-1,1,'One'); self.db.player(-1,2,'Two')
        self.z.games['token']={'uid':1,'name':'One','target':2,'chat':-1,'kind':'duel','expires':time.time()+60}
        q=SimpleNamespace(data='duel:token:yes',from_user=SimpleNamespace(id=3,full_name='Other'),answer=AsyncMock(),edit_message_text=AsyncMock())
        update=SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        await self.z.callbacks(update,SimpleNamespace())
        self.assertIn('token',self.z.games)
        q.from_user=SimpleNamespace(id=2,full_name='Two')
        with patch('main.random.choice',return_value=2): await self.z.callbacks(update,SimpleNamespace())
        self.assertNotIn('token',self.z.games)
        self.assertEqual(self.db.player(-1,2,'Two')['bounty'],150)
        await self.z.callbacks(update,SimpleNamespace())
        self.assertEqual(self.db.player(-1,2,'Two')['bounty'],150)

    async def test_bad_link_is_deleted_for_non_admin(self):
        self.db.set(-1,'lock_links','1')
        u=SimpleNamespace(id=12,is_bot=False,full_name='Pirate')
        m=SimpleNamespace(new_chat_members=[],left_chat_member=None,text='visit https://example.com',caption=None,entities=[],caption_entities=[],photo=None,video=None,animation=None,document=None,audio=None,voice=None,sticker=None,video_note=None,forward_origin=None,delete=AsyncMock(),reply_text=AsyncMock())
        update=SimpleNamespace(effective_message=m,effective_user=u,effective_chat=SimpleNamespace(id=-1,type='supergroup'))
        context=SimpleNamespace(bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member'))))
        await self.z.observe(update,context)
        m.delete.assert_awaited_once()

    def test_application_handlers_build(self):
        from telegram.ext import Application, CommandHandler
        app=Application.builder().token('123456:fake').build()
        app.add_handler(CommandHandler(['ban','mute','warn'],self.z.moderation))
        self.assertIsNotNone(app.job_queue)

if __name__=='__main__': unittest.main()
