import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sqlite3
import json
from datetime import datetime
from groq import Groq
from config import GROQ_API_KEY, GROQ_MODEL, LEARNING_LOOKBACK, MIN_TRADES_TO_LEARN

DB_PATH  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "portfolio.db")
client   = Groq(api_key=GROQ_API_KEY)

# ── Step 1: TRADE happens (recorded by trading agent) ──

# ── Step 2: ANALYSIS ──
def analyse_recent_trades():
    """Pull closed trades with full entry + exit context"""
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()

    c.execute("""
        SELECT
            b.symbol,
            b.quantity,
            b.price_at_trade    AS buy_price,
            b.trade_time        AS buy_time,
            b.reasoning         AS buy_reason,
            b.sentiment_score,
            b.sentiment_label,
            b.rsi_at_trade      AS buy_rsi,
            b.macd_at_trade     AS buy_macd,
            b.trend_at_trade    AS buy_trend,
            s.price_at_trade    AS sell_price,
            s.trade_time        AS sell_time,
            s.reasoning         AS sell_reason,
            s.rsi_at_trade      AS sell_rsi,
            s.macd_at_trade     AS sell_macd,
            s.trend_at_trade    AS sell_trend,
            s.style,
            s.exit_type,
            s.pnl,
            s.pnl_pct
        FROM trades b
        JOIN trades s ON b.symbol = s.symbol
            AND s.action = 'SELL'
            AND s.trade_time > b.trade_time
        WHERE b.action = 'BUY'
        ORDER BY s.trade_time DESC
        LIMIT ?
    """, (LEARNING_LOOKBACK,))

    rows = c.fetchall()
    conn.close()

    if not rows:
        return []

    analyses = []
    for row in rows:
        (symbol, qty, buy_price, buy_time, buy_reason,
         sent_score, sent_label, buy_rsi, buy_macd, buy_trend,
         sell_price, sell_time, sell_reason,
         sell_rsi, sell_macd, sell_trend,
         style, exit_type, pnl, pnl_pct) = row

        outcome = "WIN" if pnl > 0 else "LOSS" if pnl < 0 else "BREAKEVEN"

        analyses.append({
            "symbol"        : symbol,
            "buy_price"     : buy_price,
            "sell_price"    : sell_price,
            "buy_time"      : buy_time,
            "sell_time"     : sell_time,
            "pnl"           : pnl,
            "pnl_pct"       : pnl_pct,
            "outcome"       : outcome,
            "sentiment"     : sent_label,
            "sentiment_score": sent_score,
            "buy_reason"    : buy_reason,
            "sell_reason"   : sell_reason,
            "buy_rsi"       : buy_rsi,
            "buy_macd"      : buy_macd,
            "buy_trend"     : buy_trend,
            "sell_rsi"      : sell_rsi,
            "sell_macd"     : sell_macd,
            "sell_trend"    : sell_trend,
            "style"         : style,
            "exit_type"     : exit_type,
        })

    return analyses

# ── Step 3: INJECT — send analysis to LLM ──
def inject_to_llm(analyses):
    """
    Send full trade context to Groq for deep pattern analysis.
    Includes entry/exit indicators, sentiment, style, exit type.
    """
    if not analyses:
        return None

    trades_text = ""
    for i, t in enumerate(analyses, 1):
        trades_text += f"""
Trade {i}: {t['symbol']}
  Outcome      : {t['outcome']} ({t['pnl_pct']:+.2f}%)
  P&L          : ₹{t['pnl']}
  Style        : {t['style']}
  Exit Type    : {t.get('exit_type', 'unknown')}

  AT ENTRY ({t['buy_time']}):
    Price      : ₹{t['buy_price']}
    RSI        : {t.get('buy_rsi', 'N/A')}
    MACD       : {t.get('buy_macd', 'N/A')}
    Trend      : {t.get('buy_trend', 'N/A')}
    Sentiment  : {t['sentiment']} ({t['sentiment_score']:+.2f})
    Reason     : {t['buy_reason']}

  AT EXIT ({t['sell_time']}):
    Price      : ₹{t['sell_price']}
    RSI        : {t.get('sell_rsi', 'N/A')}
    MACD       : {t.get('sell_macd', 'N/A')}
    Trend      : {t.get('sell_trend', 'N/A')}
    Reason     : {t['sell_reason']}
"""

    prompt = f"""You are an expert trading analyst reviewing an AI agent's trades on Indian NSE market.

Here are the last {len(analyses)} closed trades with full context:
{trades_text}

Analyze deeply and identify:
1. What entry signals led to WINS? (RSI levels, MACD, sentiment, volume)
2. What entry signals led to LOSSES?
3. Were exits timed correctly? Too early? Too late?
4. Which exit types worked best? (stop loss / take profit / AI decision / time exit)
5. What should the agent do differently?
6. Any Indian market specific patterns? (sector behavior, time of day, global cues)

Return ONLY valid JSON:
{{
  "win_patterns": ["pattern 1", "pattern 2"],
  "loss_patterns": ["pattern 1", "pattern 2"],
  "exit_analysis": ["observation 1", "observation 2"],
  "lessons": ["lesson 1", "lesson 2", "lesson 3"],
  "rule_adjustments": {{
    "min_sentiment_for_buy": 0.0,
    "min_volume_spike_for_buy": 0.0,
    "preferred_exit_types": [],
    "best_rsi_entry_range": "",
    "avoid_styles": [],
    "preferred_styles": [],
    "notes": ""
  }},
  "confidence": 0.0
}}"""

    response = client.chat.completions.create(
        model       = GROQ_MODEL,
        messages    = [{"role": "user", "content": prompt}],
        temperature = 0.2,
    )

    raw = response.choices[0].message.content.strip()

    import re
    match = re.search(r'\{.*\}', raw, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except Exception:
            pass
    return None

# ── Step 4: LESSON — store lessons in DB ──
def store_lesson(lesson_data):
    """Store extracted lessons in database for future use"""
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS lessons (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at   TEXT NOT NULL,
            win_patterns TEXT,
            loss_patterns TEXT,
            lessons      TEXT,
            rule_adjustments TEXT,
            confidence   REAL,
            applied      INTEGER DEFAULT 0
        )
    """)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    c.execute("""
        INSERT INTO lessons
        (created_at, win_patterns, loss_patterns, lessons, rule_adjustments, confidence)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        now,
        json.dumps(lesson_data.get("win_patterns", [])),
        json.dumps(lesson_data.get("loss_patterns", [])),
        json.dumps(lesson_data.get("lessons", [])),
        json.dumps(lesson_data.get("rule_adjustments", {})),
        lesson_data.get("confidence", 0.5),
    ))

    conn.commit()
    conn.close()
    print(f"  💾 Lesson stored in memory database")

# ── Step 5: RETRIEVE lessons for next trade cycle ──
def get_latest_lessons():
    """
    Retrieve most recent lessons to inject into reasoning agent.
    This is what makes the agent smarter over time.
    """
    conn = sqlite3.connect(DB_PATH)
    c    = conn.cursor()

    try:
        c.execute("""
            SELECT lessons, rule_adjustments, win_patterns, loss_patterns, confidence
            FROM lessons
            ORDER BY created_at DESC
            LIMIT 1
        """)
        row = c.fetchone()
        conn.close()

        if not row:
            return None

        lessons, rules, wins, losses, confidence = row
        return {
            "lessons"          : json.loads(lessons),
            "rule_adjustments" : json.loads(rules),
            "win_patterns"     : json.loads(wins),
            "loss_patterns"    : json.loads(losses),
            "confidence"       : confidence,
        }
    except Exception:
        conn.close()
        return None

# ── Main learning loop ──
def run_learning_engine():
    """
    Full Memory & Learning Feedback Loop:
    TRADE → ANALYSIS → INJECT → LESSON → stored for next cycle
    """
    print("\n🧠 LEARNING ENGINE: Starting feedback loop...\n")

    # Step 2: Analyse trades
    analyses = analyse_recent_trades()

    if len(analyses) < MIN_TRADES_TO_LEARN:
        print(f"  ⏳ Only {len(analyses)} closed trades found. "
              f"Need {MIN_TRADES_TO_LEARN} to start learning.")
        return None

    print(f"  📊 Analysing {len(analyses)} closed trades...")
    wins   = [t for t in analyses if t["outcome"] == "WIN"]
    losses = [t for t in analyses if t["outcome"] == "LOSS"]
    print(f"  ✅ Wins: {len(wins)} | ❌ Losses: {len(losses)}")

    # Step 3: Inject to LLM
    print(f"  🤖 Sending to Groq for pattern analysis...")
    lesson_data = inject_to_llm(analyses)

    if not lesson_data:
        print("  ⚠️  Could not extract lessons this cycle")
        return None

    # Step 4: Store lesson
    store_lesson(lesson_data)

    # Print lessons
    print(f"\n  📚 LESSONS LEARNED:")
    for i, lesson in enumerate(lesson_data.get("lessons", []), 1):
        print(f"    {i}. {lesson}")

    print(f"\n  🏆 WIN PATTERNS:")
    for p in lesson_data.get("win_patterns", []):
        print(f"    ✅ {p}")

    print(f"\n  ⚠️  LOSS PATTERNS:")
    for p in lesson_data.get("loss_patterns", []):
        print(f"    ❌ {p}")

    rules = lesson_data.get("rule_adjustments", {})
    if rules:
        print(f"\n  🔧 RULE ADJUSTMENTS:")
        if rules.get("min_sentiment_for_buy"):
            print(f"    • Min sentiment for BUY: {rules['min_sentiment_for_buy']}")
        if rules.get("min_volume_spike_for_buy"):
            print(f"    • Min volume spike: {rules['min_volume_spike_for_buy']}")
        if rules.get("notes"):
            print(f"    • Notes: {rules['notes']}")

    return lesson_data

if __name__ == "__main__":
    result = run_learning_engine()
    if result:
        print(f"\n✅ Learning cycle complete")
    else:
        print(f"\n⏳ Not enough trades yet to learn from")