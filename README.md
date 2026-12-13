# Pipwise Trading Desk

## Strategy: 4H Capitulation Bounce (STRATEGY = "CB4H" in config.py)

Long only, 16 big coins, 4-hour candles. Buy when the last closed candle is below the 3-sigma
Bollinger band (20), RSI(14) < 35 and ADX(14) < 25. Target +0.5 ATR, stop -4 ATR, close after 72h.
Each trade uses 10% of the balance, no leverage.
3-year test (Dec 2023 - Dec 2026): 285 trades, 89% win rate, profit factor 1.44, average +0.33% per trade
after fees, profitable in all six 6-month blocks. Signals are rare: about 2 a week across all coins.

## Runs on GitHub (no Mac needed)

- `.github/workflows/desk.yml` starts a run every 6 hours; each run trades ~5h40m, then the next run resumes from `data/desk_state.json`.
- The dashboard is published with GitHub Pages from the `docs/` folder and refreshes every 20 seconds (data is pushed every 5 minutes).
- Telegram: add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` under Settings > Secrets and variables > Actions.
- Start or restart by hand: Actions tab > Trading Desk > Run workflow.
- Keep the repo **public**: Actions minutes and Pages are free and unlimited for public repos (a private repo only gets 2,000 free minutes a month).

Data: candles, order book and prices come from `data-api.binance.vision`. Gold = PAXGUSDT (a token backed by real gold that tracks spot gold).
Funding rate and open interest come from Binance Futures, which blocks US servers (GitHub's are in the US), so on GitHub those 2 agents stay neutral.

10-agent consensus bot for Binance USDT-M perpetuals + gold (XAUUSDT, or PAXGUSDT if XAU isn't listed).
It uses LIVE Binance prices and PAPER money: no API key, no real orders.

## Run it on your Mac (first time)

1. Unzip `PipwiseDesk.zip` into your `Projects` folder.
2. Open **Terminal** (Cmd + Space, type "Terminal", press Enter).
3. Paste these lines one at a time and press Enter after each:

```
cd ~/Projects/PipwiseDesk
python3 -m pip install -r requirements.txt
python3 desk.py
```

4. The dashboard opens in your browser at http://localhost:8765
5. To stop: click Terminal and press `Ctrl + C`.

After the first time, you only need:

```
cd ~/Projects/PipwiseDesk && python3 desk.py
```

Test mode with a fake market (works even with no internet):

```
python3 desk.py --demo
```

Keep the Mac awake while it runs: `caffeinate -i python3 desk.py`

## Telegram alerts

1. In Telegram, message **@BotFather**, send `/newbot` and copy the token.
2. Add the bot to your channel or group as an admin.
3. Get the chat id: post a message in the group, then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the `"chat":{"id": ...}` number.
4. Put both into `config.py` (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID) and restart.

Alert format:
```
🟢 BUY XAUUSDT (GOLD)
Entry: 2,651.30
Stop Loss: 2,648.10
Target: 2,657.06
Consensus: 8/10 agents
Risk: 1% · RR 1:1.8
```

## The 10 agents

| # | Agent | Votes LONG when | Votes SHORT when |
|---|-------|-----------------|------------------|
| 1 | TREND | EMA9 > EMA21 on 1m, 5m and 15m | all three down |
| 2 | MOMENTUM | RSI > 55 and MACD histogram > 0 | RSI < 45 and MACD < 0 |
| 3 | VOLUME | last candle ≥ 1.8x average volume, green | same, red |
| 4 | BOOK | bids ≥ 1.3x asks (top 20 levels) | asks ≥ 1.3x bids |
| 5 | FUNDING | funding < -0.03% (shorts crowded) | funding > +0.05% (longs crowded) |
| 6 | OPEN INT | OI up >0.4% in 20 min with price rising | OI up with price falling |
| 7 | BTC | BTC EMA trend up (blocks alts if BTC moves >0.5% against) | BTC trend down |
| 8 | VOLATILITY | gate: blocks when ATR is too low or too high | |
| 9 | LEVELS | broke the 1h high / in top of range | broke the 1h low |
| 9 | (gold) TOPG RULE | candle closes above the 15-bar high AND the next candle is green with ≥15 pips body | mirror for sells; otherwise BLOCK |
| 10 | SESSION | gate: blocks the 3 min around funding and stale/closed markets | |

A trade opens only when **7 or more of the 10 agree** and nothing blocks it.

## Risk rules (edit in config.py)

- 1% of balance risked per trade, stop = 1.2 x ATR, target = 1.8 x stop
- Stop moves to entry at +1R; 45-minute time stop
- Max 3 open trades, 10-minute cooldown on a coin after a loss
- Desk pauses for the day after -3%
- 0.05% fee + 0.02% slippage charged on every entry and exit

## Plug in your TopG gold indicator

In `engine.py`, find `# 9 LEVELS (crypto) / TOPG RULE (gold)`. Replace `buy_lvl` / `sell_lvl`
with your TopG buy and sell prices. The confirmation-candle check below them stays as it is.

## Before going live

Run it for 2-4 weeks. Judge it on at least 100 trades: win rate, average win vs average loss,
and the deepest drawdown. Only then think about connecting the Binance demo or a small real account.
