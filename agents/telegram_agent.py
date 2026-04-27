import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import asyncio
import sqlite3
from datetime import datetime
import pytz
from telegram import Bot
from telegram.constants import ParseMode
from config import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, CURRENCY, VIRTUAL_CAPITAL
from agents.trading_agent import get_portfolio_summary, DB_PATH

IST = pytz.timezone("Asia/Kolkata")

async def send_message(text):
    """Send a message to Telegram"""
    bot = Bot(token=TELEGRAM_TOKEN)
    # Telegram has 4096 char limit — split if needed
    if len(text) <= 4096:
        await bot.send_message(
            chat_id  = TELEGRAM_CHAT_ID,
            text     = text,
            parse_mode = ParseMode.HTML
        )
    else:
        for i in range(0, len(text), 4096):
            await bot.send_message(
                chat_id    = TELEGRAM_CHAT_ID,
                text       = text[i:i+4096],
                parse_mode = ParseMode.HTML
            )

def send(text):
    """Sync wrapper for send_message"""
    asyncio.run(send_message(text))

# ── Trade alert (sent immediately after every trade) ──
def send_trade_alert(trade_result):
    """Send instant alert when a trade is executed"""
    if not trade_result:
        return

    now = datetime.now(IST).strftime("%d %b %Y %H:%M:%S IST")

    if trade_result["action"] == "BUY":
        msg = (
            f"🟢 <b>TRADE EXECUTED — BUY</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 Stock     : <b>{trade_result['symbol']}</b>\n"
            f"💰 Price     : <b>{CURRENCY}{trade_result['price']}</b>\n"
            f"📦 Quantity  : <b>{trade_result['quantity']} shares</b>\n"
            f"💸 Invested  : <b>{CURRENCY}{trade_result['total']:,.2f}</b>\n"
            f"📊 Style     : <b>{trade_result['style'].upper()}</b>\n"
            f"🕐 Time      : <b>{trade_result['time']}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🤖 <i>Sent by Stock Agent</i>"
        )
    else:
        pnl     = trade_result.get("pnl", 0)
        pnl_pct = trade_result.get("pnl_pct", 0)
        emoji   = "📈" if pnl >= 0 else "📉"
        msg = (
            f"🔴 <b>TRADE EXECUTED — SELL</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 Stock      : <b>{trade_result['symbol']}</b>\n"
            f"🏷️  Entry Price : <b>{CURRENCY}{trade_result['entry_price']}</b>\n"
            f"💰 Exit Price  : <b>{CURRENCY}{trade_result['exit_price']}</b>\n"
            f"📦 Quantity   : <b>{trade_result['quantity']} shares</b>\n"
            f"{emoji} P&L        : <b>{CURRENCY}{pnl:,.2f} ({pnl_pct:+.2f}%)</b>\n"
            f"📊 Style      : <b>{trade_result['style'].upper()}</b>\n"
            f"🕐 Exit Time  : <b>{trade_result['time']}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🤖 <i>Sent by Stock Agent</i>"
        )

    send(msg)
    print(f"  📱 Trade alert sent to Telegram")

# ── Interval summary (sent every 30 mins during market hours) ──
def send_interval_summary(decisions, enriched_candidates):
    """Send a summary after each screening interval"""
    now = datetime.now(IST).strftime("%d %b %Y %H:%M IST")

    buys  = [d for d in decisions if d["action"] == "BUY"]
    sells = [d for d in decisions if d["action"] == "SELL"]
    holds = [d for d in decisions if d["action"] == "HOLD"]

    summary = get_portfolio_summary()

    lines = [
        f"📊 <b>INTERVAL REPORT — {now}</b>",
        f"━━━━━━━━━━━━━━━━━━━━",
        f"💼 Portfolio Value : <b>{CURRENCY}{summary['total_value']:,.2f}</b>",
        f"💵 Cash Available  : <b>{CURRENCY}{summary['cash']:,.2f}</b>",
        f"📈 Total P&L       : <b>{CURRENCY}{summary['total_pnl']:,.2f} "
        f"({summary['total_pnl_pct']:+.2f}%)</b>",
        f"━━━━━━━━━━━━━━━━━━━━",
        f"🔍 Stocks Screened : <b>{len(enriched_candidates)}</b>",
        f"🟢 BUY signals     : <b>{len(buys)}</b>",
        f"🔴 SELL signals    : <b>{len(sells)}</b>",
        f"⚪ HOLD signals    : <b>{len(holds)}</b>",
    ]

    if buys:
        lines.append(f"\n🟢 <b>BUY Signals:</b>")
        for d in buys:
            lines.append(
                f"  • {d['symbol']} | {d['style'].upper()} | "
                f"Confidence: {d['confidence']:.0%}\n"
                f"    💬 {d['reasoning']}"
            )

    if sells:
        lines.append(f"\n🔴 <b>SELL Signals:</b>")
        for d in sells:
            lines.append(
                f"  • {d['symbol']} | {d['style'].upper()} | "
                f"Confidence: {d['confidence']:.0%}\n"
                f"    💬 {d['reasoning']}"
            )

    if summary["positions"]:
        lines.append(f"\n📂 <b>Open Positions:</b>")
        for p in summary["positions"]:
            emoji = "📈" if p["unrealised_pnl"] >= 0 else "📉"
            lines.append(
                f"  • {p['symbol']} | {p['quantity']} shares @ "
                f"{CURRENCY}{p['entry_price']} → {CURRENCY}{p['current_price']} "
                f"| {emoji} {CURRENCY}{p['unrealised_pnl']:,.2f} "
                f"({p['pnl_pct']:+.2f}%)"
            )

    lines.append(f"\n🤖 <i>Stock Agent | {now}</i>")
    send("\n".join(lines))
    print(f"  📱 Interval summary sent to Telegram")

# ── End of day report ──
def send_eod_report():
    """
    Comprehensive end-of-day report with:
    - Every trade with exact entry/exit time and price
    - Honest P&L per trade
    - Portfolio summary
    - No reverse engineering
    """
    now  = datetime.now(IST).strftime("%d %b %Y")
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()

    # All trades today
    c.execute("""
        SELECT symbol, action, quantity, price_at_trade,
               total_value, trade_time, style, reasoning,
               sentiment_score, sentiment_label, status
        FROM trades
        WHERE DATE(trade_time) = DATE('now')
        ORDER BY trade_time ASC
    """)
    trades = c.fetchall()

    # Open positions
    c.execute("SELECT symbol, quantity, entry_price, entry_time, style FROM positions")
    positions = c.fetchall()

    conn.close()

    summary = get_portfolio_summary()

    total_pnl   = summary["total_pnl"]
    total_value = summary["total_value"]
    pnl_emoji   = "📈" if total_pnl >= 0 else "📉"

    lines = [
        f"🌙 <b>END OF DAY REPORT — {now}</b>",
        f"━━━━━━━━━━━━━━━━━━━━",
        f"💰 Starting Capital : <b>{CURRENCY}{VIRTUAL_CAPITAL:,.2f}</b>",
        f"💼 Portfolio Value  : <b>{CURRENCY}{total_value:,.2f}</b>",
        f"{pnl_emoji} Day P&amp;L         : <b>{CURRENCY}{total_pnl:,.2f} "
        f"({summary['total_pnl_pct']:+.2f}%)</b>",
        f"━━━━━━━━━━━━━━━━━━━━",
    ]

    if trades:
        lines.append(f"\n📋 <b>ALL TRADES TODAY ({len(trades)}):</b>")
        for t in trades:
            (symbol, action, qty, price, total,
             trade_time, style, reasoning,
             sent_score, sent_label, status) = t

            action_emoji = "🟢" if action == "BUY" else "🔴"
            lines.append(
                f"\n{action_emoji} <b>{action} — {symbol}</b>\n"
                f"   🕐 Time      : {trade_time}\n"
                f"   💰 Price     : {CURRENCY}{price}\n"
                f"   📦 Qty       : {qty} shares\n"
                f"   💸 Value     : {CURRENCY}{total:,.2f}\n"
                f"   📊 Style     : {style.upper()}\n"
                f"   🧠 Reasoning : {reasoning}\n"
                f"   📰 Sentiment : {sent_label} ({sent_score:+.2f})\n"
                f"   📌 Status    : {status}"
            )
    else:
        lines.append("\n📋 <b>No trades executed today</b>")
        lines.append("Market may have been quiet or no strong signals found.")

    # Compute closed trade P&L
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()
    c.execute("""
        SELECT b.symbol,
               b.quantity,
               b.price_at_trade  AS buy_price,
               b.trade_time      AS buy_time,
               s.price_at_trade  AS sell_price,
               s.trade_time      AS sell_time,
               s.style
        FROM trades b
        JOIN trades s ON b.symbol = s.symbol
        WHERE b.action  = 'BUY'
          AND s.action  = 'SELL'
          AND b.status  = 'CLOSED'
          AND DATE(b.trade_time) = DATE('now')
    """)
    closed = c.fetchall()
    conn.close()

    if closed:
        lines.append(f"\n💹 <b>CLOSED TRADE P&amp;L:</b>")
        for symbol, qty, buy_price, buy_time, sell_price, sell_time, style in closed:
            pnl     = round((sell_price - buy_price) * qty, 2)
            pnl_pct = round(((sell_price - buy_price) / buy_price) * 100, 2)
            emoji   = "📈" if pnl >= 0 else "📉"
            lines.append(
                f"\n{emoji} <b>{symbol}</b>\n"
                f"   📥 Bought : {CURRENCY}{buy_price} at {buy_time}\n"
                f"   📤 Sold   : {CURRENCY}{sell_price} at {sell_time}\n"
                f"   📦 Qty    : {qty} shares\n"
                f"   {emoji} P&amp;L  : {CURRENCY}{pnl:,.2f} ({pnl_pct:+.2f}%)"
            )

    if positions:
        lines.append(f"\n📂 <b>OPEN POSITIONS (carried overnight):</b>")
        for symbol, qty, entry_price, entry_time, style in positions:
            current = summary["positions"]
            match   = next((p for p in current if p["symbol"] == symbol), None)
            if match:
                emoji = "📈" if match["unrealised_pnl"] >= 0 else "📉"
                lines.append(
                    f"\n  • <b>{symbol}</b> | {qty} shares\n"
                    f"    📥 Entry  : {CURRENCY}{entry_price} at {entry_time}\n"
                    f"    💰 Current: {CURRENCY}{match['current_price']}\n"
                    f"    {emoji} Unrealised P&amp;L: "
                    f"{CURRENCY}{match['unrealised_pnl']:,.2f} "
                    f"({match['pnl_pct']:+.2f}%)"
                )

    lines.append(f"\n━━━━━━━━━━━━━━━━━━━━")
    lines.append(f"🤖 <i>Stock Agent EOD Report | {now}</i>")

    send("\n".join(lines))
    print(f"  📱 EOD report sent to Telegram")

# ── Test standalone ──
if __name__ == "__main__":
    print("🧪 Testing Telegram connection...")
    send("🤖 <b>Stock Agent is online!</b>\nTelegram connection working ✅")
    print("✅ Message sent! Check your Telegram.")