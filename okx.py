import asyncio, json, os, sqlite3, time, logging, math
from collections import Counter
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET
from datetime import datetime, timezone
import aiohttp
from strategy import Q, detect, retest

ROOT='https://www.okx.com'; WS='wss://ws.okx.com/ws/v5/public'; RSS=os.environ.get('NEWS_RSS','https://www.coindesk.com/arc/outboundfeeds/rss/')
TERMS=[x.strip().lower() for x in os.getenv('NEWS_TERMS','delist,hack,exploit,insolvency,trading suspension,rate decision').split(',') if x.strip()]; EX=set(os.getenv('SCAN_EXCLUDE','ZEC-USDT-SWAP').upper().split(',')); utc=lambda t:datetime.fromtimestamp(t,timezone.utc).strftime('%d.%m %H:%M UTC')

# Match words, not substrings. Security words also require incident context.
import re
_SECURITY = {
    'hack': r'hack(?:s|ed|ing|er|ers)?',
    'exploit': r'exploit(?:s|ed|ing)?',
}
_EVENT = re.compile(r"\b(?:hacked|exploited|stolen|drained|breached|suffers?|confirms?|reports?|investigat(?:es|ing)|steals?|stole|loses?|lost|halts?|suspends?)\b|[$€£]\s*\d", re.I)

def news_match(title, terms):
    for term in terms:
        term = term.strip().casefold()
        if not term: continue
        if term in _SECURITY:
            if re.search(r'\b'+_SECURITY[term]+r'\b', title, re.I) and _EVENT.search(title): return True
        else:
            pattern = {'delist':r'delist(?:s|ed|ing|ings)?'}.get(term, re.escape(term))
            if re.search(r'(?<!\w)'+pattern+r'(?!\w)', title, re.I): return True
    return False

def symbols(rows):return {x['instId']:x for x in rows if x['state']=='live' and x['ctType']=='linear' and x['settleCcy']=='USDT' and x['instId'].endswith('-USDT-SWAP') and x['instId'] not in EX and x.get('instCategory','1')=='1'}

def ticks(now):return int(now)//Q*Q

def insert_coverage(db,a,b):
    # Adjacent receipts only. Never bridge separate sessions or a stalled loop.
    if not 0<b-a<=45:return
    for t in range(ticks(a),ticks(b)+1,Q):
        n=min(b,t+Q)-max(a,t)
        if n>0:db.execute('insert into cover values(?,?) on conflict(t) do update set n=min(900,n+excluded.n)',(t,n))

def eligible(coverage,z):
    # At least 94/96 nearly complete baseline bars; sweep bucket practically complete.
    return coverage.get(z,0)>=899 and sum(coverage.get(i,0)>=895 for i in range(z-96*Q,z,Q))>=94

def hist_for(rows,coverage,z):return [rows.get(i,(0,0)) for i in range(z-96*Q,z,Q) if coverage.get(i,0)>=895]

def fresh(v,k,now):
    return int(k[0])//1000==v['at'] and now<v['until'] and v['lo']<=float(k[4])<=v['hi'] and ((float(k[3])>v['sl'] and float(k[2])<v['tp1']) if v['side']==1 else (float(k[2])<v['sl'] and float(k[3])>v['tp1']))

class Engine:
 def __init__(self,s,path):
    self.s=s;self.d=sqlite3.connect(path);self.d.executescript('pragma journal_mode=WAL; create table if not exists cover(t integer primary key,n real);create table if not exists liq(s text,t int,b real,a real,primary key(s,t));');self.univ={};self.last_ws=0;self.last_event=0;self.news_at=0;self.news=None;self.cache=[];self.snap=0;self.errors=0;self.tbar=0;self.ready=False;self.note='Запуск';self.lock=asyncio.Lock();self.lastcall=0;self.daily={}
 async def api(self,path,**p):
    async with self.lock:
        await asyncio.sleep(max(0,.23-(time.monotonic()-self.lastcall)));self.lastcall=time.monotonic()
    async with self.s.get(ROOT+'/api/v5/'+path,params=p) as r:
        if r.status==429:raise RuntimeError('rate limit')
        r.raise_for_status();j=await r.json()
        if j['code']!='0':raise ValueError(j['code'])
        return j['data']
 async def instruments(self):
    m=symbols(await self.api('public/instruments',instType='SWAP'))
    if not m:raise ValueError('empty instrument list')
    self.univ=m
 async def rss(self):
    if not RSS.startswith('https://'):raise ValueError('RSS must use HTTPS')
    async with self.s.get(RSS) as r:
        r.raise_for_status();raw=await r.content.read(2500001)
        # StreamReader.read need not return the entire document in one call.
        while len(raw)<2500001:
            more=await r.content.read(2500001-len(raw))
            if not more:break
            raw+=more
    if len(raw)>2500000:raise ValueError('RSS too large')
    items=[];now=time.time()
    for i in ET.fromstring(raw).findall('.//item'):
        try:t=parsedate_to_datetime(i.findtext('pubDate','')).timestamp()
        except (ValueError,TypeError,OverflowError):continue
        if t<=now+60:items.append((t,i.findtext('title','')))
    if not items or now-max(t for t,_ in items)>86400:raise ValueError('stale RSS')
    return next((h for t,h in items if now-21600<=t<=now and news_match(h, TERMS)),'')
 async def newsloop(self):
    while True:
        try:self.news=await self.rss();self.news_at=time.time()
        except Exception as e:self.news=None;logging.warning('RSS %s',type(e).__name__)
        await asyncio.sleep(120)
 async def stream(self):
    while True:
        try:
            if not self.univ:await self.instruments()
            async with self.s.ws_connect(WS) as ws:
                await ws.send_json({'op':'subscribe','args':[{'channel':'liquidation-orders','instType':'SWAP'}]});prev=None;ping=False
                while True:
                    try:m=await ws.receive(timeout=10)
                    except asyncio.TimeoutError:
                        if ping:raise TimeoutError('pong')
                        await ws.send_str('ping');ping=True;continue
                    if m.type!=aiohttp.WSMsgType.TEXT:raise ConnectionError('closed')
                    now=time.time();j={} if m.data=='pong' else json.loads(m.data);ping=False
                    if j.get('event')=='error':raise ValueError('subscription rejected')
                    if j.get('event')=='subscribe':prev=now
                    if prev is None:continue
                    with self.d:
                        insert_coverage(self.d,prev,now)
                        for group in j.get('data',[]):
                            s=group['instId'];meta=self.univ.get(s)
                            if not meta:continue
                            for x in group['details']:
                                side=x.get('posSide');t=int(x['ts'])/1000
                                if side not in ('long','short') or abs(now-t)>120:continue
                                vol=float(x['sz'])*float(meta['ctVal'])*float(meta.get('ctMult') or 1)*float(x['bkPx']);b=vol if side=='long' else 0
                                self.d.execute('insert into liq values(?,?,?,?) on conflict(s,t) do update set b=b+excluded.b,a=a+excluded.a',(s,ticks(t),b,vol-b));self.last_event=now
                    prev=now;self.last_ws=now
        except Exception as e:logging.warning('OKX WS: %s',type(e).__name__)
        finally:self.last_ws=0
        await asyncio.sleep(3)
 async def candidate(self,s,zs,h,cover,t):
    raw=sorted(await self.api('market/candles',instId=s,bar='15m',limit=32),key=lambda k:int(k[0]));bars=[(int(k[0])//1000,*map(float,k[1:5])) for k in raw if k[8]=='1'];live=raw[-1]
    if len(bars)<20 or bars[-1][0]!=t or any(b[0]-a[0]!=Q for a,b in zip(bars,bars[1:])):raise ValueError('missing bars')
    key=(s,t//86400);days=self.daily.get(key)
    if days is None:days=await self.api('market/candles',instId=s,bar='1Dutc',limit=4);self.daily[key]=days
    oi=None
    for z in zs:
        i=next(i for i,b in enumerate(bars) if b[0]==z);b=bars[i];day=next((k for k in days if int(k[0])//1000==z//86400*86400-86400 and k[8]=='1'),None)
        if not day:continue
        low,high=float(day[3]),float(day[2]);
        if not(b[3]<low<b[4] or b[2]>high>b[4]):continue
        if oi is None:oi={int(k[0])//1000:float(k[1]) for k in await self.api('rubik/stat/contracts/open-interest-history',instId=s,period='5m',limit=24)}
        v=detect(bars[:i+1],low,high,oi[z+Q]/oi[z]-1,h.get(z,(0,0)),hist_for(h,cover,z))
        if not v:continue
        for b in bars[i+1:]:
            state,p=retest(v,b,b[4],self.univ[s]['tickSz'])
            if state=='cancel':break
            if state=='active':
                if b[0]==t:
                    v.update(p,at=t+Q,until=t+2*Q,s=s)
                    # Keep even when current price is outside zone; revalidate on request.
                    return v
                break
    return None
 async def scan(self):
    t=ticks(time.time())-Q;self.ready=False;cover=dict(self.d.execute('select t,n from cover where t>=?',(t-99*Q,)));zs=[z for z in (t-Q,t-2*Q,t-3*Q) if eligible(cover,z)];self.note=f'История: {sum(n>=895 for i,n in cover.items() if t-96*Q<=i<t)}/96 базовых интервалов. При первом запуске нужен примерно день.'
    if not zs or time.time()-self.last_ws>35:return
    rows={}
    for s,i,b,a in self.d.execute('select s,t,b,a from liq where t>=?',(t-99*Q,)):rows.setdefault(s,{})[i]=(b,a)
    sem=asyncio.Semaphore(4)
    async def one(s,zz,h):
        async with sem:return await self.candidate(s,zz,h,cover,t)
    tasks=[]
    for s,h in rows.items():
        if s not in self.univ:continue
        zz=[]
        for z in zs:
            if z not in h:continue
            hist=hist_for(h,cover,z)
            if any(0<(base:=sum(x[j] for x in hist)/len(hist))<=h[z][j]/3 for j in (0,1)):zz.append(z)
        if zz:tasks.append(one(s,zz,h))
    result=await asyncio.gather(*tasks,return_exceptions=True);self.errors=sum(isinstance(v,Exception) for v in result);self.cache=sorted((v for v in result if isinstance(v,dict)),key=lambda v:(-v['ratio'],v['oi'],v['s']));self.snap=time.time();self.tbar=t;self.ready=True;self.note=f'Прошли фильтр ликвидаций: {len(tasks)}. Ошибки кандидатов: {self.errors}.'
 async def scanner(self):
    refreshed=0
    while True:
        try:
            if time.time()-refreshed>1800:
                await self.instruments();refreshed=time.time();self.daily.clear()
                with self.d:
                    for tab in ('cover','liq'):self.d.execute(f'delete from {tab} where t<?',(ticks(time.time())-3*86400,))
            await self.scan()
        except Exception as e:self.ready=False;self.note='Ошибка данных: '+type(e).__name__;logging.warning(self.note)
        await asyncio.sleep(45 if not self.ready or self.errors else min(90,max(5,ticks(time.time())+Q-time.time()+2)))
