from getpass import getpass
import json, urllib.request, urllib.error, urllib.parse, os
from pathlib import Path
p=Path.home()/'.config/okx-signal/bot.env'
if p.exists():raise SystemExit('bot.env already exists; edit it locally or move it before rerunning.')
t=getpass('Токен BotFather: ').strip()
import re
if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',t):raise SystemExit('Некорректный формат токена')
def api(method,**kw):
    try:
        with urllib.request.urlopen('https://api.telegram.org/bot'+t+'/'+method,urllib.parse.urlencode(kw).encode(),timeout=15) as r:return json.load(r)['result']
    except Exception as e:raise SystemExit(f'Telegram: {type(e).__name__}, HTTP {getattr(e,"code","?")}.') from None
print('@'+api('getMe')['username'])
if api('getWebhookInfo').get('url'):raise SystemExit('Сначала отключите webhook вашей старой интеграции.')
chats={}
for u in api('getUpdates'):
    c=u.get('message',{}).get('chat',{})
    if c.get('type')=='private':chats[c['id']]=c.get('first_name','')
if not chats:raise SystemExit('Напишите /start боту и повторите; старая копия должна быть остановлена.')
print(chats);cid=int(input('Ваш числовой CHAT_ID из списка: '))
if cid not in chats:raise SystemExit('Неверный ID')
api('sendMessage',chat_id=cid,text='Тест установки OKX-бота: доставка работает.')
p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:f.write(f"BOT_TOKEN='{t}'\nCHAT_ID='{cid}'\nNEWS_RSS='https://www.coindesk.com/arc/outboundfeeds/rss/'\nSCAN_EXCLUDE='ZEC-USDT-SWAP'\n")
print('Сохранено:',p)
