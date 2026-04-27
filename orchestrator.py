import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import time
import pytz
import sqlite3
import argparse
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

# ── Lightweight imports always loaded ──
from config import (SCREEN_INTERVAL_MINUTES, MARKET_OPEN,
                    MARKET_CLOSE, TIMEZONE, VIRTUAL_CAPITAL,
                    CURRENCY, MAX_OPEN_POSITIONS)
from agents.trading_agent  import (init_db, get_portfolio_summary,
                                    get_portfolio, execute_sell,
                                    DB_PATH, run_trading_agent)
from agents.telegram_agent import (send, send_trade_alert, send_eod_report)
from memory.learning_engine import run_learning_engine, get_latest_lessons

IST       = pytz.timezone(TIMEZONE)
scheduler = BlockingScheduler(timezone=TIMEZONE)

# ── Market hours check ──
def is_market_open():
    now          = datetime.now(IST)
    current_time = now.strftime("%H:%M")
    if now.weekday() >= 5:
        return False
    return MARKET_OPEN <= current_time <= MARKET_CLOSE

# ── Main agent cycle ──
def run_agent_cycle():
    from agents.data_agent      import run_data_agent
    from agents.sentiment_agent import run_sentiment_agent
    from agents.reasoning_agent import run_reasoning_agent, run_exit_reasoning
    from tools.indian_market    import get_market_context

    now = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{'='*60}")
    print(f"🔄 AGENT CYCLE — {now}")
    print(f"{'='*60}\n")

    if not is_market_open():
        print("🔒 Market closed — skipping")
        return

    try:
        # ── Fetch Indian market context ONCE per cycle ──
        print("📊 MARKET CONTEXT\n")
        market_context = get_market_context()

        # ── PART A: Review existing positions first ──
        summary = get_portfolio_summary()

        if summary["positions"]:
            print("\nPART A — EXIT REASONING (reviewing open positions)\n")
            exit_decisions = run_exit_reasoning(
                summary["positions"],
                market_context
            )

            for decision in exit_decisions:
                symbol  = decision.get("symbol", "")
                reason  = decision.get("reasoning", "")
                urgency = decision.get("urgency", "low")
                print(f"  🔴 Executing AI EXIT: {symbol}")
                print(f"     Reason  : {reason}")
                print(f"     Urgency : {urgency}")
                result = execute_sell(
                    symbol    = symbol,
                    reasoning = reason,
                    exit_type = "AI_EXIT"
                )
                if result:
                    send_trade_alert(result)
                    time.sleep(1)
        else:
            print("PART A — No open positions to review\n")

        # ── Check if market conditions allow new entries ──
        verdict = market_context.get("verdict", "FAVORABLE")
        if verdict == "AVOID_AGGRESSIVE_TRADES":
            reason = market_context.get("verdict_reason", "")
            print(f"\n  🚫 Market conditions unfavorable: {reason}")
            print("  Skipping new entries this cycle — protecting capital")
            return

        # ── PART B: Scan for new opportunities ──
        print("\nPART B — SCANNING FOR NEW OPPORTUNITIES\n")

        # Refresh portfolio after exits
        current_summary = get_portfolio_summary()
        open_count      = len(current_summary["positions"])

        if open_count >= MAX_OPEN_POSITIONS:
            print(f"  ⚠️  Max positions ({MAX_OPEN_POSITIONS}) reached "
                  f"— skipping new entries this cycle")
            return

        print("STEP 1/4 — DATA AGENT")
        candidates = run_data_agent()
        if not candidates:
            print("⚠️  No candidates found this cycle")
            return

        print("\nSTEP 2/4 — SENTIMENT AGENT")
        enriched = run_sentiment_agent(candidates)

        print("\nSTEP 3/4 — REASONING AGENT")
        decisions = run_reasoning_agent(enriched, market_context)
        if not decisions:
            print("⚠️  No actionable decisions this cycle")
            return

        print("\nSTEP 4/4 — TRADING AGENT")
        for decision in decisions:
            # Refresh open count before each trade
            current_summary = get_portfolio_summary()
            open_count      = len(current_summary["positions"])

            if decision["action"] == "BUY":
                if open_count >= MAX_OPEN_POSITIONS:
                    print(f"  ⚠️  Max positions reached — "
                          f"skipping {decision['symbol']}")
                    continue
                result = run_trading_agent(decision)
                if result:
                    send_trade_alert(result)
                    time.sleep(1)

            elif decision["action"] == "SELL":
                result = run_trading_agent(decision)
                if result:
                    send_trade_alert(result)
                    time.sleep(1)

            else:
                print(f"  ⚪ HOLD {decision['symbol']} — "
                      f"{decision.get('reasoning','')[:80]}")

        print(f"\n✅ Cycle complete — {now}")

    except Exception as e:
        msg = f"❌ Cycle error: {str(e)}"
        print(msg)
        import traceback
        traceback.print_exc()
        send(f"⚠️ <b>Agent Error</b>\n{msg}")

# ── EOD: close intraday, report, learn ──
def run_eod():
    now = datetime.now(IST)
    if now.weekday() >= 5:
        return

    print(f"\n🌙 EOD — {now.strftime('%Y-%m-%d %H:%M:%S')}")

    try:
        # Auto-close all intraday positions
        cash, positions = get_portfolio()
        closed_count    = 0

        for pos in positions:
            _, symbol, qty, entry_price, entry_time, style, reasoning = pos
            if style == "intraday":
                print(f"  ⏰ Auto-closing intraday: {symbol}")
                result = execute_sell(
                    symbol    = symbol,
                    reasoning = "Auto-closed at market close (intraday)",
                    exit_type = "INTRADAY_CLOSE"
                )
                if result:
                    send_trade_alert(result)
                    closed_count += 1
                    time.sleep(1)

        if closed_count > 0:
            print(f"  ✅ Closed {closed_count} intraday positions")

        # Full EOD report to Telegram
        send_eod_report()

        # ── Learning feedback loop ──
        print("\n🧠 Running learning loop...")
        lesson = run_learning_engine()

        if lesson:
            lessons_list  = lesson.get("lessons", [])
            wins          = lesson.get("win_patterns", [])
            losses        = lesson.get("loss_patterns", [])
            exit_analysis = lesson.get("exit_analysis", [])

            msg = "🧠 <b>AGENT LEARNING REPORT</b>\n━━━━━━━━━━━━━━━━━━━━\n"

            if lessons_list:
                msg += "<b>📚 Lessons:</b>\n"
                for i, l in enumerate(lessons_list, 1):
                    msg += f"  {i}. {l}\n"

            if wins:
                msg += "\n✅ <b>Win Patterns:</b>\n"
                for w in wins:
                    msg += f"  • {w}\n"

            if losses:
                msg += "\n❌ <b>Loss Patterns:</b>\n"
                for l in losses:
                    msg += f"  • {l}\n"

            if exit_analysis:
                msg += "\n🚪 <b>Exit Analysis:</b>\n"
                for e in exit_analysis:
                    msg += f"  • {e}\n"

            msg += "\n🤖 <i>Lessons applied from tomorrow</i>"
            send(msg)
        else:
            print("  ⏳ Not enough trades yet for learning")

    except Exception as e:
        msg = f"❌ EOD error: {str(e)}"
        print(msg)
        import traceback
        traceback.print_exc()
        send(f"⚠️ <b>EOD Error</b>\n{msg}")

# ── Market open greeting ──
def run_market_open():
    now = datetime.now(IST)
    if now.weekday() >= 5:
        return

    summary = get_portfolio_summary()
    lessons = get_latest_lessons()

    lesson_line = ""
    if lessons and lessons.get("lessons"):
        lesson_line = f"\n📚 {len(lessons['lessons'])} lessons active from memory"

    msg = (
        f"🔔 <b>MARKET OPEN — {now.strftime('%d %b %Y')}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"💼 Portfolio : <b>{CURRENCY}{summary['total_value']:,.2f}</b>\n"
        f"💵 Cash      : <b>{CURRENCY}{summary['cash']:,.2f}</b>\n"
        f"📈 P&amp;L   : <b>{CURRENCY}{summary['total_pnl']:,.2f} "
        f"({summary['total_pnl_pct']:+.2f}%)</b>"
        f"{lesson_line}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
    )

    if summary["positions"]:
        msg += f"📂 Carrying {len(summary['positions'])} open positions:\n"
        for p in summary["positions"]:
            e = "📈" if p["unrealised_pnl"] >= 0 else "📉"
            msg += (
                f"  {e} {p['symbol']} | {p['quantity']} shares | "
                f"Entry ₹{p['entry_price']} | "
                f"P&amp;L: ₹{p['unrealised_pnl']:,.2f} "
                f"({p['pnl_pct']:+.2f}%)\n"
            )
        msg += "\n"

    msg += f"🤖 Scanning every {SCREEN_INTERVAL_MINUTES} mins..."
    send(msg)
    print(f"📱 Market open message sent")

# ── Live scheduler ──
def start():
    print("🚀 Starting Agentic Trading System...")
    print(f"   LLM      : Groq/{os.getenv('GROQ_MODEL', 'llama-3.3-70b-versatile')}")
    print(f"   Capital  : {CURRENCY}{VIRTUAL_CAPITAL:,.2f}")
    print(f"   Interval : every {SCREEN_INTERVAL_MINUTES} mins")
    print(f"   Hours    : {MARKET_OPEN} — {MARKET_CLOSE} IST")
    print(f"   Max Pos  : {MAX_OPEN_POSITIONS}")
    print(f"   Sentiment: Groq (Indian market aware)")
    print(f"   Tech     : Candlesticks + S/R + RSI + MACD")
    print(f"   Context  : VIX + FII/DII + Nifty + Sectors")
    print(f"   Commands : /portfolio  /status  /reset")

    init_db()

    # 9:15 AM — market open greeting
    scheduler.add_job(
        run_market_open,
        CronTrigger(hour=9, minute=15, timezone=TIMEZONE),
        id   = "market_open",
        name = "Market Open Greeting"
    )

    # Every 15 mins during market hours
    scheduler.add_job(
        run_agent_cycle,
        CronTrigger(
            minute   = "0,15,30,45",
            hour     = "9-15",
            timezone = TIMEZONE
        ),
        id   = "agent_cycle",
        name = "Agent Cycle"
    )

    # 3:35 PM — EOD report + learning
    scheduler.add_job(
        run_eod,
        CronTrigger(hour=15, minute=35, timezone=TIMEZONE),
        id   = "eod",
        name = "EOD Report"
    )

    send(
        "🤖 <b>Agentic Trading System Online!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🧠 LLM        : Groq/{os.getenv('GROQ_MODEL','llama-3.3-70b-versatile')}\n"
        f"💰 Capital    : {CURRENCY}{VIRTUAL_CAPITAL:,.2f}\n"
        f"⏰ Interval   : every {SCREEN_INTERVAL_MINUTES} mins\n"
        f"🕐 Hours      : {MARKET_OPEN} — {MARKET_CLOSE} IST\n"
        f"📊 Max Pos    : {MAX_OPEN_POSITIONS} simultaneous\n"
        f"🇮🇳 Context   : VIX + FII/DII + Sectors\n"
        f"🕯️  Technical  : Candlesticks + S/R + Fundamentals\n"
        f"🔁 Learning   : after every market close\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "📱 Commands: /portfolio  /status  /reset\n"
        "⏳ Waiting for market open at 9:15 AM IST..."
    )

    print("\n✅ System live! Ctrl+C to stop.\n")

    try:
        scheduler.start()
    except KeyboardInterrupt:
        print("\n🛑 Stopped by user")
        send("🛑 <b>Trading system stopped.</b>")

# ── CLI ──
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Agentic Trading System")
    parser.add_argument("--test",      action="store_true",
                        help="Run one full cycle now (ignores market hours)")
    parser.add_argument("--eod",       action="store_true",
                        help="Run EOD report + learning now")
    parser.add_argument("--learn",     action="store_true",
                        help="Run learning engine only")
    parser.add_argument("--portfolio", action="store_true",
                        help="Print portfolio summary instantly")
    parser.add_argument("--reset",     action="store_true",
                        help="Reset portfolio to starting capital")
    parser.add_argument("--context",   action="store_true",
                        help="Show current Indian market context")
    args = parser.parse_args()

    init_db()

    # ── --test ──
    if args.test:
        print("🧪 TEST MODE — bypassing market hours\n")
        globals()["is_market_open"] = lambda: True
        run_agent_cycle()

    # ── --eod ──
    elif args.eod:
        print("🧪 EOD TEST\n")
        run_eod()

    # ── --learn ──
    elif args.learn:
        print("🧪 LEARNING TEST\n")
        result = run_learning_engine()
        if result:
            print("\n✅ Learning complete")
            for l in result.get("lessons", []):
                print(f"  • {l}")
        else:
            print("\n⏳ Not enough closed trades yet")

    # ── --portfolio ──
    elif args.portfolio:
        summary = get_portfolio_summary()
        pnl_e   = "📈" if summary["total_pnl"] >= 0 else "📉"

        print(f"\n💼 PORTFOLIO SUMMARY")
        print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"  Starting Capital : {CURRENCY}{VIRTUAL_CAPITAL:,.2f}")
        print(f"  Cash             : {CURRENCY}{summary['cash']:,.2f}")
        print(f"  Positions Value  : {CURRENCY}{summary['position_value']:,.2f}")
        print(f"  Total Value      : {CURRENCY}{summary['total_value']:,.2f}")
        print(f"  {pnl_e} Total P&L     : "
              f"{CURRENCY}{summary['total_pnl']:,.2f} "
              f"({summary['total_pnl_pct']:+.2f}%)")
        print(f"  As of            : {summary['as_of']}")
        print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

        if summary["positions"]:
            print(f"\n  📂 Open Positions ({len(summary['positions'])}):\n")
            print(f"  {'Symbol':<22} {'Qty':>4}  {'Entry':>10}  "
                  f"{'Current':>10}  {'Value':>10}  "
                  f"{'P&L':>10}  {'P&L%':>7}  {'Style':<10}  Entry Time")
            print(f"  {'─'*110}")
            for p in summary["positions"]:
                e = "📈" if p["unrealised_pnl"] >= 0 else "📉"
                print(
                    f"  {e} {p['symbol']:<20}  "
                    f"{p['quantity']:>4}  "
                    f"{CURRENCY}{p['entry_price']:>9,.2f}  "
                    f"{CURRENCY}{p['current_price']:>9,.2f}  "
                    f"{CURRENCY}{p['current_value']:>9,.2f}  "
                    f"{CURRENCY}{p['unrealised_pnl']:>9,.2f}  "
                    f"{p['pnl_pct']:>+6.2f}%  "
                    f"{p['style']:<10}  "
                    f"{p['entry_time']}"
                )
        else:
            print(f"\n  📂 No open positions currently")
        print()

    # ── --context ──
    elif args.context:
        print("🇮🇳 INDIAN MARKET CONTEXT\n")
        from tools.indian_market import get_market_context
        ctx = get_market_context()

        vix    = ctx.get("vix")    or {}
        nifty  = ctx.get("nifty")  or {}
        fii    = ctx.get("fii_dii") or {}
        sector = ctx.get("sectors") or {}

        print(f"\n  India VIX  : {vix.get('value','N/A')} "
              f"({vix.get('label','N/A')}) — "
              f"{'✅ Safe to trade' if vix.get('safe_to_trade') else '⚠️ High volatility'}")

        print(f"  Nifty      : {nifty.get('trend','N/A')} | "
              f"Day: {nifty.get('day_change','N/A')}% | "
              f"Week: {nifty.get('week_change','N/A')}%")

        print(f"  FII/DII    : {fii.get('interpretation','N/A')}")

        if sector.get("sectors"):
            print(f"  Sectors    : {sector.get('interpretation','N/A')}")
            print(f"\n  Sector Performance:")
            for name, data in sorted(
                sector["sectors"].items(),
                key=lambda x: x[1]["change"],
                reverse=True
            ):
                e = "📈" if data["change"] > 0 else "📉"
                print(f"    {e} {name:<12} {data['change']:>+.2f}%")

        print(f"\n  Verdict    : {ctx.get('verdict','N/A')}")
        print(f"  Reason     : {ctx.get('verdict_reason','N/A')}\n")

    # ── --reset ──
    elif args.reset:
        print(f"\n⚠️  PORTFOLIO RESET")
        print(f"  This will:")
        print(f"  • Close all open positions at current market price")
        print(f"  • Reset cash to {CURRENCY}{VIRTUAL_CAPITAL:,.2f}")
        print(f"  • Delete all trade history")
        print(f"  • Preserve agent lessons (memory kept)\n")

        confirm = input("Type 'yes' to confirm: ")

        if confirm.lower() == "yes":
            # Close all open positions
            cash, positions = get_portfolio()
            closed = []
            total_pnl = 0

            for pos in positions:
                _, symbol, *_ = pos
                result = execute_sell(
                    symbol    = symbol,
                    reasoning = "Portfolio reset by user",
                    exit_type = "MANUAL_RESET"
                )
                if result:
                    closed.append(symbol)
                    total_pnl += result.get("pnl", 0)
                    print(f"  Closed {symbol}: "
                          f"P&L ₹{result['pnl']:,.2f} "
                          f"({result['pnl_pct']:+.2f}%)")

            # Reset database
            conn = sqlite3.connect(DB_PATH)
            c    = conn.cursor()
            now  = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
            c.execute(
                "UPDATE portfolio SET cash=?, last_updated=? WHERE id=1",
                (VIRTUAL_CAPITAL, now)
            )
            c.execute("DELETE FROM trades")
            c.execute("DELETE FROM positions")
            conn.commit()
            conn.close()

            print(f"\n✅ Portfolio reset complete")
            print(f"   Starting fresh with {CURRENCY}{VIRTUAL_CAPITAL:,.2f}")
            if closed:
                print(f"   Closed: {', '.join(closed)}")
                print(f"   Final P&L from closed: {CURRENCY}{total_pnl:,.2f}")
            print(f"   Trade history cleared")
            print(f"   Lessons preserved")
            print(f"   Time: {now}")

            send(
                f"🔄 <b>Portfolio Reset!</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"💰 Fresh start: {CURRENCY}{VIRTUAL_CAPITAL:,.2f}\n"
                f"📋 Trade history cleared\n"
                f"🧠 Lessons preserved\n"
                f"🕐 {now}"
            )
        else:
            print("❌ Reset cancelled")

    # ── default: start live system ──
    else:
        start()