"""Strategy research lab: signals on 15m/1h bars, exits simulated on 1m bars."""
import json, numpy as np
from numba import njit

COST = 0.0014   # round trip: 0.05% taker + 0.02% slippage, each side

def load(sym):
    a = np.array(json.load(open(f"{sym}.json")), dtype=float)
    return a  # t,o,h,l,c,v

def agg(a, minutes):
    t = a[:,0].astype(np.int64); b = t // (minutes*60000)
    idx = np.flatnonzero(np.diff(b, prepend=b[0]-1))          # first 1m of each bucket
    o = a[idx,1]; c = a[np.r_[idx[1:]-1, len(a)-1],4]
    h = np.maximum.reduceat(a[:,2], idx); l = np.minimum.reduceat(a[:,3], idx); v = np.add.reduceat(a[:,5], idx)
    end1m = np.r_[idx[1:], len(a)]                               # 1m index where next bar starts (entry)
    return dict(t=t[idx], o=o, h=h, l=l, c=c, v=v, nxt=end1m)

@njit(cache=True)
def ema(x, n):
    k = 2.0/(n+1); out = np.empty_like(x); out[0] = x[0]
    for i in range(1, len(x)): out[i] = x[i]*k + out[i-1]*(1-k)
    return out

@njit(cache=True)
def rma(x, n):
    out = np.full_like(x, np.nan); s = 0.0
    for i in range(1, n+1): s += x[i]
    a = s/n; out[n] = a
    for i in range(n+1, len(x)): a = (a*(n-1)+x[i])/n; out[i] = a
    return out

def rsi(c, n):
    d = np.diff(c, prepend=c[0]); g = rma(np.maximum(d,0.), n); l = rma(np.maximum(-d,0.), n)
    return 100 - 100/(1 + g/np.where(l==0, 1e-12, l))

def atr(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    return rma(np.maximum(h-l, np.maximum(abs(h-pc), abs(l-pc))), n)

def adx(h, l, c, n=14):
    up = np.r_[0, np.diff(h)]; dn = np.r_[0, -np.diff(l)]
    pdm = np.where((up>dn)&(up>0), up, 0.); mdm = np.where((dn>up)&(dn>0), dn, 0.)
    tr = atr(h, l, c, n)
    pdi = 100*rma(pdm, n)/tr; mdi = 100*rma(mdm, n)/tr
    dx = 100*abs(pdi-mdi)/np.where(pdi+mdi==0, 1, pdi+mdi)
    return rma(np.nan_to_num(dx), n)

def bands(c, n=20):
    m = np.convolve(c, np.ones(n)/n, mode="full")[:len(c)]
    sq = np.convolve(c*c, np.ones(n)/n, mode="full")[:len(c)]
    sd = np.sqrt(np.maximum(sq - m*m, 0)); m[:n] = np.nan; sd[:n] = np.nan
    return m, sd

def features(b):
    c, h, l = b["c"], b["h"], b["l"]
    f = dict(b)
    for n in (20, 50, 200): f[f"e{n}"] = ema(c, n)
    f["rsi14"], f["rsi2"] = rsi(c, 14), rsi(c, 2)
    f["atr"] = atr(h, l, c); f["adx"] = adx(h, l, c)
    f["bm"], f["bsd"] = bands(c)
    f["vr"] = b["v"]/np.maximum(np.convolve(b["v"], np.ones(20)/20, "full")[:len(c)], 1e-12)
    return f

@njit(cache=True)
def simulate(ent, dirs, tp, sl, o, h, l, c, maxbars, cost):
    """Sequential, one position at a time per symbol. Returns net returns and entry/exit idx."""
    n = len(ent); rets = np.empty(n); ei = np.empty(n, np.int64); xi = np.empty(n, np.int64)
    k = 0; busy = -1
    for j in range(n):
        e = ent[j]
        if e <= busy or e >= len(o): continue
        d = dirs[j]; px = o[e]; T = px*(1+d*tp[j]); S = px*(1-d*sl[j])
        end = min(e+maxbars, len(o)-1); xp = c[end]; x = end
        for i in range(e, end+1):
            if d > 0:
                if l[i] <= S: xp = S; x = i; break
                if h[i] >= T: xp = T; x = i; break
            else:
                if h[i] >= S: xp = S; x = i; break
                if l[i] <= T: xp = T; x = i; break
        rets[k] = d*(xp/px-1) - cost; ei[k] = e; xi[k] = x; k += 1; busy = x
    return rets[:k], ei[:k], xi[:k]

def stats(r):
    if len(r) == 0: return dict(n=0, wr=0, pf=0, avg=0, tot=0)
    w = r[r>0].sum(); L = -r[r<=0].sum()
    return dict(n=len(r), wr=(r>0).mean()*100, pf=w/L if L else 99, avg=r.mean()*100, tot=r.sum()*100)
