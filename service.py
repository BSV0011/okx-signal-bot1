import asyncio,os,time,json,logging
from datetime import datetime,timezone
import aiohttp
from okx import ticks,Q,fresh,utc
from marketview import chart,caption,fmt,analyze,LABEL
from journal import database,outcome,report

class TgError(Exception):
    def __init__(self,code):self.code=code

class Service:
    def __init__(self,e,status):
        self.e=e;self.status=status;self.db=database('signals.sqlite3');self.admin=int(os.environ['CHAT_ID']);self.base='https://api.telegram.org/bot'+os.environ['BOT_TOKEN']+'/';self.allowed={int(x.strip()) for x in os.getenv('ALLOWED_IDS','').split(',') if x.strip()}|{self.admin};self.images=set();self.tasks=set();self.limit=int(os.getenv('IMAGE_DAILY_LIMIT','5'))
    def allowed_user(self,u):return u in self.allowed
    def spawn(self,coro):
        t=asyncio.create_task(coro);self.tasks.add(t);t.add_done_callback(self.tasks.discard)
    async def tg(self,method,photo=None,**kw):
        for attempt in range(2):
            if photo is not None:
                f=aiohttp.FormData();f.add_field('photo',photo,filename='chart.png',content_type='image/png');
                for k,v in kw.items():f.add_field(k,json.dumps(v,ensure_ascii=False) if not isinstance(v,str) else v)
                data={'data':f}
            else:data={'json':kw}
            async with self.e.s.post(self.base+method,**data) as r:j=await r.json()
            if j.get('ok'):return j['result']
            if method.startswith('edit') and 'message is not modified' in j.get('description',''):return
            if j.get('error_code')==429 and not attempt:await asyncio.sleep(max(1,j.get('parameters',{}).get('retry_after',2)));continue
            raise TgError(j.get('error_code'))
    def menu(self,u):return {'keyboard':[['📈 Сигнал','📡 Статус'],['🔔 Рассылка','🔕 Пауза']]+([['📊 Отчёт']] if u==self.admin else []),'resize_keyboard':True}
    def keys(self,sid,follow):return {'inline_keyboard':[[{'text':'🔄 Проверить актуальность','callback_data':f'check:{sid}'}],[{'text':'🔕 Не следить' if follow else '🔔 Следить за сигналом','callback_data':f'watch:{sid}'}]]}
    async def msg(self,u,text,**kw):return await self.tg('sendMessage',chat_id=u,text=text,**kw)
    def gate(self):
        e=self.e;n=time.time();return e.ready and e.tbar==ticks(n)-Q and n-e.snap<=180 and n-e.last_ws<=35 and e.news=='' and n-e.news_at<=240
    async def verify(self,v):
        if not self.gate() or time.time()>=v['until']:return None
        k=(await self.e.api('market/candles',instId=v['s'],bar='15m',limit=1))[0];t=(await self.e.api('market/ticker',instId=v['s']))[0];px=float(t['last']);ts=int(t['ts'])/1000;n=time.time()
        if self.gate() and v['at']<=ts and -1<=n-ts<=10 and fresh(v,k,n) and v['lo']<=px<=v['hi']:return px,ts
    async def publish(self):
        while True:
            try:
                if self.gate():
                    for candidate in list(self.e.cache[:25]):
                        users=[r[0] for r in self.db.execute('SELECT id FROM users WHERE push=1') if self.allowed_user(r[0])];
                        if not users:break
                        v=dict(candidate); row=self.db.execute('SELECT * FROM signals WHERE symbol=? AND bar=?',(v['s'],v['at'])).fetchone()
                        if row:
                            if row['state']!='open':continue
                            users=[u for u in users if not self.db.execute('SELECT 1 FROM cards WHERE sid=? AND uid=?',(row['id'],u)).fetchone()];v=json.loads(row['data'])
                        if not users:continue
                        rows=await self.e.api('market/candles',instId=v['s'],bar='15m',limit=32); img=None
                        for u in users:
                            check=await self.verify(v)
                            if not check:break
                            if not row:
                                v.update(entry=check[0],stamp=check[1]);cursor=int(v['stamp']//60)*60
                                # Record only upon first successful publication below.
                                sid=self.db.execute('SELECT coalesce(max(id),0)+1 FROM signals').fetchone()[0]
                            else:sid=row['id']
                            if img is None:img=chart(v,rows)
                            if row and self.db.execute('SELECT state FROM signals WHERE id=?',(sid,)).fetchone()[0]!='open':break
                            try:m=await self.tg('sendPhoto',photo=img,chat_id=u,caption=caption(v,'open',None),reply_markup=self.keys(sid,False))
                            except TgError as ex:
                                if ex.code==403:self.db.execute('UPDATE users SET push=0 WHERE id=?',(u,));continue
                                raise
                            if not row:
                                self.db.execute('INSERT INTO signals(id,symbol,bar,created,data,cursor) VALUES(?,?,?,?,?,?)',(sid,v['s'],v['at'],time.time(),json.dumps(v),cursor));row=self.db.execute('SELECT * FROM signals WHERE id=?',(sid,)).fetchone()
                            self.db.execute('INSERT OR IGNORE INTO cards(sid,uid,mid) VALUES(?,?,?)',(sid,u,m['message_id']))
            except Exception as ex:logging.warning('Publisher: %s',type(ex).__name__)
            await asyncio.sleep(12)
    async def settle(self,row):
        v=json.loads(row['data']);cur=row['cursor'];now=time.time();
        if cur+62>now:return
        # Walk contiguous confirmed 1m bars, including outages. Oldest window first.
        end=min(int(now//60)*60,cur+60*90);path='market/candles' if now-cur<95*60 else 'market/history-candles';rows=await self.e.api(path,instId=v['s'],bar='1m',after=str(end*1000),limit='100');bars=sorted((k for k in rows if k[8]=='1' and cur<=int(k[0])//1000<end),key=lambda k:int(k[0]));state=None;ended=None
        for k in bars:
            t=int(k[0])//1000
            if t!=cur:state='unknown';ended=cur;break
            state=outcome(v,float(k[3]),float(k[2]));cur+=60
            if state:
                # High/low of the first minute can precede publication. Never guess.
                if t<=v['stamp']<cur and v['stamp']!=t:state='unknown'
                ended=cur;break
        if not bars and now-cur>86400:state='unknown';ended=cur
        self.db.execute('UPDATE signals SET cursor=?,state=?,ended=? WHERE id=?',(cur,state or 'open',ended,row['id']))
    async def monitor(self):
        while True:
            for row in list(self.db.execute("SELECT * FROM signals WHERE state='open' ORDER BY cursor")):
                try:await self.settle(row)
                except Exception as ex:logging.warning('Monitor: %s',type(ex).__name__)
            await asyncio.sleep(8)
    async def updates(self):
        while True:
            for r in list(self.db.execute("SELECT c.*,s.data,s.ended,s.state FROM cards c JOIN signals s ON s.id=c.sid WHERE s.state!='open' AND (shown!=state OR (follow=1 AND notified=0))")):
                u=r['uid'];sid=r['sid'];v=json.loads(r['data']);state=r['state'];w=' WHERE sid=? AND uid=?';db=self.db
                if not self.allowed_user(u):continue
                try:
                    if r['shown']!=state:
                        try:await self.tg('editMessageCaption',chat_id=u,message_id=r['mid'],caption=caption(v,state,r['ended']),reply_markup={'inline_keyboard':[]})
                        except TgError as ex:
                            if ex.code not in (400,403):raise
                        db.execute('UPDATE cards SET shown=?'+w,(state,sid,u))
                    if r['follow'] and not r['notified']:
                        try:await self.msg(u,LABEL[state]+' · '+v['s'].removesuffix('-SWAP')+' · '+utc(r['ended']))
                        except TgError as ex:
                            if ex.code!=403:raise
                        db.execute('UPDATE cards SET notified=1'+w,(sid,u))
                except Exception as ex:logging.warning('Delivery: %s',type(ex).__name__)
            await asyncio.sleep(5)
    async def photo(self,u,f):
        try:
            meta=await self.tg('getFile',file_id=f['file_id']);url=self.base.replace('/bot','/file/bot')+meta['file_path'];
            async with self.e.s.get(url) as r:
                r.raise_for_status();raw=bytearray()
                async for chunk in r.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw)>6_000_000:raise ValueError('Максимум 6 МБ.')
            img,text=await analyze(self.e.s,raw)
            if img:await self.tg('sendPhoto',photo=img,chat_id=u,caption=text)
            else:await self.msg(u,text)
        except Exception as ex:
            logging.warning('Image: %s',type(ex).__name__);await self.msg(u,'Не удалось разобрать снимок. Проверьте формат, шкалу цен и доступность Gemini.')
        finally:self.images.discard(u)
    async def handle(self,update):
        cb=update.get('callback_query');m=cb.get('message',{}) if cb else update.get('message',{});chat=m.get('chat',{});u=chat.get('id');
        if chat.get('type')!='private' or (cb or m).get('from',{}).get('id')!=u:return
        if cb:await self.tg('answerCallbackQuery',callback_query_id=cb['id'])
        if not self.allowed_user(u):
            if m.get('text','').startswith('/start'):await self.msg(u,f'Доступ по приглашению. Ваш Telegram ID: {u}. Передайте его администратору.')
            return
        self.db.execute('INSERT OR IGNORE INTO users(id) VALUES(?)',(u,)); cmd=cb['data'] if cb else m.get('text','').strip()
        if cmd=='/demo' and u==self.admin:
            now=time.time();v=dict(s='DEMO-USDT-SWAP',entry=100,side=1,ratio=4,oi=-.01,lo=99,hi=101,sl=98,tp1=104,stamp=now,until=now+900);rows=[[i,99+i*.03,100+i*.03,98+i*.03,99.6+i*.03] for i in range(24)]
            await self.tg('sendPhoto',photo=chart(v,rows),chat_id=u,caption='🧪 ДЕМО · условные данные, не сигнал\n'+caption(v,'open',None));return
        if cmd=='📊 Отчёт' or cmd=='/report':
            if u==self.admin:await self.msg(u,'📊 Выберите период:',reply_markup={'inline_keyboard':[[{'text':f'{n} дней','callback_data':f'report:{n}'} for n in (7,14,30)]]});
            return
        if cb and cmd.startswith('report:'):
            if u==self.admin and cmd[7:] in ('7','14','30'):await self.msg(u,report(self.db,int(cmd[7:]),time.time()));
            return
        if cb and ':' in cmd:
            act,num=cmd.split(':',1)
            if not num.isdigit():return
            row=self.db.execute('SELECT c.*,s.data,s.state FROM cards c JOIN signals s ON c.sid=s.id WHERE sid=? AND uid=?',(int(num),u)).fetchone()
            if not row:return
            v=json.loads(row['data']); state=row['state']
            if state!='open':await self.msg(u,LABEL[state]);return
            if act=='watch':
                on=1-row['follow'];self.db.execute('UPDATE cards SET follow=? WHERE uid=? AND sid=?',(on,u,num));await self.tg('editMessageReplyMarkup',chat_id=u,message_id=row['mid'],reply_markup=self.keys(num,on));return
            if act=='check':
                if time.time()>=v['until']:await self.msg(u,'⚪ Окно нового входа закрыто. Исход уже открытого сценария отслеживается.');return
                try:q=await self.verify(v)
                except Exception:q=None
                await self.msg(u,('🟢 Вход актуален · '+fmt(q[0])+' · '+utc(q[1])) if q else '🟡 Вход не подтверждён: цена, условия стратегии или свежесть данных не прошли проверку.');return
        if cmd in ('📡 Статус','/status'):await self.msg(u,self.status(self.e));return
        if cmd in ('🔔 Рассылка','🔕 Пауза','/stop'):
            on=cmd=='🔔 Рассылка';self.db.execute('UPDATE users SET push=? WHERE id=?',(int(on),u));await self.msg(u,'Новые карточки включены.' if on else 'Новые карточки выключены. Подписки на открытые сделки сохраняются.');return
        if cmd in ('📈 Сигнал','Сигнал','/signal'):
            freshcards=[]
            for r in self.db.execute("SELECT * FROM signals WHERE state='open' AND bar=? ORDER BY created DESC LIMIT 5",(ticks(time.time()),)).fetchall():
                v=json.loads(r['data']);
                if await self.verify(v):freshcards.append((r,v))
            if not freshcards:await self.msg(u,'Сейчас нет подтверждённых опубликованных входов. Автопроверка продолжится.');return
            for r,v in freshcards:
                old=self.db.execute('SELECT mid FROM cards WHERE uid=? AND sid=?',(u,r['id'])).fetchone();
                if old:await self.msg(u,'Карточка сигнала выше. Проверьте актуальность перед входом.',reply_parameters={'message_id':old[0],'allow_sending_without_reply':True});continue
                bars=await self.e.api('market/candles',instId=v['s'],bar='15m',limit=32)
                if not await self.verify(v):continue
                m2=await self.tg('sendPhoto',photo=chart(v,bars),chat_id=u,caption=caption(v,'open',None),reply_markup=self.keys(r['id'],False));self.db.execute('INSERT OR IGNORE INTO cards(sid,uid,mid) VALUES(?,?,?)',(r['id'],u,m2['message_id']))
            return
        if cmd in ('/consent','/revoke'):
            self.db.execute('UPDATE users SET consent=? WHERE id=?',(int(cmd=='/consent'),u));await self.msg(u,'Разрешение на передачу будущих снимков в Gemini '+('дано.' if cmd=='/consent' else 'отозвано.'));return
        if 'photo' in m or 'document' in m:
            f=m['photo'][-1] if 'photo' in m else m['document'];usr=self.db.execute('SELECT * FROM users WHERE id=?',(u,)).fetchone();day=datetime.now(timezone.utc).date().isoformat()
            if not os.getenv('GEMINI_API_KEY') or not os.getenv('GEMINI_MODEL'):await self.msg(u,'Разбор снимков пока не подключён.');return
            if not usr['consent']:await self.msg(u,'Снимок будет отправлен Google Gemini. Обрежьте баланс и личные данные. Для согласия: /consent, затем пришлите снимок снова. Отзыв: /revoke.');return
            if u in self.images or len(self.images)>=2:await self.msg(u,'Идёт обработка, попробуйте позже.');return
            if f.get('file_size',0)>6_000_000 or ('document' in m and f.get('mime_type') not in ('image/png','image/jpeg','image/webp')):await self.msg(u,'Пришлите JPG, PNG или WebP до 6 МБ.');return
            used=usr['used'] if day==usr['quota_day'] else 0
            if used>=self.limit:await self.msg(u,'Лимит разборов на сегодня исчерпан.');return
            self.db.execute('UPDATE users SET quota_day=?,used=? WHERE id=?',(day,used+1,u));self.images.add(u);self.spawn(self.photo(u,f));return
        await self.msg(u,'Сигналы приходят автоматически. Для разбора пришлите скриншот без личных данных. /stop — отключить новые сигналы.',reply_markup=self.menu(u))
    async def poll(self):
        off=0
        while True:
            try:
                for up in await self.tg('getUpdates',offset=off,timeout=10,allowed_updates=['message','callback_query']):
                    off=up['update_id']+1
                    try:await self.handle(up)
                    except Exception as ex:logging.warning('Command failed: %s',type(ex).__name__)
            except Exception as ex:logging.warning('Polling: %s',type(ex).__name__);await asyncio.sleep(4)
    async def run(self):await asyncio.gather(self.poll(),self.publish(),self.monitor(),self.updates())
