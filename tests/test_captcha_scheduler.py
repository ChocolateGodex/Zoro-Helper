import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from main import Database, Zoro


class CaptchaSchedulerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Database(Path(self.temp.name)/'test.sqlite3')
        self.z=Zoro(self.db)

    def tearDown(self):
        self.db.db.close()
        self.temp.cleanup()

    async def test_periodic_loop_survives_error_and_runs_again(self):
        called=asyncio.Event()
        attempts=[]
        async def check(context):
            attempts.append(context.bot)
            if len(attempts)==1:
                raise RuntimeError('transient test error')
            called.set()
        self.z.captcha_expire=check
        bot=object()
        task=asyncio.create_task(self.z.captcha_loop(bot,initial_delay=0,interval=0.001))
        try:
            await asyncio.wait_for(called.wait(),timeout=1)
            self.assertGreaterEqual(len(attempts),2)
            self.assertIs(attempts[0],bot)
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)

    async def test_start_does_not_duplicate_and_stop_cancels(self):
        app=SimpleNamespace(bot=object())
        await self.z.start_background(app)
        first=self.z.captcha_task
        await self.z.start_background(app)
        self.assertIs(first,self.z.captcha_task)
        await self.z.stop_background(app)
        self.assertTrue(first.done())
        self.assertIsNone(self.z.captcha_task)

if __name__=='__main__': unittest.main()
