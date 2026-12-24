from statistics import mean
from decimal import Decimal as D, ROUND_FLOOR, ROUND_CEILING

Q=900 # 15 min

def detect(bars,low,high,oi,liq,history):
    # bars: [open time in seconds, open, high, low, close]; last bar is closed
    t,o,h,l,c=bars[-1]
    if oi>=0 or (l<low and h>high): return
    side=1 if l<low<c else -1 if h>high>c else 0
    if not side:return
    ix=0 if side==1 else 1
    baseline=mean(x[ix] for x in history)
    if baseline<=0 or liq[ix]<3*baseline:return
    atr=mean(max(b[2]-b[3],abs(b[2]-a[4]),abs(b[3]-a[4])) for a,b in zip(bars[-16:-2],bars[-15:-1]))
    level=low if side==1 else high
    if atr<=0:return
    return dict(side=side,level=level,stop=l-.1*atr if side==1 else h+.1*atr,atr=atr,t=t,oi=oi,ratio=liq[ix]/baseline)

def price(x,tick,up):
    q=D(str(tick));return float((D(str(x))/q).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)*q)

def retest(s,b,last,tick):
    t,o,h,l,c=b; side=s['side'];level=s['level'];a=s['atr'];stop=price(s['stop'],tick,side<0)
    if t<=s['t']:return 'wait',None
    if t>s['t']+3*Q or (l<=stop if side==1 else h>=stop) or side*(c-level)<=0:return 'cancel',None
    if not (l<=level+.1*a if side==1 else h>=level-.1*a):return 'wait',None
    end=price(level+side*.25*a,tick,side<0);lo,hi=sorted((level,end));risk=side*(end-stop)
    if risk<=0 or not(lo<=last<=hi and lo<=c<=hi):return 'wait',None
    return 'active',dict(lo=lo,hi=hi,sl=stop,tp1=price(end+side*risk,tick,side==1),tp2=price(end+2*side*risk,tick,side==1))
