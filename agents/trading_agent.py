import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sqlite3
import yfinance as yf
from datetime import datetime
import pytz
from config import VIRTUAL_CAPITAL, CURRENCY, TIMEZONE

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 
                       "memory", "portfolio.db")

IST = pytz.timezone("Asia/Kolkata")

def _ensure_columns(cursor, table_name, required_columns):
    """
    Backfill newly introduced columns on existing SQLite tables.
    SQLite doesn't support ADD COLUMN IF NOT EXISTS, so we compare first.
    """
    cursor.execute(f"PRAGMA table_info({table_name})")
    existing_columns = {row[1] for row in cursor.fetchall()}

    for column_name, column_type in required_columns.items():
        if column_name not in existing_columns:
            cursor.execute(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
            )
            print(f"🛠️  DB migration: added {table_name}.{column_name}")

# ── Database setup ──
def init_db():
    """Create tables if they don't exist"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()

    # Portfolio state
    c.execute("""
        CREATE TABLE IF NOT EXISTS portfolio (
            id            INTEGER PRIMARY KEY,
            cash          REAL NOT NULL,
            last_updated  TEXT NOT NULL
        )
    """)

    # Every trade ever made
    c.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol            TEXT NOT NULL,
            action            TEXT NOT NULL,
            quantity          INTEGER NOT NULL,
            price_at_trade    REAL NOT NULL,
            total_value       REAL NOT NULL,
            trade_time        TEXT NOT NULL,
            style             TEXT NOT NULL,
            reasoning         TEXT NOT NULL,
            sentiment_score   REAL,
            sentiment_label   TEXT,
            rsi_at_trade      REAL,
            macd_at_trade     TEXT,
            trend_at_trade    TEXT,
            pnl               REAL,
            pnl_pct           REAL,
            exit_type         TEXT,
            status            TEXT DEFAULT 'OPEN'
        )
    """)

    # Ensure older DB files get new columns introduced in later versions.
    _ensure_columns(c, "trades", {
        "sentiment_score": "REAL",
        "sentiment_label": "TEXT",
        "rsi_at_trade": "REAL",
        "macd_at_trade": "TEXT",
        "trend_at_trade": "TEXT",
        "pnl": "REAL",
        "pnl_pct": "REAL",
        "exit_type": "TEXT",
        "status": "TEXT DEFAULT 'OPEN'",
    })

    # Open positions
    c.execute("""
        CREATE TABLE IF NOT EXISTS positions (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol        TEXT NOT NULL UNIQUE,
            quantity      INTEGER NOT NULL,
            entry_price   REAL NOT NULL,
            entry_time    TEXT NOT NULL,
            style         TEXT NOT NULL,
            reasoning     TEXT NOT NULL
        )
    """)

    # Daily P&L log
    c.execute("""
        CREATE TABLE IF NOT EXISTS daily_pnl (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            date        TEXT NOT NULL,
            opening_val REAL NOT NULL,
            closing_val REAL NOT NULL,
            pnl         REAL NOT NULL,
            pnl_pct     REAL NOT NULL,
            trades_made INTEGER NOT NULL,
            summary     TEXT NOT NULL
        )
    """)

    # Initialize portfolio if first run
    c.execute("SELECT COUNT(*) FROM portfolio")
    if c.fetchone()[0] == 0:
        c.execute(
            "INSERT INTO portfolio (id, cash, last_updated) VALUES (1, ?, ?)",
            (VIRTUAL_CAPITAL, datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"))
        )
        print(f"💰 Portfolio initialized with {CURRENCY}{VIRTUAL_CAPITAL:,.2f}")

    conn.commit()
    conn.close()

# ── Portfolio helpers ──
def get_portfolio():
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()
    c.execute("SELECT cash FROM portfolio WHERE id=1")
    cash = c.fetchone()[0]
    c.execute("SELECT * FROM positions")
    positions = c.fetchall()
    conn.close()
    return cash, positions

def get_live_price(symbol):
    """Fetch the real current price at this exact moment"""
    try:
        ticker = yf.Ticker(symbol)
        data   = ticker.history(period="1d", interval="1m")
        if data.empty:
            return None
        price = round(data["Close"].iloc[-1], 2)
        return price
    except Exception:
        return None

# ── Execute trades ──
def execute_buy(symbol, reasoning, style, sentiment_score, sentiment_label):
    """
    Buy a stock:
    - Gets REAL current price at this exact moment
    - Records exact timestamp
    - Uses max 20% of available cash per trade
    """
    now  = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    cash, positions = get_portfolio()

    # Check if already holding this stock
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()
    c.execute("SELECT id FROM positions WHERE symbol=?", (symbol,))
    if c.fetchone():
        print(f"  ⏭️  Already holding {symbol} — skipping BUY")
        conn.close()
        return None

    # Get live price RIGHT NOW
    price = get_live_price(symbol)
    if not price:
        print(f"  ⚠️  Could not fetch live price for {symbol}")
        conn.close()
        return None

    # Use max 20% of cash per trade (risk management)
    max_invest = cash * 0.20
    if max_invest < price:
        print(f"  ⚠️  Not enough cash to buy even 1 share of {symbol}")
        conn.close()
        return None

    quantity    = int(max_invest / price)
    total_cost  = round(quantity * price, 2)

    if quantity < 1:
        print(f"  ⚠️  Cannot afford any shares of {symbol} at {CURRENCY}{price}")
        conn.close()
        return None

    new_cash = round(cash - total_cost, 2)

    # Record trade
    c.execute("""
        INSERT INTO trades 
        (symbol, action, quantity, price_at_trade, total_value, 
         trade_time, style, reasoning, sentiment_score, sentiment_label, status)
        VALUES (?, 'BUY', ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
    """, (symbol, quantity, price, total_cost, now, 
          style, reasoning, sentiment_score, sentiment_label))

    # Add to positions
    c.execute("""
        INSERT OR REPLACE INTO positions 
        (symbol, quantity, entry_price, entry_time, style, reasoning)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (symbol, quantity, price, now, style, reasoning))

    # Update cash
    c.execute("UPDATE portfolio SET cash=?, last_updated=? WHERE id=1",
              (new_cash, now))

    conn.commit()
    conn.close()

    print(f"  ✅ BUY  | {symbol} | {quantity} shares @ {CURRENCY}{price} "
          f"| Total: {CURRENCY}{total_cost} | Time: {now}")
    print(f"     Style: {style} | Cash left: {CURRENCY}{new_cash:,.2f}")

    return {
        "action"  : "BUY",
        "symbol"  : symbol,
        "quantity": quantity,
        "price"   : price,
        "total"   : total_cost,
        "time"    : now,
        "style"   : style,
    }

def execute_sell(symbol, reasoning, exit_type="AI_DECISION",
                 rsi=None, macd=None, trend=None):
    """
    Sell a stock with full context recorded:
    - Real price at exact moment
    - Honest P&L
    - Why it was sold (exit_type)
    - Technical indicators at time of exit
    """
    now  = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()

    # Get position
    c.execute("""
        SELECT quantity, entry_price, entry_time, style
        FROM positions WHERE symbol=?
    """, (symbol,))
    position = c.fetchone()

    if not position:
        print(f"  ⚠️  No open position for {symbol}")
        conn.close()
        return None

    quantity, entry_price, entry_time, style = position

    # Get live price RIGHT NOW
    price = get_live_price(symbol)
    if not price:
        print(f"  ⚠️  Could not fetch price for {symbol}")
        conn.close()
        return None

    total_value = round(quantity * price, 2)
    cost_basis  = round(quantity * entry_price, 2)
    pnl         = round(total_value - cost_basis, 2)
    pnl_pct     = round((pnl / cost_basis) * 100, 2)

    # Fetch fresh indicators if not provided
    if rsi is None or macd is None:
        try:
            import yfinance as yf
            import ta as ta_lib
            ticker = yf.Ticker(symbol)
            hist   = ticker.history(period="30d", interval="1d")
            if not hist.empty and len(hist) >= 14:
                rsi_s  = ta_lib.momentum.RSIIndicator(hist["Close"], window=14).rsi()
                rsi    = round(float(rsi_s.iloc[-1]), 2)
                macd_i = ta_lib.trend.MACD(hist["Close"])
                macd   = "BULLISH" if float(macd_i.macd().iloc[-1]) > float(macd_i.macd_signal().iloc[-1]) else "BEARISH"
                ma5    = float(hist["Close"].rolling(5).mean().iloc[-1])
                ma20   = float(hist["Close"].rolling(20).mean().iloc[-1])
                trend  = "BULLISH" if ma5 > ma20 else "BEARISH"
        except Exception:
            rsi, macd, trend = None, None, None

    cash, _ = get_portfolio()
    new_cash = round(cash + total_value, 2)

    # Record sell trade with full context
    c.execute("""
        INSERT INTO trades
        (symbol, action, quantity, price_at_trade, total_value,
         trade_time, style, reasoning, rsi_at_trade,
         macd_at_trade, trend_at_trade, pnl, pnl_pct,
         exit_type, status)
        VALUES (?, 'SELL', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CLOSED')
    """, (symbol, quantity, price, total_value, now,
          style, reasoning, rsi, macd, trend,
          pnl, pnl_pct, exit_type))

    # Update buy trade with P&L
    c.execute("""
        UPDATE trades SET status='CLOSED', pnl=?, pnl_pct=?
        WHERE symbol=? AND action='BUY' AND status='OPEN'
    """, (pnl, pnl_pct, symbol))

    # Remove position
    c.execute("DELETE FROM positions WHERE symbol=?", (symbol,))

    # Update cash
    c.execute("UPDATE portfolio SET cash=?, last_updated=? WHERE id=1",
              (new_cash, now))

    conn.commit()
    conn.close()

    emoji = "📈" if pnl >= 0 else "📉"
    print(f"  {emoji} SELL | {symbol} | {quantity} shares @ {CURRENCY}{price} "
          f"| P&L: {CURRENCY}{pnl} ({pnl_pct:+.2f}%) | {exit_type}")

    return {
        "action"     : "SELL",
        "symbol"     : symbol,
        "quantity"   : quantity,
        "entry_price": entry_price,
        "exit_price" : price,
        "pnl"        : pnl,
        "pnl_pct"    : pnl_pct,
        "time"       : now,
        "style"      : style,
        "exit_type"  : exit_type,
    }

def get_portfolio_summary():
    """Get accurate portfolio value including open positions"""
    cash, positions = get_portfolio()
    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")

    position_value   = 0
    position_details = []

    for pos in positions:
        _, symbol, quantity, entry_price, entry_time, style, reasoning = pos
        current_price  = get_live_price(symbol) or entry_price
        current_value  = round(quantity * current_price, 2)
        cost_basis     = round(quantity * entry_price, 2)
        unrealised_pnl = round(current_value - cost_basis, 2)
        pnl_pct        = round((unrealised_pnl / cost_basis) * 100, 2) if cost_basis > 0 else 0

        position_value += current_value   # add ONCE only

        position_details.append({
            "symbol"        : symbol,
            "quantity"      : quantity,
            "entry_price"   : entry_price,
            "entry_time"    : entry_time,
            "current_price" : current_price,
            "current_value" : current_value,
            "unrealised_pnl": unrealised_pnl,
            "pnl_pct"       : pnl_pct,
            "style"         : style,
        })

    total_value   = round(cash + position_value, 2)
    total_pnl     = round(total_value - VIRTUAL_CAPITAL, 2)
    total_pnl_pct = round((total_pnl / VIRTUAL_CAPITAL) * 100, 2)

    return {
        "cash"          : round(cash, 2),
        "position_value": round(position_value, 2),
        "total_value"   : total_value,
        "total_pnl"     : total_pnl,
        "total_pnl_pct" : total_pnl_pct,
        "positions"     : position_details,
        "as_of"         : now,
    }
def run_trading_agent(decision):
    """
    TRADING AGENT
    Receives a decision from the LLM Reasoning Agent and executes it
    decision = {
        "action"         : "BUY" | "SELL" | "HOLD",
        "symbol"         : "RELIANCE.NS",
        "reasoning"      : "...",
        "style"          : "intraday" | "swing",
        "sentiment_score": 0.72,
        "sentiment_label": "BULLISH"
    }
    """
    print(f"\n🤖 TRADING AGENT: Processing {decision['action']} for {decision['symbol']}")

    if decision["action"] == "BUY":
        return execute_buy(
            symbol          = decision["symbol"],
            reasoning       = decision["reasoning"],
            style           = decision["style"],
            sentiment_score = decision.get("sentiment_score", 0),
            sentiment_label = decision.get("sentiment_label", "NEUTRAL")
        )

    elif decision["action"] == "SELL":
        return execute_sell(
            symbol    = decision["symbol"],
            reasoning = decision["reasoning"]
        )

    else:
        print(f"  ⏸️  HOLD — {decision['reasoning']}")
        return None
def check_open_positions_for_exit():
    """
    Check all open positions and decide if any should be sold.
    Called every cycle to ensure positions are actively monitored.
    Returns list of symbols that should be sold with reasons.
    """
    cash, positions = get_portfolio()
    exit_signals    = []

    for pos in positions:
        _, symbol, quantity, entry_price, entry_time, style, reasoning = pos

        current_price = get_live_price(symbol)
        if not current_price:
            continue

        pnl_pct = ((current_price - entry_price) / entry_price) * 100

        # ── Hard exit rules (non-negotiable) ──

        # Stop loss: exit if down more than 3%
        if pnl_pct <= -3.0:
            exit_signals.append({
                "symbol" : symbol,
                "reason" : f"Stop loss triggered — down {pnl_pct:.2f}%",
                "pnl_pct": pnl_pct,
                "type"   : "STOP_LOSS"
            })
            continue

        # Target: exit if up more than 5% (take profit)
        if pnl_pct >= 5.0:
            exit_signals.append({
                "symbol" : symbol,
                "reason" : f"Target hit — up {pnl_pct:.2f}%, taking profit",
                "pnl_pct": pnl_pct,
                "type"   : "TAKE_PROFIT"
            })
            continue

        # Swing trade held too long (more than 5 days)
        try:
            entry_dt  = datetime.strptime(entry_time, "%Y-%m-%d %H:%M:%S")
            days_held = (datetime.now(IST).replace(tzinfo=None) - entry_dt).days
            if style == "swing" and days_held > 5:
                exit_signals.append({
                    "symbol" : symbol,
                    "reason" : f"Swing trade held {days_held} days — exiting",
                    "pnl_pct": pnl_pct,
                    "type"   : "TIME_EXIT"
                })
        except Exception:
            pass

    return exit_signals
# ── Test standalone ──
if __name__ == "__main__":
    init_db()
    summary = get_portfolio_summary()
    print(f"\n💼 Portfolio Summary")
    print(f"   Cash          : {CURRENCY}{summary['cash']:,.2f}")
    print(f"   Position Value: {CURRENCY}{summary['position_value']:,.2f}")
    print(f"   Total Value   : {CURRENCY}{summary['total_value']:,.2f}")
    print(f"   Total P&L     : {CURRENCY}{summary['total_pnl']:,.2f} ({summary['total_pnl_pct']:+.2f}%)")
    print(f"   As of         : {summary['as_of']}")
