"""Pipwise Trading Desk engine: data feed, 10 agents, consensus, paper broker."""
import math
import random
import threading
import time
from datetime import datetime, timezone, timedelta

import requests

import config as C

IST = timezone(timedelta(hours=5, minutes=30))
FAPI = "https://fapi.binance.com"
SPOT = "https://data-api.binance.vision"


# ------------------------------------------------------------------ indicators
def ema(values, n):
    if not values:
        return []
    k = 2 / (n + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(closes, n=14):
    if len(closes) < n + 2:
        return 50.0
    gains, losses = 0.0, 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if al == 0:
        return 100.0
    return 100 - 100 / (1 + ag / al)


def macd_hist(closes):
    if len(closes) < 35:
        return 0.0
    fast, slow = ema(closes, 12), ema(closes, 26)
    line = [f - s for f, s in zip(fast, slow)]
    sig = ema(line, 9)
    return line[-1] - sig[-1]


def atr(bars, n=14):
    if len(bars) < n + 1:
        return 0.0
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i][2], bars[i][3], bars[i - 1][4]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / n
    for t in trs[n:]:
        a = (a * (n - 1) + t) / n
    return a


def resample(bars, minutes):
    """bars: [t_ms, o, h, l, c, v] 1m -> N-minute bars."""
    out, step = [], minutes * 60_000
    for b in bars:
        bucket = b[0] - b[0] % step
        if out and out[-1][0] == bucket:
            o = out[-1]
            o[2] = max(o[2], b[2]); o[3] = min(o[3], b[3]); o[4] = b[4]; o[5] += b[5]
        else:
            out.append([bucket, b[1], b[2], b[3], b[4], b[5]])
    return out


# ------------------------------------------------------------------ data feeds
class LiveFeed:
    """Public Binance market data. No API key needed.
    Prices/candles/order book come from data-api.binance.vision (works from cloud
    servers such as GitHub). Funding + open interest come from the futures API when
    it is reachable; otherwise those two agents stay neutral."""

    STABLE = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "BUSD", "EUR", "AEUR", "USDE", "XUSD", "EURI", "BFUSD", "RLUSD", "USD1"}

    def __init__(self):
        self.s = requests.Session()
        self.gold = None
        self.oi_cache = {}
        self.fapi_ok = True

    def get(self, base, path, **params):
        r = self.s.get(base + path, params=params, timeout=10)
        r.raise_for_status()
        return r.json()

    def fget(self, path, **params):
        if not self.fapi_ok:
            raise RuntimeError("futures api not reachable")
        try:
            return self.get(FAPI, path, **params)
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code in (403, 451):
                self.fapi_ok = False
            raise

    def universe(self):
        tick = [t for t in self.get(SPOT, "/api/v3/ticker/24hr")
                if t["symbol"].endswith("USDT") and t["symbol"][:-4] not in self.STABLE
                and not t["symbol"][:-4].endswith(("UP", "DOWN")) and float(t["quoteVolume"]) > 0]
        have = {t["symbol"] for t in tick}
        self.gold = next((g for g in C.GOLD_SYMBOLS if g in have), None)
        by_vol = sorted(tick, key=lambda t: float(t["quoteVolume"]), reverse=True)
        chosen = [s for s in C.ALWAYS_INCLUDE if s in have]
        for t in by_vol:
            if len(chosen) >= C.TOP_BY_VOLUME:
                break
            if t["symbol"] not in chosen and t["symbol"] not in C.GOLD_SYMBOLS:
                chosen.append(t["symbol"])
        gainers = sorted([t for t in tick if float(t["quoteVolume"]) >= C.GAINER_MIN_VOLUME],
                         key=lambda t: float(t["priceChangePercent"]), reverse=True)
        n = 0
        for t in gainers:
            if n >= C.TOP_GAINERS:
                break
            if t["symbol"] not in chosen and t["symbol"] not in C.GOLD_SYMBOLS:
                chosen.append(t["symbol"]); n += 1
        if self.gold:
            chosen.append(self.gold)
        change = {t["symbol"]: float(t["priceChangePercent"]) for t in tick}
        return chosen, change

    def klines(self, sym):
        raw = self.get(SPOT, "/api/v3/klines", symbol=sym, interval="1m", limit=500)
        return [[int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])] for k in raw]

    def klines4h(self, sym):
        raw = self.get(SPOT, "/api/v3/klines", symbol=sym, interval="4h", limit=300)
        return [[int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])] for k in raw]

    def depth(self, sym):
        d = self.get(SPOT, "/api/v3/depth", symbol=sym, limit=20)
        bid = sum(float(p) * float(q) for p, q in d["bids"])
        ask = sum(float(p) * float(q) for p, q in d["asks"])
        return bid, ask

    def funding(self):
        try:
            return {p["symbol"]: (float(p["lastFundingRate"]), int(p["nextFundingTime"]))
                    for p in self.fget("/fapi/v1/premiumIndex")}
        except Exception:
            return {}

    def oi_change(self, sym):
        c = self.oi_cache.get(sym)
        if c and time.time() - c[0] < 60:
            return c[1]
        try:
            h = self.fget("/futures/data/openInterestHist", symbol=sym, period="5m", limit=4)
            a, b = float(h[0]["sumOpenInterest"]), float(h[-1]["sumOpenInterest"])
            val = (b - a) / a if a else 0.0
        except Exception:
            val = 0.0
        self.oi_cache[sym] = (time.time(), val)
        return val

    def prices(self):
        return {p["symbol"]: float(p["price"]) for p in self.get(SPOT, "/api/v3/ticker/price")}

    def advance(self):
        pass


class DemoFeed:
    """Synthetic market so the dashboard can be tested without Binance access."""
    BASE = {"BTCUSDT": 98000, "ETHUSDT": 3600, "SOLUSDT": 210, "BNBUSDT": 690, "XRPUSDT": 2.3,
            "DOGEUSDT": 0.38, "ADAUSDT": 1.02, "LINKUSDT": 24, "AVAXUSDT": 45, "SUIUSDT": 4.4,
            "LTCUSDT": 120, "DOTUSDT": 8.5, "PEPEUSDT": 0.000021, "WIFUSDT": 2.9, "XAUUSDT": 2650}

    def __init__(self):
        self.gold = "XAUUSDT"
        self.bars, self.drift, self.t = {}, {}, int(time.time() // 60 * 60_000) - 500 * 60_000
        for s, p in self.BASE.items():
            vol = 0.0006 if s == "XAUUSDT" else 0.0016
            bars, price, d = [], p, 0.0
            for i in range(500):
                d = self._step_drift(d)
                bars.append(self._bar(self.t + i * 60_000, price, d, vol))
                price = bars[-1][4]
            self.bars[s], self.drift[s] = bars, d
        self.t += 499 * 60_000

    @staticmethod
    def _step_drift(d):
        d = d * 0.97 + random.gauss(0, 0.00012)
        if random.random() < 0.02:
            d = random.choice([-1, 1]) * random.uniform(0.0006, 0.0015)
        return d

    @staticmethod
    def _bar(t, o, d, vol):
        c = o * (1 + d + random.gauss(0, vol))
        h = max(o, c) * (1 + abs(random.gauss(0, vol / 2)))
        l = min(o, c) * (1 - abs(random.gauss(0, vol / 2)))
        v = random.uniform(500, 1500) * (1 + 400 * abs(d))
        return [t, o, h, l, c, v]

    def advance(self):
        self.t += 60_000
        for s, bars in self.bars.items():
            d = self._step_drift(self.drift[s])
            self.drift[s] = d
            vol = 0.0006 if s == "XAUUSDT" else 0.0016
            bars.append(self._bar(self.t, bars[-1][4], d, vol))
            del bars[0]

    def universe(self):
        ch = {s: (b[-1][4] / b[-60 * 4][4] - 1) * 100 for s, b in self.bars.items()}
        return list(self.bars), ch

    def klines(self, sym):
        return [list(b) for b in self.bars[sym]]

    def klines4h(self, sym):
        return resample(self.klines(sym), 15)   # demo: 15m bars stand in for 4h

    def depth(self, sym):
        d = self.drift[sym]
        bid = random.uniform(0.8, 1.2) * (1 + 300 * d)
        return max(bid, 0.1), random.uniform(0.8, 1.2)

    def funding(self):
        nxt = int((time.time() // 28800 + 1) * 28800 * 1000)
        return {s: (random.gauss(0.0001, 0.0002), nxt) for s in self.bars}

    def oi_change(self, sym):
        return self.drift[sym] * 20 + random.gauss(0, 0.004)

    def prices(self):
        return {s: b[-1][4] for s, b in self.bars.items()}


# ------------------------------------------------------------------ agents
AGENTS = [
    ("TREND", "📈"), ("MOMENTUM", "⚡"), ("VOLUME", "📊"), ("BOOK", "📖"), ("FUNDING", "💸"),
    ("OPEN INT", "🧲"), ("BTC", "₿"), ("VOLATILITY", "🌡️"), ("LEVELS", "🎯"), ("SESSION", "🕒"),
]


def run_agents(sym, bars, btc_bars, depth, fund, oi, is_gold):
    closes = [b[4] for b in bars]
    price = closes[-1]
    out = []

    def add(name, vote, note, block=False):
        out.append({"name": name, "vote": vote, "note": note, "block": block})

    # 1 TREND - EMA9/21 aligned on 1m, 5m, 15m
    votes = []
    for m in (1, 5, 15):
        c = closes if m == 1 else [b[4] for b in resample(bars, m)]
        e9, e21 = ema(c, 9)[-1], ema(c, 21)[-1]
        votes.append(1 if e9 > e21 else -1)
    s = sum(votes)
    add("TREND", 1 if s == 3 else -1 if s == -3 else 0, f"1m/5m/15m {'up' if s > 0 else 'down'} {abs(s)}/3")

    # 2 MOMENTUM - RSI + MACD histogram
    r, mh = rsi(closes), macd_hist(closes)
    v = 1 if r > 55 and mh > 0 else -1 if r < 45 and mh < 0 else 0
    add("MOMENTUM", v, f"rsi {r:.0f}")

    # 3 VOLUME - last candle volume vs 20-bar average
    avg = sum(b[5] for b in bars[-22:-2]) / 20 or 1
    ratio = bars[-1][5] / avg
    green = bars[-1][4] >= bars[-1][1]
    v = (1 if green else -1) if ratio >= 1.8 else 0
    add("VOLUME", v, f"vol {ratio:.1f}x avg")

    # 4 BOOK - order-book imbalance (top 20 levels)
    bid, ask = depth
    imb = bid / ask if ask else 1
    add("BOOK", 1 if imb > 1.3 else -1 if imb < 0.77 else 0, f"bid/ask {imb:.2f}")

    # 5 FUNDING - crowded side is faded
    rate, nxt = fund
    v = -1 if rate > 0.0005 else 1 if rate < -0.0003 else 0
    add("FUNDING", v, f"funding {rate * 100:.3f}%")

    # 6 OPEN INTEREST - rising OI confirms the move
    move = closes[-1] / closes[-16] - 1
    v = (1 if move > 0 else -1) if oi > 0.004 and abs(move) > 0.001 else 0
    add("OPEN INT", v, f"oi {oi * 100:+.1f}% / 20m")

    # 7 BTC - alts follow the king; block fighting a fast BTC move
    bc = [b[4] for b in btc_bars]
    b15 = bc[-1] / bc[-16] - 1
    b_trend = 1 if ema(bc, 9)[-1] > ema(bc, 21)[-1] else -1
    if is_gold:
        add("BTC", 0, "gold: btc ignored")
    else:
        add("BTC", b_trend, f"btc {b15 * 100:+.2f}% 15m", block=False)
        out[-1]["fast"] = b15

    # 8 VOLATILITY - gate: ATR% must be tradable
    a = atr(bars)
    ap = a / price if price else 0
    lo, hi = (0.0002, 0.006) if is_gold else (0.0006, 0.015)
    ok = lo <= ap <= hi
    add("VOLATILITY", 0, f"atr {ap * 100:.2f}%" + ("" if ok else " out of range"), block=not ok)
    out[-1]["gate"] = True

    # 9 LEVELS (crypto) / TOPG RULE (gold)
    if is_gold:
        n = C.GOLD_LEVEL_LOOKBACK
        prev = bars[-(n + 2):-2]
        buy_lvl, sell_lvl = max(b[2] for b in prev), min(b[3] for b in prev)
        b1, b2 = bars[-2], bars[-1]
        body = b2[4] - b2[1]
        if b1[4] > buy_lvl and body >= C.GOLD_MIN_BODY_USD and b2[4] > b1[4]:
            add("LEVELS", 1, f"close>{buy_lvl:.1f} + {body / 0.1:.0f}pip green")
        elif b1[4] < sell_lvl and -body >= C.GOLD_MIN_BODY_USD and b2[4] < b1[4]:
            add("LEVELS", -1, f"close<{sell_lvl:.1f} + {-body / 0.1:.0f}pip red")
        else:
            add("LEVELS", 0, "waiting confirm candle", block=True)
        out[-1]["gate"] = True
    else:
        h60 = max(b[2] for b in bars[-61:-1]); l60 = min(b[3] for b in bars[-61:-1])
        if price > h60:
            add("LEVELS", 1, "broke 1h high")
        elif price < l60:
            add("LEVELS", -1, "broke 1h low")
        else:
            pos = (price - l60) / (h60 - l60) if h60 > l60 else 0.5
            add("LEVELS", 1 if pos > 0.7 else -1 if pos < 0.3 else 0, f"1h range {pos * 100:.0f}%")

    # 10 SESSION - gate: avoid funding minute, stale data, dead hours
    now = time.time() * 1000
    near_fund = abs(nxt - now) < 3 * 60_000
    stale = now - bars[-1][0] > 5 * 60_000
    if near_fund or stale:
        add("SESSION", 0, "funding window" if near_fund else "market closed", block=True)
    else:
        add("SESSION", 0, "open")
    out[-1]["gate"] = True
    return out, a


def consensus(agents, is_gold):
    direction_sum = sum(a["vote"] for a in agents if not a.get("gate") or a["name"] == "LEVELS")
    d = 1 if direction_sum > 0 else -1 if direction_sum < 0 else 0
    agree, blocks = 0, []
    for a in agents:
        if a["block"]:
            blocks.append(a)
            continue
        if a.get("gate") and a["name"] != "LEVELS":
            agree += 1
        elif a["vote"] == d and d != 0:
            agree += 1
        elif is_gold and a["name"] == "BTC":
            agree += 1          # neutral for gold
    btc = next((a for a in agents if a["name"] == "BTC"), None)
    if btc and "fast" in btc and d != 0 and btc["fast"] * d < -0.005:
        blocks.append({"name": "BTC", "note": "btc moving hard against"})
    return d, agree, blocks



# ------------------------------------------------------------------ CB4H strategy
def cb_check(bars4h):
    """Evaluate the last CLOSED 4h candle. Returns (signal, checks, atr, bar_time)."""
    import numpy as np
    from strategy_lab import features
    a = np.array(bars4h[:-1], dtype=float)          # drop the candle still forming
    f = features(dict(t=a[:, 0], o=a[:, 1], h=a[:, 2], l=a[:, 3], c=a[:, 4], v=a[:, 5]))
    c = f["c"][-1]; low = f["bm"][-1] - C.CB_BAND_SIGMA * f["bsd"][-1]
    r, adx_v, atr_v = f["rsi14"][-1], f["adx"][-1], f["atr"][-1]
    checks = [
        ("3σ BAND", "📉", c < low, f"close {(c / low - 1) * 100:+.1f}% vs band"),
        ("RSI", "⚡", r < C.CB_RSI_MAX, f"rsi {r:.0f}"),
        ("ADX", "🧭", adx_v < C.CB_ADX_MAX, f"adx {adx_v:.0f}"),
        ("TREND", "📈", f["e50"][-1] > f["e200"][-1], "ema50>200" if f["e50"][-1] > f["e200"][-1] else "ema50<200"),
        ("VOLUME", "📊", f["vr"][-1] > 1.5, f"vol {f['vr'][-1]:.1f}x"),
    ]
    sig = checks[0][2] and checks[1][2] and checks[2][2]
    return sig, checks, float(atr_v), int(a[-1, 0]), float(c)

# ------------------------------------------------------------------ desk
class Desk:
    def __init__(self, demo=False):
        self.demo = demo
        self.feed = DemoFeed() if demo else LiveFeed()
        self.lock = threading.Lock()
        self.balance = C.START_BALANCE
        self.started = datetime.now(IST)
        self.positions = {}
        self.closed = []
        self.log = []
        self.markers = {}
        self.cooldown = {}
        self.scanned = 0
        self.passed = 0
        self.blocked = 0
        self.signals_sec = 0.0
        self.last_consensus = 0.0
        self.symbols, self.change = [], {}
        self.agent_view = [{"name": n, "icon": i, "vote": 0, "note": ""} for n, i in AGENTS]
        self.verdict = {"tag": "SCAN", "sym": "", "note": "warming up"}
        self.focus = None
        self.bars_cache = {}
        self.transmit = {"title": "BOOTING", "text": "loading markets"}
        self.day = datetime.now(IST).date()
        self.day_start_balance = self.balance
        self.halted = False
        self.error = ""
        self.cb_seen = {}
        self.market = {}

    # ---------------- helpers
    def short(self, sym):
        return sym.replace("USDT", "")

    def add_log(self, tag, sym, note, pnl=None, size=None):
        t = datetime.now(IST).strftime("%H:%M:%S")
        self.log.insert(0, {"t": t, "tag": tag, "sym": self.short(sym), "note": note,
                            "pnl": pnl, "size": size})
        del self.log[250:]

    def telegram(self, text):
        if not (C.TELEGRAM_BOT_TOKEN and C.TELEGRAM_CHAT_ID):
            return

        def send():
            try:
                requests.post(f"https://api.telegram.org/bot{C.TELEGRAM_BOT_TOKEN}/sendMessage",
                              data={"chat_id": C.TELEGRAM_CHAT_ID, "text": text}, timeout=10)
            except Exception:
                pass
        threading.Thread(target=send, daemon=True).start()

    @staticmethod
    def fmt(p):
        if p >= 1000:
            return f"{p:,.2f}"
        if p >= 1:
            return f"{p:.4f}"
        return f"{p:.8f}".rstrip("0")

    # ---------------- trading
    def open_trade(self, sym, d, price, a, agree):
        stop_dist = max(a * C.ATR_STOP_MULT, price * C.MIN_STOP_PCT)
        risk = self.balance * C.RISK_PER_TRADE
        qty = risk / stop_dist
        qty = min(qty, self.balance * C.MAX_NOTIONAL_X / price)
        entry = price * (1 + C.SLIPPAGE * d)
        fee = entry * qty * C.FEE_RATE
        self.balance -= fee
        pos = {"sym": sym, "dir": d, "entry": entry, "qty": qty, "stop": entry - d * stop_dist,
               "target": entry + d * stop_dist * C.REWARD_RISK, "r": stop_dist, "fees": fee,
               "opened": time.time(), "t_ms": self.bars_cache[sym][-1][0], "agree": agree, "be": False}
        self.positions[sym] = pos
        tag = "BUY" if d > 0 else "SELL"
        size_pct = entry * qty / self.balance * 100
        self.markers.setdefault(sym, []).append({"t": pos["t_ms"], "p": entry, "type": tag.lower(), "text": tag})
        self.add_log(tag, sym, f"{agree}/10 agents agree", size=f"{size_pct:.0f}%")
        self.verdict = {"tag": tag, "sym": sym, "note": f"{agree}/10 agree · risk 1%"}
        self.focus = sym
        icon = "🟢" if d > 0 else "🔴"
        self.telegram(
            f"{icon} {tag} {sym}{' (GOLD)' if sym == self.feed.gold else ''}\n"
            f"Entry: {self.fmt(entry)}\nStop Loss: {self.fmt(pos['stop'])}\n"
            f"Target: {self.fmt(pos['target'])}\nConsensus: {agree}/10 agents\n"
            f"Risk: 1% · RR 1:{C.REWARD_RISK}\n— {C.DESK_NAME} Trading Desk")

    def close_trade(self, sym, price, reason):
        pos = self.positions.pop(sym)
        d = pos["dir"]
        exitp = price * (1 - C.SLIPPAGE * d)
        fee = exitp * pos["qty"] * C.FEE_RATE
        gross = (exitp - pos["entry"]) * pos["qty"] * d
        self.balance += gross - fee
        pnl = gross - fee - pos["fees"]
        self.closed.append({"sym": sym, "pnl": pnl, "reason": reason})
        tag = "STOP" if reason == "stop" else "EXIT"
        t_ms = self.bars_cache.get(sym, [[int(time.time() * 1000)]])[-1][0]
        self.markers.setdefault(sym, []).append({"t": t_ms, "p": exitp, "type": "exit",
                                                 "text": f"{'+' if pnl >= 0 else '-'}${abs(pnl):.2f}"})
        note = {"stop": "stop loss hit", "target": "target hit", "time": "time stop",
                "be": "breakeven exit"}.get(reason, reason)
        self.add_log(tag, sym, note, pnl=pnl)
        self.verdict = {"tag": tag, "sym": sym, "note": note}
        self.focus = sym
        if pnl < 0:
            self.cooldown[sym] = time.time() + C.COOLDOWN_AFTER_LOSS_MIN * 60
        self.telegram(f"{'✅' if pnl >= 0 else '❌'} {sym} {note}\nExit: {self.fmt(exitp)}\n"
                      f"P&L: {'+' if pnl >= 0 else '-'}${abs(pnl):.2f}\nBalance: ${self.balance:,.2f}")

    def scan_cb(self):
        t0 = time.time()
        _, change = self.feed.universe()
        syms = list(C.CB_COINS) if not self.demo else [s for s in self.feed.bars if s != self.feed.gold]
        best = None
        for sym in syms:
            try:
                b4 = self.feed.klines4h(sym)
                if len(b4) < 230:
                    continue
                self.bars_cache[sym] = self.feed.klines(sym) if self.demo else b4
                sig, checks, a, bar_t, close = cb_check(b4)
                self.scanned += 1
                last = b4[-1][4]
                self.market[sym] = {
                    "sym": sym, "short": self.short(sym), "last": last,
                    "change": (last / b4[-7][4] - 1) * 100 if len(b4) > 7 else 0.0,
                    "high": max(k[2] for k in b4[-6:]), "low": min(k[3] for k in b4[-6:]),
                    "vol": sum(k[5] * k[4] for k in b4[-6:]),
                    "score": sum(1 for ch in checks[:3] if ch[2]), "signal": bool(sig),
                    "checks": [[n, bool(ok), note] for n, _, ok, note in checks],
                    "bars": [list(k) for k in b4[-80:]],
                }
                score = sum(1 for ch in checks[:3] if ch[2])
                if best is None or score > best[0]:
                    best = (score, sym, checks)
                if not sig or self.cb_seen.get(sym) == bar_t:
                    continue
                self.cb_seen[sym] = bar_t
                if sym in self.positions or self.halted:
                    self.blocked += 1
                    continue
                self.passed += 1
                price = self.feed.prices().get(sym, close)
                self.open_cb(sym, price, a)
            except Exception as ex:
                self.error = f"{sym}: {ex}"
        if best:
            score, sym, checks = best
            self.last_consensus = score / 3
            self.agent_view = [{"name": n, "icon": i, "vote": 1 if ok else 0, "block": False, "note": note}
                               for n, i, ok, note in checks]
            if self.verdict["tag"] not in ("BUY",) or self.verdict["sym"] not in self.positions:
                self.verdict = {"tag": "SCAN", "sym": sym, "note": f"closest: {score}/3 entry checks"}
            self.transmit = {"title": "CAPITULATION WATCH", "text": f"{self.short(sym)} {score}/3 checks"}
            self.focus = self.focus if self.focus in self.positions else sym
        self.symbols, self.change = syms, change
        self.signals_sec = len(syms) / max(time.time() - t0, 0.5)

    def open_cb(self, sym, price, a):
        notional = self.balance * C.CB_POSITION_PCT
        entry = price * (1 + C.SLIPPAGE)
        qty = notional / entry
        fee = notional * C.FEE_RATE
        self.balance -= fee
        pos = {"sym": sym, "dir": 1, "entry": entry, "qty": qty, "stop": entry - C.CB_SL_ATR * a,
               "target": entry + C.CB_TP_ATR * a, "r": 1e18, "fees": fee, "opened": time.time(),
               "t_ms": self.bars_cache[sym][-1][0], "agree": 3, "be": True, "max_sec": C.CB_MAX_HOURS * 3600}
        self.positions[sym] = pos
        self.markers.setdefault(sym, []).append({"t": pos["t_ms"], "p": entry, "type": "buy", "text": "BUY"})
        self.add_log("BUY", sym, f"3σ capitulation · tp +{(pos['target'] / entry - 1) * 100:.1f}% sl {(pos['stop'] / entry - 1) * 100:.1f}%",
                     size=f"{C.CB_POSITION_PCT * 100:.0f}%")
        self.verdict = {"tag": "BUY", "sym": sym, "note": "3σ dip · RSI<35 · ADX<25"}
        self.focus = sym
        self.telegram(f"🟢 BUY {sym}  (4H Capitulation Bounce)\nEntry: {self.fmt(entry)}\n"
                      f"Target: {self.fmt(pos['target'])}\nStop Loss: {self.fmt(pos['stop'])}\n"
                      f"Max hold: {C.CB_MAX_HOURS}h · size {C.CB_POSITION_PCT * 100:.0f}%\n— {C.DESK_NAME} Trading Desk")

    def check_positions(self, prices):
        for sym in list(self.positions):
            p = prices.get(sym)
            if p is None:
                continue
            pos = self.positions[sym]
            d = pos["dir"]
            if "max_sec" in pos:
                if (p - pos["stop"]) <= 0:
                    self.close_trade(sym, p, "stop")
                elif (p - pos["target"]) >= 0:
                    self.close_trade(sym, p, "target")
                elif time.time() - pos["opened"] > pos["max_sec"] * (1 / 240 if self.demo else 1):
                    self.close_trade(sym, p, "time")
                continue
            if not pos["be"] and (p - pos["entry"]) * d >= pos["r"] * C.BREAKEVEN_AT_R:
                pos["stop"], pos["be"] = pos["entry"], True
                self.add_log("TRAIL", sym, "stop moved to entry")
            if (p - pos["stop"]) * d <= 0:
                self.close_trade(sym, p, "be" if pos["be"] else "stop")
            elif (p - pos["target"]) * d >= 0:
                self.close_trade(sym, p, "target")
            elif time.time() - pos["opened"] > C.TIME_STOP_MIN * 60 * (1 / 30 if self.demo else 1):
                self.close_trade(sym, p, "time")

    # ---------------- scan
    def scan(self):
        t0 = time.time()
        today = datetime.now(IST).date()
        if today != self.day:
            self.day, self.day_start_balance, self.halted = today, self.balance, False
        if self.balance <= self.day_start_balance * (1 - C.DAILY_LOSS_LIMIT):
            if not self.halted:
                self.add_log("BLOCK", "DESK", "daily loss limit hit - paused till tomorrow")
            self.halted = True

        syms, change = self.feed.universe()
        fund = self.feed.funding()
        btc = self.feed.klines("BTCUSDT")
        self.bars_cache["BTCUSDT"] = btc
        best = None
        signals = 0
        for sym in syms:
            try:
                bars = btc if sym == "BTCUSDT" else self.feed.klines(sym)
                if len(bars) < 120:
                    continue
                self.bars_cache[sym] = bars
                is_gold = sym == self.feed.gold
                agents, a = run_agents(sym, bars, btc, self.feed.depth(sym),
                                       fund.get(sym, (0.0, 0)), self.feed.oi_change(sym), is_gold)
                d, agree, blocks = consensus(agents, is_gold)
                self.scanned += 1
                signals += 1
                score = agree + (0.5 if not blocks else 0)
                if best is None or score > best[0]:
                    best = (score, sym, agents, d, agree, blocks)
                if d == 0 or agree < C.MIN_AGREE - 1:
                    continue
                if blocks:
                    self.blocked += 1
                    if agree >= C.MIN_AGREE:
                        self.add_log("BLOCK", sym, f"{blocks[0]['name'].lower()}: {blocks[0]['note']}")
                    continue
                if agree < C.MIN_AGREE:
                    continue
                if sym in self.positions or self.halted:
                    continue
                if len(self.positions) >= C.MAX_OPEN_POSITIONS:
                    self.add_log("SKIP", sym, "max open positions")
                    continue
                if self.cooldown.get(sym, 0) > time.time():
                    self.add_log("SKIP", sym, "cooldown after loss")
                    continue
                self.passed += 1
                self.open_trade(sym, d, bars[-1][4], a, agree)
            except Exception as e:
                self.error = f"{sym}: {e}"

        if best:
            _, sym, agents, d, agree, blocks = best
            self.last_consensus = agree / 10
            self.agent_view = [{"name": ag["name"], "icon": dict(AGENTS)[ag["name"]],
                                "vote": ag["vote"], "block": ag["block"], "note": ag["note"]}
                               for ag in agents]
            if not self.positions:
                self.focus = self.focus if self.focus in self.positions else sym
                if self.verdict["tag"] not in ("BUY", "SELL") or self.verdict["sym"] not in self.positions:
                    self.verdict = ({"tag": "BLOCK", "sym": sym, "note": f"{blocks[0]['name'].lower()}: {blocks[0]['note']}"}
                                    if blocks else {"tag": "SCAN", "sym": sym, "note": f"best {agree}/10 - waiting"})
            names = {-1: "SHORT BIAS", 0: "MIXED", 1: "LONG BIAS"}
            self.transmit = {"title": names[d], "text": f"{self.short(sym)} {agree}/10 agree"}
        self.symbols, self.change = syms, change
        self.signals_sec = signals / max(time.time() - t0, 0.5)

    # ---------------- loops
    def run(self):
        last_scan = 0
        while True:
            try:
                self.feed.advance()
                with self.lock:
                    cb = C.STRATEGY == "CB4H"
                    if time.time() - last_scan >= (1.5 if self.demo else (60 if cb else C.SCAN_EVERY_SEC)):
                        self.scan_cb() if cb else self.scan()
                        last_scan = time.time()
                    self.check_positions(self.feed.prices())
                self.error = "" if not self.error.startswith("feed") else self.error
            except Exception as e:
                self.error = f"feed: {e}"
            time.sleep(1.5 if self.demo else C.PRICE_CHECK_SEC)


    # ---------------- persistence (so GitHub runs continue where the last one stopped)
    KEEP = ["balance", "positions", "closed", "log", "markers", "cooldown", "scanned", "cb_seen",
            "passed", "blocked", "day_start_balance", "halted"]

    def save(self, path):
        import json
        with self.lock:
            data = {k: getattr(self, k) for k in self.KEEP}
            data["started"] = self.started.isoformat()
            data["day"] = self.day.isoformat()
        with open(path, "w") as f:
            json.dump(data, f)

    def load(self, path):
        import json, os
        if not os.path.exists(path):
            return
        with open(path) as f:
            data = json.load(f)
        for k in self.KEEP:
            if k in data:
                setattr(self, k, data[k])
        self.started = datetime.fromisoformat(data["started"])
        self.day = datetime.fromisoformat(data["day"]).date()
        # positions opened in an earlier run: restart their clocks from now
        self.cb_seen = {k: int(v) for k, v in self.cb_seen.items()}
        self.add_log("BOOT", "DESK", f"resumed · balance ${self.balance:,.2f} · {len(self.positions)} open")

    # ---------------- dashboard state
    def state(self):
        with self.lock:
            wins = [t for t in self.closed if t["pnl"] > 0]
            n = len(self.closed)
            focus = self.focus or (self.symbols[0] if self.symbols else None)
            chart = None
            if focus and focus in self.bars_cache:
                bars = self.bars_cache[focus][-90:]
                closes = [b[4] for b in self.bars_cache[focus]]
                e9, e21 = ema(closes, 9)[-90:], ema(closes, 21)[-90:]
                first = bars[0][0]
                mk = [m for m in self.markers.get(focus, []) if m["t"] >= first]
                pos = self.positions.get(focus)
                chart = {"sym": focus, "bars": bars, "ema9": e9, "ema21": e21, "markers": mk,
                         "last": bars[-1][4], "change": self.change.get(focus, 0.0),
                         "status": "HOLDING" if pos else "FLAT",
                         "entry": pos["entry"] if pos else None,
                         "stop": pos["stop"] if pos else None,
                         "target": pos["target"] if pos else None,
                         "dir": pos["dir"] if pos else 0}
            pos = self.positions.get(focus) if focus else None
            pos_view = None
            if pos:
                last = self.bars_cache[focus][-1][4]
                pos_view = {"sym": focus, "dir": pos["dir"], "entry": pos["entry"],
                            "size": pos["entry"] * pos["qty"] / max(self.balance, 1) * 100,
                            "now": (last / pos["entry"] - 1) * 100 * pos["dir"],
                            "progress": max(0, min(1, (last - pos["stop"]) / (pos["target"] - pos["stop"])))}
            return {
                "mode": "DEMO DATA" if self.demo else "LIVE · PAPER",
                "desk": C.DESK_NAME, "handle": C.HANDLE,
                "started": self.started.strftime("%b %d %H:%M"),
                "now": datetime.now(IST).strftime("%b %d %H:%M:%S"),
                "balance": self.balance, "start_balance": C.START_BALANCE,
                "trades": n, "wins": len(wins), "losses": n - len(wins),
                "scanned": self.scanned, "signals_sec": self.signals_sec,
                "passed": self.passed, "blocked": self.blocked,
                "consensus": self.last_consensus, "transmit": self.transmit,
                "agents": self.agent_view,
                "symbols": [{"sym": s, "short": self.short(s), "change": self.change.get(s, 0.0),
                             "open": s in self.positions, "gold": s == self.feed.gold} for s in self.symbols],
                "focus": focus, "verdict": self.verdict, "position": pos_view,
                "open_count": len(self.positions),
                "win_rate": len(wins) / n * 100 if n else 0.0,
                "best": max((t["pnl"] for t in self.closed), default=0.0),
                "growth": self.balance / C.START_BALANCE,
                "chart": chart, "log": self.log[:60], "halted": self.halted, "error": self.error,
                "gold": self.feed.gold,
                "markets": [self.market[s] for s in self.symbols if s in self.market],
                "open": [{"sym": s, "dir": p["dir"], "entry": p["entry"], "stop": p["stop"], "target": p["target"],
                          "size": p["entry"] * p["qty"], "opened": p["opened"],
                          "last": self.market.get(s, {}).get("last", p["entry"])} for s, p in self.positions.items()],
                "closed_list": self.closed[-50:],
            }
