import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from PIL import Image
from telegram.error import BadRequest
import main


class CardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'cards.sqlite3'
        self.db=main.Database(self.path);self.z=main.Zoro(self.db,1)
        for uid in (1,2,3):
            self.db.player(-1,uid,'Pirate '+str(uid));self.db.award(-1,uid,coins=10000)
    def tearDown(self):
        self.db.db.close();self.tmp.cleanup()
    def update(self,text,uid=1,reply=None,chat=-1,chat_type='supergroup'):
        u=SimpleNamespace(id=uid,is_bot=False,full_name='Pirate '+str(uid))
        m=SimpleNamespace(text=text,reply_to_message=reply,chat_id=chat,reply_text=AsyncMock(),reply_photo=AsyncMock())
        return SimpleNamespace(effective_user=u,effective_message=m,effective_chat=SimpleNamespace(id=chat,type=chat_type))
    def draw(self,uid=1,box='free',now=1_000_000):
        return self.db.open_card_box(-1,uid,box,now)

    def test_real_catalogue_not_filler_and_snapshot_size(self):
        records=json.loads(main.CATALOG_SNAPSHOT_JSON)
        self.assertEqual(len(records),1434);self.assertEqual(len({x['id'] for x in records}),1434)
        self.assertGreater(Path(main.__file__).stat().st_size,600*1024)
        self.assertEqual(self.db.db.execute('SELECT count(*) FROM card_catalog WHERE image_url IS NOT NULL').fetchone()[0],906)
        self.assertEqual(self.db.card_search('Gol D. Roger')[0]['rarity'],'legendary')

    def test_box_cost_odds_and_rare_pool(self):
        for key,config in main.CARD_BOXES.items():
            self.assertEqual(sum(config['weights'].values()),100)
            self.assertGreaterEqual(config['price'],0)
        self.assertGreater(main.CARD_BOXES['roger']['weights']['legendary'],main.CARD_BOXES['gold']['weights']['legendary'])
        with patch('main.secrets.randbelow',side_effect=[99,0]):
            card=self.draw(box='roger')
        self.assertEqual(card['rarity'],'legendary')
        self.assertTrue(card['image_url'].startswith('https://'))
        self.assertEqual(self.db.player(-1,1,'Pirate 1')['coins'],5000)

    def test_free_daily_and_group_isolation_persist(self):
        a=self.draw()
        with self.assertRaises(ValueError):self.draw(now=1_086_399)
        b=self.draw(now=1_086_400)
        self.db.player(-2,1,'One'); c=self.db.open_card_box(-2,1,'free',1_000_000)
        self.db.db.close();self.db=main.Database(self.path)
        self.assertEqual(len(self.db.card_collection(-1,1)),2)
        self.assertEqual(len(self.db.card_collection(-2,1)),1)
        self.assertIsNone(self.db.card_instance(-2,1,a['id']))
        self.assertIsNotNone(self.db.card_instance(-1,1,b['id']))
        self.assertIsNotNone(self.db.card_instance(-2,1,c['id']))

    def test_cannot_buy_without_wallet_even_with_bank(self):
        self.db.bank_move(-1,1,10000,True)
        with self.assertRaises(ValueError):self.draw(box='bronze')
        self.assertEqual(self.db.player(-1,1,'One')['coins'],0)
        self.assertEqual(self.db.bank_balance(-1,1),10000)
        self.assertEqual(len(self.db.card_collection(-1,1)),0)

    def test_empty_pool_rolls_back_charge(self):
        self.db.db.execute('UPDATE card_catalog SET active=0');self.db.db.commit()
        with self.assertRaises(ValueError):self.draw(box='gold')
        self.assertEqual(self.db.player(-1,1,'One')['coins'],10000)

    def test_catalog_invalid_update_leaves_existing_data_intact(self):
        records=json.loads(main.CATALOG_SNAPSHOT_JSON)
        records[1]['id']=records[0]['id']
        with self.assertRaises(ValueError):self.db.install_catalog(records)
        self.assertEqual(self.db.db.execute('SELECT count(*) FROM card_catalog WHERE active=1').fetchone()[0],1434)
        self.assertEqual(len(self.db.card_search('Gol D. Roger')),1)

    def test_refresh_keeps_owned_cards_even_when_record_removed(self):
        c=self.draw(); records=json.loads(main.CATALOG_SNAPSHOT_JSON)
        records=[x for x in records if x['id']!=c['character_id']]
        self.db.install_catalog(records)
        self.assertIsNotNone(self.db.card_instance(-1,1,c['id']))
        self.assertEqual(self.db.card_details(c['character_id'])['active'],0)

    def test_trade_rechecks_consent_and_completes_only_once(self):
        a=self.draw(1); b=self.draw(2)
        nonce=self.db.create_card_trade(-1,1,2,a['id'],b['id'],100)
        with self.assertRaises(ValueError):self.db.resolve_card_trade(nonce,-1,3,'accept',101)
        with self.assertRaises(ValueError):self.db.resolve_card_trade(nonce,-2,2,'accept',101)
        self.assertEqual(self.db.resolve_card_trade(nonce,-1,2,'accept',101),'accepted')
        self.assertIsNotNone(self.db.card_instance(-1,2,a['id']))
        self.assertIsNotNone(self.db.card_instance(-1,1,b['id']))
        with self.assertRaises(ValueError):self.db.resolve_card_trade(nonce,-1,2,'accept',102)
        self.assertEqual(self.db.db.execute('SELECT count(*) FROM card_instances').fetchone()[0],2)

    def test_conflicting_offers_cannot_duplicate(self):
        a=self.draw(1);b=self.draw(2);c=self.draw(3)
        first=self.db.create_card_trade(-1,1,2,a['id'],b['id'],100)
        second=self.db.create_card_trade(-1,1,3,a['id'],c['id'],100)
        self.assertEqual(self.db.resolve_card_trade(first,-1,2,'accept',101),'accepted')
        self.assertEqual(self.db.resolve_card_trade(second,-1,3,'accept',102),'invalid')
        self.assertIsNotNone(self.db.card_instance(-1,3,c['id']))
        self.assertIsNotNone(self.db.card_instance(-1,2,a['id']))

    def test_trade_expires_and_restricts_cancel(self):
        a=self.draw(1);b=self.draw(2);nonce=self.db.create_card_trade(-1,1,2,a['id'],b['id'],100)
        with self.assertRaises(ValueError):self.db.resolve_card_trade(nonce,-1,2,'cancel',101)
        self.assertEqual(self.db.resolve_card_trade(nonce,-1,2,'accept',700),'expired')
        self.assertIsNotNone(self.db.card_instance(-1,1,a['id']))
        self.assertIsNotNone(self.db.card_instance(-1,2,b['id']))

    async def test_trade_callback_and_message_display(self):
        a=self.draw(1);b=self.draw(2)
        target=SimpleNamespace(id=2,is_bot=False,full_name='Pirate 2')
        u=self.update('/trade',reply=SimpleNamespace(from_user=target))
        await self.z.cards(u,SimpleNamespace(args=[str(a['id']),str(b['id'])]))
        nonce=self.db.db.execute('SELECT id FROM card_trades').fetchone()[0]
        q=SimpleNamespace(data=f'ct:{nonce}:accept',from_user=target,answer=AsyncMock(),edit_message_text=AsyncMock(),message=u.effective_message)
        await self.z.callbacks(SimpleNamespace(callback_query=q,effective_chat=u.effective_chat),SimpleNamespace())
        self.assertIsNotNone(self.db.card_instance(-1,2,a['id']))
        self.assertIn('accepted',q.answer.await_args.args[0])

    async def test_draw_saves_card_when_photo_fails(self):
        u=self.update('/draw free');u.effective_message.reply_photo.side_effect=BadRequest('Bad photo')
        async def fallback(message,row,title):
            await self.z.reply(message,'Photo unavailable; card saved')
        with patch.object(self.z,'send_card',new=fallback):
            await self.z.cards(u,SimpleNamespace(args=['free']))
        self.assertEqual(len(self.db.card_collection(-1,1)),1)
        self.assertIn('saved',u.effective_message.reply_text.await_args.args[0])

    async def test_real_image_conversion_and_fallback(self):
        card=self.draw();u=self.update('/card')
        image=io.BytesIO();Image.new('RGB',(10,10),'red').save(image,format='WEBP');raw=image.getvalue()
        class Response:
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            def raise_for_status(self):pass
            async def aiter_bytes(self):yield raw
        class Client:
            def __init__(self,*args,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            def stream(self,*args,**kwargs):return Response()
        with patch('httpx.AsyncClient',Client):
            await self.z.send_card(u.effective_message,card,'Your card')
        photo=u.effective_message.reply_photo.await_args.kwargs['photo']
        self.assertEqual(Image.open(photo).format,'JPEG')
        u.effective_message.reply_photo.side_effect=BadRequest('bad photo')
        with patch('httpx.AsyncClient',Client):
            await self.z.send_card(u.effective_message,card,'Your card')
        self.assertIn('Portrait unavailable',u.effective_message.reply_text.await_args.args[0])
        self.assertEqual(len(self.db.card_collection(-1,1)),1)

    async def test_refresh_rejects_non_owner_without_network(self):
        u=self.update('/refreshcards',uid=2,chat=2,chat_type='private')
        with patch('httpx.AsyncClient') as client:
            await self.z.cards(u,SimpleNamespace(args=[]))
            client.assert_not_called()
        self.assertIn('Only the bot owner',u.effective_message.reply_text.await_args.args[0])

    async def test_refresh_network_failure_retains_catalogue(self):
        import httpx
        class Client:
            def __init__(self,*args,**kwargs):pass
            async def __aenter__(self):return self
            async def __aexit__(self,*args):pass
            async def get(self,*args,**kwargs):raise httpx.ConnectError('offline')
        u=self.update('/refreshcards',uid=1,chat=1,chat_type='private')
        with patch('httpx.AsyncClient',Client):
            await self.z.cards(u,SimpleNamespace(args=[]))
        self.assertIn('previous data remains intact',u.effective_message.reply_text.await_args.args[0])
        self.assertEqual(self.db.db.execute('SELECT count(*) FROM card_catalog WHERE active=1').fetchone()[0],1434)

    def test_trade_decline_preserves_card_ownership_and_limited_offers(self):
        a=self.draw(1);b=self.draw(2)
        ids=[self.db.create_card_trade(-1,1,2,a['id'],b['id'],100) for _ in range(5)]
        with self.assertRaises(ValueError):self.db.create_card_trade(-1,1,2,a['id'],b['id'],100)
        self.assertEqual(self.db.resolve_card_trade(ids[0],-1,2,'decline',101),'decline')
        self.assertIsNotNone(self.db.card_instance(-1,1,a['id']))
        self.assertIsNotNone(self.db.card_instance(-1,2,b['id']))

    def test_help_and_source_fields(self):
        helptext=self.z.guide('games')+'\n'+self.z.guide('owner')
        for cmd in ('cardboxes','draw','collection','card','cardsearch','character','trade','cardtrades','refreshcards'):
            self.assertIn('/'+cmd,helptext)
        for row in self.db.card_search('Luffy'):
            self.assertTrue(self.db.card_details(row['id'])['record'])

if __name__=='__main__':unittest.main()
