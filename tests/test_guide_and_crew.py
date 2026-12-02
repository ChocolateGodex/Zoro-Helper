import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from telegram.error import BadRequest
from main import Database,Zoro

class GuideAndCrewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Database(Path(self.tmp.name)/'data.sqlite3'); self.bot=Zoro(self.db,1)
        self.telegram=SimpleNamespace(id=999,username='zoro_test_bot',get_chat_member=AsyncMock(),get_chat=AsyncMock(),send_poll=AsyncMock(),send_message=AsyncMock(),restrict_chat_member=AsyncMock(),ban_chat_member=AsyncMock(),unban_chat_member=AsyncMock())
    def tearDown(self): self.db.db.close(); self.tmp.cleanup()
    def update(self,command,uid=1,chat=-1,kind='supergroup',reply=None):
        user=SimpleNamespace(id=uid,full_name=f'Pirate {uid}',is_bot=False)
        m=SimpleNamespace(text=command,reply_to_message=reply,reply_text=AsyncMock())
        return SimpleNamespace(effective_message=m,effective_chat=SimpleNamespace(id=chat,type=kind,title='Crew'),effective_user=user)

    async def test_group_help_is_only_dm_deeplink(self):
        u=self.update('/help'); await self.bot.help(u,SimpleNamespace(bot=self.telegram))
        call=u.effective_message.reply_text.call_args
        self.assertNotIn('/ban',call.args[0]); self.assertIn('?start=help',call.kwargs['reply_markup'].inline_keyboard[0][0].url)

    async def test_private_deep_link_and_callback_edits_menu(self):
        u=self.update('/start help',kind='private',chat=1)
        await self.bot.start(u,SimpleNamespace(bot=self.telegram,args=['help']))
        text=u.effective_message.reply_text.call_args.args[0]
        self.assertIn('FIELD GUIDE',text); self.assertIn('╔',text)
        q=SimpleNamespace(data='help:mod',from_user=u.effective_user,answer=AsyncMock(),edit_message_text=AsyncMock())
        v=SimpleNamespace(callback_query=q,effective_chat=u.effective_chat)
        await self.bot.callbacks(v,SimpleNamespace(bot=self.telegram))
        text=q.edit_message_text.call_args.args[0]
        self.assertIn('/ban [ID] [reason] — Ban a member.',text)
        self.assertIn('/unban ID — Allow a banned member to rejoin.',text)

    async def test_help_callbacks_are_private_only(self):
        q=SimpleNamespace(data='help:mod',from_user=SimpleNamespace(id=1),answer=AsyncMock(),edit_message_text=AsyncMock())
        await self.bot.callbacks(SimpleNamespace(callback_query=q,effective_chat=SimpleNamespace(type='group')),SimpleNamespace(bot=self.telegram))
        q.edit_message_text.assert_not_awaited();self.assertTrue(q.answer.call_args.kwargs['show_alert'])

    async def test_warning_action_and_limit(self):
        self.telegram.get_chat_member.return_value=SimpleNamespace(status='administrator',can_restrict_members=True)
        u=self.update('/warning mode mute');await self.bot.warning_settings(u,SimpleNamespace(bot=self.telegram,args=['mode','mute']))
        u=self.update('/setwarnlimit 2');await self.bot.save_setting(u,SimpleNamespace(bot=self.telegram,args=['2']))
        self.assertEqual(self.db.get(-1,'warn_mode'),'mute'); self.assertEqual(self.db.get(-1,'warn_limit'),'2')
        async def member(chat,uid):
            return SimpleNamespace(status='administrator',can_restrict_members=True) if uid==1 else SimpleNamespace(status='member')
        self.telegram.get_chat_member.side_effect=member
        u=self.update('/warn',reply=SimpleNamespace(from_user=SimpleNamespace(id=5)))
        await self.bot.moderation(u,SimpleNamespace(bot=self.telegram,args=[]))
        await self.bot.moderation(u,SimpleNamespace(bot=self.telegram,args=[]))
        self.telegram.restrict_chat_member.assert_awaited_once(); self.assertEqual(self.db.warnings(-1,5),0)

    async def test_crew_lifecycle(self):
        async def do(cmd,uid,args):
            u=self.update('/'+cmd,uid); await self.bot.crews(u,SimpleNamespace(args=args)); return u
        await do('createcrew',1,['Straw','Hats']);await do('joincrew',2,['straw','hats'])
        self.assertEqual(self.db.db.execute('SELECT COUNT(*) FROM crew_members').fetchone()[0],2)
        u=await do('crew',2,[]); self.assertIn('Pirate 1',u.effective_message.reply_text.call_args.args[0])
        u=await do('disbandcrew',2,[]);self.assertIn('Only the captain',u.effective_message.reply_text.call_args.args[0])
        await do('disbandcrew',1,[]);self.assertEqual(self.db.db.execute('SELECT COUNT(*) FROM crew_members').fetchone()[0],0)

    async def test_crew_rank_rename_and_captain_kick(self):
        async def do(cmd,uid,args,reply=None):
            u=self.update('/'+cmd,uid,reply=reply); await self.bot.crews(u,SimpleNamespace(args=args)); return u
        await do('createcrew',1,['Crew']); await do('joincrew',2,['Crew'])
        self.db.award(-1,2,bounty=250,xp=35)
        u=await do('crewstats',1,[]); self.assertIn('250',u.effective_message.reply_text.call_args.args[0])
        u=await do('crewrank',2,[]); self.assertIn('Crew — 250',u.effective_message.reply_text.call_args.args[0])
        await do('renamecrew',1,['Ocean','Crew'])
        u=await do('crewleader',2,[]); self.assertIn('Pirate 1',u.effective_message.reply_text.call_args.args[0])
        await do('crewkick',1,[],SimpleNamespace(from_user=SimpleNamespace(id=2)))
        self.assertEqual(self.db.db.execute('SELECT COUNT(*) FROM crew_members').fetchone()[0],1)

    async def test_group_tools_require_permission(self):
        self.telegram.get_chat_member.return_value=SimpleNamespace(status='member')
        self.telegram.set_chat_title=AsyncMock()
        u=self.update('/settitle Name')
        await self.bot.group_tools(u,SimpleNamespace(bot=self.telegram,args=['Name']))
        self.telegram.set_chat_title.assert_not_awaited()
        self.telegram.get_chat_member.return_value=SimpleNamespace(status='administrator',can_change_info=True)
        await self.bot.group_tools(u,SimpleNamespace(bot=self.telegram,args=['Name']))
        self.telegram.set_chat_title.assert_awaited_once_with(-1,'Name')

    async def test_needed_blocks_only_confirmed_nonmembers(self):
        self.db.set(-1,'needed_channel','@mychannel')
        user=SimpleNamespace(id=22,is_bot=False,full_name='Nami')
        m=SimpleNamespace(new_chat_members=[],left_chat_member=None,text='Ahoy',caption=None,delete=AsyncMock(),reply_text=AsyncMock())
        u=SimpleNamespace(effective_chat=SimpleNamespace(id=-1,type='supergroup'),effective_user=user,effective_message=m)
        async def lookup(chat,uid):
            if chat==-1: return SimpleNamespace(status='member')
            return SimpleNamespace(status='left')
        self.telegram.get_chat_member.side_effect=lookup
        await self.bot.observe(u,SimpleNamespace(bot=self.telegram))
        m.delete.assert_awaited_once(); self.telegram.send_message.assert_awaited_once()

    async def test_poll_validation_and_creation(self):
        u=self.update('/createpoll Where | East | West')
        await self.bot.create_poll(u,SimpleNamespace(bot=self.telegram,args=['Where','|','East','|','West']))
        self.telegram.send_poll.assert_awaited_once_with(chat_id=-1,question='Where',options=['East','West'],is_anonymous=True)
        u=self.update('/vote a|same|same')
        await self.bot.create_poll(u,SimpleNamespace(bot=self.telegram,args=['a|same|same']))
        self.assertIn('different',u.effective_message.reply_text.call_args.args[0])

    async def test_needed_set_and_fail_open(self):
        self.telegram.get_chat_member.return_value=SimpleNamespace(status='administrator')
        self.telegram.get_chat.return_value=SimpleNamespace(id=-100,type='channel')
        u=self.update('/needed @mychannel')
        await self.bot.needed(u,SimpleNamespace(bot=self.telegram,args=['@mychannel']))
        self.assertEqual(self.db.get(-1,'needed_channel'),'@mychannel')
        self.telegram.get_chat_member.side_effect=BadRequest('unavailable')
        self.assertIsNone(await self.bot.channel_member(self.telegram,'@mychannel',2))
        self.telegram.get_chat_member.side_effect=None
        self.telegram.get_chat_member.return_value=SimpleNamespace(status='left')
        self.assertFalse(await self.bot.channel_member(self.telegram,'@mychannel',2))

    async def test_joinfed_in_guide(self):
        self.assertIn('/joinfed ID —',self.bot.guide('fed'))
        self.assertIn('/warning mode ban —',self.bot.guide('setup'))
        self.assertIn('/createcrew NAME —',self.bot.guide('crew'))

if __name__=='__main__': unittest.main()
