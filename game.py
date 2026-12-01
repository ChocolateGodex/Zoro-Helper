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
