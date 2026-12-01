import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import main
from main import Database, Zoro
from telegram.ext import ApplicationHandlerStop
from telegram.error import BadRequest


class NewFeatures(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name); self.db=Database(self.path/'db.sqlite3'); self.z=Zoro(self.db,1)
    def tearDown(self): self.db.db.close(); self.tmp.cleanup()

    def test_config_without_env_and_private_file(self):
        with patch.object(main,'BOT_TOKEN',''),patch.object(main,'OWNER_ID',''),patch.object(main,'CONFIG_FILE',''),patch('sys.stdin.isatty',return_value=True),patch('main.getpass.getpass',return_value='12345:private-token'),patch('builtins.input',return_value='42'):
            token,uid=main.get_configuration(self.path,setup=True)
        self.assertEqual((token,uid),('12345:private-token',42))
        path=self.path/'config.json'; self.assertEqual(path.stat().st_mode & 0o777,0o600)
        with patch.object(main,'BOT_TOKEN',''),patch.object(main,'OWNER_ID',''),patch.object(main,'CONFIG_FILE',''),patch.dict(os.environ,{'BOT_TOKEN':'ignored:environment','OWNER_ID':'999'}):
            self.assertEqual(main.get_configuration(self.path),('12345:private-token',42))

    def test_noninteractive_setup_explains_next_step(self):
        with patch.object(main,'BOT_TOKEN',''),patch.object(main,'OWNER_ID',''),patch.object(main,'CONFIG_FILE',''),patch('sys.stdin.isatty',return_value=False):
            with self.assertRaisesRegex(SystemExit,'--setup'): main.get_configuration(self.path)

    def test_hunt_columns_migrate_existing_player_data(self):
        p=self.path/'legacy.sqlite3'; conn=sqlite3.connect(p)
        conn.execute('CREATE TABLE players(chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,name TEXT NOT NULL,coins INTEGER NOT NULL DEFAULT 0,bounty INTEGER NOT NULL DEFAULT 0,xp INTEGER NOT NULL DEFAULT 0,hunts INTEGER NOT NULL DEFAULT 0,last_daily REAL NOT NULL DEFAULT 0,last_hunt REAL NOT NULL DEFAULT 0,last_treasure REAL NOT NULL DEFAULT 0,last_duel REAL NOT NULL DEFAULT 0,last_xp REAL NOT NULL DEFAULT 0,PRIMARY KEY(chat_id,user_id))')
        conn.execute("INSERT INTO players(chat_id,user_id,name,coins) VALUES (-1,9,'Nami',123)");conn.commit();conn.close()
        other=Database(p); player=other.player(-1,9,'Nami')
        self.assertEqual(player['coins'],123);self.assertEqual(player['hunt_opt_in'],0);self.assertEqual(player['shield_until'],0)
        other.db.close()

    def make_pirate_update(self,command,uid=10,target=None):
        player=SimpleNamespace(id=uid,full_name=f'P{uid}',is_bot=False)
        reply=SimpleNamespace(from_user=SimpleNamespace(id=target,full_name=f'P{target}',is_bot=False)) if target else None
        msg=SimpleNamespace(text=command,reply_to_message=reply,reply_text=AsyncMock())
        return SimpleNamespace(effective_user=player,effective_message=msg,effective_chat=SimpleNamespace(id=-1,type='supergroup'))

    async def test_attack_requires_consent_and_respects_shield(self):
        self.db.player(-1,10,'P10');self.db.player(-1,20,'P20');self.db.award(-1,20,coins=200)
        ctx=SimpleNamespace(args=[])
        u=self.make_pirate_update('/attack',10,20)
        await self.z.pirate(u,ctx)
        self.assertEqual(self.db.player(-1,20,'P20')['coins'],200)
        self.db.set_hunt_mode(-1,10,True);self.db.set_hunt_mode(-1,20,True)
        self.db.set_shield(-1,20,time.time()+100)
        await self.z.pirate(u,ctx)
        self.assertIn('protected',u.effective_message.reply_text.call_args.args[0])
        self.db.set_shield(-1,20,0)
        with patch('main.random.random',return_value=0.1),patch('main.random.randint',return_value=50):
            await self.z.pirate(u,ctx)
        self.assertEqual(self.db.player(-1,10,'P10')['coins'],50)
        self.assertEqual(self.db.player(-1,20,'P20')['coins'],150)
        await self.z.pirate(u,ctx)
        self.assertEqual(self.db.player(-1,20,'P20')['coins'],150)

    async def test_protect_and_slots_cooldown(self):
        ctx=SimpleNamespace(args=[]); u=self.make_pirate_update('/joingame')
        await self.z.pirate(u,ctx)
        u.effective_message.text='/protectme';await self.z.pirate(u,ctx)
        self.assertGreater(self.db.player(-1,10,'P10')['shield_until'],time.time())
        u.effective_message.text='/777'
        with patch('main.random.choice',return_value='7️⃣'): await self.z.pirate(u,ctx)
        self.assertEqual(self.db.player(-1,10,'P10')['coins'],777)
        await self.z.pirate(u,ctx);self.assertEqual(self.db.player(-1,10,'P10')['coins'],777)

    async def test_lock_all_blocks_commands_for_members_but_not_admins(self):
        self.db.set(-1,'lock_all','1')
        msg=SimpleNamespace(new_chat_members=[],left_chat_member=None,sender_chat=None,delete=AsyncMock())
        user=SimpleNamespace(id=20,is_bot=False)
        update=SimpleNamespace(effective_chat=SimpleNamespace(id=-1,title='Crew',type='supergroup'),effective_message=msg,effective_user=user)
        bot=SimpleNamespace(get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member')))
        with self.assertRaises(ApplicationHandlerStop): await self.z.track_group_update(update,SimpleNamespace(bot=bot))
        msg.delete.assert_awaited_once()
        user.id=30;bot.get_chat_member.return_value=SimpleNamespace(status='administrator')
        await self.z.track_group_update(update,SimpleNamespace(bot=bot))
        msg.delete.assert_awaited_once()

    def fed_update(self,chat,uid,command,reply_target=None):
        user=SimpleNamespace(id=uid,full_name=f'Admin {uid}')
        reply=SimpleNamespace(from_user=SimpleNamespace(id=reply_target)) if reply_target else None
        msg=SimpleNamespace(text=command,reply_to_message=reply,reply_text=AsyncMock())
        return SimpleNamespace(effective_user=user,effective_message=msg,effective_chat=SimpleNamespace(id=chat,type='supergroup'))

    async def test_federation_ban_and_unban_across_opted_in_groups(self):
        async def get_member(chat,uid):
            if uid in (10,20): return SimpleNamespace(status='administrator',can_restrict_members=True)
            return SimpleNamespace(status='member')
        bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(side_effect=get_member),ban_chat_member=AsyncMock(),unban_chat_member=AsyncMock())
        ctx=SimpleNamespace(bot=bot,args=['Grand','Fleet'])
        a=self.fed_update(-1,10,'/newfed Grand Fleet');await self.z.federation(a,ctx)
        fid=self.db.group_federation(-1)['id']
        b=self.fed_update(-2,20,f'/joinfed {fid}');ctx.args=[fid];await self.z.federation(b,ctx)
        self.assertEqual(len(self.db.fed_group_ids(fid)),2)
        ctx.args=['spam'];a=self.fed_update(-1,10,'/fban spam',42)
        with patch('main.asyncio.sleep',new=AsyncMock()): await self.z.federation(a,ctx)
        self.assertIsNotNone(self.db.fed_banned(fid,42));self.assertEqual(bot.ban_chat_member.await_count,2)
        self.assertEqual(set(self.db.fed_action_groups(fid,42)),{-1,-2})
        ctx.args=['42'];a=self.fed_update(-1,10,'/funban 42')
        with patch('main.asyncio.sleep',new=AsyncMock()): await self.z.federation(a,ctx)
        self.assertIsNone(self.db.fed_banned(fid,42));self.assertEqual(bot.unban_chat_member.await_count,2)
        self.assertEqual(self.db.fed_action_groups(fid,42),[])

    async def test_antiraid_removes_only_after_join_burst(self):
        self.db.set(-1,'antiraid','1'); self.db.set(-1,'welcome_on','0')
        members=[SimpleNamespace(id=i,is_bot=False,full_name=f'User {i}') for i in range(100,111)]
        m=SimpleNamespace(new_chat_members=members,reply_text=AsyncMock())
        update=SimpleNamespace(effective_message=m,effective_chat=SimpleNamespace(id=-1,title='Crew',type='supergroup'))
        bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member')),ban_chat_member=AsyncMock(),unban_chat_member=AsyncMock())
        await self.z.joins(update,SimpleNamespace(bot=bot))
        bot.ban_chat_member.assert_awaited_once(); bot.unban_chat_member.assert_awaited_once()
        self.assertEqual(bot.ban_chat_member.call_args.args[:2],(-1,110))

    async def test_federation_unban_retry_after_partial_failure(self):
        self.db.new_federation('abcdef1234','Fleet',10);self.db.join_federation(-1,'abcdef1234')
        self.db.fed_ban('abcdef1234',42,'reason',10,time.time());self.db.record_fed_action('abcdef1234',-1,42)
        bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(return_value=SimpleNamespace(status='administrator',can_restrict_members=True)),unban_chat_member=AsyncMock(side_effect=BadRequest('unavailable')))
        u=self.fed_update(-1,10,'/funban 42');ctx=SimpleNamespace(bot=bot,args=['42'])
        with patch('main.asyncio.sleep',new=AsyncMock()): await self.z.federation(u,ctx)
        self.assertIsNone(self.db.fed_banned('abcdef1234',42));self.assertEqual(self.db.fed_action_groups('abcdef1234',42),[-1])
        bot.unban_chat_member.side_effect=None
        with patch('main.asyncio.sleep',new=AsyncMock()): await self.z.federation(u,ctx)
        self.assertEqual(self.db.fed_action_groups('abcdef1234',42),[])

    async def test_goodbye_is_optional_and_uses_template(self):
        self.db.set(-1,'goodbye_on','1'); self.db.set(-1,'goodbye','Bye {user} from {chat}')
        m=SimpleNamespace(left_chat_member=SimpleNamespace(id=50,is_bot=False,full_name='Nami'),reply_text=AsyncMock())
        u=SimpleNamespace(effective_message=m,effective_chat=SimpleNamespace(id=-1,title='Crew',type='supergroup'))
        await self.z.goodbyes(u,SimpleNamespace())
        self.assertEqual(m.reply_text.call_args.args[0],'Bye Nami from Crew')

    async def test_temporary_ban_uses_duration(self):
        async def member(chat,uid):
            return SimpleNamespace(status='administrator',can_restrict_members=True) if uid==10 else SimpleNamespace(status='member')
        bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(side_effect=member),ban_chat_member=AsyncMock())
        u=self.fed_update(-1,10,'/tban 2h',42)
        await self.z.moderation(u,SimpleNamespace(bot=bot,args=['2h']))
        self.assertEqual(bot.ban_chat_member.call_args.args,(-1,42))
        self.assertIsNotNone(bot.ban_chat_member.call_args.kwargs['until_date'])

    async def test_non_federation_admin_cannot_fban(self):
        self.db.new_federation('abcdef1234','Fleet',10);self.db.join_federation(-1,'abcdef1234')
        bot=SimpleNamespace(id=999,get_chat_member=AsyncMock(return_value=SimpleNamespace(status='administrator',can_restrict_members=True)),ban_chat_member=AsyncMock())
        u=self.fed_update(-1,20,'/fban 42');await self.z.federation(u,SimpleNamespace(bot=bot,args=['42']))
        self.assertIsNone(self.db.fed_banned('abcdef1234',42));bot.ban_chat_member.assert_not_awaited()

if __name__=='__main__': unittest.main()
