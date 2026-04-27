import os
from dotenv import load_dotenv
load_dotenv()

# ── LLM ──────────────────────────────────────────────
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL   = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# ── Telegram ─────────────────────────────────────────
TELEGRAM_TOKEN   = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# ── Trading ──────────────────────────────────────────
VIRTUAL_CAPITAL    = float(os.getenv("VIRTUAL_CAPITAL", 10000))
CURRENCY           = "₹"
MAX_POSITION_PCT   = 0.20
MIN_CONFIDENCE     = 0.55
MAX_OPEN_POSITIONS = 4

# ── Stock Universe ────────────────────────────────────
MIN_PRICE        = 50
MAX_PRICE        = 8000
MIN_VOLUME       = 100000
VOLUME_SPIKE_MIN = 1.5
PRICE_CHANGE_MIN = 0.5
TOP_N_PICKS      = 5

SCAN_INDICES = [
    "ind_nifty50list.csv",
    "ind_niftynext50list.csv",
    "ind_niftymidcap100list.csv",
]

# ── Scheduler ────────────────────────────────────────
SCREEN_INTERVAL_MINUTES = int(os.getenv("SCREEN_INTERVAL_MINUTES", 15))
MARKET_OPEN  = "09:15"
MARKET_CLOSE = "15:30"
TIMEZONE     = "Asia/Kolkata"

# ── Memory & Learning ─────────────────────────────────
MIN_TRADES_TO_LEARN = 3
LEARNING_LOOKBACK   = 10

# ── Technical Analysis ────────────────────────────────
CANDLESTICK_LOOKBACK = 5   # candles to analyse
SR_LOOKBACK          = 20  # days for support/resistance

# ── Risk Management ──────────────────────────────────
INTRADAY_STOP_LOSS   = -3.0   # % stop loss for intraday
INTRADAY_TARGET      = 3.0    # % target for intraday
SWING_STOP_LOSS      = -5.0   # % stop loss for swing
SWING_TARGET         = 8.0    # % target for swing
MAX_SWING_DAYS       = 5      # max days to hold swing

# ── News Sources (Indian specific only) ──────────────
NEWS_SOURCES = [
    {
        "name": "Economic Times Markets",
        "url" : "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    },
    {
        "name": "Moneycontrol Latest",
        "url" : "https://www.moneycontrol.com/rss/latestnews.xml",
    },
    {
        "name": "Business Standard Markets",
        "url" : "https://www.business-standard.com/rss/markets-106.rss",
    },
    {
        "name": "ET Corporate News",
        "url" : "https://economictimes.indiatimes.com/industry/rssfeeds/13352306.cms",
    },
    {
        "name": "Livemint Markets",
        "url" : "https://www.livemint.com/rss/markets",
    },
    {
        "name": "Hindu Business Line",
        "url" : "https://www.thehindubusinessline.com/markets/rss?id=298",
    },
]