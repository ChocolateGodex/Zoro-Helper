import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import main

class PirateQuizTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=main.Database(Path(self.tmp.name)/'data.sqlite3')
        self.z=main.Zoro(self.db,1)
    def tearDown(self):
        self.db.db.close()
        self.tmp.cleanup()
    def update(self,command):
        user=SimpleNamespace(id=7,full_name='Nami',is_bot=False)
        message=SimpleNamespace(text=command,reply_text=AsyncMock(),reply_to_message=None,chat_id=-1)
        return SimpleNamespace(effective_user=user,effective_message=message,effective_chat=SimpleNamespace(id=-1,type='supergroup'))

    def test_generated_questions_are_correct(self):
        for category in ('S','N','C','D'):
            for _ in range(100):
                question,choices,correct=main.make_pirate_puzzle(category)
                x,y=map(int,re.findall(r'\d+',question))
                self.assertEqual(len(set(choices)),3)
                if category=='S': expected=x+y
                elif category=='N': expected=x-y
                elif category=='C': expected=x*y
                else:
                    self.assertEqual(x%y,0)
                    expected=x//y
                self.assertEqual(int(choices[correct]),expected)

    async def test_mathquiz_correct_answer_awards_once(self):
        u=self.update('/mathquiz')
        await self.z.pirate(u,SimpleNamespace(args=[]))
        nonce=next(iter(self.z.games)); answer=self.z.games[nonce]['answer']
        q=SimpleNamespace(data=f'game:{nonce}:{answer}',from_user=u.effective_user,answer=AsyncMock(),edit_message_text=AsyncMock(),message=u.effective_message)
        update=SimpleNamespace(callback_query=q,effective_chat=u.effective_chat)
        await self.z.callbacks(update,SimpleNamespace())
        self.assertEqual(self.db.player(-1,7,'Nami')['coins'],40)
        await self.z.callbacks(update,SimpleNamespace())
        self.assertEqual(self.db.player(-1,7,'Nami')['coins'],40)

    async def test_categories_and_cooldown(self):
        for command in ('supplyquiz','navquiz','crewquiz','sharequiz'):
            self.db.db.execute('DELETE FROM game_timers');self.db.db.commit()
            u=self.update('/'+command)
            await self.z.pirate(u,SimpleNamespace(args=[]))
            self.assertIn('🧠',u.effective_message.reply_text.call_args.args[0])
            await self.z.pirate(u,SimpleNamespace(args=[]))
            self.assertIn('reopens',u.effective_message.reply_text.call_args.args[0])

    def test_format_symbols_and_size(self):
        text=self.z.decorate('Ahoy!')
        for symbol in ('╔══════════════════════╗','╚══════════════════════╝','✦','────୨ৎ────'):
            self.assertIn(symbol,text)
        self.assertIn('═══════',self.z.guide('home'))

if __name__=='__main__': unittest.main()
