"""Zoro Helper: single-file Telegram group manager and pirate games.

No environment variables are required. Configure the token locally or use --setup.
"""



BOT_TOKEN = ''
OWNER_ID = ''
DATA_DIR = './data'
CONFIG_FILE = ''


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
        CREATE TABLE IF NOT EXISTS crews(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, name TEXT NOT NULL COLLATE NOCASE, owner_id INTEGER NOT NULL, created REAL NOT NULL, UNIQUE(chat_id,name));
        CREATE TABLE IF NOT EXISTS crew_members(chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, crew_id INTEGER NOT NULL, joined REAL NOT NULL, PRIMARY KEY(chat_id,user_id));
        CREATE TABLE IF NOT EXISTS game_timers(chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, action TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(chat_id,user_id,action));

        ''')
        self.db.commit()

        columns={r[1] for r in self.db.execute('PRAGMA table_info(players)')}
        for column in ('hunt_opt_in','shield_until','last_attack','last_steal','last_protect','last_slot'):
            if column not in columns:
                self.db.execute(f'ALTER TABLE players ADD COLUMN {column} REAL NOT NULL DEFAULT 0')
        self.db.commit()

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

    def game_cooldown(self,chat,user,action,now,seconds):
        row=self.db.execute('SELECT at FROM game_timers WHERE chat_id=? AND user_id=? AND action=?',(chat,user,action)).fetchone()
        remaining=max(0,int(seconds-(now-row[0])+0.999)) if row else 0
        if remaining: return remaining
        self.db.execute('INSERT OR REPLACE INTO game_timers VALUES (?,?,?,?)',(chat,user,action,now)); self.db.commit()
        return 0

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

RIDDLES=[
 ('I have a face and hands but no arms or legs. What am I?', ['A clock','A crab','A sail'],0),
 ('The more you take, the more you leave behind. What are they?', ['Coins','Footsteps','Maps'],1),
 ('What has keys but cannot open a lock?', ['A treasure chest','A piano','An anchor'],1),
 ('What gets wetter while it dries?', ['A towel','A candle','A compass'],0),
 ('What has an eye but cannot see?', ['A needle','A pirate','An octopus'],0),
 ('What travels around the world but stays in a corner?', ['A ship','A stamp','A seagull'],1),
 ('I have branches but no leaves, trunk or fruit. What am I?', ['A bank','An island','A ship'],0),
 ('What has a neck but no head?', ['A bottle','A parrot','A shark'],0),
 ('What goes up but never comes down?', ['Your age','A rope','An anchor'],0),
 ('What has words but never speaks?', ['A book','A fish','A mast'],0),
 ('What has many teeth but cannot bite?', ['A comb','A shark','A sea monster'],0),
 ('What can fill a room but takes up no space?', ['Light','Treasure','A boat'],0),
]
VOYAGES={
 'work': ('⚒️ You helped repair a ship', 80, 150, 3600),
 'fish': ('🎣 You caught fish for the crew', 35, 110, 3600),
 'voyage': ('⛵ You completed a short island voyage', 90, 170, 7200),
 'cook': ('🍲 You cooked dinner for the crew', 40, 100, 3600),
 'explore': ('🗺️ You mapped a mysterious island', 70, 160, 7200),
 'mission': ('📜 You completed a marine-board mission', 100, 180, 7200),
 'scavenge': ('🧰 You recovered supplies from a shipwreck', 50, 130, 5400),
 'rescue': ('🛟 You rescued a stranded sailor', 60, 140, 5400),
 'dig': ('⛏️ You dug for buried treasure', 30, 150, 7200),
 'deliver': ('📦 You delivered supplies to an island', 60, 125, 5400),
}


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

game = SimpleNamespace(SHOP=SHOP, QUESTIONS=QUESTIONS, level=level,
                       remaining=remaining, hunt=hunt, daily=daily, treasure=treasure)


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

from telegram import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, MessageEntity, Update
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
        self.channel_cache={}
        self.needed_notices={}
        self.games={}
        self.reports={}
        self.captcha_locks=defaultdict(asyncio.Lock)

    def decorate(self,text):
        if not isinstance(text,str) or text.startswith('╔') or text.startswith('┏'):
            return text
        header='╭━━━ ⚔️ ZORO HELPER ━━━╮\n'
        footer='\n╰━━━━━━━━━━━━━━━━━━╯'
        if len(text)+len(header)+len(footer)>4096:
            return text
        return header+text+footer

    def preview_options(self,message,kwargs):
        chat_id=getattr(message,'chat_id',None)
        if isinstance(chat_id,int) and chat_id<0 and self.db.get(chat_id,'bot_link_previews','1')=='0':
            if 'link_preview_options' not in kwargs and 'disable_web_page_preview' not in kwargs:
                kwargs['link_preview_options']=LinkPreviewOptions(is_disabled=True)
        return kwargs

    async def reply(self,message,text,*args,**kwargs):
        return await message.reply_text(self.decorate(text),*args,**self.preview_options(message,kwargs))

    async def edit_reply(self,query,text,*args,**kwargs):
        return await query.edit_message_text(self.decorate(text),*args,**self.preview_options(getattr(query,'message',None),kwargs))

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
            await self.reply(update.effective_message, 'Use this command in a group. ⚓'); return False
        u=update.effective_user
        if not u or not await self.admin(context.bot,update.effective_chat.id,u.id,permission):
            await self.reply(update.effective_message, 'Only a group admin with the required permission can use this. ⚔️'); return False
        return True

    async def is_privileged(self,bot,chat,uid):
        key=(chat,uid); now=time.monotonic(); item=self.admin_cache.get(key)
        if item and item[1]>now: return item[0]
        try:
            member=await bot.get_chat_member(chat,uid)
            answer=member.status in ('creator','administrator')
        except TelegramError:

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

                    raise ApplicationHandlerStop
            text=getattr(m,'text',None) if m else None
            if (self.db.get(chat.id,'lock_links','0')=='1' and text and text.startswith('/') and u and not u.is_bot and not getattr(m,'sender_chat',None)):
                entities=getattr(m,'entities',None) or []
                if LINK.search(text) or any(e.type in (MessageEntity.URL,MessageEntity.TEXT_LINK) for e in entities):
                    if not await self.is_privileged(context.bot,chat.id,u.id):
                        try: await m.delete()
                        except TelegramError: pass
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
            if update.effective_message: await self.reply(update.effective_message, 'Owner panel is available only to the configured bot owner in private chat.')
            return
        self.owner_state=None
        await self.reply(update.effective_message, '👑 ZORO OWNER PANEL\nManage bot statistics, groups, and permission-based announcements.\n\nBroadcast status: '+self.broadcast_status,reply_markup=self.owner_keyboard())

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
        await self.reply(message, f'👥 KNOWN GROUPS: {len(rows)}\n🟢 active · ❔ unverified · 🔴 left\nTap a group for details.',reply_markup=buttons(keys))

    async def owner_action(self,update,context):
        q=update.callback_query; d=q.data or ''
        if not self.is_owner(update): await q.answer('Bot owner only.',show_alert=True); return
        await q.answer(); parts=d.split(':'); action=parts[1] if len(parts)>1 else ''
        if action=='home':
            self.owner_state=None
            await self.reply(q.message, '👑 ZORO OWNER PANEL\nBroadcast status: '+self.broadcast_status,reply_markup=self.owner_keyboard())
        elif action=='stats':
            st=self.db.stats()
            text=(f'📊 BOT STATISTICS\n\nKnown groups: {st["known_groups"]}\nActive: {st["active_groups"]} · Unverified: {st["unknown_groups"]} · Left: {st["left_groups"]}\nGroups allowing owner ads: {st["ad_groups"]}\nDistinct observed group players: {st["players"]}\nPrivate users who started the bot: {st["private_users"]}\nAnnouncement subscribers: {st["subscribers"]}\n\nBroadcast: {self.broadcast_status}')
            await self.reply(q.message, text,reply_markup=buttons([[('👥 Groups','owner:groups:0')],[('👑 Owner panel','owner:home')]]))
        elif action=='groups':
            try: page=int(parts[2])
            except (ValueError,IndexError): page=0
            await self.owner_group_list(q.message,page)
        elif action=='group':
            try: gid=int(parts[2]); page=int(parts[3])
            except (ValueError,IndexError): await self.reply(q.message, 'Invalid group.'); return
            group=self.db.group(gid)
            if not group: await self.reply(q.message, 'Group not found.'); return
            count='Unavailable'
            try: count=str(await context.bot.get_chat_member_count(gid))
            except TelegramError: pass
            ads=self.db.get(gid,'allow_ads','0')=='1'
            text=f'👥 {group["title"]}\nID: {gid}\nStatus: {group["status"]}\nCurrent member count: {count}\nOwner group ads: {"allowed" if ads else "off"}'
            await self.reply(q.message, text,reply_markup=buttons([[('⬅️ Groups',f'owner:groups:{page}')],[('👑 Owner panel','owner:home')]]))
        elif action=='broadcast':
            await self.reply(q.message, '📢 BROADCAST\nChoose a permitted audience. Group ads only go to active groups whose admins enabled owner ads. Private announcements only go to users who opted in.',reply_markup=buttons([[('👥 Approved groups','owner:compose:groups')],[('📩 Subscribed users','owner:compose:users')],[('⏹ Stop broadcast','owner:stop')],[('👑 Owner panel','owner:home')]]))
        elif action=='compose':
            if len(parts)!=3 or parts[2] not in ('groups','users'): await self.reply(q.message, 'Invalid audience.'); return
            if self.broadcast_task and not self.broadcast_task.done(): await self.reply(q.message, 'A broadcast is already running. Stop it or wait.'); return
            self.owner_state={'phase':'compose','audience':parts[2]}
            await self.reply(q.message, 'Send the broadcast as plain text (1–4,000 characters). You will review it before sending.',reply_markup=buttons([[('✖️ Cancel','owner:cancel')]]))
        elif action=='cancel':
            self.owner_state=None
            await self.reply(q.message, 'Draft cancelled.',reply_markup=self.owner_keyboard())
        elif action=='confirm':
            state=self.owner_state
            if not state or state.get('phase')!='confirm': await self.reply(q.message, 'No draft to send.'); return
            if self.broadcast_task and not self.broadcast_task.done(): await self.reply(q.message, 'A broadcast is already running.'); return
            audience=state['audience']; text=state['text']; targets=self.db.ad_groups() if audience=='groups' else self.db.subscribers()
            self.owner_state=None
            if not targets: await self.reply(q.message, 'No eligible recipients. Groups must enable owner ads or private users must subscribe first.',reply_markup=self.owner_keyboard()); return
            self.broadcast_stop=asyncio.Event(); self.broadcast_status=f'Running: 0/{len(targets)}'
            self.broadcast_task=asyncio.create_task(self.run_broadcast(context.bot,audience,text,targets),name='zoro-owner-broadcast')
            await self.reply(q.message, f'✅ Broadcast started for up to {len(targets)} eligible {audience}.',reply_markup=buttons([[('⏹ Stop broadcast','owner:stop')],[('👑 Owner panel','owner:home')]]))
        elif action=='stop':
            if self.broadcast_task and not self.broadcast_task.done():
                self.broadcast_stop.set(); await self.reply(q.message, '⏹ Stop requested. An in-flight message may still arrive.',reply_markup=self.owner_keyboard())
            else: await self.reply(q.message, 'No broadcast is running.',reply_markup=self.owner_keyboard())
        else: await self.reply(q.message, 'Unknown owner action.')

    async def owner_text(self,update,context):
        if not self.is_owner(update) or not self.owner_state or self.owner_state.get('phase')!='compose': return
        text=(update.effective_message.text or '').strip()
        if not 1<=len(text)<=4000:
            await self.reply(update.effective_message, 'Please send 1–4,000 characters, or cancel.'); return
        audience=self.owner_state['audience']; targets=self.db.ad_groups() if audience=='groups' else self.db.subscribers()
        self.owner_state={'phase':'confirm','audience':audience,'text':text}
        await self.reply(update.effective_message, f'📋 PREVIEW — {audience}\nEligible now: {len(targets)}\n\n{text}',reply_markup=buttons([[('✅ Confirm send','owner:confirm'),('✖️ Cancel','owner:cancel')]]))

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
            try: await bot.send_message(chat_id=self.owner_id,text=self.decorate('📢 '+self.broadcast_status))
            except TelegramError: pass
        except asyncio.CancelledError:
            self.broadcast_status='Interrupted by shutdown'; raise
        except Exception:
            self.broadcast_status=f'Error: {success} sent · {failed} failed'
            log.exception('Broadcast failed')
            try: await bot.send_message(chat_id=self.owner_id,text=self.decorate('Broadcast stopped after an internal error. Check logs.'))
            except TelegramError: pass

    async def start_background(self,app):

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


    def help_keyboard(self,section='home'):
        rows=[[('🛡 Moderation','help:mod'),('⚙️ Setup','help:setup')],
              [('🔒 Protection','help:protection'),('👋 Greetings','help:greetings')],
              [('🌐 Federations','help:fed'),('📜 Notes & filters','help:notes')],
              [('⚔️ Hunt Down','help:hunt'),('🎲 Games','help:games')],
              [('🚢 Crews & polls','help:crew'),('👑 Owner','help:owner')]]
        if section!='home': rows.append([('⬅️ Back to menu','help:home')])
        return buttons(rows)

    def guide(self,section):
        pages={
        'home': ('⚔️ ZORO HELPER • FIELD GUIDE', [
            'Ahoy, crewmate! Welcome to your private guide.',
            'Choose a section below to explore commands.',
            'Commands for moderation and games run in your group.',
            'Berries and bounty are fictional game points.']),
        'mod': ('🛡 MODERATION • KEEP THE CREW SAFE', [
            '/ban [ID] [reason] — Ban a member.', '/tban [ID] 2h — Temporarily ban a member.',
            '/unban ID — Allow a banned member to rejoin.', '/kick [ID] — Remove a member without a permanent ban.',
            '/mute [ID] [10m] — Temporarily mute a member.', '/tmute [ID] 10m — Mute for a specified time.',
            '/unmute [ID] — Restore group defaults.', '/warn [ID] [reason] — Give a warning.',
            '/unwarn [ID] — Remove one warning.', '/warns [ID] — Show a member’s warnings.',
            '/clearwarns [ID] — Remove all warnings.', '/del — Reply to delete one message.',
            '/purge — Reply to the first message in a range of up to 100.', '/pin — Reply to pin a message.', '/unpin — Reply to unpin a message.', '/unpinall confirm — Unpin every message.',
            '/report — Reply to flag a message for admins.', '/id — Show your ID or a replied user’s ID.', '/mywarns — Show your own warnings.', '/admins — List group admins.', '/members — Show the member count.', '/groupinfo — Show group details.',
            '⚓ Reply to a member or provide their numeric ID. Required admin rights apply.']),
        'setup': ('⚙️ SETUP • COMMAND THE SHIP', [
            '/settings — Open inline group settings.', '/setrules text — Save your group rules.', '/rules — Show group rules.',
            '/setwarnlimit 3 — Set the warning limit (1–10).', '/warnlimit 3 — Alternative warning-limit command.',
            '/warning mode — Show the current warning action.', '/warning mode ban — Ban at the warning limit.',
            '/warning mode mute — Mute for 30 minutes at the limit.', '/warning mode kick — Remove at the limit.',
            '/setflood 5 10 — Set message count and time window.', '/settitle NAME — Change the group title.', '/setdescription TEXT — Change the group description.',
            '⚓ Promote the bot with the permissions needed for your chosen tools.']),
        'protection': ('🔒 PROTECTION • SECURE THE DECK', [
            '/lock all — Delete non-admin messages, including commands.', '/unlock all — Switch the all-message lock off.',
            '/lock links — Delete detected links.', '/linkremover on|off — Toggle the link remover.', '/linkpreview on|off — Toggle previews in bot replies.', '/lock media — Delete supported media.',
            '/lock forwards — Delete forwards.', '/lock text — Delete ordinary text messages.',
            '/lock stickers — Delete stickers.', '/lock photos — Delete photos.',
            '/lock videos — Delete videos and animations.', '/lock voice — Delete voice and audio.',
            '/lock documents — Delete files.', '/lock bots — Remove newly added bots.',
            '/unlock TYPE — Turn a category off.', '/locks — Show the lock status.',
            '/needed @channel — Require membership in a public channel.', '/needed off — Disable the channel requirement.',
            '/needed status — Show the configured channel.', '⚓ Channel checks require bot admin access in the channel; failed checks do not delete messages.']),
        'greetings': ('👋 GREETINGS • WELCOME ABOARD', [
            '/setwelcome text — Save a welcome message.', '/welcome on — Enable welcomes.', '/welcome off — Disable welcomes.',
            '/setgoodbye text — Save a goodbye message.', '/goodbye on — Enable goodbyes.', '/goodbye off — Disable goodbyes.',
            'Use {user} for a member’s name and {chat} for the group name.',
            '⚓ CAPTCHA and anti-raid can be switched on in /settings.']),
        'notes': ('📜 NOTES & FILTERS • SHIP LOG', [
            '/save name text — Store a note.', '/get name — Read a note.', '/notes — List saved notes.',
            '/clear name — Delete a note.', '/filter word reply — Set a keyword reply.', '/filters — List keyword filters.',
            '/stopfilter word — Remove a keyword filter.', '/block word — Block messages containing a word.',
            '/unblock word — Remove a blocked word.', '/blocklist — View blocked words.',
            '⚓ Filter and blocklist matching is case-insensitive substring matching.']),
        'fed': ('🌐 FEDERATIONS • GRAND FLEET', [
            '/newfed name — Create a federation and join it.', '/joinfed ID — Link this group to a federation.',
            '/leavefed — Unlink this group; existing local bans remain.', '/finfo — Show federation details and ID.',
            '/fedadmin ID — Authorize a federation moderator.', '/unfedadmin ID — Remove a federation moderator.',
            '/fban [ID] [reason] — Share a ban across linked groups.', '/funban ID — Remove a federation ban.',
            '/unfban ID — Alternative federation-unban command.', '/fbanlist — List recent federation bans.',
            '⚓ A group admin must explicitly join a federation. Telegram permissions still apply.']),
        'hunt': ('⚔️ HUNT DOWN • CHASE THE BOUNTY', [
            '/joingame — Opt in to player-versus-player attacks.', '/leavegame — Opt out of attacks and theft.',
            '/daily — Claim daily Berries and XP.', '/hunt — Hunt a fictional enemy.', '/treasure — Search for a chest.',
            '/attack — Reply to an opted-in player to attack.', '/steal — Reply to an opted-in player to steal Berries.',
            '/protectme — Activate your one-hour shield.', '/fight — Reply to offer an optional duel.',
            '/rank — Show your bounty rank.', '/xp — Show your XP and level.', '/level — Show your level.',
            '/profile — Display your pirate profile.', '/bounty — Display your bounty.', '/balance — Display your Berries.',
            '/top [bounty|coins|xp] — View the leaderboard.', '/achievements — See your pirate badges.', '/work · /fish · /voyage — Earn Berries on timed adventures.', '/cook · /explore · /mission — Complete more adventures.', '/scavenge · /rescue · /dig · /deliver — Explore for rewards.', '⚓ PvP requires both players to opt in.']),
        'games': ('🎲 GAMES • LUCK OF THE SEA', [
            '/dice — Roll a six-sided die.', '/roll — Another way to roll a die.', '/flip — Flip a coin.',
            '/777 — Spin the free slot machine for fictional Berries.', '/rps — Play rock-paper-scissors with buttons.',
            '/quiz — Answer a pirate quiz.', '/riddle — Solve a riddle.', '/blackjack — Play a free quick blackjack hand.', '/choose A | B — Let the compass decide.', '/8ball QUESTION — Ask the pirate oracle.', '/duel — Challenge a player who can accept or decline.',
            '/fortune — Read a pirate fortune.', '/shop — Browse collectible items.',
            '/inventory — View your collectibles.', '/give 100 — Reply to gift Berries.',
            '⚓ Berries cannot be bought, cashed out or exchanged for real money.']),
        'crew': ('🚢 CREWS & POLLS • SAIL TOGETHER', [
            '/createcrew NAME — Create a crew in this group.', '/joincrew NAME — Join an existing crew.',
            '/crew — View your crew and members.', '/crews — List this group’s crews.',
            '/leavecrew — Leave your crew.', '/disbandcrew — The captain can delete their crew.', '/crewleader — Show your crew captain.', '/crewstats — View combined crew bounty and XP.', '/crewrank — Rank crews by total bounty.', '/renamecrew NAME — Captain renames the crew.', '/crewkick — Captain replies to remove a crew member.',
            '/createpoll Question | Option 1 | Option 2 — Create a Telegram poll.',
            '/vote Question | Option 1 | Option 2 — Create a poll, then vote using Telegram’s buttons.',
            '⚓ Crews are local to each group. Polls use Telegram’s native voting interface.']),
        'owner': ('👑 OWNER • BOT CONTROL', [
            '/owner — Open the bot-owner panel in private chat.',
            'View known groups and bot statistics.',
            'Send announcements to opted-in groups or subscribers.',
            'Group admins can enable or disable owner ads in /settings.',
            '⚓ Only the configured bot owner can open this panel.'])
        }
        title,lines=pages.get(section,pages['home'])
        return '╔════════════════════╗\n'+title+'\n╚════════════════════╝\n\n'+'\n\n'.join(lines)+'\n\n━━━━━━━━━━━━━━━━━━━━'

    async def show_help(self,message):
        await self.reply(message, self.guide('home'),reply_markup=self.help_keyboard())

    async def start(self,update,context):
        username=context.bot.username
        if update.effective_chat.type=='private' and getattr(context,'args',None)==['help']:
            u=update.effective_user
            if u: self.db.private_user(u.id,u.full_name)
            await self.show_help(update.effective_message); return
        rows=[]
        if username: rows.append([InlineKeyboardButton('➕ Add me to your crew',url=f'https://t.me/{username}?startgroup=true')])
        if update.effective_chat.type=='private': rows.append([InlineKeyboardButton('📚 Open the guide',callback_data='help:home')])
        elif username: rows.append([InlineKeyboardButton('📚 Open guide in DM',url=f'https://t.me/{username}?start=help')])
        if update.effective_chat.type=='private' and update.effective_user:
            u=update.effective_user; self.db.private_user(u.id,u.full_name)
            if u.id==self.owner_id: self.owner_state=None
            subscribed=self.db.subscription(u.id)
            rows.append([InlineKeyboardButton('🔕 Unsubscribe from announcements' if subscribed else '📩 Subscribe to announcements',callback_data='sub:off' if subscribed else 'sub:on')])
            if u.id==self.owner_id: rows.append([InlineKeyboardButton('👑 Owner panel',callback_data='owner:home')])
        await self.reply(update.effective_message, '╔════════════════════╗\n⚔️ ZORO HELPER\n╚════════════════════╝\n\nAhoy, crewmate! Protect your crew, chase your bounty and sail the Grand Line.\n\n━━━━━━━━━━━━━━━━━━━━',reply_markup=InlineKeyboardMarkup(rows))

    async def help(self,update,context):
        if update.effective_chat.type!='private':
            username=context.bot.username
            if username:
                await self.reply(update.effective_message, '📚 The guide is waiting in your private chat. Tap below to open it! ⚔️',reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('📚 Open help in DM',url=f'https://t.me/{username}?start=help')]]))
            else: await self.reply(update.effective_message, '📚 Open a private chat with this bot and send /help.')
            return
        await self.show_help(update.effective_message)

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
        await self.reply(update.effective_message, '⚙️ CREW SETTINGS\nOnly group admins can change these buttons. Anti-flood defaults to 5 messages in 10 seconds; /setflood changes it. Anti-raid removes new members after 10 joins in 30 seconds. CAPTCHA applies to new members. Owner group ads are opt-in and disabled by default.',reply_markup=self.settings_keyboard(update.effective_chat.id))

    async def save_setting(self,update,context):
        if not await self.require(update,context): return
        cmd=update.effective_message.text.split()[0].split('@')[0][1:].lower(); args=context.args; chat=update.effective_chat.id
        if cmd in ('setrules','setwelcome','setgoodbye'):
            text=' '.join(args).strip()
            if not text or len(text)>2000:
                await self.reply(update.effective_message, f'Usage: /{cmd} followed by text (up to 2,000 characters).'); return
            self.db.set(chat,{'setrules':'rules','setwelcome':'welcome','setgoodbye':'goodbye'}[cmd],text)
            await self.reply(update.effective_message, '✅ Saved for this crew.')
        elif cmd in ('welcome','goodbye'):
            if len(args)!=1 or args[0].lower() not in ('on','off'):
                await self.reply(update.effective_message, f'Usage: /{cmd} on|off'); return
            self.db.set(chat,cmd+'_on','1' if args[0].lower()=='on' else '0')
            await self.reply(update.effective_message, f'✅ {cmd.title()} {args[0].lower()}.')
        elif cmd=='setflood':
            if len(args)!=2 or not all(x.isdigit() for x in args) or not 2<=int(args[0])<=30 or not 2<=int(args[1])<=60:
                await self.reply(update.effective_message, 'Usage: /setflood MESSAGES SECONDS (2–30 messages, 2–60 seconds).'); return
            self.db.set(chat,'flood_limit',args[0]); self.db.set(chat,'flood_window',args[1])
            await self.reply(update.effective_message, f'✅ Anti-flood set to {args[0]} messages in {args[1]} seconds.')
        elif cmd in ('warnlimit','setwarnlimit'):
            if len(args)!=1 or not args[0].isdigit() or not 1<=int(args[0])<=10:
                await self.reply(update.effective_message, 'Usage: /warnlimit 1–10'); return
            self.db.set(chat,'warn_limit',args[0]); await self.reply(update.effective_message, f'✅ Warning limit set to {args[0]}.')

    async def warning_settings(self,update,context):
        if not await self.require(update,context,'can_restrict_members'): return
        m=update.effective_message; chat=update.effective_chat.id; args=[x.lower() for x in context.args]
        if not args or args==['mode']:
            await self.reply(m, f'⚠️ WARNING SETTINGS\n\nLimit: {self.db.get(chat,"warn_limit","3")}\nAction: {self.db.get(chat,"warn_mode","ban")}\n\n/warning mode ban|mute|kick\n/setwarnlimit 1–10'); return
        if len(args)==2 and args[0]=='mode' and args[1] in ('ban','mute','kick'):
            self.db.set(chat,'warn_mode',args[1]); await self.reply(m, f'✅ Warning action set to {args[1]}.'); return
        await self.reply(m, 'Usage: /warning mode [ban|mute|kick]')

    async def rules(self,update,context):
        if not is_group(update): await self.reply(update.effective_message, 'Use /rules in a group.'); return
        await self.reply(update.effective_message, '📜 CREW RULES\n\n'+self.db.get(update.effective_chat.id,'rules',DEFAULT_RULES))

    async def group_tools(self,update,context):
        if not is_group(update): await self.reply(update.effective_message, 'Use this command in a group.'); return
        m=update.effective_message; chat=update.effective_chat.id; user=update.effective_user
        cmd=m.text.split()[0].split('@')[0][1:].lower(); args=context.args
        if cmd=='mywarns':
            if user: await self.reply(m, f'⚠️ You have {self.db.warnings(chat,user.id)} warning(s).')
            return
        if cmd=='groupinfo':
            try:
                info=await context.bot.get_chat(chat); count=await context.bot.get_chat_member_count(chat)
                await self.reply(m, f'🏴‍☠️ GROUP INFO\n\nName: {info.title or "Group"}\nID: {chat}\nMembers: {count}\nType: {info.type}')
            except TelegramError: await self.reply(m, 'Could not retrieve group information.')
            return
        if cmd=='members':
            try: await self.reply(m, f'👥 Group members: {await context.bot.get_chat_member_count(chat)}')
            except TelegramError: await self.reply(m, 'Could not retrieve the member count.')
            return
        if cmd=='admins':
            try:
                admins=await context.bot.get_chat_administrators(chat)
                names=[('👑 ' if x.status=='creator' else '🛡 ')+x.user.full_name for x in admins if not x.user.is_bot]
                await self.reply(m, '🛡 GROUP ADMINS\n\n'+('\n'.join(names)[:3500] if names else 'No human admins found.'))
            except TelegramError: await self.reply(m, 'Could not retrieve the admin list.')
            return
        permission='can_pin_messages' if cmd in ('unpin','unpinall') else 'can_change_info'
        if not await self.require(update,context,permission): return
        try:
            if cmd=='unpin':
                if not m.reply_to_message: await self.reply(m, 'Reply to the pinned message with /unpin.'); return
                await context.bot.unpin_chat_message(chat,m.reply_to_message.message_id)
                await self.reply(m, '📌 Message unpinned.')
            elif cmd=='unpinall':
                if args!=['confirm']: await self.reply(m, 'This will unpin every message in the group. Use /unpinall confirm to proceed.'); return
                await context.bot.unpin_all_chat_messages(chat); await self.reply(m, '📌 All group messages unpinned.')
            elif cmd=='settitle':
                text=' '.join(args).strip()
                if not 1<=len(text)<=128: await self.reply(m, 'Usage: /settitle NEW NAME (1–128 characters).'); return
                await context.bot.set_chat_title(chat,text); await self.reply(m, '✅ Group title updated.')
            elif cmd=='setdescription':
                text=' '.join(args).strip()
                if not 1<=len(text)<=255: await self.reply(m, 'Usage: /setdescription TEXT (1–255 characters).'); return
                await context.bot.set_chat_description(chat,text); await self.reply(m, '✅ Group description updated.')
        except TelegramError: await self.reply(m, 'Telegram could not complete that action. Check my admin rights and group type.')

    async def link_controls(self,update,context):
        if not await self.require(update,context): return
        m=update.effective_message; chat=update.effective_chat.id
        cmd=m.text.split()[0].split('@')[0][1:].lower(); args=[x.lower() for x in context.args]
        key='lock_links' if cmd=='linkremover' else 'bot_link_previews'
        if not args or args==['status']:
            value=self.db.get(chat,key,'0' if cmd=='linkremover' else '1')=='1'
            await self.reply(m, f'🔗 {"Link remover" if cmd=="linkremover" else "Bot link previews"}: {"ON" if value else "OFF"}\nUse /{cmd} on|off|status.'); return
        if len(args)!=1 or args[0] not in ('on','off'):
            await self.reply(m, f'Usage: /{cmd} on|off|status'); return
        self.db.set(chat,key,'1' if args[0]=='on' else '0')
        if cmd=='linkremover':
            await self.reply(m, '✅ Link remover '+('enabled for non-admin messages.' if args[0]=='on' else 'disabled.'))
        else:
            await self.reply(m, '✅ Link previews '+('enabled' if args[0]=='on' else 'disabled')+' for bot replies in this group. Telegram controls previews in other users’ messages.')

    async def needed(self,update,context):
        if not await self.require(update,context): return
        m=update.effective_message; chat=update.effective_chat.id; args=context.args
        if not args or (len(args)==1 and args[0].lower()=='status'):
            value=self.db.get(chat,'needed_channel','')
            await self.reply(m, '📣 Required channel: '+(value or 'off')+'\nUsage: /needed @channel | /needed off | /needed status'); return
        if len(args)!=1: await self.reply(m, 'Usage: /needed @channel | /needed off | /needed status'); return
        value=args[0].lower()
        if value=='off':
            self.db.set(chat,'needed_channel',''); self.channel_cache.clear(); await self.reply(m, '✅ Channel requirement disabled.'); return
        if not re.fullmatch(r'@[a-z][a-z0-9_]{4,31}',value):
            await self.reply(m, 'Use a public channel username, for example /needed @mychannel.'); return
        try:
            channel=await context.bot.get_chat(value)
            if channel.type!='channel': await self.reply(m, 'That username does not identify a channel.'); return
            botmember=await context.bot.get_chat_member(channel.id,context.bot.id)
            if botmember.status not in ('administrator','creator'):
                await self.reply(m, 'Make this bot an admin in the channel first so it can check membership.'); return
        except TelegramError:
            await self.reply(m, 'Cannot access that channel. Make this bot a channel admin, then try again.'); return
        self.db.set(chat,'needed_channel',value); self.channel_cache.clear()
        await self.reply(m, f'✅ Channel requirement set to {value}. Non-admin messages will be deleted when membership can be checked and is missing.')

    async def channel_member(self,bot,channel,uid):
        key=(channel,uid); now=time.monotonic(); cached=self.channel_cache.get(key)
        if cached and cached[1]>now: return cached[0]
        try:
            member=await bot.get_chat_member(channel,uid)
            allowed=(member.status in ('creator','administrator','member') or (member.status=='restricted' and bool(getattr(member,'is_member',False))))
        except TelegramError:

            return None
        self.channel_cache[key]=(allowed,now+30)
        if len(self.channel_cache)>10000: self.channel_cache={k:v for k,v in self.channel_cache.items() if v[1]>now}
        return allowed

    async def locks(self,update,context):
        if not await self.require(update,context): return
        m=update.effective_message; chat=update.effective_chat.id
        command=m.text.split()[0].split('@')[0][1:].lower()
        mapping={'all':'lock_all','links':'lock_links','media':'lock_media','forwards':'lock_forwards','text':'lock_text','stickers':'lock_stickers','photos':'lock_photos','videos':'lock_videos','voice':'lock_voice','documents':'lock_documents','bots':'lock_bots'}
        if command=='locks':
            lines=[f'{name}: {"ON" if self.db.get(chat,key,"0")=="1" else "OFF"}' for name,key in mapping.items()]
            await self.reply(m, '🔒 GROUP LOCKS\n'+'\n'.join(lines)); return
        if len(context.args)!=1 or context.args[0].lower() not in mapping:
            await self.reply(m, f'Usage: /{command} all|links|media|forwards|text|stickers|photos|videos|voice|documents|bots'); return
        category=context.args[0].lower(); self.db.set(chat,mapping[category],'1' if command=='lock' else '0')
        await self.reply(m, f'🔒 {category.title()} lock {"enabled" if command=="lock" else "disabled"}.')

    async def moderation(self,update,context):
        command=update.effective_message.text.split()[0].split('@')[0][1:].lower()
        perm='can_delete_messages' if command in ('del','purge') else ('can_pin_messages' if command=='pin' else 'can_restrict_members')
        if not await self.require(update,context,perm): return
        m=update.effective_message; chat=update.effective_chat.id
        if command=='pin':
            if not m.reply_to_message: await self.reply(m, 'Reply to the message to pin.'); return
            try: await context.bot.pin_chat_message(chat,m.reply_to_message.message_id,disable_notification=True); await self.reply(m, '📌 Message pinned.')
            except TelegramError: await self.reply(m, 'Could not pin that message. Check my permissions.')
            return
        if command=='purge':
            if not m.reply_to_message: await self.reply(m, 'Reply to the first message to delete. Maximum 100 messages.'); return
            first=m.reply_to_message.message_id; last=m.message_id-1
            if first>last or last-first+1>100: await self.reply(m, 'Choose a range of at most 100 messages.'); return
            deleted=0
            for mid in range(first,last+1):
                try: await context.bot.delete_message(chat,mid); deleted+=1
                except TelegramError: pass
            await self.reply(m, f'🧹 Deleted {deleted} message(s). Some may be too old or unavailable.'); return
        if command=='del':
            if not m.reply_to_message: await self.reply(m, 'Reply to the message you want to delete.'); return
            try: await m.reply_to_message.delete(); await self.reply(m, '🧹 Message deleted.')
            except TelegramError: await self.reply(m, 'Could not delete that message. Check my delete permission and Telegram restrictions.')
            return
        uid,rest=target_from(update,context.args)
        if not uid: await self.reply(m, 'Reply to a user’s message or provide their numeric user ID.'); return
        if uid==context.bot.id: await self.reply(m, 'I cannot moderate myself.'); return
        try:
            target=await context.bot.get_chat_member(chat,uid)
            if target.status in ('creator','administrator'):
                await self.reply(m, 'Crew admins cannot be targeted.'); return
            if command in ('ban','tban'):
                if command=='tban':
                    if not rest: raise ValueError('Usage: reply with /tban 10m, 2h or 1d.')
                    duration=parse_duration(rest[0])
                    await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=duration))
                    await self.reply(m, f'🚫 User banned for {game.remaining(duration)}.')
                else: await context.bot.ban_chat_member(chat,uid); await self.reply(m, '🚫 User banned.')
            elif command=='unban':
                await context.bot.unban_chat_member(chat,uid,only_if_banned=True); await self.reply(m, '✅ User unbanned (they can rejoin).')
            elif command=='kick':
                await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=60)); await context.bot.unban_chat_member(chat,uid,only_if_banned=True); await self.reply(m, '👢 User removed; they may rejoin.')
            elif command in ('mute','tmute'):
                if command=='tmute' and not rest: raise ValueError('Usage: reply with /tmute 10m, 2h or 1d.')
                duration=parse_duration(rest[0]) if rest else 1800
                async with self.captcha_locks[(chat,uid)]:
                    await context.bot.restrict_chat_member(chat,uid,ChatPermissions(can_send_messages=False),until_date=datetime.now(timezone.utc)+timedelta(seconds=duration))
                    self.db.del_captcha(chat,uid)
                await self.reply(m, f'🔇 User muted for {game.remaining(duration)}.')
            elif command=='unmute':
                info=await context.bot.get_chat(chat)
                if not info.permissions: raise ValueError('Group default permissions are unavailable; unmute the member manually in Telegram.')
                await context.bot.restrict_chat_member(chat,uid,info.permissions); await self.reply(m, '🔊 Group default permissions restored.')
            elif command=='warns':
                await self.reply(m, f'⚠️ User {uid} has {self.db.warnings(chat,uid)} warning(s).')
            elif command=='unwarn':
                await self.reply(m, f'✅ User {uid} now has {self.db.warn(chat,uid,-1)} warning(s).')
            elif command=='clearwarns':
                self.db.clear_warns(chat,uid); await self.reply(m, f'✅ All warnings cleared for user {uid}.')
            elif command=='warn':
                count=self.db.warn(chat,uid,1); limit=int(self.db.get(chat,'warn_limit','3'))
                reason=' '.join(rest)[:300] or 'No reason provided'
                await self.reply(m, f'⚠️ Warning {count}/{limit} for user {uid}.\nReason: {reason}')
                if count>=limit:
                    try:
                        mode=self.db.get(chat,'warn_mode','ban')
                        if mode=='mute':
                            async with self.captcha_locks[(chat,uid)]:
                                await context.bot.restrict_chat_member(chat,uid,ChatPermissions(can_send_messages=False),until_date=datetime.now(timezone.utc)+timedelta(minutes=30))
                                self.db.del_captcha(chat,uid)
                        elif mode=='kick':
                            await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                            await context.bot.unban_chat_member(chat,uid,only_if_banned=True)
                        elif mode=='ban': await context.bot.ban_chat_member(chat,uid)
                        else: raise ValueError('Invalid warning mode; ask an admin to configure it again.')
                        self.db.clear_warns(chat,uid)
                        await self.reply(m, f'🚨 Warning limit reached: {mode} applied.')
                    except TelegramError:
                        await self.reply(m, 'Could not apply the warning action. Check my restrict-members permission; warnings were kept.')
        except ValueError as e: await self.reply(m, str(e))
        except TelegramError: await self.reply(m, 'Telegram could not complete that action. Check my admin permissions and the target’s status.')

    async def federation(self,update,context):
        if not is_group(update): await self.reply(update.effective_message, 'Use federation commands in a group.'); return
        m=update.effective_message; chat=update.effective_chat.id; user=update.effective_user
        command=m.text.split()[0].split('@')[0][1:].lower(); args=context.args
        fed=self.db.group_federation(chat)
        if command=='finfo':
            if not fed: await self.reply(m, 'This group has not joined a federation.'); return
            count=len(self.db.fed_group_ids(fed['id']))
            bans=self.db.db.execute('SELECT COUNT(*) FROM fed_bans WHERE fed_id=?',(fed['id'],)).fetchone()[0]
            await self.reply(m, f'🌐 FEDERATION\nName: {fed["name"]}\nID: {fed["id"]}\nOwner: {fed["owner_id"]}\nLinked groups: {count}\nFederation bans: {bans}')
            return
        if not await self.require(update,context,'can_restrict_members'): return
        if command=='newfed':
            name=' '.join(args).strip()
            if fed: await self.reply(m, 'This group already belongs to a federation.'); return
            if not 1<=len(name)<=80: await self.reply(m, 'Usage: /newfed Federation name (1–80 characters).'); return
            fid=secrets.token_hex(5)
            self.db.new_federation(fid,name,user.id); self.db.join_federation(chat,fid)
            await self.reply(m, f'🌐 Federation created and linked to this group!\nName: {name}\nID: {fid}\nShare the ID only with group admins who consent to shared bans.')
            return
        if command=='joinfed':
            if len(args)!=1 or not re.fullmatch(r'[0-9a-f]{10}',args[0].lower()): await self.reply(m, 'Usage: /joinfed FEDERATION_ID'); return
            fid=args[0].lower()
            try:
                if len(self.db.fed_group_ids(fid))>=100: raise ValueError('Federation is limited to 100 groups.')
                self.db.join_federation(chat,fid)
            except ValueError as e: await self.reply(m, str(e)); return
            await self.reply(m, '✅ This group joined the federation. Its authorized federation moderators can now issue shared bans here. Use /leavefed to leave.')
            return
        if command=='leavefed':
            if not fed: await self.reply(m, 'This group is not in a federation.'); return
            self.db.leave_federation(chat)
            await self.reply(m, '✅ Group left the federation. Existing Telegram bans remain until a group admin removes them.'); return
        if not fed: await self.reply(m, 'This group is not in a federation. Use /newfed or /joinfed.'); return
        fid=fed['id']
        if command=='fbanlist':
            rows=self.db.db.execute('SELECT user_id,reason FROM fed_bans WHERE fed_id=? ORDER BY created DESC LIMIT 50',(fid,)).fetchall()
            await self.reply(m, '🌐 FEDERATION BANS\n'+('\n'.join(f'{r["user_id"]}: {r["reason"][:60]}' for r in rows) if rows else 'No federation bans.')[:3800])
            return
        if command in ('fedadmin','unfedadmin'):
            if user.id!=fed['owner_id']: await self.reply(m, 'Only the federation owner can manage federation admins.'); return
            if len(args)!=1 or not args[0].isdigit() or int(args[0])<=0: await self.reply(m, f'Usage: /{command} USER_ID'); return
            uid=int(args[0])
            if uid==fed['owner_id']: await self.reply(m, 'The federation owner always remains an admin.'); return
            self.db.set_fed_admin(fid,uid,command=='fedadmin')
            await self.reply(m, '✅ Federation admin list updated.'); return
        if not self.db.is_fed_admin(fid,user.id):
            await self.reply(m, 'Only the federation owner or an authorized federation admin can do that.'); return
        uid,rest=target_from(update,args)
        if not uid or uid==context.bot.id or self.db.is_fed_admin(fid,uid):
            await self.reply(m, 'Reply to a non-admin target or give a numeric user ID. Federation admins and the bot cannot be targeted.'); return
        if command=='fban':
            try:
                member=await context.bot.get_chat_member(chat,uid)
                if member.status in ('creator','administrator'):
                    await self.reply(m, 'Group admins cannot be federation-banned here.'); return
            except TelegramError:
                await self.reply(m, 'Could not check the target in this group.'); return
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
            await self.reply(m, f'🌐 Federation ban saved for {uid}.\nReason: {reason}\nBanned in {ok} group(s); {skipped} skipped or unavailable. Future joins will also be checked.')
            return
        if command in ('funban','unfban'):
            if not self.db.fed_banned(fid,uid) and not self.db.fed_action_groups(fid,uid): await self.reply(m, 'That user is not on this federation ban list and has no recorded bans to retry.'); return
            self.db.fed_unban(fid,uid)
            linked=set(self.db.fed_group_ids(fid)); ok=failed=0

            for gid in self.db.fed_action_groups(fid,uid):
                if gid not in linked: continue
                try:
                    await self.fed_telegram_call(context.bot.unban_chat_member,gid,uid,only_if_banned=True)
                    self.db.remove_fed_action(fid,gid,uid); ok+=1
                except TelegramError: failed+=1
                await asyncio.sleep(0.35)
            await self.reply(m, f'✅ Removed from federation ban list. Unbanned in {ok} recorded group(s); {failed} could not be updated. Review independent local bans manually.')

    async def fed_telegram_call(self,method,*args,**kwargs):

        for attempt in range(3):
            try: return await method(*args,**kwargs)
            except RetryAfter as exc:
                if attempt==2: raise
                seconds=exc.retry_after.total_seconds() if hasattr(exc.retry_after,'total_seconds') else float(exc.retry_after)
                await asyncio.sleep(seconds+1)


    async def content(self,update,context):
        cmd=update.effective_message.text.split()[0].split('@')[0][1:].lower(); m=update.effective_message; chat=update.effective_chat.id
        if not is_group(update): await self.reply(m, 'Use this command in a group.'); return
        if cmd in ('save','clear','filter','stopfilter','block','unblock') and not await self.require(update,context): return
        args=context.args
        if cmd in ('save','filter'):
            if len(args)<2: await self.reply(m, f'Usage: /{cmd} name text'); return
            name=args[0].casefold(); text=' '.join(args[1:])
            if not VALID_NAME.fullmatch(name) or len(text)>2000: await self.reply(m, 'Use a simple name (letters, digits, underscore or hyphen) and text up to 2,000 characters.'); return
            self.db.save_text('notes' if cmd=='save' else 'filters',chat,name,text); await self.reply(m, '✅ Saved.'); return
        if cmd in ('get','clear','stopfilter','block','unblock'):
            if len(args)!=1 or not VALID_NAME.fullmatch(args[0].casefold()): await self.reply(m, f'Usage: /{cmd} name'); return
            name=args[0].casefold()
            if cmd=='get':
                found={r[0]:r[1] for r in self.db.texts('notes',chat)}.get(name)
                await self.reply(m, found if found else 'No note by that name.'); return
            if cmd=='clear': self.db.delete_text('notes',chat,name)
            elif cmd=='stopfilter': self.db.delete_text('filters',chat,name)
            elif cmd=='block': self.db.add_block(chat,name)
            else: self.db.remove_block(chat,name)
            await self.reply(m, '✅ Updated.'); return
        if cmd=='notes': items=[r[0] for r in self.db.texts('notes',chat)]
        elif cmd=='filters': items=[r[0] for r in self.db.texts('filters',chat)]
        else: items=self.db.blocks(chat)
        await self.reply(m, f'📜 {cmd.title()}: '+(', '.join(items)[:3500] if items else 'none yet.'))

    async def user_id(self,update,context):
        m=update.effective_message; user=update.effective_user
        target=m.reply_to_message.from_user if m.reply_to_message else user
        if not target: await self.reply(m, 'No user is available for this message.'); return
        await self.reply(m, f'🆔 {target.full_name}: {target.id}')

    async def report(self,update,context):
        if not is_group(update): return
        m=update.effective_message; user=update.effective_user
        if not m.reply_to_message or not user: await self.reply(m, 'Reply to the message you want admins to review.'); return
        key=(update.effective_chat.id,user.id); now=time.monotonic()
        if now-self.reports.get(key,-1000)<60: await self.reply(m, '⏳ Please wait before sending another report.'); return
        self.reports[key]=now
        if len(self.reports)>10000: self.reports={k:v for k,v in self.reports.items() if now-v<60}
        try:
            admins=await context.bot.get_chat_administrators(update.effective_chat.id)
            names=[f'<a href="tg://user?id={a.user.id}">{html.escape(a.user.first_name or "Admin")}</a>' for a in admins if not a.user.is_bot][:10]
            await self.reply(m, '🚨 Crew report for admin review: '+(' '.join(names) if names else 'No admins available.'),parse_mode='HTML')
        except TelegramError: await self.reply(m, 'Could not notify the group admins.')

    async def joins(self,update,context):
        m=update.effective_message; chat=update.effective_chat
        if not is_group(update) or not m.new_chat_members: return
        for user in m.new_chat_members:
            if user.is_bot:
                if user.id!=context.bot.id and self.db.get(chat.id,'lock_bots','0')=='1' and not await self.is_privileged(context.bot,chat.id,user.id):
                    try:
                        await context.bot.ban_chat_member(chat.id,user.id,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                        await context.bot.unban_chat_member(chat.id,user.id,only_if_banned=True)
                        await self.reply(m, '🤖 New bot removed by the bot lock.')
                    except TelegramError:
                        await self.reply(m, 'Could not remove a new bot; check my restrict-members permission.')
                continue
            if self.db.get(chat.id,'antiraid','0')=='1':
                q=self.raid_joins[chat.id]; now=time.monotonic()
                while q and now-q[0]>30: q.popleft()
                q.append(now)
                if len(q)>10 and not await self.is_privileged(context.bot,chat.id,user.id):
                    try:
                        await context.bot.ban_chat_member(chat.id,user.id,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                        await context.bot.unban_chat_member(chat.id,user.id,only_if_banned=True)
                        await self.reply(m, '🚨 Anti-raid removed a new member after a burst of joins; they may rejoin later.')
                    except TelegramError:
                        await self.reply(m, 'Anti-raid could not remove a new member; check my restrict-members permission.')
                    continue
            fed=self.db.group_federation(chat.id)
            if fed and self.db.fed_banned(fed['id'],user.id) and not await self.is_privileged(context.bot,chat.id,user.id):
                try:
                    await self.fed_telegram_call(context.bot.ban_chat_member,chat.id,user.id)
                    self.db.record_fed_action(fed['id'],chat.id,user.id)
                    await self.reply(m, '🌐 A federation-banned account was removed.')
                except TelegramError:
                    await self.reply(m, 'Could not enforce a federation ban; check my restrict-members permission.')
                continue
            if self.db.get(chat.id,'welcome_on','1')=='1':
                template=self.db.get(chat.id,'welcome',DEFAULT_WELCOME)
                text=template.replace('{user}',user.full_name).replace('{chat}',chat.title or 'the crew')
                await self.reply(m, text[:4000])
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
                    await self.reply(m, f'🧩 {user.full_name}, verify you are human: {a} + {b} = ?\nYou have 2 minutes.',reply_markup=buttons(rows))
                except TelegramError:
                    self.db.del_captcha(chat.id,user.id)
                    if restricted:
                        try:
                            info=await context.bot.get_chat(chat.id)
                            if info.permissions: await context.bot.restrict_chat_member(chat.id,user.id,info.permissions)
                        except TelegramError: pass
                    try: await self.reply(m, 'CAPTCHA could not start. Check my permission to restrict members and review the new member.')
                    except TelegramError: pass

    async def goodbyes(self,update,context):
        m=update.effective_message; chat=update.effective_chat
        user=m.left_chat_member if m else None
        if not is_group(update) or not user or user.is_bot: return
        if self.db.get(chat.id,'goodbye_on','0')!='1': return
        template=self.db.get(chat.id,'goodbye','Fair winds, {user}! The crew of {chat} wishes you well. ⚓')
        await self.reply(m, template.replace('{user}',user.full_name).replace('{chat}',chat.title or 'the crew')[:4000])

    async def captcha_expire(self,context):
        for snapshot in self.db.expired_captchas(time.time()):
            chat,uid=snapshot['chat_id'],snapshot['user_id']
            async with self.captcha_locks[(chat,uid)]:
                row=self.db.captcha(chat,uid)
                if not row or row['nonce']!=snapshot['nonce'] or row['expires']>time.time(): continue
                try:
                    member=await context.bot.get_chat_member(chat,uid)

                    if member.status!='restricted' or not getattr(member,'is_member',True):
                        self.db.del_captcha(chat,uid); continue

                    await context.bot.ban_chat_member(chat,uid,until_date=datetime.now(timezone.utc)+timedelta(seconds=60))
                    await context.bot.unban_chat_member(chat,uid,only_if_banned=True)
                    self.db.del_captcha(chat,uid)
                    try: await context.bot.send_message(chat,self.decorate('🧩 An unverified new member was removed. They may rejoin and try again.'))
                    except TelegramError: pass
                except TelegramError:

                    try:
                        info=await context.bot.get_chat(chat)
                        if not info.permissions: continue
                        await context.bot.restrict_chat_member(chat,uid,info.permissions)
                        self.db.del_captcha(chat,uid)
                        await context.bot.send_message(chat,self.decorate('Could not remove an unverified member; please review permissions.'))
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
        channel=self.db.get(chat,'needed_channel','')
        if channel:
            member=await self.channel_member(context.bot,channel,user.id)
            if member is False:
                try:
                    await m.delete()
                except TelegramError:
                    return
                key=(chat,user.id); clock=time.monotonic()
                if clock-self.needed_notices.get(key,-1000)>=60:
                    self.needed_notices[key]=clock
                    if len(self.needed_notices)>10000: self.needed_notices={k:v for k,v in self.needed_notices.items() if clock-v<60}
                    try: await context.bot.send_message(chat_id=chat,text=self.decorate(f'📣 {user.full_name}, please join {channel} before messaging this group.'))
                    except TelegramError: pass
                return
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
                await self.reply(m, reply); break

    async def crews(self,update,context):
        if not is_group(update): await self.reply(update.effective_message, 'Use crew commands in a group.'); return
        user=update.effective_user
        if not user or user.is_bot: return
        m=update.effective_message; chat=update.effective_chat.id; uid=user.id
        cmd=m.text.split()[0].split('@')[0][1:].lower(); name=' '.join(context.args).strip()
        membership=self.db.db.execute('SELECT c.* FROM crews c JOIN crew_members cm ON cm.crew_id=c.id WHERE cm.chat_id=? AND cm.user_id=?',(chat,uid)).fetchone()
        if cmd=='createcrew':
            if membership: await self.reply(m, 'You are already in a crew. Leave it first.'); return
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{1,29}',name):
                await self.reply(m, 'Use /createcrew NAME with 2–30 letters, numbers, spaces, underscores or hyphens.'); return
            if self.db.db.execute('SELECT COUNT(*) FROM crews WHERE chat_id=?',(chat,)).fetchone()[0]>=100:
                await self.reply(m, 'This group already has the maximum of 100 crews.'); return
            try:
                with self.db.db:
                    cur=self.db.db.execute('INSERT INTO crews(chat_id,name,owner_id,created) VALUES (?,?,?,?)',(chat,name,uid,time.time()))
                    self.db.db.execute('INSERT INTO crew_members VALUES (?,?,?,?)',(chat,uid,cur.lastrowid,time.time()))
            except sqlite3.IntegrityError: await self.reply(m, 'That crew name is already taken.'); return
            self.db.player(chat,uid,user.full_name)
            await self.reply(m, f'🚢 Crew created: {name}! Captain: {user.full_name}.'); return
        if cmd=='joincrew':
            if membership: await self.reply(m, 'You are already in a crew. Leave it first.'); return
            if not name: await self.reply(m, 'Usage: /joincrew NAME'); return
            crew=self.db.db.execute('SELECT * FROM crews WHERE chat_id=? AND name=? COLLATE NOCASE',(chat,name)).fetchone()
            if not crew: await self.reply(m, 'Crew not found. Try /crews.'); return
            count=self.db.db.execute('SELECT COUNT(*) FROM crew_members WHERE crew_id=?',(crew['id'],)).fetchone()[0]
            if count>=50: await self.reply(m, 'That crew already has 50 members.'); return
            self.db.db.execute('INSERT INTO crew_members VALUES (?,?,?,?)',(chat,uid,crew['id'],time.time())); self.db.db.commit()
            self.db.player(chat,uid,user.full_name)
            await self.reply(m, f'⚓ {user.full_name} joined {crew["name"]}!'); return
        if cmd=='crewrank':
            rows=self.db.db.execute('SELECT c.name,COALESCE(SUM(p.bounty),0) AS total FROM crews c LEFT JOIN crew_members cm ON cm.crew_id=c.id LEFT JOIN players p ON p.chat_id=cm.chat_id AND p.user_id=cm.user_id WHERE c.chat_id=? GROUP BY c.id ORDER BY total DESC,c.name LIMIT 10',(chat,)).fetchall()
            await self.reply(m, '🏆 CREW BOUNTY RANKINGS\n\n'+('\n'.join(f'{i}. {r["name"]} — {r["total"]:,}' for i,r in enumerate(rows,1)) if rows else 'No crews yet.')); return
        if cmd=='crews':
            rows=self.db.db.execute('SELECT c.name,COUNT(cm.user_id) AS n FROM crews c LEFT JOIN crew_members cm ON cm.crew_id=c.id WHERE c.chat_id=? GROUP BY c.id ORDER BY c.name LIMIT 100',(chat,)).fetchall()
            text='🚢 GROUP CREWS\n\n'+('\n'.join(f'• {r["name"]} — {r["n"]}/50' for r in rows) if rows else 'No crews yet. Start one with /createcrew NAME.')
            await self.reply(m, text[:4000]); return
        if not membership: await self.reply(m, 'You are not in a crew. Use /createcrew or /joincrew.'); return
        if cmd=='crew':
            rows=self.db.db.execute('SELECT cm.user_id,p.name FROM crew_members cm LEFT JOIN players p ON p.chat_id=cm.chat_id AND p.user_id=cm.user_id WHERE cm.crew_id=? ORDER BY cm.joined',(membership['id'],)).fetchall()
            lines=[('👑 ' if r['user_id']==membership['owner_id'] else '⚔️ ')+(r['name'] or str(r['user_id'])) for r in rows]
            await self.reply(m, f'🚢 {membership["name"]}\n━━━━━━━━━━━━━━━━━━━━\n'+'\n'.join(lines)[:3500]); return
        if cmd=='crewleader':
            row=self.db.db.execute('SELECT name FROM players WHERE chat_id=? AND user_id=?',(chat,membership['owner_id'])).fetchone()
            await self.reply(m, f'👑 Captain of {membership["name"]}: {row[0] if row else membership["owner_id"]}'); return
        if cmd=='crewstats':
            r=self.db.db.execute('SELECT COUNT(*) AS n,COALESCE(SUM(p.bounty),0) AS bounty,COALESCE(SUM(p.xp),0) AS xp FROM crew_members cm LEFT JOIN players p ON p.chat_id=cm.chat_id AND p.user_id=cm.user_id WHERE cm.crew_id=?',(membership['id'],)).fetchone()
            await self.reply(m, f'📊 {membership["name"]}\nMembers: {r["n"]}/50\nTotal bounty: {r["bounty"]:,}\nTotal XP: {r["xp"]:,}'); return
        if cmd=='renamecrew':
            if uid!=membership['owner_id']: await self.reply(m, 'Only the captain can rename this crew.'); return
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{1,29}',name): await self.reply(m, 'Usage: /renamecrew NEW NAME (2–30 simple characters).'); return
            try:
                self.db.db.execute('UPDATE crews SET name=? WHERE id=?',(name,membership['id'])); self.db.db.commit()
            except sqlite3.IntegrityError: await self.reply(m, 'That crew name is already taken.'); return
            await self.reply(m, f'✅ Crew renamed to {name}.'); return
        if cmd=='crewkick':
            if uid!=membership['owner_id']: await self.reply(m, 'Only the captain can remove a crew member.'); return
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.id==uid: await self.reply(m, 'Reply to a crew member to remove them from the crew.'); return
            cur=self.db.db.execute('DELETE FROM crew_members WHERE crew_id=? AND user_id=?',(membership['id'],target.id)); self.db.db.commit()
            await self.reply(m, '⚓ Member removed from crew.' if cur.rowcount else 'That user is not in your crew.'); return
        if cmd=='leavecrew':
            if uid==membership['owner_id']: await self.reply(m, 'Captains cannot leave their crew. Use /disbandcrew to delete it.'); return
            self.db.db.execute('DELETE FROM crew_members WHERE chat_id=? AND user_id=?',(chat,uid)); self.db.db.commit()
            await self.reply(m, '⚓ You left your crew.'); return
        if cmd=='disbandcrew':
            if uid!=membership['owner_id']: await self.reply(m, 'Only the captain can disband this crew.'); return
            with self.db.db:
                self.db.db.execute('DELETE FROM crew_members WHERE crew_id=?',(membership['id'],))
                self.db.db.execute('DELETE FROM crews WHERE id=?',(membership['id'],))
            await self.reply(m, '🗑 Crew disbanded.'); return

    async def create_poll(self,update,context):
        if not is_group(update): await self.reply(update.effective_message, 'Create polls inside a group.'); return
        m=update.effective_message; raw=' '.join(context.args)
        parts=[part.strip() for part in raw.split('|')]
        if len(parts)<3 or len(parts)>11 or not 1<=len(parts[0])<=300 or any(not 1<=len(opt)<=100 for opt in parts[1:]):
            await self.reply(m, 'Usage: /createpoll Question | Option 1 | Option 2 [| more options]\nUse 2–10 options. Members vote with Telegram’s poll buttons.'); return
        if len(set(x.casefold() for x in parts[1:]))!=len(parts)-1:
            await self.reply(m, 'Poll options must be different.'); return
        try: await context.bot.send_poll(chat_id=update.effective_chat.id,question=parts[0],options=parts[1:],is_anonymous=True)
        except TelegramError: await self.reply(m, 'Could not create the poll. Check my group permissions.'); return

    async def pirate(self,update,context):
        if not is_group(update): await self.reply(update.effective_message, 'Set sail in a group to play.'); return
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
            if not p['hunt_opt_in']: await self.reply(m, 'Use /joingame before activating a Hunt Down shield.'); return
            now=time.time(); wait=self.db.cooldown(chat,uid,'last_protect',now,21600)
            if wait: await self.reply(m, f'⏳ Shield recharge: {game.remaining(wait)}.'); return
            self.db.set_shield(chat,uid,now+3600)
            result='🛡 Shield activated for 1 hour! Attacks and theft cannot target you while it lasts.'
        elif cmd in ('attack','steal'):
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.is_bot or target.id==uid:
                await self.reply(m, f'Reply to another player with /{cmd}. Both players must opt in with /joingame.'); return
            target_row=self.db.player(chat,target.id,target.full_name)
            if not p['hunt_opt_in'] or not target_row['hunt_opt_in']:
                await self.reply(m, 'Both players must opt in with /joingame. No Berries were moved.'); return
            now=time.time()
            if target_row['shield_until']>now:
                await self.reply(m, f'🛡 {target.full_name} is protected for another {game.remaining(int(target_row["shield_until"]-now)+1)}.'); return
            field='last_attack' if cmd=='attack' else 'last_steal'
            wait=self.db.cooldown(chat,uid,field,now,600 if cmd=='attack' else 900)
            if wait: await self.reply(m, f'⏳ Try again in {game.remaining(wait)}.'); return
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
            if wait: await self.reply(m, f'🎰 Spin again in {game.remaining(wait)}.'); return
            icons=[random.choice(['🍒','🍊','⭐','7️⃣']) for _ in range(3)]
            reward=777 if len(set(icons))==1 else (77 if len(set(icons))==2 else 0)
            if reward: self.db.award(chat,uid,coins=reward,xp=5)
            result=f'🎰 {" | ".join(icons)}\n'+(f'🎉 You won {reward} fictional Berries!' if reward else 'No win this time. Spins are free!')
        elif cmd in VOYAGES:
            label,low,high,cooldown=VOYAGES[cmd]
            wait=self.db.game_cooldown(chat,uid,cmd,time.time(),cooldown)
            if wait: await self.reply(m, f'⏳ {cmd.title()} is recharging. Try again in {game.remaining(wait)}.'); return
            reward=random.randint(low,high); xp=random.randint(5,15)
            self.db.award(chat,uid,coins=reward,xp=xp)
            result=f'{label}!\n🪙 +{reward} Berries · ⭐ +{xp} XP'
        elif cmd=='achievements':
            badges=[]
            if p['hunts']>=1: badges.append('⚔️ First Hunt')
            if p['hunts']>=10: badges.append('🗡️ Veteran Hunter')
            if p['bounty']>=1000: badges.append('🎯 Wanted Pirate')
            if p['coins']>=1000: badges.append('💰 Treasure Hoarder')
            if game.level(p['xp'])>=5: badges.append('⭐ Rising Star')
            if p['hunt_opt_in']: badges.append('🏴‍☠️ Hunt Down Crewmate')
            result='🏅 PIRATE ACHIEVEMENTS\n\n'+('\n'.join(badges) if badges else 'No badges yet. Try /hunt or /daily!')
        elif cmd=='choose':
            options=[x.strip() for x in ' '.join(context.args).split('|') if x.strip()]
            if not 2<=len(options)<=10 or any(len(x)>100 for x in options):
                await self.reply(m, 'Usage: /choose option 1 | option 2 [| option 3]'); return
            result='🧭 The compass chooses: '+random.choice(options)
        elif cmd=='8ball':
            if not context.args: await self.reply(m, 'Ask a question: /8ball Will we find treasure?'); return
            result='🔮 The pirate oracle says: '+random.choice(['Aye, certainly!','The seas say yes.','Maybe after the next island.','Ask again after dinner.','The compass points to no.','Not today, captain.'])
        elif cmd=='blackjack':
            wait=self.db.game_cooldown(chat,uid,'blackjack',time.time(),300)
            if wait: await self.reply(m, f'⏳ Another hand in {game.remaining(wait)}.'); return
            deck=[str(rank) for rank in range(2,11) for _ in range(4)]+[rank for rank in ('J','Q','K','A') for _ in range(4)]
            random.shuffle(deck)
            def total(cards):
                score=sum(11 if c=='A' else 10 if c in ('J','Q','K') else int(c) for c in cards)
                for _ in range(cards.count('A')):
                    if score<=21: break
                    score-=10
                return score
            player_cards=[deck.pop(),deck.pop()]; dealer_cards=[deck.pop(),deck.pop()]
            while total(dealer_cards)<17: dealer_cards.append(deck.pop())
            player_total=total(player_cards); dealer_total=total(dealer_cards)
            if dealer_total>21 or player_total>dealer_total:
                self.db.award(chat,uid,coins=50,xp=5); outcome='You win! +50 Berries · +5 XP'
            elif player_total==dealer_total: outcome='A draw!'
            else: outcome='Dealer wins. Better luck next time!'
            result=f'🃏 QUICK BLACKJACK\nYour cards: {", ".join(player_cards)} = {player_total}\nDealer: {", ".join(dealer_cards)} = {dealer_total}\n{outcome}\nYou automatically stand on two cards; dealer draws to 17. Free to play, no wager.'
        elif cmd in ('profile','balance','bounty'):
            result=f'🏴‍☠️ {user.full_name}\n🪙 Berries: {p["coins"]:,}\n🎯 Bounty: {p["bounty"]:,}\n⭐ XP: {p["xp"]:,} · Level {game.level(p["xp"])}\n⚔️ Hunts: {p["hunts"]}'
        elif cmd=='top':
            field=context.args[0].lower() if context.args else 'bounty'
            if field not in ('bounty','coins','xp'): await self.reply(m, 'Usage: /top [bounty|coins|xp]'); return
            rows=self.db.leaderboard(chat,field)
            result=f'🏆 TOP {field.upper()}\n'+'\n'.join(f'{i}. {r["name"]} — {r[field]:,}' for i,r in enumerate(rows,1))
        elif cmd=='inventory':
            items=self.db.inventory(chat,uid); result='🎒 YOUR INVENTORY\n'+('\n'.join(f'{game.SHOP.get(r["item"],(r["item"],0))[0]} × {r["quantity"]}' for r in items) if items else 'Empty. Visit /shop!')
        elif cmd=='shop':
            rows=[[(f'{label} — {price} 🪙',f'buy:{uid}:{key}')] for key,(label,price) in game.SHOP.items()]
            await self.reply(m, '🛍️ PIRATE SHOP\nItems are collectibles and have no real-world value.',reply_markup=buttons(rows)); return
        elif cmd=='give':
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.is_bot or target.id==uid or len(context.args)!=1 or not context.args[0].isdigit():
                await self.reply(m, 'Reply to another player with /give AMOUNT to send Berries.'); return
            amount=int(context.args[0])
            if not 1<=amount<=1_000_000_000: await self.reply(m, 'Choose an amount between 1 and 1,000,000,000.'); return
            self.db.player(chat,target.id,target.full_name)
            if self.db.transfer(chat,uid,target.id,amount): result=f'💸 {user.full_name} sent {amount:,} Berries to {target.full_name}!'
            else: result='Not enough Berries.'
        elif cmd in ('duel','fight'):
            target=m.reply_to_message.from_user if m.reply_to_message else None
            if not target or target.is_bot or target.id==uid:
                await self.reply(m, 'Reply to another human player to offer a friendly duel.'); return
            wait=self.db.cooldown(chat,uid,'last_duel',time.time(),600)
            if wait: await self.reply(m, f'⏳ Duel again in {game.remaining(wait)}.'); return
            self.games={k:v for k,v in self.games.items() if v['expires']>time.time()}
            if len(self.games)>=1000: await self.reply(m, 'Too many active games. Try again shortly.'); return
            nonce=secrets.token_hex(6)
            self.games[nonce]={'uid':uid,'name':user.full_name,'target':target.id,'chat':chat,'kind':'duel','expires':time.time()+300}
            await self.reply(m, f'⚔️ {user.full_name} challenges {target.full_name} to a friendly duel! Only the challenged player may accept.',reply_markup=buttons([[('⚔️ Accept',f'duel:{nonce}:yes'),('🏳️ Decline',f'duel:{nonce}:no')]])); return
        elif cmd in ('rps','quiz','riddle'):
            self.games={k:v for k,v in self.games.items() if v['expires']>time.time()}
            if len(self.games)>=1000: await self.reply(m, 'Too many active games. Try again shortly.'); return
            nonce=secrets.token_hex(6); session={'uid':uid,'chat':chat,'kind':cmd,'expires':time.time()+300}
            if cmd=='rps':
                rows=[[('🪨 Rock',f'game:{nonce}:rock'),('📜 Paper',f'game:{nonce}:paper'),('✂️ Scissors',f'game:{nonce}:scissors')]]
                prompt=f'⚔️ {user.full_name}, choose your move!'
            else:
                question,choices,answer=random.choice(RIDDLES if cmd=='riddle' else game.QUESTIONS); session['answer']=answer
                rows=[[(choice,f'game:{nonce}:{i}')] for i,choice in enumerate(choices)]; prompt=f'🧠 {user.full_name}: {question}'
            self.games[nonce]=session
            await self.reply(m, prompt,reply_markup=buttons(rows)); return
        elif cmd in ('roll','dice'): result=f'🎲 {user.full_name} rolled a {random.randint(1,6)}!'
        elif cmd=='flip': result=f'🪙 {user.full_name} flipped {random.choice(["heads", "tails"])}!'
        elif cmd=='fortune': result=f'🔮 {user.full_name}, the Grand Line says: '+random.choice(['A treasure awaits!', 'Trust your crew.', 'A sea of luck is ahead.', 'The next island holds a surprise.', 'Keep sailing, captain!'])
        else: return
        await self.reply(m, result)

    async def callbacks(self,update,context):
        q=update.callback_query; data=q.data or ''; chat=update.effective_chat; user=q.from_user
        if data.startswith('owner:'):
            await self.owner_action(update,context); return
        if data in ('sub:on','sub:off'):
            if not chat or chat.type!='private': await q.answer('Use this button in private chat.',show_alert=True); return
            self.db.private_user(user.id,user.full_name)
            self.db.set_subscription(user.id,data=='sub:on')
            await q.answer('Subscription updated.')
            await self.reply(q.message, '✅ Announcements '+('enabled.' if data=='sub:on' else 'disabled.'))
            return
        if data.startswith('help:'):
            if not chat or chat.type!='private':
                await q.answer('Open /help in a private chat with me.',show_alert=True); return
            section=data.split(':',1)[1]
            await q.answer()
            try: await self.edit_reply(q, self.guide(section),reply_markup=self.help_keyboard(section))
            except TelegramError: pass
            return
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
                try: await self.edit_reply(q, '✅ Verification complete. Welcome aboard!')
                except TelegramError: pass
            return
        if data.startswith('buy:'):
            try: _,uid,key=data.split(':'); uid=int(uid)
            except ValueError: await q.answer('Invalid item.'); return
            if not chat or user.id!=uid or key not in game.SHOP: await q.answer('This shop belongs to another player.',show_alert=True); return
            label,price=game.SHOP[key]; self.db.player(chat.id,uid,user.full_name)
            if self.db.buy(chat.id,uid,key,price): await q.answer(f'Purchased {label}!'); await self.reply(q.message, f'🛍️ {user.full_name} bought {label} for {price} Berries!')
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
                self.games.pop(nonce,None); await q.answer('Duel declined.'); await self.edit_reply(q, '🏳️ Duel declined. No hard feelings!'); return
            self.db.player(chat.id,user.id,user.full_name)
            wait=self.db.cooldown(chat.id,user.id,'last_duel',time.time(),600)
            if wait: await q.answer(f'Duel cooldown: {game.remaining(wait)}.',show_alert=True); return
            self.games.pop(nonce,None)
            challenger=self.db.player(chat.id,session['uid'],session['name'])
            winner=random.choice([session['uid'],user.id])
            name=session['name'] if winner==session['uid'] else user.full_name
            self.db.award(chat.id,winner,coins=120,bounty=150,xp=20)
            await q.answer('Duel complete!')
            await self.edit_reply(q, f'⚔️ Friendly duel complete! {name} wins!\n🪙 +120 Berries · 🎯 +150 bounty · ⭐ +20 XP')
            return
        if data.startswith('game:'):
            try: _,nonce,choice=data.split(':')
            except ValueError: await q.answer('Invalid game.'); return
            session=self.games.get(nonce)
            if not session or session['expires']<=time.time(): self.games.pop(nonce,None); await q.answer('Game expired. Start a new one.'); return
            if not chat or chat.id!=session['chat'] or user.id!=session['uid']: await q.answer('This game belongs to another player.',show_alert=True); return
            if session['kind']=='rps' and choice not in ('rock','paper','scissors'): await q.answer('Invalid move.'); return
            if session['kind'] in ('quiz','riddle') and choice not in ('0','1','2'): await q.answer('Invalid answer.'); return
            self.games.pop(nonce,None)
            self.db.player(chat.id,user.id,user.full_name)
            if session['kind'] in ('quiz','riddle'):
                won=int(choice)==session['answer']; reward=40 if won else 0
                result='🧠 Correct! +40 Berries · +10 XP' if won else '🧠 Not this time. Try another quiz!'
            else:
                opponent=random.choice(['rock','paper','scissors'])
                won=(choice,opponent) in (('rock','scissors'),('paper','rock'),('scissors','paper'))
                draw=choice==opponent; reward=30 if won else 0
                result=f'⚔️ You: {choice} · Zoro: {opponent}\n'+('Win! +30 Berries · +10 XP' if won else ('A draw!' if draw else 'Zoro wins!'))
            if won: self.db.award(chat.id,user.id,coins=reward,xp=10)
            await q.answer('Game complete!')
            try: await self.edit_reply(q, result)
            except TelegramError: await self.reply(q.message, result)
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
    app.add_handler(CommandHandler(['setrules','setwelcome','setgoodbye','welcome','goodbye','warnlimit','setwarnlimit','setflood'],bot.save_setting))
    app.add_handler(CommandHandler('rules',bot.rules))
    app.add_handler(CommandHandler('warning',bot.warning_settings))
    app.add_handler(CommandHandler('needed',bot.needed))
    app.add_handler(CommandHandler(['linkremover','linkpreview'],bot.link_controls))
    app.add_handler(CommandHandler(['lock','unlock','locks'],bot.locks))
    app.add_handler(CommandHandler(['newfed','joinfed','leavefed','finfo','fedadmin','unfedadmin','fban','funban','unfban','fbanlist'],bot.federation))
    app.add_handler(CommandHandler(['ban','tban','unban','kick','mute','tmute','unmute','warn','unwarn','warns','clearwarns','del','purge','pin'],bot.moderation))
    app.add_handler(CommandHandler(['save','get','clear','notes','filter','filters','stopfilter','block','unblock','blocklist'],bot.content))
    app.add_handler(CommandHandler('report',bot.report))
    app.add_handler(CommandHandler('id',bot.user_id))
    app.add_handler(CommandHandler(['groupinfo','members','admins','mywarns','unpin','unpinall','settitle','setdescription'],bot.group_tools))
    app.add_handler(CommandHandler(['createcrew','joincrew','crew','crews','leavecrew','disbandcrew','crewstats','crewrank','renamecrew','crewkick','crewleader'],bot.crews))
    app.add_handler(CommandHandler(['vote','createpoll'],bot.create_poll))
    app.add_handler(CommandHandler(['profile','balance','bounty','top','daily','hunt','treasure','inventory','shop','rps','quiz','duel','fight','roll','dice','flip','fortune','give','joingame','leavegame','attack','steal','protectme','rank','xp','level','777','work','fish','voyage','cook','explore','mission','scavenge','rescue','dig','deliver','achievements','choose','8ball','blackjack','riddle'],bot.pirate))
    app.add_handler(CallbackQueryHandler(bot.callbacks))
    app.add_handler(ChatMemberHandler(bot.member_changed,ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(ChatMemberHandler(bot.bot_membership,ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,bot.owner_text))
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS,bot.joins),group=0)
    app.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER,bot.goodbyes),group=0)
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & ~filters.COMMAND,bot.observe),group=1)
    app.run_polling(allowed_updates=Update.ALL_TYPES,drop_pending_updates=False)


if __name__=='__main__': main()
