import sqlite3,time,json
from marketview import LABEL

def database(path):
    d=sqlite3.connect(path,isolation_level=None);d.row_factory=sqlite3.Row;d.executescript('''PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, push INTEGER DEFAULT 1, consent INTEGER DEFAULT 0, quota_day TEXT, used INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY, symbol TEXT, bar INTEGER, created REAL, data TEXT, state TEXT DEFAULT 'open', cursor INTEGER, ended REAL, UNIQUE(symbol,bar));
    CREATE TABLE IF NOT EXISTS cards(sid INTEGER, uid INTEGER, mid INTEGER, shown TEXT DEFAULT 'open', follow INTEGER DEFAULT 0, notified INTEGER DEFAULT 0, PRIMARY KEY(sid,uid));''');return d

def outcome(v,low,high):
    tp= high>=v['tp1'] if v['side']==1 else low<=v['tp1'];sl=low<=v['sl'] if v['side']==1 else high>=v['sl'];return 'unknown' if tp and sl else 'tp' if tp else 'sl' if sl else None

def report(d,days,now):
    counts=dict(d.execute('SELECT state,count(*) FROM signals WHERE created>=? GROUP BY state',(now-days*86400,)));n=lambda k:counts.get(k,0);resolved=n('tp')+n('sl'); win=f"{100*n('tp')/resolved:.1f}% ({n('tp')}/{resolved})" if resolved else 'пока нет завершённых сделок';return f"📊 Последние {days} дней · по дате публикации\nОпубликовано: {sum(counts.values())}\n🎯 Тейк: {n('tp')} · 🛑 Стоп: {n('sl')}\n🟢 Открыты: {n('open')} · ⚪ Не определён: {n('unknown')}\nБез входа: 0 (публикуем только внутри зоны)\nДоля тейков: {win}\nРасчётные исходы, не доходность клиентов."
