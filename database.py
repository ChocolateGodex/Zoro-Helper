"""Single-process SQLite storage; all data is isolated by Telegram group ID."""
import sqlite3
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
        ''')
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
        if field not in ('last_daily','last_hunt','last_treasure','last_duel','last_xp'): raise ValueError('invalid cooldown')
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

    def set_captcha(self,chat,user,nonce,answer,expires):
        self.db.execute('INSERT OR REPLACE INTO captcha VALUES (?,?,?,?,?)',(chat,user,nonce,answer,expires)); self.db.commit()

    def captcha(self,chat,user):
        return self.db.execute('SELECT * FROM captcha WHERE chat_id=? AND user_id=?',(chat,user)).fetchone()

    def expired_captchas(self,now):
        return self.db.execute('SELECT * FROM captcha WHERE expires<=?',(now,)).fetchall()

    def del_captcha(self,chat,user):
        self.db.execute('DELETE FROM captcha WHERE chat_id=? AND user_id=?',(chat,user)); self.db.commit()
