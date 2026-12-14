# ============================================================
#  Pipwise Trading Desk - settings
#  Edit the values below, save, and restart the desk.
# ============================================================

# --- Strategy ---
# "CB4H" = 3-sigma Capitulation Bounce on 4h candles (the one that passed the
#          3-year test on 36 coins: 77.5% win rate, profit factor 1.27, 506 trades)
# "AGENTS" = original 1-minute 10-agent desk (lost money in testing - kept for reference)
STRATEGY = "CB4H"
CB_COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "LTCUSDT", "TRXUSDT",
            "NEARUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT", "BCHUSDT", "UNIUSDT", "DOTUSDT", "ATOMUSDT",
            "ZECUSDT", "PEPEUSDT", "ETCUSDT", "WLDUSDT", "CFXUSDT", "SUIUSDT", "AAVEUSDT", "ARKUSDT",
            "XLMUSDT", "FILUSDT", "JOEUSDT", "QNTUSDT", "ALGOUSDT", "PORTOUSDT", "FETUSDT", "INJUSDT",
            "BTTCUSDT", "HBARUSDT", "ENSUSDT", "MOVRUSDT"]
CB_BAND_SIGMA = 3.0       # close below the 20-period Bollinger band at 3 standard deviations
CB_RSI_MAX = 35           # RSI(14) below 35
CB_ADX_MAX = 25           # ADX(14) below 25 (no strong trend = dip, not a collapse)
CB_TP_ATR = 0.75          # take profit = entry + 0.75 x ATR(14, 4h)
CB_SL_ATR = 4.0           # stop loss  = entry - 4 x ATR(14, 4h)
CB_MAX_HOURS = 48         # close after 48 hours if neither is hit
CB_POSITION_PCT = 0.10    # each trade uses 10% of balance (no leverage)

# --- Money & risk (paper trading) ---
START_BALANCE = 10000.0     # USDT the paper account starts with
RISK_PER_TRADE = 0.01       # 1% of balance risked per trade
REWARD_RISK = 1.8           # take-profit distance = 1.8 x stop distance
ATR_STOP_MULT = 1.2         # stop distance = 1.2 x ATR(14) on 1m
MIN_STOP_PCT = 0.0015       # stop is never tighter than 0.15% of price
MAX_NOTIONAL_X = 2.0        # one position max = 2x balance (2x leverage)
MAX_OPEN_POSITIONS = 3
DAILY_LOSS_LIMIT = 0.03     # desk stops for the day after -3%
TIME_STOP_MIN = 45          # close a trade that goes nowhere after 45 min
BREAKEVEN_AT_R = 1.0        # move stop to entry once trade is +1R
COOLDOWN_AFTER_LOSS_MIN = 10

# --- Costs (Binance USDT-M taker fee + slippage) ---
FEE_RATE = 0.0005           # 0.05% each side
SLIPPAGE = 0.0002           # 0.02% each side

# --- Consensus ---
MIN_AGREE = 7               # out of 10 agents must agree to trade

# --- Universe ---
TOP_BY_VOLUME = 14          # biggest USDT perpetuals by 24h volume
TOP_GAINERS = 5             # plus today's top gainers ...
GAINER_MIN_VOLUME = 30_000_000   # ... that have at least $30M volume
GOLD_SYMBOLS = ["PAXGUSDT", "XAUTUSDT"]  # gold-backed tokens that track spot gold (first found is used)
ALWAYS_INCLUDE = ["BTCUSDT", "ETHUSDT"]

# --- Gold entry rule (your confirmation-candle rule) ---
# Buy only after a candle CLOSES above the buy level AND the next candle is a
# strong green candle. 1 pip = $0.10 in gold, so 15 pips = $1.50.
GOLD_LEVEL_LOOKBACK = 15    # buy/sell level = high/low of last 15 x 1m candles
GOLD_MIN_BODY_USD = 1.5     # follow-through candle body must be >= 15 pips ($1.50)

# --- Timing ---
SCAN_EVERY_SEC = 15         # full scan of all coins (CB4H: every 60s)
PRICE_CHECK_SEC = 3         # stop / target check

# --- Telegram (optional) ---
# On GitHub: add them as repository secrets (Settings > Secrets > Actions).
import os
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")   # e.g. "-1001234567890"

# --- Dashboard ---
PORT = 8765
DESK_NAME = "Pipwise"
HANDLE = "@tradingwithamitb"
