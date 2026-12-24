import asyncio, os, sys, time, logging, json, tempfile
from pathlib import Path
import aiohttp
from okx import Engine,WS,Q,ticks,utc,fresh

def card(v):
    return (f"{'🟢 LONG' if v['side']==1 else '🔴 SHORT'} · OKX · {v['s']} · 15m\nВход: {v['lo']:.10g}–{v['hi']:.10g}\nSL: {v['sl']:.10g} | TP1: {v['tp1']:.10g} | TP2: {v['tp2']:.10g}\nВозврат уровня {v['level']:.10g} и ретест. Ликвидации {v['ratio']:.1f}×, OI {v['oi']:+.2%}.\nДо {utc(v['until'])}; только внутри зоны, до касания SL/TP1.")

def status(e):
    now=time.time();age=lambda t:f'{int(now-t)} с назад' if t else 'нет';return f'OKX · контрактов: {len(e.univ)}\nСвязь с потоком: {age(e.last_ws)}; последнее событие ликвидации: {age(e.last_event)}\nRSS: '+('недоступна' if e.news is None else 'новостная пауза' if e.news else 'проверена')+f'\nПоследний расчёт: {age(e.snap)}\n'+e.note
async def signal(e):
    def issue():
        if time.time()-e.last_ws>35:return 'Поток OKX недоступен или устарел.'
        if not e.ready or e.tbar!=ticks(time.time())-Q:return e.note+' Расчёт ещё не готов.'
        if time.time()-e.snap>180:return 'Расчёт устарел.'
        if e.news is None or time.time()-e.news_at>240:return 'Нет свежей проверки RSS.'
        if e.news:return 'Новостная пауза: '+e.news[:160]
    reason=issue()
    if reason:return 'Сигнал не выдаётся. '+reason
    result=[];bad=e.errors
    for v in list(e.cache):
        try:
            tick=(await e.api('market/ticker',instId=v['s']))[0];now=time.time();px=float(tick['last']);stamp=int(tick['ts'])/1000
            if not -1<=now-stamp<=10:bad+=1;continue
            if not v['lo']<=px<=v['hi']:continue
            k=(await e.api('market/candles',instId=v['s'],bar='15m',limit=1))[0]
            if fresh(v,k,time.time()):result.append((v,stamp))
        except Exception:bad+=1
        if len(result)>=5:break
    reason=issue()
    if reason:return 'Сигнал не выдаётся. '+reason
    now=time.time();valid=[v for v,stamp in result if now-stamp<=12 and now<v['until']];return '\n\n'.join([f'OKX · {utc(now)} · входов: {len(valid)}/5\nОшибки/устаревшие данные: {bad}. Цели без комиссий.']+[card(v) for v in valid])
async def telegram(e):
    token=os.environ['BOT_TOKEN'];owner=int(os.environ['CHAT_ID']);off=0;job=None
    async def tg(method,**data):
        async with e.s.post('https://api.telegram.org/bot'+token+'/'+method,json=data) as r:
            j=await r.json();
            if not j.get('ok'):raise RuntimeError('Telegram '+str(r.status))
            return j['result']
    async def report():
        try:await tg('sendMessage',chat_id=owner,text=await signal(e))
        except Exception as ex:logging.warning('Telegram report %s',type(ex).__name__)
    while True:
        try:
            for u in await tg('getUpdates',offset=off,timeout=10):
                off=u['update_id']+1;m=u.get('message',{});
                if m.get('chat',{}).get('id')!=owner:continue
                cmd=m.get('text','').lower().strip()
                if cmd in ('сигнал','/signal') and not(job and not job.done()):job=asyncio.create_task(report());continue
                text='Расчёт уже идёт.' if cmd in ('сигнал','/signal') else status(e) if cmd=='/status' else 'OKX · Нажмите «Сигнал» для поиска до пяти входов. /status — данные и готовность.'
                await tg('sendMessage',chat_id=owner,text=text,reply_markup={'keyboard':[[{'text':'Сигнал'}]],'resize_keyboard':True})
        except Exception as ex:logging.warning('Telegram polling: %s',str(ex) if type(ex)==RuntimeError else type(ex).__name__);await asyncio.sleep(4)
async def diagnose(e):
    failed=False
    for name,fn in [('instruments',e.instruments),('candles',lambda:e.api('market/candles',instId='BTC-USDT-SWAP',bar='15m',limit=3)),('OI history',lambda:e.api('rubik/stat/contracts/open-interest-history',instId='BTC-USDT-SWAP',period='5m',limit=3)),('RSS',e.rss)]:
        try:
            data=await fn();print(name,'OK',len(e.univ) if name=='instruments' else ('news pause' if data else 'clear') if name=='RSS' else f'{len(data)} rows',flush=True)
        except Exception as ex:print(name,'FAIL',type(ex).__name__,flush=True);failed=True
    async def watch():
        async with e.s.ws_connect(WS) as ws:
            await ws.send_json({'op':'subscribe','args':[{'channel':'liquidation-orders','instType':'SWAP'}]})
            async for m in ws:
                if m.type!=aiohttp.WSMsgType.TEXT:break
                j=json.loads(m.data)
                if j.get('event')=='error':raise ValueError('subscribe error')
                if j.get('event')=='subscribe':print('WS subscribed',flush=True)
                for g in j.get('data',[]):
                    if g['instId'] in e.univ and any(x.get('posSide') in ('long','short') for x in g['details']):print('WS liquidation received:',g['instId'],flush=True);return
            raise ConnectionError()
    try:await asyncio.wait_for(watch(),25)
    except asyncio.TimeoutError:print('WS: no relevant event in 25s; delivery unconfirmed');failed=True
    except Exception as ex:print('WS FAIL',type(ex).__name__);failed=True
    return int(failed)
async def main():
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20),trust_env=True) as s:
        diag='--doctor' in sys.argv;e=Engine(s,':memory:' if diag else 'okx.sqlite3')
        if diag:return await diagnose(e)
        if not os.getenv('BOT_TOKEN') or not os.getenv('CHAT_ID','').isdigit():raise SystemExit('Set BOT_TOKEN and numeric private CHAT_ID (see README.md)')
        await asyncio.gather(e.stream(),e.newsloop(),e.scanner(),telegram(e))
if __name__=='__main__':raise SystemExit(asyncio.run(main()))
