"""Zoro Helper: single-file Telegram group manager and pirate games.

No environment variables are required. Configure the token locally or use --setup.
"""

# OPTIONAL LOCAL SETTINGS: leave blank to use the one-time setup wizard.
# Do not commit real tokens or share a copy containing credentials.
BOT_TOKEN = ''
OWNER_ID = ''  # Numeric Telegram user ID; required for the owner panel.
DATA_DIR = './data'
CONFIG_FILE = ''  # Blank means DATA_DIR/config.json. Can point to a mounted secret file.

# ─── Persistent storage ───────────────────────────────────────────────
"""Single-process SQLite storage; all data is isolated by Telegram group ID."""
import sqlite3
import json
import sys
import getpass
from pathlib import Path


class Database:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS settings(chat_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(chat_id,key));
        CREATE TABLE IF NOT EXISTS warnings(chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS notes(chat_id INTEGER NOT NULL, name TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(chat_id,name));
        CREATE TABLE IF NOT EXISTS filters(chat_id INTEGER NOT NULL, word TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(chat_id,word));
        CREATE TABLE IF NOT EXISTS blocked(chat_id INTEGER NOT NULL, word TEXT NOT NULL, PRIMARY KEY(chat_id,word));
        CREATE TABLE IF NOT EXISTS players(chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, name TEXT NOT NULL, coins INTEGER NOT NULL DEFAULT 0, bounty INTEGER NOT NULL DEFAULT 0, xp INTEGER NOT NULL DEFAULT 0, hunts INTEGER NOT NULL DEFAULT 0, last_daily REAL NOT NULL DEFAULT 0, last_hunt REAL NOT NULL DEFAULT 0, last_treasure REAL NOT NULL DEFAULT 0, last_duel REAL NOT NULL DEFAULT 0, last_xp REAL NOT NULL DEFAULT 0, PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS inventory(chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,item TEXT NOT NULL,quantity INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(chat_id,user_id,item));
        CREATE TABLE IF NOT EXISTS captcha(chat_id INTEGER NOT NULL,user_id INTEGER NOT NULL,nonce TEXT NOT NULL,answer INTEGER NOT NULL,expires REAL NOT NULL,PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS groups_registry(chat_id INTEGER PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL, last_seen REAL NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS private_users(user_id INTEGER PRIMARY KEY, name TEXT NOT NULL, subscribed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS federations(id TEXT PRIMARY KEY, name TEXT NOT NULL, owner_id INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS fed_chats(chat_id INTEGER PRIMARY KEY, fed_id TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS fed_admins(fed_id TEXT NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY(fed_id,user_id));
        CREATE TABLE IF NOT EXISTS fed_bans(fed_id TEXT NOT NULL, user_id INTEGER NOT NULL, reason TEXT NOT NULL, by_user INTEGER NOT NULL, created REAL NOT NULL, PRIMARY KEY(fed_id,user_id));
        CREATE TABLE IF NOT EXISTS fed_actions(fed_id TEXT NOT NULL, chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY(fed_id,chat_id,user_id));

        ''')
        self.db.commit()
        # Add Hunt Down columns to older player databases without losing progress.
        columns={r[1] for r in self.db.execute('PRAGMA table_info(players)')}
        for column in ('hunt_opt_in','shield_until','last_attack','last_steal','last_protect','last_slot'):
            if column not in columns:
                self.db.execute(f'ALTER TABLE players ADD COLUMN {column} REAL NOT NULL DEFAULT 0')
        self.db.commit()
        # Preserve visibility of groups present in older databases; Telegram cannot enumerate all prior groups.
        for table in ('settings','warnings','notes','filters','blocked','players','captcha'):
            self.db.execute(f"INSERT OR IGNORE INTO groups_registry(chat_id,title,status,last_seen) SELECT DISTINCT chat_id,'Group ' || chat_id,'unknown',0 FROM {table}")
        self.db.commit()

    def get(self, chat, key, default=''):

        r=self.db.execute('SELECT value FROM settings WHERE chat_id=? AND key=?',(chat,key)).fetchone()
        return r[0] if r else default

    def set(self, chat, key, value):
        self.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?,?)',(chat,key,str(value))); self.db.commit()

    def toggle(self,chat,key):
        val='0' if self.get(chat,key,'0')=='1' else '1'; self.set(chat,key,val); return val

    def warnings(self,chat,user):
        r=self.db.execute('SELECT count FROM warnings WHERE chat_id=? AND user_id=?',(chat,user)).fetchone(); return r[0] if r else 0

    def warn(self,chat,user,delta):
        n=max(0,self.warnings(chat,user)+delta)
        self.db.execute('INSERT OR REPLACE INTO warnings VALUES (?,?,?)',(chat,user,n)); self.db.commit(); return n

    def clear_warns(self,chat,user):
        self.db.execute('DELETE FROM warnings WHERE chat_id=? AND user_id=?',(chat,user)); self.db.commit()

    def save_text(self,kind,chat,name,text):
        if kind not in ('notes','filters'): raise ValueError('invalid kind')
        self.db.execute(f'INSERT OR REPLACE INTO {kind} VALUES (?,?,?)',(chat,name,text)); self.db.commit()

    def texts(self,kind,chat):
        if kind not in ('notes','filters'): raise ValueError('invalid kind')
        col='name' if kind=='notes' else 'word'
        return self.db.execute(f'SELECT {col},text FROM {kind} WHERE chat_id=? ORDER BY {col}',(chat,)).fetchall()

    def delete_text(self,kind,chat,name):
        if kind not in ('notes','filters'): raise ValueError('invalid kind')
        col='name' if kind=='notes' else 'word'
        self.db.execute(f'DELETE FROM {kind} WHERE chat_id=? AND {col}=?',(chat,name)); self.db.commit()

    def add_block(self,chat,word):
        self.db.execute('INSERT OR IGNORE INTO blocked VALUES (?,?)',(chat,word)); self.db.commit()

    def remove_block(self,chat,word):
        self.db.execute('DELETE FROM blocked WHERE chat_id=? AND word=?',(chat,word)); self.db.commit()

    def blocks(self,chat):
        return [r[0] for r in self.db.execute('SELECT word FROM blocked WHERE chat_id=? ORDER BY word',(chat,))]

    def player(self,chat,user,name):
        self.db.execute('INSERT INTO players(chat_id,user_id,name) VALUES (?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET name=excluded.name',(chat,user,name[:100])); self.db.commit()
        return self.db.execute('SELECT * FROM players WHERE chat_id=? AND user_id=?',(chat,user)).fetchone()

    def award(self,chat,user,*,coins=0,bounty=0,xp=0,hunts=0):
        self.db.execute('UPDATE players SET coins=MAX(0,coins+?),bounty=MAX(0,bounty+?),xp=MAX(0,xp+?),hunts=MAX(0,hunts+?) WHERE chat_id=? AND user_id=?',(coins,bounty,xp,hunts,chat,user)); self.db.commit()

    def cooldown(self,chat,user,field,now,seconds):
        if field not in ('last_daily','last_hunt','last_treasure','last_duel','last_xp','last_attack','last_steal','last_protect','last_slot'): raise ValueError('invalid cooldown')
        row=self.db.execute(f'SELECT {field} FROM players WHERE chat_id=? AND user_id=?',(chat,user)).fetchone()
        if not row: raise ValueError('player not found')
        remaining=max(0,int(seconds-(now-row[0])+0.999))
        if remaining: return remaining
        self.db.execute(f'UPDATE players SET {field}=? WHERE chat_id=? AND user_id=?',(now,chat,user)); self.db.commit(); return 0

    def leaderboard(self,chat,field,limit=10):
        if field not in ('bounty','xp','coins'): raise ValueError('invalid leaderboard')
        return self.db.execute(f'SELECT name,{field} FROM players WHERE chat_id=? ORDER BY {field} DESC,user_id ASC LIMIT ?',(chat,limit)).fetchall()

    def buy(self,chat,user,item,price):
        with self.db:
            cur=self.db.execute('UPDATE players SET coins=coins-? WHERE chat_id=? AND user_id=? AND coins>=?',(price,chat,user,price))
            if cur.rowcount!=1: return False
            self.db.execute('INSERT INTO inventory VALUES (?,?,?,1) ON CONFLICT(chat_id,user_id,item) DO UPDATE SET quantity=quantity+1',(chat,user,item))
        return True

    def transfer(self,chat,sender,recipient,amount):
        if amount<=0 or sender==recipient: raise ValueError('invalid transfer')
        with self.db:
            cur=self.db.execute('UPDATE players SET coins=coins-? WHERE chat_id=? AND user_id=? AND coins>=?',(amount,chat,sender,amount))
            if cur.rowcount!=1: return False
            recipient_row=self.db.execute('UPDATE players SET coins=coins+? WHERE chat_id=? AND user_id=?',(amount,chat,recipient))
            if recipient_row.rowcount!=1: raise ValueError('recipient not found')
        return True

    def inventory(self,chat,user):
        return self.db.execute('SELECT item,quantity FROM inventory WHERE chat_id=? AND user_id=? ORDER BY item',(chat,user)).fetchall()

    def set_hunt_mode(self,chat,user,enabled):
        self.db.execute('UPDATE players SET hunt_opt_in=? WHERE chat_id=? AND user_id=?',(int(bool(enabled)),chat,user)); self.db.commit()

    def set_shield(self,chat,user,until):
        self.db.execute('UPDATE players SET shield_until=? WHERE chat_id=? AND user_id=?',(until,chat,user)); self.db.commit()

    def rank(self,chat,user):
        row=self.db.execute('SELECT bounty FROM players WHERE chat_id=? AND user_id=?',(chat,user)).fetchone()
        if not row: return None
        return 1+self.db.execute('SELECT COUNT(*) FROM players WHERE chat_id=? AND bounty>?',(chat,row[0])).fetchone()[0]

    def new_federation(self,fid,name,owner):
        self.db.execute('INSERT INTO federations VALUES (?,?,?)',(fid,name,owner)); self.db.commit()

    def federation(self,fid):
        return self.db.execute('SELECT * FROM federations WHERE id=?',(fid,)).fetchone()

    def group_federation(self,chat):
        return self.db.execute('SELECT f.* FROM federations f JOIN fed_chats c ON c.fed_id=f.id WHERE c.chat_id=?',(chat,)).fetchone()

    def join_federation(self,chat,fid):
        if not self.federation(fid): raise ValueError('Federation not found.')
        if self.group_federation(chat): raise ValueError('This group already belongs to a federation; leave it first.')
        self.db.execute('INSERT INTO fed_chats VALUES (?,?)',(chat,fid)); self.db.commit()

    def leave_federation(self,chat):
        self.db.execute('DELETE FROM fed_chats WHERE chat_id=?',(chat,)); self.db.commit()

    def fed_group_ids(self,fid):
        return [r[0] for r in self.db.execute('SELECT chat_id FROM fed_chats WHERE fed_id=? ORDER BY chat_id',(fid,))]

    def is_fed_admin(self,fid,uid):
        fed=self.federation(fid)
        return bool(fed and (fed['owner_id']==uid or self.db.execute('SELECT 1 FROM fed_admins WHERE fed_id=? AND user_id=?',(fid,uid)).fetchone()))

    def set_fed_admin(self,fid,uid,enabled):
        if enabled: self.db.execute('INSERT OR IGNORE INTO fed_admins VALUES (?,?)',(fid,uid))
        else: self.db.execute('DELETE FROM fed_admins WHERE fed_id=? AND user_id=?',(fid,uid))
        self.db.commit()

    def fed_banned(self,fid,uid):
        return self.db.execute('SELECT * FROM fed_bans WHERE fed_id=? AND user_id=?',(fid,uid)).fetchone()

    def fed_ban(self,fid,uid,reason,by,now):
        self.db.execute('INSERT OR REPLACE INTO fed_bans VALUES (?,?,?,?,?)',(fid,uid,reason[:300],by,now)); self.db.commit()

    def fed_unban(self,fid,uid):
        self.db.execute('DELETE FROM fed_bans WHERE fed_id=? AND user_id=?',(fid,uid)); self.db.commit()

    def record_fed_action(self,fid,chat,uid):
        self.db.execute('INSERT OR IGNORE INTO fed_actions VALUES (?,?,?)',(fid,chat,uid)); self.db.commit()

    def remove_fed_action(self,fid,chat,uid):
        self.db.execute('DELETE FROM fed_actions WHERE fed_id=? AND chat_id=? AND user_id=?',(fid,chat,uid)); self.db.commit()

    def fed_action_groups(self,fid,uid):
        return [r[0] for r in self.db.execute('SELECT chat_id FROM fed_actions WHERE fed_id=? AND user_id=?',(fid,uid))]

    def track_group(self,chat,title,status,now):
        if status not in ('active','left','unknown'): raise ValueError('invalid group status')
        self.db.execute('INSERT INTO groups_registry VALUES (?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title,status=excluded.status,last_seen=excluded.last_seen',(chat,(title or f'Group {chat}')[:200],status,now)); self.db.commit()

    def groups(self):
        return self.db.execute('SELECT * FROM groups_registry ORDER BY lower(title),chat_id').fetchall()

    def group(self,chat):
        return self.db.execute('SELECT * FROM groups_registry WHERE chat_id=?',(chat,)).fetchone()

    def private_user(self,uid,name):
        self.db.execute('INSERT INTO private_users(user_id,name) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name',(uid,name[:100])); self.db.commit()

    def subscription(self,uid):
        row=self.db.execute('SELECT subscribed FROM private_users WHERE user_id=?',(uid,)).fetchone()
        return bool(row and row[0])

    def set_subscription(self,uid,enabled):
        self.db.execute('UPDATE private_users SET subscribed=? WHERE user_id=?',(int(bool(enabled)),uid)); self.db.commit()

    def subscribers(self):
        return [r[0] for r in self.db.execute('SELECT user_id FROM private_users WHERE subscribed=1 ORDER BY user_id')]

    def ad_groups(self):
        return [r[0] for r in self.db.execute("SELECT g.chat_id FROM groups_registry g JOIN settings s ON s.chat_id=g.chat_id AND s.key='allow_ads' AND s.value='1' WHERE g.status='active' ORDER BY g.chat_id")]

    def stats(self):
        def count(sql): return self.db.execute(sql).fetchone()[0]
        return {'known_groups':count('SELECT COUNT(*) FROM groups_registry'),
                'active_groups':count("SELECT COUNT(*) FROM groups_registry WHERE status='active'"),
                'unknown_groups':count("SELECT COUNT(*) FROM groups_registry WHERE status='unknown'"),
                'left_groups':count("SELECT COUNT(*) FROM groups_registry WHERE status='left'"),
                'ad_groups':len(self.ad_groups()),
                'players':count('SELECT COUNT(DISTINCT user_id) FROM players'),
                'private_users':count('SELECT COUNT(*) FROM private_users'),
                'subscribers':count('SELECT COUNT(*) FROM private_users WHERE subscribed=1')}

    def set_captcha(self,chat,user,nonce,answer,expires):
        self.db.execute('INSERT OR REPLACE INTO captcha VALUES (?,?,?,?,?)',(chat,user,nonce,answer,expires)); self.db.commit()

    def captcha(self,chat,user):
        return self.db.execute('SELECT * FROM captcha WHERE chat_id=? AND user_id=?',(chat,user)).fetchone()

    def expired_captchas(self,now):
        return self.db.execute('SELECT * FROM captcha WHERE expires<=?',(now,)).fetchall()

    def del_captcha(self,chat,user):
        self.db.execute('DELETE FROM captcha WHERE chat_id=? AND user_id=?',(chat,user)); self.db.commit()


# ─── Pirate game rules ───────────────────────────────────────────────
"""Original lighthearted pirate-themed game rules; points have no real-world value."""
import math
import random
import time

SHOP={'sword':('⚔️ Training Sword',300),'strawhat':('👒 Straw Hat',500),'compass':('🧭 Grand Compass',750),'ship':('⛵ Mini Ship',1200)}
ENEMIES=['a sneaky sea monster','a rival pirate crew','a mischievous marine','a cursed treasure chest','a rogue bounty hunter','a giant sea crab']
QUESTIONS=[
 ('Which direction does a compass usually point?', ['North','Down','Yesterday'],0),
 ('What does a ship use to catch the wind?', ['Anchor','Sail','Treasure'],1),
 ('What is a pirate crew sailing on?', ['A ship','A bicycle','A cloud'],0),
 ('Which item helps a sailor navigate?', ['Compass','Teaspoon','Pillow'],0),
 ('Where is treasure often hidden in pirate tales?', ['In a chest','Inside the moon','In a sandwich'],0),
 ('Which sea creature has eight arms?', ['Octopus','Shark','Seagull'],0),
]

def level(xp): return 1+math.isqrt(max(0,xp)//50)

def remaining(seconds):
    if seconds>=3600: return f'{seconds//3600}h {(seconds%3600)//60}m'
    if seconds>=60: return f'{seconds//60}m {seconds%60}s'
    return f'{seconds}s'

def hunt(db,chat,user,name,now=None,rng=random):
    now=time.time() if now is None else now
    db.player(chat,user,name)
    wait=db.cooldown(chat,user,'last_hunt',now,600)
    if wait: return f'⏳ Your crew is resting. Hunt again in {remaining(wait)}.'
    enemy=rng.choice(ENEMIES)
    if rng.random()<0.75:
        coins=rng.randint(60,150); bounty=rng.randint(80,220); xp=rng.randint(15,35)
        db.award(chat,user,coins=coins,bounty=bounty,xp=xp,hunts=1)
        return f'⚔️ You defeated {enemy}!\n🪙 +{coins} Berries · 🎯 +{bounty} bounty · ⭐ +{xp} XP'
    db.award(chat,user,xp=5,hunts=1)
    return f'🌊 You escaped {enemy} and lived to sail again!\n⭐ +5 XP'

def daily(db,chat,user,name,now=None):
    now=time.time() if now is None else now; db.player(chat,user,name)
    wait=db.cooldown(chat,user,'last_daily',now,86400)
    if wait: return f'⏳ Daily treasure returns in {remaining(wait)}.'
    db.award(chat,user,coins=300,xp=10)
    return '🎁 Daily treasure claimed! +300 Berries · +10 XP'

def treasure(db,chat,user,name,now=None,rng=random):
    now=time.time() if now is None else now; db.player(chat,user,name)
    wait=db.cooldown(chat,user,'last_treasure',now,7200)
    if wait: return f'⏳ Search again in {remaining(wait)}.'
    coins=rng.randint(30,200); db.award(chat,user,coins=coins,xp=5)
    return f'🗝 You found a treasure chest! +{coins} Berries · +5 XP'


from types import SimpleNamespace
# Preserve a compact namespace for the game commands below.
game = SimpleNamespace(SHOP=SHOP, QUESTIONS=QUESTIONS, level=level,
                       remaining=remaining, hunt=hunt, daily=daily, treasure=treasure)

# ─── Telegram interface ──────────────────────────────────────────────
"""Zoro Helper: an original pirate-themed Telegram group manager."""
import asyncio
import html
import logging
import os
import random
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from telegram import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, MessageEntity, Update
from telegram.error import TelegramError, RetryAfter
from telegram.ext import Application, ApplicationHandlerStop, CallbackQueryHandler, ChatMemberHandler, CommandHandler, MessageHandler, filters


logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)
log=logging.getLogger('zoro-helper')
LINK=re.compile(r'(?i)(?:https?://|www\.|\bt\.me/|\btelegram\.me/)')
VALID_NAME=re.compile(r'^[a-z0-9_-]{1,32}$')
DEFAULT_WELCOME='Ahoy, {user}! Welcome aboard {chat}. Read /rules and enjoy your voyage! 🏴‍☠️'
DEFAULT_RULES='Be respectful, avoid spam, and follow the crew’s rules. ⚓'


def buttons(rows):
    return InlineKeyboardMarkup([[InlineKeyboardButton(label,callback_data=data) for label,data in row] for row in rows])


def is_group(update):
    return bool(update.effective_chat and update.effective_chat.type in ('group','supergroup'))


def target_from(update, args):
    reply=update.effective_message.reply_to_message
    if reply and reply.from_user: return reply.from_user.id, args
    if args and args[0].isdigit(): return int(args[0]),args[1:]
    return None,args


def parse_duration(value):
    m=re.fullmatch(r'(\d+)([mhd])',value.lower())
    if not m: raise ValueError('Use a duration such as 10m, 2h or 1d.')
    seconds=int(m.group(1))*{'m':60,'h':3600,'d':86400}[m.group(2)]
    if not 60<=seconds<=366*86400: raise ValueError('Duration must be between 1 minute and 366 days.')
    return seconds


class Zoro:
    def __init__(self,db,owner_id=None):
        self.db=db
        self.owner_id=owner_id
        self.owner_state=None
        self.broadcast_task=None
        self.captcha_task=None
        self.broadcast_stop=asyncio.Event()
        self.broadcast_status='Idle'
        self.flood=defaultdict(deque)
        self.raid_joins=defaultdict(deque)
        self.admin_cache={}
        self.games={}
        self.reports={}
        self.captcha_locks=defaultdict(asyncio.Lock)

    async def admin(self,bot,chat,uid,permission=None):
        if not uid: return False
        try: member=await bot.get_chat_member(chat,uid)
        except TelegramError: return False
        status=member.status
        if status=='creator': return True
        if status!='administrator': return False
        return permission is None or bool(getattr(member,permission,False))

    async def require(self,update,context,permission=None):
        if not is_group(update):
            await update.effective_message.reply_text('Use this command in a group. ⚓'); return False
        u=update.effective_user
        if not u or not await self.admin(context.bot,update.effective_chat.id,u.id,permission):
            await update.effective_message.reply_text('Only a group admin with the required permission can use this. ⚔️'); return False
        return True

    async def is_privileged(self,bot,chat,uid):
        key=(chat,uid); now=time.monotonic(); item=self.admin_cache.get(key)
        if item and item[1]>now: return item[0]
        try:
            member=await bot.get_chat_member(chat,uid)
            answer=member.status in ('creator','administrator')
        except TelegramError:
            # Fail open for protection rules: never delete an admin's message when role lookup fails.
            return True
        self.admin_cache[key]=(answer,now+30)
        if len(self.admin_cache)>10000:
            self.admin_cache={k:v for k,v in self.admin_cache.items() if v[1]>now}
        return answer

    async def track_group_update(self,update,context):
        chat=update.effective_chat
        if chat and chat.type in ('group','supergroup'):
            self.db.track_group(chat.id,chat.title,'active',time.time())
            m=update.effective_message; u=update.effective_user
            if (self.db.get(chat.id,'lock_all','0')=='1' and m and u and not u.is_bot
                    and not m.new_chat_members and not m.left_chat_member and not getattr(m,'sender_chat',None)):
                if not await self.is_privileged(context.bot,chat.id,u.id):
                    try: await m.delete()
                    except TelegramError: pass
                    # Block command handlers as well, not only regular text.
                    raise ApplicationHandlerStop

    async def bot_membership(self,update,context):
        change=update.my_chat_member
        if not change or change.chat.type not in ('group','supergroup'): return
        member=change.new_chat_member
        active=member.status not in ('left','kicked') and (member.status!='restricted' or getattr(member,'is_member',True))
        self.db.track_group(change.chat.id,change.chat.title,'active' if active else 'left',time.time())

    def is_owner(self,update):
        return bool(self.owner_id and update.effective_user and update.effective_user.id==self.owner_id and update.effective_chat and update.effective_chat.type=='private')

    def owner_keyboard(self):
        return buttons([[('📊 Bot statistics','owner:stats'),('👥 All known groups','owner:groups:0')],
                        [('📢 Broadcast / ads','owner:broadcast')],
                        [('⏹ Stop broadcast','owner:stop')]])

    async def owner_home(self,update,context):
        if not self.is_owner(update):
            if update.effective_message: await update.effective_message.reply_text('Owner panel is available only to the configured bot owner in private chat.')
            return
        self.owner_state=None
        await update.effective_message.reply_text('👑 ZORO OWNER PANEL\nManage bot statistics, groups, and permission-based announcements.\n\nBroadcast status: '+self.broadcast_status,reply_markup=self.owner_keyboard())

    async def owner_group_list(self,message,page):
        rows=self.db.groups(); page=max(0,page); chunk=rows[page*8:page*8+8]
        keys=[]
        for row in chunk:
            icon={'active':'🟢','unknown':'❔','left':'🔴'}.get(row['status'],'❔')
            keys.append([(f'{icon} {row["title"][:28]}',f'owner:group:{row["chat_id"]}:{page}')])
        nav=[]
        if page: nav.append(('⬅️ Previous',f'owner:groups:{page-1}'))
        if (page+1)*8<len(rows): nav.append(('Next ➡️',f'owner:groups:{page+1}'))
        if nav: keys.append(nav)
        keys.append([('👑 Owner panel','owner:home')])
        await message.reply_text(f'👥 KNOWN GROUPS: {len(rows)}\n🟢 active · ❔ unverified · 🔴 left\nTap a group for details.',reply_markup=buttons(keys))

    async def owner_action(self,update,context):
        q=update.callback_query; d=q.data or ''
        if not self.is_owner(update): await q.answer('Bot owner only.',show_alert=True); return
        await q.answer(); parts=d.split(':'); action=parts[1] if len(parts)>1 else ''
        if action=='home':
            self.owner_state=None
            await q.message.reply_text('👑 ZORO OWNER PANEL\nBroadcast status: '+self.broadcast_status,reply_markup=self.owner_keyboard())
        elif action=='stats':
            st=self.db.stats()
            text=(f'📊 BOT STATISTICS\n\nKnown groups: {st["known_groups"]}\nActive: {st["active_groups"]} · Unverified: {st["unknown_groups"]} · Left: {st["left_groups"]}\nGroups allowing owner ads: {st["ad_groups"]}\nDistinct observed group players: {st["players"]}\nPrivate users who started the bot: {st["private_users"]}\nAnnouncement subscribers: {st["subscribers"]}\n\nBroadcast: {self.broadcast_status}')
            await q.message.reply_text(text,reply_markup=buttons([[('👥 Groups','owner:groups:0')],[('👑 Owner panel','owner:home')]]))
        elif action=='groups':
            try: page=int(parts[2])
            except (ValueError,IndexError): page=0
            await self.owner_group_list(q.message,page)
        elif action=='group':
            try: gid=int(parts[2]); page=int(parts[3])
            except (ValueError,IndexError): await q.message.reply_text('Invalid group.'); return
            group=self.db.group(gid)
            if not group: await q.message.reply_text('Group not found.'); return
            count='Unavailable'
            try: count=str(await context.bot.get_chat_member_count(gid))
            except TelegramError: pass
            ads=self.db.get(gid,'allow_ads','0')=='1'
            text=f'👥 {group["title"]}\nID: {gid}\nStatus: {group["status"]}\nCurrent member count: {count}\nOwner group ads: {"allowed" if ads else "off"}'
            await q.message.reply_text(text,reply_markup=buttons([[('⬅️ Groups',f'owner:groups:{page}')],[('👑 Owner panel','owner:home')]]))
        elif action=='broadcast':
            await q.message.reply_text('📢 BROADCAST\nChoose a permitted audience. Group ads only go to active groups whose admins enabled owner ads. Private announcements only go to users who opted in.',reply_markup=buttons([[('👥 Approved groups','owner:compose:groups')],[('📩 Subscribed users','owner:compose:users')],[('⏹ Stop broadcast','owner:stop')],[('👑 Owner panel','owner:home')]]))
        elif action=='compose':
            if len(parts)!=3 or parts[2] not in ('groups','users'): await q.message.reply_text('Invalid audience.'); return
            if self.broadcast_task and not self.broadcast_task.done(): await q.message.reply_text('A broadcast is already running. Stop it or wait.'); return
            self.owner_state={'phase':'compose','audience':parts[2]}
            await q.message.reply_text('Send the broadcast as plain text (1–4,000 characters). You will review it before sending.',reply_markup=buttons([[('✖️ Cancel','owner:cancel')]]))
        elif action=='cancel':
            self.owner_state=None
            await q.message.reply_text('Draft cancelled.',reply_markup=self.owner_keyboard())
        elif action=='confirm':
            state=self.owner_state
            if not state or state.get('phase')!='confirm': await q.message.reply_text('No draft to send.'); return
            if self.broadcast_task and not self.broadcast_task.done(): await q.message.reply_text('A broadcast is already running.'); return
            audience=state['audience']; text=state['text']; targets=self.db.ad_groups() if audience=='groups' else self.db.subscribers()
            self.owner_state=None
            if not targets: await q.message.reply_text('No eligible recipients. Groups must enable owner ads or private users must subscribe first.',reply_markup=self.owner_keyboard()); return
            self.broadcast_stop=asyncio.Event(); self.broadcast_status=f'Running: 0/{len(targets)}'
            self.broadcast_task=asyncio.create_task(self.run_broadcast(context.bot,audience,text,targets),name='zoro-owner-broadcast')
            await q.message.reply_text(f'✅ Broadcast started for up to {len(targets)} eligible {audience}.',reply_markup=buttons([[('⏹ Stop broadcast','owner:stop')],[('👑 Owner panel','owner:home')]]))
        elif action=='stop':
            if self.broadcast_task and not self.broadcast_task.done():
                self.broadcast_stop.set(); await q.message.reply_text('⏹ Stop requested. An in-flight message may still arrive.',reply_markup=self.owner_keyboard())
            else: await q.message.reply_text('No broadcast is running.',reply_markup=self.owner_keyboard())
        else: await q.message.reply_text('Unknown owner action.')

    async def owner_text(self,update,context):
        if not self.is_owner(update) or not self.owner_state or self.owner_state.get('phase')!='compose': return
        text=(update.effective_message.text or '').strip()
        if not 1<=len(text)<=4000:
            await update.effective_message.reply_text('Please send 1–4,000 characters, or cancel.'); return
        audience=self.owner_state['audience']; targets=self.db.ad_groups() if audience=='groups' else self.db.subscribers()
        self.owner_state={'phase':'confirm','audience':audience,'text':text}
        await update.effective_message.reply_text(f'📋 PREVIEW — {audience}\nEligible now: {len(targets)}\n\n{text}',reply_markup=buttons([[('✅ Confirm send','owner:confirm'),('✖️ Cancel','owner:cancel')]]))

    async def wait_or_stop(self,seconds):
        try: await asyncio.wait_for(self.broadcast_stop.wait(),timeout=max(0,seconds)); return True
        except asyncio.TimeoutError: return False

    def broadcast_eligible(self,audience,target):
        if audience=='users': return self.db.subscription(target)
        group=self.db.group(target)
        return bool(group and group['status']=='active' and self.db.get(target,'allow_ads','0')=='1')

    async def run_broadcast(self,bot,audience,text,targets):
        success=failed=skipped=0
        try:
            for index,target in enumerate(targets,1):
                if self.broadcast_stop.is_set(): break
                while not self.broadcast_stop.is_set():
                    # Recheck after every rate-limit wait in case consent changed.
                    if not self.broadcast_eligible(audience,target):
                        skipped+=1; break
                    try:
                        await bot.send_message(chat_id=target,text=text,disable_web_page_preview=True)
                        success+=1; break
                    except RetryAfter as exc:
                        wait=exc.retry_after.total_seconds() if hasattr(exc.retry_after,'total_seconds') else float(exc.retry_after)
                        self.broadcast_status=f'Rate-limited, waiting {int(wait)+1}s'
                        if await self.wait_or_stop(wait+1): break
                    except TelegramError:
                        failed+=1; break
                self.broadcast_status=f'Running: {index}/{len(targets)} · {success} sent · {failed} failed'
                if self.broadcast_stop.is_set(): break
                if index<len(targets) and await self.wait_or_stop(1.25): break
            status='Stopped' if self.broadcast_stop.is_set() else 'Finished'
            self.broadcast_status=f'{status}: {success} sent · {failed} failed · {skipped} skipped'
            try: await bot.send_message(chat_id=self.owner_id,text='📢 '+self.broadcast_status)
            except TelegramError: pass
        except asyncio.CancelledError:
            self.broadcast_status='Interrupted by shutdown'; raise
        except Exception:
            self.broadcast_status=f'Error: {success} sent · {failed} failed'
            log.exception('Broadcast failed')
            try: await bot.send_message(chat_id=self.owner_id,text='Broadcast stopped after an internal error. Check logs.')
            except TelegramError: pass

    async def start_background(self,app):
        # Use asyncio rather than the optional PTB JobQueue/APScheduler extra.
        if self.captcha_task is None or self.captcha_task.done():
            self.captcha_task=asyncio.create_task(self.captcha_loop(app.bot),name='zoro-captcha-expiry')

    async def captcha_loop(self,bot,initial_delay=10,interval=20):
        context=SimpleNamespace(bot=bot)
        await asyncio.sleep(initial_delay)
        while True:
            try:
                await self.captcha_expire(context)
            except asyncio.CancelledError:
                raise
            except Exception:
                # One transient error must not permanently stop CAPTCHA expiry.
                log.exception('CAPTCHA expiry check failed; retrying on the next pass')
            await asyncio.sleep(interval)

    async def stop_background(self,app):
        if self.captcha_task is not None:
            self.captcha_task.cancel()
            await asyncio.gather(self.captcha_task,return_exceptions=True)
            self.captcha_task=None
        if self.broadcast_task and not self.broadcast_task.done():
            self.broadcast_stop.set()
            try: await asyncio.wait_for(self.broadcast_task,timeout=5)
            except (asyncio.TimeoutError,asyncio.CancelledError):
                self.broadcast_task.cancel()
                await asyncio.gather(self.broadcast_task,return_exceptions=True)


    async def start(self,update,context):
        username=context.bot.username
        rows=[]
        if username: rows.append([InlineKeyboardButton('➕ Add me to your crew',url=f'https://t.me/{username}?startgroup=true')])
        rows.append([InlineKeyboardButton('📚 Feature guide',callback_data='help:overview')])
        if update.effective_chat.type=='private' and update.effective_user:
            u=update.effective_user; self.db.private_user(u.id,u.full_name)
            if u.id==self.owner_id: self.owner_state=None
            subscribed=self.db.subscription(u.id)
            rows.append([InlineKeyboardButton('🔕 Unsubscribe from announcements' if subscribed else '📩 Subscribe to announcements',callback_data='sub:off' if subscribed else 'sub:on')])
            if u.id==self.owner_id: rows.append([InlineKeyboardButton('👑 Owner panel',callback_data='owner:home')])
        await update.effective_message.reply_text('⚔️ Ahoy! I’m Zoro Helper.\n\nI protect your crew, track bounties, and bring pirate games to the Grand Line. Add me to a group and use /help!',reply_markup=InlineKeyboardMarkup(rows))

    async def help(self,update,context):
        await update.effective_message.reply_text('📚 ZORO HELPER GUIDE\nChoose a section:',reply_markup=buttons([[('🛡 Moderation','help:mod'),('⚙️ Setup','help:setup')],[('🏴‍☠️ Games','help:games'),('📜 Notes & filters','help:notes')],[('🌐 Federations','help:fed')]]))

    def guide(self,section):
        return {
          'overview':'⚔️ Zoro Helper combines group moderation, greetings, notes, filters, bounties and pirate mini-games. Use /help for the full guide.',
          'mod':'🛡 MODERATION\nReply to a user or provide a numeric user ID:\n/ban [ID] [reason] · /unban ID · /kick [ID]\n/mute [ID] [10m|2h|1d] · /unmute [ID]\n/warn [ID] [reason] · /unwarn [ID] · /warns [ID]\n/del · /purge · /pin · /report (reply to a message)\n/id (reply or self)\n\nModerators need the relevant Telegram admin rights. Admins and the bot cannot be targeted.',
          'setup':'⚙️ SETUP\n/settings — inline admin controls\n/setrules text · /rules\n/setwelcome text · /setgoodbye text\n/welcome on|off · /goodbye on|off\n/lock all|links|media|forwards and more · /unlock · /locks\n/warnlimit 1–10\n\nIn @BotFather, disable group privacy so locks, filters, and activity XP can see ordinary messages. Promote the bot with required rights. CAPTCHA applies to new users when enabled.',
          'notes':'📜 NOTES & FILTERS\n/save name text · /get name · /notes · /clear name\n/filter word reply · /filters · /stopfilter word\n/block word · /unblock word · /blocklist\n\nNames and filter triggers are single words. Blocklisted text is deleted when possible.',
          'games':'🏴‍☠️ HUNT DOWN\n/joingame · /leavegame · /daily · /hunt · /attack · /steal · /protectme\n/rank · /xp · /level · /profile · /top · /shop · /give\n/fight · /rps · /quiz · /dice · /flip · /777\n\nReply to a player to attack or steal. Both must opt in. Berries and bounties are fictional points.',
          'fed':'🌐 FEDERATIONS\n/newfed name · /joinfed ID · /leavefed · /finfo\n/fedadmin ID · /unfedadmin ID · /fban (reply or ID) · /funban ID\n\nJoining a federation lets its authorized moderators share bans across consenting linked groups.'
        }.get(section,'Use /help to choose a section.')

    def settings_keyboard(self,chat):
        keys=[('🔒 Lock all','lock_all'),('🔗 Links','lock_links'),('🖼 Media','lock_media'),('↪️ Forwards','lock_forwards'),('🌊 Anti-flood','antiflood'),('🚨 Anti-raid','antiraid'),('🧩 CAPTCHA','captcha'),('👋 Welcome','welcome_on'),('👋 Goodbye','goodbye_on'),('📣 Owner group ads','allow_ads')]
        rows=[]
        for label,key in keys:
            default='1' if key=='welcome_on' else '0'
            on=self.db.get(chat,key,default)=='1'
            rows.append([(f'{label}: {"ON ✅" if on else "OFF ◻️"}',f'set:{key}')])
        return buttons(rows)

    async def settings(self,update,context):
        if not await self.require(update,context): return
        await update.effective_message.reply_text('⚙️ CREW SETTINGS\nOnly group admins can change these buttons. Anti-flood defaults to 5 messages in 10 seconds; /setflood changes it. Anti-raid removes new members after 10 joins in 30 seconds. CAPTCHA applies to new members. Owner group ads are opt-in and disabled by default.',reply_markup=self.settings_keyboard(update.effective_chat.id))

    async def save_setting(self,update,context):
        if not await self.require(update,context): return
        cmd=update.effective_message.text.split()[0].split('@')[0][1:].lower(); args=context.args; chat=update.effective_chat.id
        if cmd in ('setrules','setwelcome','setgoodbye'):
            text=' '.join(args).strip()
            if not text or len(text)>2000:
                await update.effective_message.reply_text(f'Usage: /{cmd} followed by text (up to 2,000 characters).'); return
            self.db.set(chat,{'setrules':'rules','setwelcome':'welcome','setgoodbye':'goodbye'}[cmd],text)
            await update.effective_message.reply_text('✅ Saved for this crew.')
        elif cmd in ('welcome','goodbye'):
            if len(args)!=1 or args[0].lower() not in ('on','off'):
                await update.effective_message.reply_text(f'Usage: /{cmd} on|off'); return
            self.db.set(chat,cmd+'_on','1' if args[0].lower()=='on' else '0')
            await update.effective_message.reply_text(f'✅ {cmd.title()} {args[0].lower()}.')
        elif cmd=='setflood':
            if len(args)!=2 or not all(x.isdigit() for x in args) or not 2<=int(args[0])<=30 or not 2<=int(args[1])<=60:
                await update.effective_message.reply_text('Usage: /setflood MESSAGES SECONDS (2–30 messages, 2–60 seconds).'); return
            self.db.set(chat,'flood_limit',args[0]); self.db.set(chat,'flood_window',args[1])
            await update.effective_message.reply_text(f'✅ Anti-flood set to {args[0]} messages in {args[1]} seconds.')
        elif cmd=='warnlimit':
            if len(args)!=1 or not args[0].isdigit() or not 1<=int(args[0])<=10:
                await update.effective_message.reply_text('Usage: /warnlimit 1–10'); return
            self.db.set(chat,'warn_limit',args[0]); await update.effective_message.reply_text(f'✅ Warning limit set to {args[0]}.')

    async def rules(self,update,context):
        if not is_group(update): await update.effective_message.reply_text('Use /rules in a group.'); return
        await update.effective_message.reply_text('📜 CREW RULES\n\n'+self.db.get(update.effective_chat.id,'rules',DEFAULT_RULES))

    async def locks(self,update,context):
        if not await self.require(update,context): return
        m=update.effective_message; chat=update.effective_chat.id
        command=m.text.split()[0].split('@')[0][1:].lower()
        mapping={'all':'lock_all','links':'lock_links','media':'lock_media','forwards':'lock_forwards','text':'lock_text','stickers':'lock_stickers','photos':'lock_photos','videos':'lock_videos','voice':'lock_voice','documents':'lock_documents','bots':'lock_bots'}
        if command=='locks':
            lines=[f'{name}: {"ON" if self.db.get(chat,key,"0")=="1" else "OFF"}' for name,key in mapping.items()]
            await m.reply_text('🔒 GROUP LOCKS\n'+'\n'.join(lines)); return
        if len(context.args)!=1 or context.args[0].lower() not in mapping:
            await m.reply_text(f'Usage: /{command} all|links|media|forwards|text|stickers|photos|videos|voice|documents|bots'); return
        category=context.args[0].lower(); self.db.set(chat,mapping[category],'1' if command=='lock' else '0')
        await m.reply_text(f'🔒 {category.title()} lock {"enabled" if command=="lock" else "disabled"}.')

    async def moderation(self,update,context):
        command=update.effective_message.text.split()[0].split('@')[0][1:].lower()
        perm='can_delete_messages' if command in ('del','purge') else ('can_pin_messages' if command=='pin' else 'can_restrict_members')
        if not await self.require(update,context,perm): return
        m=update.effective_message; chat=update.effective_chat.id
        if command=='pin':
            if not m.reply_to_message: await m.reply_text('Reply to the message to pin.'); return
            try: await context.bot.pin_chat_message(chat,m.reply_to_message.message_id,disable_notification=True); await m.reply_text('📌 Message pinned.')
            except TelegramError: await m.reply_text('Could not pin that message. Check my permissions.')
            return
        if command=='purge':
            if not m.reply_to_message: await m.reply_text('Reply to the first message to delete. Maximum 100 messages.'); return
            first=m.reply_to_message.message_id; last=m.message_id-1
            if first>last or last-first+1>100: await m.reply_text('Choose a range of at most 100 messages.'); return
            deleted=0
            for mid in range(first,last+1):
                try: await context.bot.delete_message(chat,mid); deleted+=1
                except TelegramError: pass
            await m.reply_text(f'🧹 Deleted {deleted} message(s). Some may be too old or unavailable.'); return
        if command=='del':
            if not m.reply_to_message: await m.reply_text('Reply to the message you want to delete.'); return
            try: await m.reply_to_message.delete(); await m.reply_text('🧹 Message deleted.')
            except TelegramError: await m.reply_text('Could not delete that message. Check my delete permission and Telegram restrictions.')
            return
        uid,rest=target_from(update,context.args)
        if not uid: await m.reply_text('Reply to a user’s message or provide their numeric user ID.'); return
        if uid==context.bot.id: await m.reply_text('I cannot moderate myself.'); return
        try:
            target=await context.bot.get_chat_member(chat,uid)
            if target.status in ('creator','administrator'):
                await m.reply_text('Crew admins cannot be targeted.'); return
            if command in ('ban','tban'):
                if command=='tban':
                    if not rest: raise ValueError('Usage: reply with /tban 10m, 2h or 1d.')
                    duration=parse_duration(rest[0])
                    await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=duration))
                    await m.reply_text(f'🚫 User banned for {game.remaining(duration)}.')
                else: await context.bot.ban_chat_member(chat,uid); await m.reply_text('🚫 User banned.')
            elif command=='unban':
                await context.bot.unban_chat_member(chat,uid,only_if_banned=True); await m.reply_text('✅ User unbanned (they can rejoin).')
            elif command=='kick':
                await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=60)); await context.bot.unban_chat_member(chat,uid,only_if_banned=True); await m.reply_text('👢 User removed; they may rejoin.')
            elif command in ('mute','tmute'):
                if command=='tmute' and not rest: raise ValueError('Usage: reply with /tmute 10m, 2h or 1d.')
                duration=parse_duration(rest[0]) if rest else 1800
                async with self.captcha_locks[(chat,uid)]:
                    await context.bot.restrict_chat_member(chat,uid,ChatPermissions(can_send_messages=False),until_date=datetime.now(timezone.utc)+timedelta(seconds=duration))
                    self.db.del_captcha(chat,uid)  # A moderator's manual restriction takes precedence.
                await m.reply_text(f'🔇 User muted for {game.remaining(duration)}.')
            elif command=='unmute':
                info=await context.bot.get_chat(chat)
                if not info.permissions: raise ValueError('Group default permissions are unavailable; unmute the member manually in Telegram.')
                await context.bot.restrict_chat_member(chat,uid,info.permissions); await m.reply_text('🔊 Group default permissions restored.')
            elif command=='warns':
                await m.reply_text(f'⚠️ User {uid} has {self.db.warnings(chat,uid)} warning(s).')
            elif command=='unwarn':
                await m.reply_text(f'✅ User {uid} now has {self.db.warn(chat,uid,-1)} warning(s).')
            elif command=='clearwarns':
                self.db.clear_warns(chat,uid); await m.reply_text(f'✅ All warnings cleared for user {uid}.')
            elif command=='warn':
                count=self.db.warn(chat,uid,1); limit=int(self.db.get(chat,'warn_limit','3'))
                reason=' '.join(rest)[:300] or 'No reason provided'
                await m.reply_text(f'⚠️ Warning {count}/{limit} for user {uid}.\nReason: {reason}')
                if count>=limit:
                    try:
                        await context.bot.ban_chat_member(chat,uid); self.db.clear_warns(chat,uid)
                        await m.reply_text('🚫 Warning limit reached: user banned.')
                    except TelegramError:
                        await m.reply_text('Could not ban at the warning limit. Check my restrict-members permission; warnings were kept.')
        except ValueError as e: await m.reply_text(str(e))
        except TelegramError: await m.reply_text('Telegram could not complete that action. Check my admin permissions and the target’s status.')

    async def federation(self,update,context):
        if not is_group(update): await update.effective_message.reply_text('Use federation commands in a group.'); return
        m=update.effective_message; chat=update.effective_chat.id; user=update.effective_user
        command=m.text.split()[0].split('@')[0][1:].lower(); args=context.args
        fed=self.db.group_federation(chat)
        if command=='finfo':
            if not fed: await m.reply_text('This group has not joined a federation.'); return
            count=len(self.db.fed_group_ids(fed['id']))
            bans=self.db.db.execute('SELECT COUNT(*) FROM fed_bans WHERE fed_id=?',(fed['id'],)).fetchone()[0]
            await m.reply_text(f'🌐 FEDERATION\nName: {fed["name"]}\nID: {fed["id"]}\nOwner: {fed["owner_id"]}\nLinked groups: {count}\nFederation bans: {bans}')
            return
        if not await self.require(update,context,'can_restrict_members'): return
        if command=='newfed':
            name=' '.join(args).strip()
            if fed: await m.reply_text('This group already belongs to a federation.'); return
            if not 1<=len(name)<=80: await m.reply_text('Usage: /newfed Federation name (1–80 characters).'); return
            fid=secrets.token_hex(5)
            self.db.new_federation(fid,name,user.id); self.db.join_federation(chat,fid)
            await m.reply_text(f'🌐 Federation created and linked to this group!\nName: {name}\nID: {fid}\nShare the ID only with group admins who consent to shared bans.')
            return
        if command=='joinfed':
            if len(args)!=1 or not re.fullmatch(r'[0-9a-f]{10}',args[0].lower()): await m.reply_text('Usage: /joinfed FEDERATION_ID'); return
            fid=args[0].lower()
            try:
                if len(self.db.fed_group_ids(fid))>=100: raise ValueError('Federation is limited to 100 groups.')
                self.db.join_federation(chat,fid)
            except ValueError as e: await m.reply_text(str(e)); return
            await m.reply_text('✅ This group joined the federation. Its authorized federation moderators can now issue shared bans here. Use /leavefed to leave.')
            return
        if command=='leavefed':
            if not fed: await m.reply_text('This group is not in a federation.'); return
            self.db.leave_federation(chat)
            await m.reply_text('✅ Group left the federation. Existing Telegram bans remain until a group admin removes them.'); return
        if not fed: await m.reply_text('This group is not in a federation. Use /newfed or /joinfed.'); return
        fid=fed['id']
        if command=='fbanlist':
            rows=self.db.db.execute('SELECT user_id,reason FROM fed_bans WHERE fed_id=? ORDER BY created DESC LIMIT 50',(fid,)).fetchall()
            await m.reply_text('🌐 FEDERATION BANS\n'+('\n'.join(f'{r["user_id"]}: {r["reason"][:60]}' for r in rows) if rows else 'No federation bans.')[:3800])
            return
        if command in ('fedadmin','unfedadmin'):
            if user.id!=fed['owner_id']: await m.reply_text('Only the federation owner can manage federation admins.'); return
            if len(args)!=1 or not args[0].isdigit() or int(args[0])<=0: await m.reply_text(f'Usage: /{command} USER_ID'); return
            uid=int(args[0])
            if uid==fed['owner_id']: await m.reply_text('The federation owner always remains an admin.'); return
            self.db.set_fed_admin(fid,uid,command=='fedadmin')
            await m.reply_text('✅ Federation admin list updated.'); return
        if not self.db.is_fed_admin(fid,user.id):
            await m.reply_text('Only the federation owner or an authorized federation admin can do that.'); return
        uid,rest=target_from(update,args)
        if not uid or uid==context.bot.id or self.db.is_fed_admin(fid,uid):
            await m.reply_text('Reply to a non-admin target or give a numeric user ID. Federation admins and the bot cannot be targeted.'); return
        if command=='fban':
            try:
                member=await context.bot.get_chat_member(chat,uid)
                if member.status in ('creator','administrator'):
                    await m.reply_text('Group admins cannot be federation-banned here.'); return
            except TelegramError:
                await m.reply_text('Could not check the target in this group.'); return
            reason=' '.join(rest)[:300] or 'No reason provided'
            self.db.fed_ban(fid,uid,reason,user.id,time.time())
            ok=skipped=0
            for gid in self.db.fed_group_ids(fid):
                try:
                    member=await context.bot.get_chat_member(gid,uid)
                    if member.status in ('creator','administrator','kicked'): skipped+=1; continue
                    await self.fed_telegram_call(context.bot.ban_chat_member,gid,uid)
                    self.db.record_fed_action(fid,gid,uid); ok+=1
                except TelegramError: skipped+=1
                await asyncio.sleep(0.35)
            await m.reply_text(f'🌐 Federation ban saved for {uid}.\nReason: {reason}\nBanned in {ok} group(s); {skipped} skipped or unavailable. Future joins will also be checked.')
            return
        if command in ('funban','unfban'):
            if not self.db.fed_banned(fid,uid) and not self.db.fed_action_groups(fid,uid): await m.reply_text('That user is not on this federation ban list and has no recorded bans to retry.'); return
            self.db.fed_unban(fid,uid)
            linked=set(self.db.fed_group_ids(fid)); ok=failed=0
            # Only undo bans that this bot recorded for this federation and still-linked groups.
            for gid in self.db.fed_action_groups(fid,uid):
                if gid not in linked: continue
                try:
                    await self.fed_telegram_call(context.bot.unban_chat_member,gid,uid,only_if_banned=True)
                    self.db.remove_fed_action(fid,gid,uid); ok+=1
                except TelegramError: failed+=1
                await asyncio.sleep(0.35)
            await m.reply_text(f'✅ Removed from federation ban list. Unbanned in {ok} recorded group(s); {failed} could not be updated. Review independent local bans manually.')

    async def fed_telegram_call(self,method,*args,**kwargs):
        # Bound retries; never skip a Telegram-requested wait to use another group.
        for attempt in range(3):
            try: return await method(*args,**kwargs)
            except RetryAfter as exc:
                if attempt==2: raise
                seconds=exc.retry_after.total_seconds() if hasattr(exc.retry_after,'total_seconds') else float(exc.retry_after)
                await asyncio.sleep(seconds+1)


    async def content(self,update,context):
        cmd=update.effective_message.text.split()[0].split('@')[0][1:].lower(); m=update.effective_message; chat=update.effective_chat.id
        if not is_group(update): await m.reply_text('Use this command in a group.'); return
        if cmd in ('save','clear','filter','stopfilter','block','unblock') and not await self.require(update,context): return
        args=context.args
        if cmd in ('save','filter'):
            if len(args)<2: await m.reply_text(f'Usage: /{cmd} name text'); return
            name=args[0].casefold(); text=' '.join(args[1:])
            if not VALID_NAME.fullmatch(name) or len(text)>2000: await m.reply_text('Use a simple name (letters, digits, underscore or hyphen) and text up to 2,000 characters.'); return
            self.db.save_text('notes' if cmd=='save' else 'filters',chat,name,text); await m.reply_text('✅ Saved.'); return
        if cmd in ('get','clear','stopfilter','block','unblock'):
            if len(args)!=1 or not VALID_NAME.fullmatch(args[0].casefold()): await m.reply_text(f'Usage: /{cmd} name'); return
            name=args[0].casefold()
            if cmd=='get':
                found={r[0]:r[1] for r in self.db.texts('notes',chat)}.get(name)
                await m.reply_text(found if found else 'No note by that name.'); return
            if cmd=='clear': self.db.delete_text('notes',chat,name)
            elif cmd=='stopfilter': self.db.delete_text('filters',chat,name)
            elif cmd=='block': self.db.add_block(chat,name)
            else: self.db.remove_block(chat,name)
            await m.reply_text('✅ Updated.'); return
        if cmd=='notes': items=[r[0] for r in self.db.texts('notes',chat)]
        elif cmd=='filters': items=[r[0] for r in self.db.texts('filters',chat)]
        else: items=self.db.blocks(chat)
        await m.reply_text(f'📜 {cmd.title()}: '+(', '.join(items)[:3500] if items else 'none yet.'))

    async def user_id(self,update,context):
        m=update.effective_message; user=update.effective_user
        target=m.reply_to_message.from_user if m.reply_to_message else user
        if not target: await m.reply_text('No user is available for this message.'); return
        await m.reply_text(f'🆔 {target.full_name}: {target.id}')

    async def report(self,update,context):
        if not is_group(update): return
        m=update.effective_message; user=update.effective_user
        if not m.reply_to_message or not user: await m.reply_text('Reply to the message you want admins to review.'); return
        key=(update.effective_chat.id,user.id); now=time.monotonic()
        if now-self.reports.get(key,-1000)<60: await m.reply_text('⏳ Please wait before sending another report.'); return
        self.reports[key]=now
        if len(self.reports)>10000: self.reports={k:v for k,v in self.reports.items() if now-v<60}
        try:
            admins=await context.bot.get_chat_administrators(update.effective_chat.id)
            names=[f'<a href="tg://user?id={a.user.id}">{html.escape(a.user.first_name or "Admin")}</a>' for a in admins if not a.user.is_bot][:10]
            await m.reply_text('🚨 Crew report for admin review: '+(' '.join(names) if names else 'No admins available.'),parse_mode='HTML')
        except TelegramError: await m.reply_text('Could not notify the group admins.')

    async def joins(self,update,context):
        m=update.effective_message; chat=update.effective_chat
        if not is_group(update) or not m.new_chat_members: return
        for user in m.new_chat_members:
            if user.is_bot:
                if user.id!=context.bot.id and self.db.get(chat.id,'lock_bots','0')=='1' and not await self.is_privileged(context.bot,chat.id,user.id):
                    try:
                        await context.bot.ban_chat_member(chat.id,user.id,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                        await context.bot.unban_chat_member(chat.id,user.id,only_if_banned=True)
                        await m.reply_text('🤖 New bot removed by the bot lock.')
                    except TelegramError:
                        await m.reply_text('Could not remove a new bot; check my restrict-members permission.')
                continue
            if self.db.get(chat.id,'antiraid','0')=='1':
                q=self.raid_joins[chat.id]; now=time.monotonic()
                while q and now-q[0]>30: q.popleft()
                q.append(now)
                if len(q)>10 and not await self.is_privileged(context.bot,chat.id,user.id):
                    try:
                        await context.bot.ban_chat_member(chat.id,user.id,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                        await context.bot.unban_chat_member(chat.id,user.id,only_if_banned=True)
                        await m.reply_text('🚨 Anti-raid removed a new member after a burst of joins; they may rejoin later.')
                    except TelegramError:
                        await m.reply_text('Anti-raid could not remove a new member; check my restrict-members permission.')
                    continue
            fed=self.db.group_federation(chat.id)
            if fed and self.db.fed_banned(fed['id'],user.id) and not await self.is_privileged(context.bot,chat.id,user.id):
                try:
                    await self.fed_telegram_call(context.bot.ban_chat_member,chat.id,user.id)
                    self.db.record_fed_action(fed['id'],chat.id,user.id)
                    await m.reply_text('🌐 A federation-banned account was removed.')
                except TelegramError:
                    await m.reply_text('Could not enforce a federation ban; check my restrict-members permission.')
                continue
            if self.db.get(chat.id,'welcome_on','1')=='1':
                template=self.db.get(chat.id,'welcome',DEFAULT_WELCOME)
                text=template.replace('{user}',user.full_name).replace('{chat}',chat.title or 'the crew')
                await m.reply_text(text[:4000])
            if self.db.get(chat.id,'captcha','0')!='1': continue
            if await self.admin(context.bot,chat.id,user.id): continue
            async with self.captcha_locks[(chat.id,user.id)]:
                restricted=False
                try:
                    await context.bot.restrict_chat_member(chat.id,user.id,ChatPermissions(can_send_messages=False))
                    restricted=True
                    a=random.randint(1,9); b=random.randint(1,9); answer=a+b; nonce=secrets.token_hex(4)
                    choices=[answer,answer+1,answer-1]; random.shuffle(choices)
                    self.db.set_captcha(chat.id,user.id,nonce,answer,time.time()+120)
                    rows=[[(str(x),f'cap:{user.id}:{nonce}:{x}') for x in choices]]
                    await m.reply_text(f'🧩 {user.full_name}, verify you are human: {a} + {b} = ?\nYou have 2 minutes.',reply_markup=buttons(rows))
                except TelegramError:
                    self.db.del_captcha(chat.id,user.id)
                    if restricted:
                        try:
                            info=await context.bot.get_chat(chat.id)
                            if info.permissions: await context.bot.restrict_chat_member(chat.id,user.id,info.permissions)
                        except TelegramError: pass
                    try: await m.reply_text('CAPTCHA could not start. Check my permission to restrict members and review the new member.')
                    except TelegramError: pass

    async def goodbyes(self,update,context):
        m=update.effective_message; chat=update.effective_chat
        user=m.left_chat_member if m else None
        if not is_group(update) or not user or user.is_bot: return
        if self.db.get(chat.id,'goodbye_on','0')!='1': return
        template=self.db.get(chat.id,'goodbye','Fair winds, {user}! The crew of {chat} wishes you well. ⚓')
        await m.reply_text(template.replace('{user}',user.full_name).replace('{chat}',chat.title or 'the crew')[:4000])

    async def captcha_expire(self,context):
        for snapshot in self.db.expired_captchas(time.time()):
            chat,uid=snapshot['chat_id'],snapshot['user_id']
            async with self.captcha_locks[(chat,uid)]:
                row=self.db.captcha(chat,uid)
                if not row or row['nonce']!=snapshot['nonce'] or row['expires']>time.time(): continue
                try:
                    member=await context.bot.get_chat_member(chat,uid)
                    # Respect a manual unmute, departure or promotion by an admin.
                    if member.status!='restricted' or not getattr(member,'is_member',True):
                        self.db.del_captcha(chat,uid); continue
                    # If the process crashes between ban and unban, Telegram lifts this short ban.
                    await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                    await context.bot.unban_chat_member(chat,uid,only_if_banned=True)
                    self.db.del_captcha(chat,uid)
                    try: await context.bot.send_message(chat,'🧩 An unverified new member was removed. They may rejoin and try again.')
                    except TelegramError: pass
                except TelegramError:
                    # Retry on a later job if neither removal nor release can be completed.
                    try:
                        info=await context.bot.get_chat(chat)
                        if not info.permissions: continue
                        await context.bot.restrict_chat_member(chat,uid,info.permissions)
                        self.db.del_captcha(chat,uid)
                        await context.bot.send_message(chat,'Could not remove an unverified member; please review permissions.')
                    except TelegramError: pass

    async def member_changed(self,update,context):
        change=update.chat_member
        if change and change.new_chat_member and change.new_chat_member.user:
            self.admin_cache.pop((change.chat.id,change.new_chat_member.user.id),None)

    async def observe(self,update,context):
        if not is_group(update): return
        m=update.effective_message; user=update.effective_user
        if not m or not user or user.is_bot or m.new_chat_members or m.left_chat_member: return
        chat=update.effective_chat.id; now=time.time(); text=m.text or m.caption or ''
        self.db.player(chat,user.id,user.full_name)
        if self.db.cooldown(chat,user.id,'last_xp',now,30)==0: self.db.award(chat,user.id,xp=2)
        admin=await self.is_privileged(context.bot,chat,user.id)
        if admin: return
        reason=None
        if self.db.get(chat,'lock_links','0')=='1':
            ents=list(m.entities or [])+list(m.caption_entities or [])
            if LINK.search(text) or any(e.type in (MessageEntity.URL,MessageEntity.TEXT_LINK) for e in ents): reason='links'
        if self.db.get(chat,'lock_media','0')=='1' and any((m.photo,m.video,m.animation,m.document,m.audio,m.voice,m.sticker,m.video_note)): reason='media'
        if self.db.get(chat,'lock_forwards','0')=='1' and m.forward_origin: reason='forwards'
        if self.db.get(chat,'lock_text','0')=='1' and m.text: reason='text'
        if self.db.get(chat,'lock_stickers','0')=='1' and m.sticker: reason='stickers'
        if self.db.get(chat,'lock_photos','0')=='1' and m.photo: reason='photos'
        if self.db.get(chat,'lock_videos','0')=='1' and (m.video or m.animation or m.video_note): reason='videos'
        if self.db.get(chat,'lock_voice','0')=='1' and (m.voice or m.audio): reason='voice/audio'
        if self.db.get(chat,'lock_documents','0')=='1' and m.document: reason='documents'
        blocked=self.db.blocks(chat)
        if any(word in text.casefold() for word in blocked): reason='blocklisted words'
        if self.db.get(chat,'antiflood','0')=='1':
            key=(chat,user.id); q=self.flood[key]; clock=time.monotonic()
            window=int(self.db.get(chat,'flood_window','10')); limit=int(self.db.get(chat,'flood_limit','5'))
            while q and clock-q[0]>window: q.popleft()
            q.append(clock)
            if len(q)>limit: reason='flooding'
            if len(self.flood)>10000:
                self.flood={k:v for k,v in self.flood.items() if v and clock-v[-1]<=60}
                self.flood=defaultdict(deque,self.flood)
        if reason:
            try: await m.delete()
            except TelegramError: pass
            return
        low=text.casefold()
        for word,reply in self.db.texts('filters',chat):
            if word in low:
                await m.reply_text(reply); break

    async def pirate(self,update,context):
        if not is_group(update): await update.effective_message.reply_text('Set sail in a group to play.'); return
        user=update.effective_user
        if not user or user.is_bot: return
        m=update.effective_message; chat=update.effective_chat.id; uid=user.id
        cmd=m.text.split()[0].split('@')[0][1:].lower(); p=self.db.player(chat,uid,user.full_name)
        if cmd=='daily': result=game.daily(self.db,chat,uid,user.full_name)
        elif cmd=='hunt': result=game.hunt(self.db,chat,uid,user.full_name)
        elif cmd=='treasure': result=game.treasure(self.db,chat,uid,user.full_name)
        elif cmd in ('joingame','leavegame'):
            self.db.set_hunt_mode(chat,uid,cmd=='joingame')
            result=('🏴‍☠️ You joined Hunt Down! Other opted-in players can /attack or /steal from you. Use /protectme for a shield or /leavegame anytime.' if cmd=='joingame' else '🕊 You left Hunt Down PvP. Other players cannot attack or steal from you.')
        elif cmd=='protectme':
            if not p['hunt_opt_in']: await m.reply_text('Use /joingame before activating a Hunt Down shield.'); return
            now=time.time(); wait=self.db.cooldown(chat,uid,'last_protect',now,21600)
            if wait: await m.reply_text(f'⏳ Shield recharge: {game.remaining(wait)}.'); return
            self.db.set_shield(chat,uid,now+3600)
            result='🛡 Shield activated for 1 hour! Attacks and theft cannot target you while it lasts.'
        elif cmd in ('attack','steal'):
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.is_bot or target.id==uid:
                await m.reply_text(f'Reply to another player with /{cmd}. Both players must opt in with /joingame.'); return
            target_row=self.db.player(chat,target.id,target.full_name)
            if not p['hunt_opt_in'] or not target_row['hunt_opt_in']:
                await m.reply_text('Both players must opt in with /joingame. No Berries were moved.'); return
            now=time.time()
            if target_row['shield_until']>now:
                await m.reply_text(f'🛡 {target.full_name} is protected for another {game.remaining(int(target_row["shield_until"]-now)+1)}.'); return
            field='last_attack' if cmd=='attack' else 'last_steal'
            wait=self.db.cooldown(chat,uid,field,now,600 if cmd=='attack' else 900)
            if wait: await m.reply_text(f'⏳ Try again in {game.remaining(wait)}.'); return
            success=random.random()<(0.60 if cmd=='attack' else 0.45)
            if success:
                amount=min(int(target_row['coins']),random.randint(30,100) if cmd=='attack' else random.randint(10,50))
                if amount: self.db.transfer(chat,target.id,uid,amount)
                self.db.award(chat,uid,bounty=60 if cmd=='attack' else 25,xp=15 if cmd=='attack' else 8)
                result=f'{"⚔️ Attack" if cmd=="attack" else "🕵️ Steal"} succeeded against {target.full_name}!\n🪙 {amount} fictional Berries transferred · 🎯 Bounty increased.'
            else:
                self.db.award(chat,uid,xp=3)
                result=f'🌊 Your {cmd} against {target.full_name} missed! No Berries moved. +3 XP'
        elif cmd in ('rank','xp','level'):
            result=f'🏅 {user.full_name} — bounty rank #{self.db.rank(chat,uid)}\n⭐ XP: {p["xp"]:,} · Level {game.level(p["xp"])}\n🎯 Bounty: {p["bounty"]:,}'
        elif cmd=='777':
            now=time.time(); wait=self.db.cooldown(chat,uid,'last_slot',now,60)
            if wait: await m.reply_text(f'🎰 Spin again in {game.remaining(wait)}.'); return
            icons=[random.choice(['🍒','🍊','⭐','7️⃣']) for _ in range(3)]
            reward=777 if len(set(icons))==1 else (77 if len(set(icons))==2 else 0)
            if reward: self.db.award(chat,uid,coins=reward,xp=5)
            result=f'🎰 {" | ".join(icons)}\n'+(f'🎉 You won {reward} fictional Berries!' if reward else 'No win this time. Spins are free!')
        elif cmd in ('profile','balance','bounty'):
            result=f'🏴‍☠️ {user.full_name}\n🪙 Berries: {p["coins"]:,}\n🎯 Bounty: {p["bounty"]:,}\n⭐ XP: {p["xp"]:,} · Level {game.level(p["xp"])}\n⚔️ Hunts: {p["hunts"]}'
        elif cmd=='top':
            field=context.args[0].lower() if context.args else 'bounty'
            if field not in ('bounty','coins','xp'): await m.reply_text('Usage: /top [bounty|coins|xp]'); return
            rows=self.db.leaderboard(chat,field)
            result=f'🏆 TOP {field.upper()}\n'+'\n'.join(f'{i}. {r["name"]} — {r[field]:,}' for i,r in enumerate(rows,1))
        elif cmd=='inventory':
            items=self.db.inventory(chat,uid); result='🎒 YOUR INVENTORY\n'+('\n'.join(f'{game.SHOP.get(r["item"],(r["item"],0))[0]} × {r["quantity"]}' for r in items) if items else 'Empty. Visit /shop!')
        elif cmd=='shop':
            rows=[[(f'{label} — {price} 🪙',f'buy:{uid}:{key}')] for key,(label,price) in game.SHOP.items()]
            await m.reply_text('🛍️ PIRATE SHOP\nItems are collectibles and have no real-world value.',reply_markup=buttons(rows)); return
        elif cmd=='give':
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.is_bot or target.id==uid or len(context.args)!=1 or not context.args[0].isdigit():
                await m.reply_text('Reply to another player with /give AMOUNT to send Berries.'); return
            amount=int(context.args[0])
            if not 1<=amount<=1_000_000_000: await m.reply_text('Choose an amount between 1 and 1,000,000,000.'); return
            self.db.player(chat,target.id,target.full_name)
            if self.db.transfer(chat,uid,target.id,amount): result=f'💸 {user.full_name} sent {amount:,} Berries to {target.full_name}!'
            else: result='Not enough Berries.'
        elif cmd in ('duel','fight'):
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.is_bot or target.id==uid:
                await m.reply_text('Reply to another human player to offer a friendly duel.'); return
            wait=self.db.cooldown(chat,uid,'last_duel',time.time(),600)
            if wait: await m.reply_text(f'⏳ Duel again in {game.remaining(wait)}.'); return
            self.games={k:v for k,v in self.games.items() if v['expires']>time.time()}
            if len(self.games)>=1000: await m.reply_text('Too many active games. Try again shortly.'); return
            nonce=secrets.token_hex(6)
            self.games[nonce]={'uid':uid,'name':user.full_name,'target':target.id,'chat':chat,'kind':'duel','expires':time.time()+300}
            await m.reply_text(f'⚔️ {user.full_name} challenges {target.full_name} to a friendly duel! Only the challenged player may accept.',reply_markup=buttons([[('⚔️ Accept',f'duel:{nonce}:yes'),('🏳️ Decline',f'duel:{nonce}:no')]])); return
        elif cmd in ('rps','quiz'):
            self.games={k:v for k,v in self.games.items() if v['expires']>time.time()}
            if len(self.games)>=1000: await m.reply_text('Too many active games. Try again shortly.'); return
            nonce=secrets.token_hex(6); session={'uid':uid,'chat':chat,'kind':cmd,'expires':time.time()+300}
            if cmd=='rps':
                rows=[[('🪨 Rock',f'game:{nonce}:rock'),('📜 Paper',f'game:{nonce}:paper'),('✂️ Scissors',f'game:{nonce}:scissors')]]
                prompt=f'⚔️ {user.full_name}, choose your move!'
            else:
                question,choices,answer=random.choice(game.QUESTIONS); session['answer']=answer
                rows=[[(choice,f'game:{nonce}:{i}')] for i,choice in enumerate(choices)]; prompt=f'🧠 {user.full_name}: {question}'
            self.games[nonce]=session
            await m.reply_text(prompt,reply_markup=buttons(rows)); return
        elif cmd in ('roll','dice'): result=f'🎲 {user.full_name} rolled a {random.randint(1,6)}!'
        elif cmd=='flip': result=f'🪙 {user.full_name} flipped {random.choice(["heads", "tails"])}!'
        elif cmd=='fortune': result=f'🔮 {user.full_name}, the Grand Line says: '+random.choice(['A treasure awaits!', 'Trust your crew.', 'A sea of luck is ahead.', 'The next island holds a surprise.', 'Keep sailing, captain!'])
        else: return
        await m.reply_text(result)

    async def callbacks(self,update,context):
        q=update.callback_query; data=q.data or ''; chat=update.effective_chat; user=q.from_user
        if data.startswith('owner:'):
            await self.owner_action(update,context); return
        if data in ('sub:on','sub:off'):
            if not chat or chat.type!='private': await q.answer('Use this button in private chat.',show_alert=True); return
            self.db.private_user(user.id,user.full_name)
            self.db.set_subscription(user.id,data=='sub:on')
            await q.answer('Subscription updated.')
            await q.message.reply_text('✅ Announcements '+('enabled.' if data=='sub:on' else 'disabled.'))
            return
        if data.startswith('help:'):
            await q.answer(); await q.message.reply_text(self.guide(data.split(':',1)[1])); return
        if data.startswith('set:'):
            if not chat or chat.type not in ('group','supergroup') or not await self.admin(context.bot,chat.id,user.id):
                await q.answer('Group admins only.',show_alert=True); return
            key=data.split(':',1)[1]
            if key not in ('lock_all','lock_links','lock_media','lock_forwards','antiflood','antiraid','captcha','welcome_on','goodbye_on','allow_ads'):
                await q.answer('Invalid setting.'); return
            if key=='welcome_on' and not self.db.get(chat.id,key): self.db.set(chat.id,key,'1')
            self.db.toggle(chat.id,key); await q.answer('Setting updated.')
            try: await q.edit_message_reply_markup(reply_markup=self.settings_keyboard(chat.id))
            except TelegramError: pass
            return
        if data.startswith('cap:'):
            try: _,uid,nonce,choice=data.split(':'); uid=int(uid); choice=int(choice)
            except ValueError: await q.answer('Invalid challenge.'); return
            if user.id!=uid: await q.answer('This challenge belongs to another crewmate.',show_alert=True); return
            if not chat: await q.answer('Invalid challenge.'); return
            async with self.captcha_locks[(chat.id,uid)]:
                row=self.db.captcha(chat.id,uid)
                if not row or row['nonce']!=nonce or row['expires']<=time.time(): await q.answer('Challenge expired.'); return
                if choice!=row['answer']: await q.answer('Not quite. Try again!',show_alert=True); return
                try:
                    info=await context.bot.get_chat(chat.id)
                    if not info.permissions: raise ValueError('Group permissions unavailable')
                    await context.bot.restrict_chat_member(chat.id,uid,info.permissions)
                except (TelegramError,ValueError):
                    await q.answer('Could not restore permissions. Ask an admin for help.',show_alert=True); return
                self.db.del_captcha(chat.id,uid); await q.answer('Welcome aboard!')
                try: await q.edit_message_text('✅ Verification complete. Welcome aboard!')
                except TelegramError: pass
            return
        if data.startswith('buy:'):
            try: _,uid,key=data.split(':'); uid=int(uid)
            except ValueError: await q.answer('Invalid item.'); return
            if not chat or user.id!=uid or key not in game.SHOP: await q.answer('This shop belongs to another player.',show_alert=True); return
            label,price=game.SHOP[key]; self.db.player(chat.id,uid,user.full_name)
            if self.db.buy(chat.id,uid,key,price): await q.answer(f'Purchased {label}!'); await q.message.reply_text(f'🛍️ {user.full_name} bought {label} for {price} Berries!')
            else: await q.answer('Not enough Berries.',show_alert=True)
            return
        if data.startswith('duel:'):
            try: _,nonce,choice=data.split(':')
            except ValueError: await q.answer('Invalid duel.'); return
            session=self.games.get(nonce)
            if not session or session['kind']!='duel' or session['expires']<=time.time():
                self.games.pop(nonce,None); await q.answer('Duel expired.'); return
            if not chat or chat.id!=session['chat'] or user.id!=session['target']:
                await q.answer('Only the challenged player can respond.',show_alert=True); return
            if choice not in ('yes','no'): await q.answer('Invalid choice.'); return
            if choice=='no':
                self.games.pop(nonce,None); await q.answer('Duel declined.'); await q.edit_message_text('🏳️ Duel declined. No hard feelings!'); return
            self.db.player(chat.id,user.id,user.full_name)
            wait=self.db.cooldown(chat.id,user.id,'last_duel',time.time(),600)
            if wait: await q.answer(f'Duel cooldown: {game.remaining(wait)}.',show_alert=True); return
            self.games.pop(nonce,None)
            challenger=self.db.player(chat.id,session['uid'],session['name'])
            winner=random.choice([session['uid'],user.id])
            name=session['name'] if winner==session['uid'] else user.full_name
            self.db.award(chat.id,winner,coins=120,bounty=150,xp=20)
            await q.answer('Duel complete!')
            await q.edit_message_text(f'⚔️ Friendly duel complete! {name} wins!\n🪙 +120 Berries · 🎯 +150 bounty · ⭐ +20 XP')
            return
        if data.startswith('game:'):
            try: _,nonce,choice=data.split(':')
            except ValueError: await q.answer('Invalid game.'); return
            session=self.games.get(nonce)
            if not session or session['expires']<=time.time(): self.games.pop(nonce,None); await q.answer('Game expired. Start a new one.'); return
            if not chat or chat.id!=session['chat'] or user.id!=session['uid']: await q.answer('This game belongs to another player.',show_alert=True); return
            if session['kind']=='rps' and choice not in ('rock','paper','scissors'): await q.answer('Invalid move.'); return
            if session['kind']=='quiz' and choice not in ('0','1','2'): await q.answer('Invalid answer.'); return
            self.games.pop(nonce,None)
            self.db.player(chat.id,user.id,user.full_name)
            if session['kind']=='quiz':
                won=int(choice)==session['answer']; reward=40 if won else 0
                result='🧠 Correct! +40 Berries · +10 XP' if won else '🧠 Not this time. Try another quiz!'
            else:
                opponent=random.choice(['rock','paper','scissors'])
                won=(choice,opponent) in (('rock','scissors'),('paper','rock'),('scissors','paper'))
                draw=choice==opponent; reward=30 if won else 0
                result=f'⚔️ You: {choice} · Zoro: {opponent}\n'+('Win! +30 Berries · +10 XP' if won else ('A draw!' if draw else 'Zoro wins!'))
            if won: self.db.award(chat.id,user.id,coins=reward,xp=10)
            await q.answer('Game complete!')
            try: await q.edit_message_text(result)
            except TelegramError: await q.message.reply_text(result)
            return
        await q.answer()


def get_configuration(data, *, setup=False):
    """Read optional local constants or a private JSON file; never read environment variables."""
    config_path=Path(CONFIG_FILE).expanduser() if CONFIG_FILE else data/'config.json'
    stored={}
    if config_path.is_file() and not setup:
        try:
            stored=json.loads(config_path.read_text(encoding='utf-8'))
            if not isinstance(stored,dict): raise ValueError('not an object')
        except (OSError,ValueError):
            raise SystemExit(f'Cannot read {config_path}. Fix its JSON or run python main.py --setup in a terminal.')
    token=str(BOT_TOKEN or stored.get('bot_token','')).strip()
    owner=str(OWNER_ID or stored.get('owner_id','')).strip()
    if setup or not token or not owner:
        if not sys.stdin.isatty():
            raise SystemExit('First-time setup is required. In a terminal run: python main.py --setup (or docker compose run --rm zoro-helper python main.py --setup).')
        print('⚔️ Zoro Helper one-time setup. Your token will not be printed.')
        token=getpass.getpass('BotFather bot token: ').strip()
        owner=input('Your numeric Telegram user ID (owner): ').strip()
        if not token or ':' not in token or not owner.isdigit() or int(owner)<=0:
            raise SystemExit('Invalid token or owner ID; no settings were saved.')
        try:
            config_path.parent.mkdir(parents=True,exist_ok=True)
            temporary=config_path.with_name(config_path.name+'.tmp')
            fd=os.open(str(temporary),os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            try:
                with os.fdopen(fd,'w',encoding='utf-8') as out:
                    json.dump({'bot_token':token,'owner_id':int(owner)},out)
                os.chmod(temporary,0o600); os.replace(temporary,config_path)
            except BaseException:
                temporary.unlink(missing_ok=True); raise
        except OSError:
            raise SystemExit('Could not save the private configuration file. Check directory permissions.')
        print(f'Setup complete. Private configuration saved to {config_path}.')
    if ':' not in token or not owner.isdigit() or int(owner)<=0:
        raise SystemExit('Invalid bot token or owner ID in main.py / configuration file.')
    return token,int(owner)


def main():
    os.umask(0o077); data=Path(DATA_DIR).expanduser(); data.mkdir(parents=True,exist_ok=True)
    if '--setup' in sys.argv:
        get_configuration(data,setup=True); return
    token,owner_id=get_configuration(data)
    bot=Zoro(Database(data/'zoro.sqlite3'),owner_id)
    app=Application.builder().token(token).concurrent_updates(False).post_init(bot.start_background).post_stop(bot.stop_background).build()
    app.add_handler(MessageHandler(filters.ChatType.GROUPS,bot.track_group_update),group=-1)
    app.add_handler(CommandHandler('start',bot.start))
    app.add_handler(CommandHandler('owner',bot.owner_home))
    app.add_handler(CommandHandler('help',bot.help))
    app.add_handler(CommandHandler('settings',bot.settings))
    app.add_handler(CommandHandler(['setrules','setwelcome','setgoodbye','welcome','goodbye','warnlimit','setflood'],bot.save_setting))
    app.add_handler(CommandHandler('rules',bot.rules))
    app.add_handler(CommandHandler(['lock','unlock','locks'],bot.locks))
    app.add_handler(CommandHandler(['newfed','joinfed','leavefed','finfo','fedadmin','unfedadmin','fban','funban','unfban','fbanlist'],bot.federation))
    app.add_handler(CommandHandler(['ban','tban','unban','kick','mute','tmute','unmute','warn','unwarn','warns','clearwarns','del','purge','pin'],bot.moderation))
    app.add_handler(CommandHandler(['save','get','clear','notes','filter','filters','stopfilter','block','unblock','blocklist'],bot.content))
    app.add_handler(CommandHandler('report',bot.report))
    app.add_handler(CommandHandler('id',bot.user_id))
    app.add_handler(CommandHandler(['profile','balance','bounty','top','daily','hunt','treasure','inventory','shop','rps','quiz','duel','fight','roll','dice','flip','fortune','give','joingame','leavegame','attack','steal','protectme','rank','xp','level','777'],bot.pirate))
    app.add_handler(CallbackQueryHandler(bot.callbacks))
    app.add_handler(ChatMemberHandler(bot.member_changed,ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(ChatMemberHandler(bot.bot_membership,ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,bot.owner_text))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS,bot.joins),group=0)
    app.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER,bot.goodbyes),group=0)
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.COMMAND,bot.observe),group=1)
    app.run_polling(allowed_updates=Update.ALL_TYPES,drop_pending_updates=False)


if __name__=='__main__': main()
