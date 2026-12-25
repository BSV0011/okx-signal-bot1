import asyncio, os, sys, time, logging, json, tempfile
from pathlib import Path
import aiohttp
from service import Service
from okx import Engine,WS,Q,ticks,utc,fresh

def status(e):
    now=time.time();age=lambda t:f'{int(now-t)} с назад' if t else 'нет';return f'OKX · контрактов: {len(e.univ)}\nСвязь с потоком: {age(e.last_ws)}; последнее событие ликвидации: {age(e.last_event)}\nRSS: '+('недоступна' if e.news is None else 'новостная пауза' if e.news else 'проверена')+f'\nПоследний расчёт: {age(e.snap)}\n'+e.note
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
        await asyncio.gather(e.stream(),e.newsloop(),e.scanner(),Service(e,status).run())
if __name__=='__main__':raise SystemExit(asyncio.run(main()))
