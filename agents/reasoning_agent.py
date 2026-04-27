import sys
import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import json
import re
from datetime import datetime
from groq import Groq
from config import GROQ_API_KEY, GROQ_MODEL, TOP_N_PICKS, MIN_CONFIDENCE
from memory.learning_engine import get_latest_lessons

client = Groq(api_key=GROQ_API_KEY)

def _format_candidates_for_prompt(candidates, include_fundamentals=False):
    """Format stock data into readable prompt section"""
    text = ""
    for i, s in enumerate(candidates, 1):
        # Candlestick info
        candle_str = ""
        if s.get("candle_patterns"):
            candle_str = f"\n  Candlestick : {', '.join(s['candle_patterns'])}"
            if s.get("candle_details"):
                for d in s["candle_details"][:2]:
                    candle_str += f"\n                {d['name']}: {d['description']}"

        # Support/Resistance
        sr_str = ""
        if s.get("support"):
            sr_str += f"\n  Support     : ₹{s['support']} ({s.get('dist_to_support','?')}% below)"
        if s.get("resistance"):
            sr_str += f"\n  Resistance  : ₹{s['resistance']} ({s.get('dist_to_resistance','?')}% above)"
        if s.get("is_breakout"):
            sr_str += "\n  ⚡ BREAKOUT above resistance with volume confirmation!"
        if s.get("is_breakdown"):
            sr_str += "\n  ⬇️  BREAKDOWN below support with volume confirmation!"

        # Fundamentals (swing only)
        fund_str = ""
        if include_fundamentals and s.get("fund_label"):
            fund_str = f"""
  --- FUNDAMENTALS ---
  Fund Score    : {s.get('fund_label','N/A')} ({s.get('fund_score',0):+.1f})
  PE Ratio      : {s.get('pe_ratio','N/A')}
  Revenue Growth: {s.get('revenue_growth','N/A')}%
  Debt/Equity   : {s.get('debt_to_equity','N/A')}
  ROE           : {s.get('roe','N/A')}%
  Promoter Hold : {s.get('promoter_holding','N/A')}%
  Near Earnings : {'⚠️ YES — HIGH RISK' if s.get('is_near_earnings') else 'No'}
  Fund Flags    : {', '.join(s.get('fund_flags',[])) or 'None'}"""

        text += f"""
Stock {i}: {s['symbol']}
  Price         : ₹{s['price']} ({s['change_pct']:+.2f}% today)
  Volume        : {s['volume_spike']}x average
  Trend         : {s['trend']} (short) | {s.get('long_trend','N/A')} (long)
  RSI           : {s.get('rsi','N/A')} ({s.get('rsi_signal','N/A')})
  MACD          : {s.get('macd_signal','N/A')} | Momentum: {s.get('macd_momentum','N/A')}
  Bollinger     : {s.get('bb_position','N/A')}{candle_str}{sr_str}
  Sentiment     : {s.get('sentiment_label','NEUTRAL')} ({s.get('sentiment_score',0.0):+.2f})
  News          : {s.get('sentiment_headline','No relevant news')}
  News reason   : {s.get('sentiment_reason','')}
  Data Score    : {s.get('score',0):.3f}{fund_str}
"""
    return text

def build_intraday_prompt(candidates, market_context, lessons):
    """Prompt optimised for intraday decisions"""

    lesson_text = ""
    if lessons:
        lesson_text = f"""
LESSONS FROM PAST TRADES (MUST apply these):
{chr(10).join(f'- {l}' for l in lessons.get('lessons', []))}
Win patterns  : {', '.join(lessons.get('win_patterns', []))}
Loss patterns : {', '.join(lessons.get('loss_patterns', []))}
"""

    context_text = ""
    if market_context:
        vix    = market_context.get("vix", {}) or {}
        nifty  = market_context.get("nifty", {}) or {}
        fii    = market_context.get("fii_dii", {}) or {}
        sector = market_context.get("sectors", {}) or {}
        context_text = f"""
INDIAN MARKET CONTEXT (very important):
- India VIX    : {vix.get('value','N/A')} ({vix.get('label','N/A')}) — {vix.get('interpretation','')}
- Nifty Today  : {nifty.get('trend','N/A')} | {nifty.get('day_change','N/A')}%
- FII/DII Flow : {fii.get('interpretation','N/A')}
- Best Sector  : {sector.get('best_sector','N/A')}
- Market Verdict: {market_context.get('verdict','N/A')} — {market_context.get('verdict_reason','')}
"""

    stocks_text = _format_candidates_for_prompt(candidates, include_fundamentals=False)

    return f"""You are an expert Indian intraday stock trader on NSE.
Focus: Same-day profit. Exit before 3:30 PM. Capital preservation is priority.

{context_text}
{lesson_text}

INTRADAY ANALYSIS for these stocks:
{stocks_text}

Intraday decision rules:
- BUY only if: RSI not overbought (<70), MACD bullish, volume spike confirmed,
  candlestick pattern bullish OR breakout confirmed, Nifty not strongly bearish
- AVOID if: VIX > 20, Nifty falling hard, FII heavily selling, near earnings
- SELL signal: if stock already held and RSI overbought, MACD turning, near resistance
- HOLD: mixed signals, wait for confirmation
- Maximum 3 BUY decisions
- Confidence must reflect real signal strength

Return ONLY valid JSON array:
[
  {{
    "symbol": "SYMBOL.NS",
    "action": "BUY" or "SELL" or "HOLD",
    "style": "intraday",
    "confidence": 0.0 to 1.0,
    "target_price": price or null,
    "stop_loss_price": price or null,
    "reasoning": "specific reasoning with actual numbers from data"
  }}
]"""

def build_swing_prompt(candidates, market_context, lessons):
    """Prompt optimised for swing trade decisions — includes fundamentals"""

    lesson_text = ""
    if lessons:
        lesson_text = f"""
LESSONS FROM PAST TRADES:
{chr(10).join(f'- {l}' for l in lessons.get('lessons', []))}
"""

    context_text = ""
    if market_context:
        nifty  = market_context.get("nifty", {}) or {}
        fii    = market_context.get("fii_dii", {}) or {}
        context_text = f"""
MARKET CONTEXT:
- Nifty Week : {nifty.get('week_change','N/A')}%
- FII Flow   : {fii.get('interpretation','N/A')}
- Verdict    : {market_context.get('verdict','N/A')}
"""

    stocks_text = _format_candidates_for_prompt(candidates, include_fundamentals=True)

    return f"""You are an expert Indian swing trader (2-5 day holds) on NSE.
Focus: Multi-day momentum with fundamental backing.

{context_text}
{lesson_text}

SWING TRADE ANALYSIS:
{stocks_text}

Swing decision rules:
- BUY only if: Strong fundamentals (revenue growing, low debt, good promoter holding),
  technical trend bullish, sentiment positive or neutral with momentum
- AVOID if: Near earnings date, weak fundamentals (AVOID/WEAK label), high debt
- AVOID if: Promoter pledging detected, FII consistently selling sector
- HOLD existing swing: if fundamentals intact and trend continuing
- SELL: if fundamental story broken or technical breakdown
- Maximum 2 SWING BUY decisions per cycle

Return ONLY valid JSON array:
[
  {{
    "symbol": "SYMBOL.NS",
    "action": "BUY" or "SELL" or "HOLD",
    "style": "swing",
    "confidence": 0.0 to 1.0,
    "target_price": price or null,
    "stop_loss_price": price or null,
    "reasoning": "specific reasoning mentioning fundamentals + technicals"
  }}
]"""

def run_reasoning_agent(enriched_candidates, market_context=None):
    """
    REASONING AGENT
    - Intraday candidates: technical + sentiment + market context
    - Swing candidates: adds fundamentals
    - Groq LLM makes final decisions
    - Lessons from memory injected
    """
    print(f"\n🤖 REASONING AGENT (Groq/{GROQ_MODEL}): "
          f"Analysing {len(enriched_candidates)} candidates...\n")

    if not enriched_candidates:
        print("  ⚠️  No candidates")
        return []

    lessons = get_latest_lessons()
    if lessons:
        print(f"  📚 {len(lessons.get('lessons',[]))} lessons injected from memory")

    top = enriched_candidates[:TOP_N_PICKS]

    # Add fundamentals for swing candidates
    swing_candidates  = []
    intraday_candidates = []

    for c in top:
        # Classify based on score and technical signals
        is_strong_momentum = (
            c.get("is_breakout") or
            c.get("change_pct", 0) > 2.0 or
            c.get("volume_spike", 1) > 3.0
        )
        if is_strong_momentum:
            intraday_candidates.append(c)
        else:
            # Add fundamentals for swing evaluation
            from tools.fundamental_analysis import get_fundamentals
            print(f"  📊 Fetching fundamentals for {c['symbol']} (swing candidate)...")
            fund = get_fundamentals(c["symbol"])
            swing_candidates.append({**c, **fund})

    all_decisions = []

    # Intraday reasoning
    if intraday_candidates:
        print(f"\n  📈 Intraday reasoning for {len(intraday_candidates)} stocks...")
        try:
            prompt   = build_intraday_prompt(intraday_candidates, market_context, lessons)
            response = client.chat.completions.create(
                model       = GROQ_MODEL,
                messages    = [{"role": "user", "content": prompt}],
                temperature = 0.2,
            )
            raw   = response.choices[0].message.content.strip()
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if match:
                decisions = json.loads(match.group())
                all_decisions.extend(decisions)
                print(f"  ✅ {len(decisions)} intraday decisions")
        except Exception as e:
            print(f"  ⚠️  Intraday reasoning failed: {e}")
            all_decisions.extend(_rule_based_fallback(intraday_candidates, "intraday"))

    # Swing reasoning
    if swing_candidates:
        print(f"\n  📊 Swing reasoning for {len(swing_candidates)} stocks...")
        try:
            prompt   = build_swing_prompt(swing_candidates, market_context, lessons)
            response = client.chat.completions.create(
                model       = GROQ_MODEL,
                messages    = [{"role": "user", "content": prompt}],
                temperature = 0.2,
            )
            raw   = response.choices[0].message.content.strip()
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if match:
                decisions = json.loads(match.group())
                all_decisions.extend(decisions)
                print(f"  ✅ {len(decisions)} swing decisions")
        except Exception as e:
            print(f"  ⚠️  Swing reasoning failed: {e}")
            all_decisions.extend(_rule_based_fallback(swing_candidates, "swing"))

    # Process and filter decisions
    candidate_map = {c["symbol"]: c for c in enriched_candidates}
    final         = []

    for d in all_decisions:
        symbol     = d.get("symbol", "")
        action     = d.get("action", "HOLD").upper()
        confidence = float(d.get("confidence", 0.5))
        style      = d.get("style", "intraday")
        reasoning  = d.get("reasoning", "")

        if action not in ["BUY", "SELL", "HOLD"]:
            continue

        # Enforce minimum confidence for BUY
        if action == "BUY" and confidence < MIN_CONFIDENCE:
            print(f"  ⬇️  {symbol} confidence {confidence:.0%} < threshold — downgraded to HOLD")
            action = "HOLD"

        candidate = candidate_map.get(symbol, {})
        emoji     = {"BUY": "🟢", "SELL": "🔴", "HOLD": "⚪"}.get(action, "⚪")

        print(f"  {emoji} {action:<4} | {symbol:<22} | "
              f"Confidence: {confidence:.0%} | Style: {style}")
        print(f"       💬 {reasoning[:120]}")

        if d.get("target_price"):
            print(f"       🎯 Target: ₹{d['target_price']} | "
                  f"SL: ₹{d.get('stop_loss_price','N/A')}")

        final.append({
            "action"          : action,
            "symbol"          : symbol,
            "style"           : style,
            "confidence"      : confidence,
            "reasoning"       : reasoning,
            "target_price"    : d.get("target_price"),
            "stop_loss_price" : d.get("stop_loss_price"),
            "sentiment_score" : candidate.get("sentiment_score", 0.0),
            "sentiment_label" : candidate.get("sentiment_label", "NEUTRAL"),
        })

    print(f"\n✅ Reasoning complete — {len(final)} decisions")
    return final

def run_exit_reasoning(open_positions, market_context=None):
    """AI reviews all open positions and decides HOLD or SELL"""
    print(f"\n🤖 EXIT REASONING: Reviewing {len(open_positions)} positions...\n")

    if not open_positions:
        return []

    positions_text = ""
    for i, p in enumerate(open_positions, 1):
        try:
            import yfinance as yf
            import ta as ta_lib
            ticker = yf.Ticker(p["symbol"])
            hist   = ticker.history(period="30d", interval="1d")
            if not hist.empty and len(hist) >= 14:
                rsi_s  = ta_lib.momentum.RSIIndicator(hist["Close"], window=14).rsi()
                rsi    = round(float(rsi_s.iloc[-1]), 2)
                macd_i = ta_lib.trend.MACD(hist["Close"])
                macd   = ("BULLISH"
                           if float(macd_i.macd().iloc[-1]) >
                              float(macd_i.macd_signal().iloc[-1])
                           else "BEARISH")
                ma5    = float(hist["Close"].rolling(5).mean().iloc[-1])
                ma20   = float(hist["Close"].rolling(20).mean().iloc[-1])
                trend  = "BULLISH" if ma5 > ma20 else "BEARISH"
                # Candlesticks on exit
                from tools.technical_analysis import detect_candlestick_patterns, get_candlestick_summary
                patterns = detect_candlestick_patterns(hist)
                candle   = get_candlestick_summary(patterns)
            else:
                rsi, macd, trend = 50, "NEUTRAL", "NEUTRAL"
                candle = {"signal": "NEUTRAL", "patterns": []}
        except Exception:
            rsi, macd, trend = 50, "NEUTRAL", "NEUTRAL"
            candle = {"signal": "NEUTRAL", "patterns": []}

        try:
            entry_dt  = datetime.strptime(p["entry_time"], "%Y-%m-%d %H:%M:%S")
            hours_held = round((datetime.now() - entry_dt).total_seconds() / 3600, 1)
            days_held  = (datetime.now() - entry_dt).days
        except Exception:
            hours_held, days_held = 0, 0

        context_str = ""
        if market_context:
            vix   = market_context.get("vix", {}) or {}
            nifty = market_context.get("nifty", {}) or {}
            context_str = (f"\n  Market VIX : {vix.get('value','N/A')} "
                           f"({vix.get('label','N/A')})"
                           f"\n  Nifty Today: {nifty.get('trend','N/A')} "
                           f"({nifty.get('day_change','N/A')}%)")

        positions_text += f"""
Position {i}: {p['symbol']}
  Style       : {p['style']}
  Entry       : ₹{p['entry_price']} at {p['entry_time']}
  Current     : ₹{p['current_price']}
  Unrealised  : ₹{p['unrealised_pnl']} ({p['pnl_pct']:+.2f}%)
  Held        : {days_held}d {hours_held}h
  RSI         : {rsi} | MACD: {macd} | Trend: {trend}
  Candlestick : {candle['signal']} — {', '.join(candle['patterns']) or 'No clear pattern'}{context_str}
"""

    lessons     = get_latest_lessons()
    lesson_text = ""
    if lessons:
        lesson_text = f"Past lessons: {'; '.join(lessons.get('lessons', []))}"

    prompt = f"""You are managing open positions on Indian NSE market.
{lesson_text}

Review these positions and decide HOLD or SELL:
{positions_text}

Rules:
- SELL intraday if: RSI > 72 (overbought), MACD turning bearish,
  Evening Star/Shooting Star pattern, near resistance,
  profit > 2% (lock in), loss deepening < -2.5%
- SELL swing if: Trend reversed (bearish engulfing, MACD crossed),
  held > 5 days with no progress, loss > -4%
- HOLD if: Trend intact, RSI neutral, momentum continuing
- If VIX suddenly high or Nifty crashing — SELL everything

Return ONLY valid JSON:
[
  {{
    "symbol": "SYMBOL.NS",
    "action": "HOLD" or "SELL",
    "reasoning": "specific reasoning with numbers",
    "urgency": "high" or "medium" or "low"
  }}
]"""

    try:
        response = client.chat.completions.create(
            model       = GROQ_MODEL,
            messages    = [{"role": "user", "content": prompt}],
            temperature = 0.2,
        )
        raw   = response.choices[0].message.content.strip()
        match = re.search(r'\[.*\]', raw, re.DOTALL)
        if not match:
            raise ValueError("No JSON found")
        decisions = json.loads(match.group())

    except Exception as e:
        print(f"  ⚠️  Exit reasoning failed: {e} — using safety rules")
        decisions = _safety_exit_rules(open_positions)

    exit_decisions = []
    for d in decisions:
        action = d.get("action", "HOLD").upper()
        emoji  = "🔴" if action == "SELL" else "⚪"
        print(f"  {emoji} {action:<4} | {d.get('symbol',''):<22} | "
              f"{d.get('reasoning','')[:100]}")
        if action == "SELL":
            exit_decisions.append(d)

    print(f"\n  ✅ Exit review done — {len(exit_decisions)} to close")
    return exit_decisions

def _rule_based_fallback(candidates, style):
    """Fallback if Groq fails"""
    decisions = []
    for c in candidates:
        sent  = c.get("sentiment_score", 0.0)
        chg   = c.get("change_pct", 0.0)
        vol   = c.get("volume_spike", 1.0)
        trend = c.get("trend", "NEUTRAL")
        rsi   = c.get("rsi", 50)
        macd  = c.get("macd_signal", "NEUTRAL")
        candle= c.get("candle_signal", "NEUTRAL")

        if (chg > 0.5 and vol > 1.5 and trend == "BULLISH"
                and rsi < 70 and macd == "BULLISH"):
            action     = "BUY"
            confidence = 0.62
        elif chg < -0.5 and trend == "BEARISH" and macd == "BEARISH":
            action     = "SELL"
            confidence = 0.60
        else:
            action     = "HOLD"
            confidence = 0.40

        decisions.append({
            "symbol"    : c["symbol"],
            "action"    : action,
            "style"     : style,
            "confidence": confidence,
            "reasoning" : (f"Rule-based: {trend} trend, RSI {rsi}, "
                           f"MACD {macd}, candle {candle}, "
                           f"sentiment {sent:+.2f}"),
        })
    return decisions

def _safety_exit_rules(positions):
    """Safety fallback for exit reasoning"""
    decisions = []
    for p in positions:
        pnl_pct = p.get("pnl_pct", 0)
        style   = p.get("style", "swing")

        if pnl_pct <= -4.0:
            action  = "SELL"
            reason  = f"Safety stop loss — down {pnl_pct:.2f}%"
        elif pnl_pct >= 4.0 and style == "intraday":
            action  = "SELL"
            reason  = f"Safety take profit — up {pnl_pct:.2f}%"
        else:
            action  = "HOLD"
            reason  = "Within acceptable range — holding"

        decisions.append({
            "symbol"   : p["symbol"],
            "action"   : action,
            "reasoning": reason,
            "urgency"  : "high" if action == "SELL" else "low",
        })
    return decisions