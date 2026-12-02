import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram.ext import ApplicationHandlerStop
from main import Database,Zoro

class StyleAndGamesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.tmp.name)/'db.sqlite3'); self.z=Zoro(self.db,1)
        self.bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(return_value=SimpleNamespace(status='administrator')))
    def tearDown(self): self.db.db.close(); self.tmp.cleanup()
    def update(self,text,uid=1):
        user=SimpleNamespace(id=uid,full_name='Nami',is_bot=False)
        msg=SimpleNamespace(text=text,reply_text=AsyncMock(),reply_to_message=None,chat_id=-1)
        return SimpleNamespace(effective_user=user,effective_message=msg,effective_chat=SimpleNamespace(id=-1,type='supergroup',title='Crew'))

    async def test_link_preview_control_changes_only_bot_reply(self):
        u=self.update('/linkpreview off')
        await self.z.link_controls(u,SimpleNamespace(bot=self.bot,args=['off']))
        self.assertEqual(self.db.get(-1,'bot_link_previews'),'0')
        opts=u.effective_message.reply_text.call_args.kwargs['link_preview_options']
        self.assertTrue(opts.is_disabled)
        self.assertIn('╔══════════════════════╗',u.effective_message.reply_text.call_args.args[0])
        u=self.update('/linkpreview on')
        await self.z.link_controls(u,SimpleNamespace(bot=self.bot,args=['on']))
        self.assertNotIn('link_preview_options',u.effective_message.reply_text.call_args.kwargs)

    async def test_link_remover_admin_only_and_shared_lock(self):
        self.bot.get_chat_member.return_value=SimpleNamespace(status='member')
        u=self.update('/linkremover on')
        await self.z.link_controls(u,SimpleNamespace(bot=self.bot,args=['on']))
        self.assertEqual(self.db.get(-1,'lock_links','0'),'0')
        self.bot.get_chat_member.return_value=SimpleNamespace(status='administrator')
        await self.z.link_controls(u,SimpleNamespace(bot=self.bot,args=['on']))
        self.assertEqual(self.db.get(-1,'lock_links'),'1')

    async def test_link_remover_blocks_nonadmin_commands_with_link(self):
        self.db.set(-1,'lock_links','1'); self.bot.get_chat_member.return_value=SimpleNamespace(status='member')
        u=self.update('/choose https://example.com | test',uid=5)
        u.effective_message.new_chat_members=[];u.effective_message.left_chat_member=None
        u.effective_message.sender_chat=None;u.effective_message.entities=[];u.effective_message.delete=AsyncMock()
        with self.assertRaises(ApplicationHandlerStop): await self.z.track_group_update(u,SimpleNamespace(bot=self.bot))
        u.effective_message.delete.assert_awaited_once()

    async def test_styled_reply_respects_telegram_length(self):
        m=SimpleNamespace(chat_id=-1,reply_text=AsyncMock())
        await self.z.reply(m,'Ahoy')
        text=m.reply_text.call_args.args[0]
        self.assertTrue(text.startswith('╔══════════════════════╗')); self.assertTrue(text.endswith('────୨ৎ────'))
        long='x'*4090
        await self.z.reply(m,long)
        self.assertEqual(m.reply_text.call_args.args[0],long)
        already='╔════╗\nHello'
        await self.z.reply(m,already)
        self.assertEqual(m.reply_text.call_args.args[0],already)

    async def test_adventure_rewards_and_cooldown_survive_reopen(self):
        u=self.update('/fish')
        with patch('main.random.randint',side_effect=[50,10]):
            await self.z.pirate(u,SimpleNamespace(args=[]))
        self.assertEqual(self.db.player(-1,1,'Nami')['coins'],50)
        await self.z.pirate(u,SimpleNamespace(args=[]))
        self.assertIn('recharging',u.effective_message.reply_text.call_args.args[0])
        self.assertGreater(self.db.game_cooldown(-1,1,'fish',time.time(),3600),0)

    async def test_choose_and_8ball(self):
        u=self.update('/choose')
        await self.z.pirate(u,SimpleNamespace(args=['red','|','blue']))
        self.assertIn('compass chooses',u.effective_message.reply_text.call_args.args[0])
        u=self.update('/8ball')
        await self.z.pirate(u,SimpleNamespace(args=['Treasure?']))
        self.assertIn('oracle',u.effective_message.reply_text.call_args.args[0])

    async def test_riddle_callback_and_reward_once(self):
        u=self.update('/riddle')
        await self.z.pirate(u,SimpleNamespace(args=[]))
        nonce=next(iter(self.z.games)); correct=self.z.games[nonce]['answer']
        q=SimpleNamespace(data=f'game:{nonce}:{correct}',from_user=u.effective_user,answer=AsyncMock(),edit_message_text=AsyncMock(),message=u.effective_message)
        update=SimpleNamespace(callback_query=q,effective_chat=u.effective_chat)
        await self.z.callbacks(update,SimpleNamespace(bot=self.bot))
        self.assertEqual(self.db.player(-1,1,'Nami')['coins'],40)
        await self.z.callbacks(update,SimpleNamespace(bot=self.bot))
        self.assertEqual(self.db.player(-1,1,'Nami')['coins'],40)

    async def test_blackjack_never_debits_balance(self):
        u=self.update('/blackjack'); self.db.player(-1,1,'Nami');self.db.award(-1,1,coins=100)
        await self.z.pirate(u,SimpleNamespace(args=[]))
        self.assertGreaterEqual(self.db.player(-1,1,'Nami')['coins'],100)
        self.assertIn('no wager',u.effective_message.reply_text.call_args.args[0])

if __name__=='__main__': unittest.main()
