import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import numpy as np

# ── Candlestick Pattern Detection ──────────────────────────────────────────

def detect_candlestick_patterns(hist):
    """
    Detect key candlestick patterns from OHLC data.
    Returns list of (pattern_name, signal, confidence, description)
    """
    patterns = []

    if len(hist) < 3:
        return patterns

    # Extract last 3 candles
    candles = []
    for i in [-3, -2, -1]:
        row = hist.iloc[i]
        o, h, l, c = float(row.Open), float(row.High), float(row.Low), float(row.Close)
        body       = abs(c - o)
        rng        = h - l if h != l else 0.0001
        upper_wick = h - max(o, c)
        lower_wick = min(o, c) - l
        is_green   = c >= o
        candles.append({
            "o": o, "h": h, "l": l, "c": c,
            "body": body, "range": rng,
            "upper_wick": upper_wick,
            "lower_wick": lower_wick,
            "is_green": is_green,
            "is_red": not is_green,
        })

    c1, c2, c3 = candles[0], candles[1], candles[2]

    # ── Single candle patterns (today = c3) ──

    # Hammer — bullish reversal after downtrend
    if (c3["lower_wick"] >= 2 * c3["body"]
            and c3["upper_wick"] <= c3["body"] * 0.3
            and c3["body"] > 0):
        patterns.append((
            "HAMMER", "BULLISH", 0.72,
            "Long lower wick — buyers rejected lower prices, reversal likely"
        ))

    # Inverted Hammer — potential bullish reversal
    if (c3["upper_wick"] >= 2 * c3["body"]
            and c3["lower_wick"] <= c3["body"] * 0.3
            and c3["is_green"]
            and c3["body"] > 0):
        patterns.append((
            "INVERTED_HAMMER", "BULLISH", 0.60,
            "Upper wick shows buying pressure — potential reversal"
        ))

    # Shooting Star — bearish reversal after uptrend
    if (c3["upper_wick"] >= 2 * c3["body"]
            and c3["lower_wick"] <= c3["body"] * 0.3
            and c3["is_red"]
            and c3["body"] > 0):
        patterns.append((
            "SHOOTING_STAR", "BEARISH", 0.72,
            "Long upper wick — sellers rejected higher prices, reversal likely"
        ))

    # Hanging Man — bearish reversal
    if (c3["lower_wick"] >= 2 * c3["body"]
            and c3["upper_wick"] <= c3["body"] * 0.3
            and c3["is_red"]
            and c3["body"] > 0):
        patterns.append((
            "HANGING_MAN", "BEARISH", 0.65,
            "Hanging man — potential bearish reversal signal"
        ))

    # Doji — indecision
    if c3["body"] <= c3["range"] * 0.1:
        patterns.append((
            "DOJI", "NEUTRAL", 0.55,
            "Doji — market indecision, watch next candle for direction"
        ))

    # Marubozu — strong momentum candle
    if c3["body"] >= c3["range"] * 0.90:
        direction = "BULLISH" if c3["is_green"] else "BEARISH"
        patterns.append((
            "MARUBOZU", direction, 0.78,
            f"Strong {direction.lower()} candle with no wicks — "
            f"{'buyers' if direction == 'BULLISH' else 'sellers'} in full control"
        ))

    # ── Two candle patterns (c2 = yesterday, c3 = today) ──

    # Bullish Engulfing
    if (c2["is_red"] and c3["is_green"]
            and c3["o"] <= c2["c"]
            and c3["c"] >= c2["o"]
            and c3["body"] > c2["body"]):
        patterns.append((
            "BULLISH_ENGULFING", "BULLISH", 0.82,
            "Green candle engulfs previous red — strong bullish reversal"
        ))

    # Bearish Engulfing
    if (c2["is_green"] and c3["is_red"]
            and c3["o"] >= c2["c"]
            and c3["c"] <= c2["o"]
            and c3["body"] > c2["body"]):
        patterns.append((
            "BEARISH_ENGULFING", "BEARISH", 0.82,
            "Red candle engulfs previous green — strong bearish reversal"
        ))

    # Bullish Harami — potential reversal
    if (c2["is_red"] and c3["is_green"]
            and c3["o"] > c2["c"]
            and c3["c"] < c2["o"]
            and c3["body"] < c2["body"] * 0.5):
        patterns.append((
            "BULLISH_HARAMI", "BULLISH", 0.62,
            "Small green inside previous red — bearish trend weakening"
        ))

    # Bearish Harami
    if (c2["is_green"] and c3["is_red"]
            and c3["o"] < c2["c"]
            and c3["c"] > c2["o"]
            and c3["body"] < c2["body"] * 0.5):
        patterns.append((
            "BEARISH_HARAMI", "BEARISH", 0.62,
            "Small red inside previous green — bullish trend weakening"
        ))

    # Tweezer Top (bearish)
    if (c2["is_green"] and c3["is_red"]
            and abs(c2["h"] - c3["h"]) < c2["range"] * 0.02):
        patterns.append((
            "TWEEZER_TOP", "BEARISH", 0.68,
            "Same high two days — resistance confirmed, reversal likely"
        ))

    # Tweezer Bottom (bullish)
    if (c2["is_red"] and c3["is_green"]
            and abs(c2["l"] - c3["l"]) < c2["range"] * 0.02):
        patterns.append((
            "TWEEZER_BOTTOM", "BULLISH", 0.68,
            "Same low two days — support confirmed, reversal likely"
        ))

    # ── Three candle patterns ──

    # Morning Star — strong bullish reversal
    if (c1["is_red"]
            and c2["body"] < c2["range"] * 0.3
            and c3["is_green"]
            and c3["c"] > (c1["o"] + c1["c"]) / 2
            and c1["body"] > c1["range"] * 0.5):
        patterns.append((
            "MORNING_STAR", "BULLISH", 0.87,
            "Morning star — strong 3-candle bullish reversal pattern"
        ))

    # Evening Star — strong bearish reversal
    if (c1["is_green"]
            and c2["body"] < c2["range"] * 0.3
            and c3["is_red"]
            and c3["c"] < (c1["o"] + c1["c"]) / 2
            and c1["body"] > c1["range"] * 0.5):
        patterns.append((
            "EVENING_STAR", "BEARISH", 0.87,
            "Evening star — strong 3-candle bearish reversal pattern"
        ))

    # Three White Soldiers — strong bullish
    if (c1["is_green"] and c2["is_green"] and c3["is_green"]
            and c2["c"] > c1["c"] and c3["c"] > c2["c"]
            and c1["body"] > c1["range"] * 0.5
            and c2["body"] > c2["range"] * 0.5
            and c3["body"] > c3["range"] * 0.5):
        patterns.append((
            "THREE_WHITE_SOLDIERS", "BULLISH", 0.85,
            "Three consecutive strong green candles — powerful bullish momentum"
        ))

    # Three Black Crows — strong bearish
    if (c1["is_red"] and c2["is_red"] and c3["is_red"]
            and c2["c"] < c1["c"] and c3["c"] < c2["c"]
            and c1["body"] > c1["range"] * 0.5
            and c2["body"] > c2["range"] * 0.5
            and c3["body"] > c3["range"] * 0.5):
        patterns.append((
            "THREE_BLACK_CROWS", "BEARISH", 0.85,
            "Three consecutive strong red candles — powerful bearish momentum"
        ))

    return patterns


def get_support_resistance(hist, lookback=20):
    """
    Find support and resistance levels.
    Also detects breakouts — very important for Indian markets.
    """
    recent  = hist.tail(lookback)
    current = float(hist["Close"].iloc[-1])
    today_v = float(hist["Volume"].iloc[-1])
    avg_v   = float(hist["Volume"].mean())

    highs = recent["High"].values.tolist()
    lows  = recent["Low"].values.tolist()

    # Resistance: highs above current price
    resistances = sorted([h for h in highs if h > current])
    # Support: lows below current price
    supports    = sorted([l for l in lows if l < current], reverse=True)

    nearest_resistance = resistances[0] if resistances else None
    nearest_support    = supports[0]    if supports    else None

    dist_to_resistance = (
        round(((nearest_resistance - current) / current) * 100, 2)
        if nearest_resistance else None
    )
    dist_to_support = (
        round(((current - nearest_support) / current) * 100, 2)
        if nearest_support else None
    )

    # Breakout: price above 20-day high with volume confirmation
    prev_high   = max(highs[:-1]) if len(highs) > 1 else current
    is_breakout = (current > prev_high and today_v > avg_v * 1.5)

    # Breakdown: price below 20-day low with volume
    prev_low     = min(lows[:-1]) if len(lows) > 1 else current
    is_breakdown = (current < prev_low and today_v > avg_v * 1.5)

    return {
        "nearest_support"   : round(nearest_support, 2)    if nearest_support    else None,
        "nearest_resistance": round(nearest_resistance, 2) if nearest_resistance else None,
        "dist_to_support"   : dist_to_support,
        "dist_to_resistance": dist_to_resistance,
        "is_breakout"       : is_breakout,
        "is_breakdown"      : is_breakdown,
    }


def get_candlestick_summary(patterns):
    """
    Summarise multiple patterns into one overall signal.
    Weighted by confidence.
    """
    if not patterns:
        return {"signal": "NEUTRAL", "score": 0.0, "patterns": []}

    bull_score = sum(conf for _, sig, conf, _ in patterns if sig == "BULLISH")
    bear_score = sum(conf for _, sig, conf, _ in patterns if sig == "BEARISH")
    neut_score = sum(conf for _, sig, conf, _ in patterns if sig == "NEUTRAL")

    total = bull_score + bear_score + neut_score or 1

    if bull_score > bear_score and bull_score > neut_score:
        signal = "BULLISH"
        score  = round(bull_score / total, 3)
    elif bear_score > bull_score and bear_score > neut_score:
        signal = "BEARISH"
        score  = round(-bear_score / total, 3)
    else:
        signal = "NEUTRAL"
        score  = 0.0

    pattern_names = [name for name, _, _, _ in patterns]

    return {
        "signal"  : signal,
        "score"   : score,
        "patterns": pattern_names,
        "details" : [
            {"name": n, "signal": s, "confidence": c, "description": d}
            for n, s, c, d in patterns
        ],
    }