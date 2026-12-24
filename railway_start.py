import os,sys,subprocess
if os.getenv('MODE','check')=='check':
    sys.exit(subprocess.call([sys.executable,'/app/bot.py','--doctor']))
if os.getenv('MODE')!='live':sys.exit('Expected MODE=check or MODE=live')
path=os.getenv('RAILWAY_VOLUME_MOUNT_PATH')
if not path or not os.path.isdir(path):sys.exit('Attach a persistent Railway volume at /data before live mode')
os.chdir(path)
os.execv(sys.executable,[sys.executable,'/app/bot.py'])
