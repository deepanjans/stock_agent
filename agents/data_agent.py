import sys
import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import yfinance as yf
import pandas as pd
import requests
import ta

from config import (MIN_PRICE, MAX_PRICE, MIN_VOLUME,
                    VOLUME_SPIKE_MIN, PRICE_CHANGE_MIN,
                    TOP_N_PICKS, SCAN_INDICES, VIRTUAL_CAPITAL,
                    MAX_POSITION_PCT)
from tools.technical_analysis import (
    detect_candlestick_patterns,
    get_support_resistance,
    get_candlestick_summary
)

def get_nse_universe():
    """Fetch NSE stocks from curated indices only"""
    try:
        print("📡 Fetching NSE universe...")
        headers     = {"User-Agent": "Mozilla/5.0"}
        all_symbols = set()
        base_url    = "https://archives.nseindia.com/content/indices/"

        for index_file in SCAN_INDICES:
            try:
                url      = base_url + index_file
                response = requests.get(url, headers=headers, timeout=10)
                df       = pd.read_csv(pd.io.common.StringIO(response.text))
                col      = "Symbol" if "Symbol" in df.columns else df.columns[0]
                symbols  = [s.strip() + ".NS" for s in df[col].tolist()]
                all_symbols.update(symbols)
                print(f"  ✅ {index_file}: {len(symbols)} stocks")
            except Exception as e:
                print(f"  ⚠️  Failed {index_file}: {e}")

        result = list(all_symbols)
        print(f"✅ Total universe: {len(result)} stocks")
        return result

    except Exception as e:
        print(f"⚠️  NSE fetch failed ({e}) — using fallback")
        return _fallback_symbols()

def _fallback_symbols():
    return [
        "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS",
        "ICICIBANK.NS", "HINDUNILVR.NS", "ITC.NS", "SBIN.NS",
        "BHARTIARTL.NS", "KOTAKBANK.NS", "LT.NS", "HCLTECH.NS",
        "AXISBANK.NS", "WIPRO.NS", "MARUTI.NS", "TITAN.NS",
        "SUNPHARMA.NS", "BAJFINANCE.NS", "ASIANPAINT.NS",
        "POWERGRID.NS", "NTPC.NS", "TECHM.NS", "TATAMOTORS.NS",
        "JSWSTEEL.NS", "ADANIENT.NS", "COALINDIA.NS",
    ]

def analyse_stock(symbol):
    """
    Full technical analysis for one stock.
    Includes: price, volume, MA, RSI, MACD, BB,
              candlestick patterns, support/resistance.
    """
    try:
        ticker = yf.Ticker(symbol)
        hist   = ticker.history(period="60d", interval="1d")

        if hist.empty or len(hist) < 20:
            return None

        # Need Open column for candlesticks
        if "Open" not in hist.columns:
            return None

        latest     = hist.iloc[-1]
        prev       = hist.iloc[-2]
        avg_volume = float(hist["Volume"].iloc[:-1].mean())

        price        = round(float(latest["Close"]), 2)
        price_change = round(
            ((float(latest["Close"]) - float(prev["Close"])) /
             float(prev["Close"])) * 100, 2
        )
        volume_spike = round(
            float(latest["Volume"]) / avg_volume, 2
        ) if avg_volume > 0 else 0
        volume = int(latest["Volume"])

        # ── Filters ──
        if not (MIN_PRICE <= price <= MAX_PRICE):
            return None
        if volume < MIN_VOLUME:
            return None
        if price > VIRTUAL_CAPITAL * MAX_POSITION_PCT:
            return None
        if (abs(price_change) < PRICE_CHANGE_MIN
                and volume_spike < VOLUME_SPIKE_MIN):
            return None

        # ── Moving Averages ──
        ma5  = float(hist["Close"].rolling(5).mean().iloc[-1])
        ma20 = float(hist["Close"].rolling(20).mean().iloc[-1])
        ma50 = float(hist["Close"].rolling(min(50, len(hist))).mean().iloc[-1])
        trend = "BULLISH" if ma5 > ma20 else "BEARISH"
        long_trend = "BULLISH" if price > ma50 else "BEARISH"

        # ── RSI ──
        rsi_series = ta.momentum.RSIIndicator(
            hist["Close"], window=14
        ).rsi()
        rsi = round(float(rsi_series.iloc[-1]), 2) if not rsi_series.empty else 50.0
        if rsi > 70:
            rsi_signal = "OVERBOUGHT"
        elif rsi < 30:
            rsi_signal = "OVERSOLD"
        else:
            rsi_signal = "NEUTRAL"

        # ── MACD ──
        macd_ind    = ta.trend.MACD(hist["Close"])
        macd_val    = float(macd_ind.macd().iloc[-1])
        macd_sig    = float(macd_ind.macd_signal().iloc[-1])
        macd_hist   = float(macd_ind.macd_diff().iloc[-1])
        macd_cross  = "BULLISH" if macd_val > macd_sig else "BEARISH"
        macd_momentum = "INCREASING" if macd_hist > 0 else "DECREASING"

        # ── Bollinger Bands ──
        bb        = ta.volatility.BollingerBands(hist["Close"])
        bb_upper  = float(bb.bollinger_hband().iloc[-1])
        bb_lower  = float(bb.bollinger_lband().iloc[-1])
        bb_mid    = float(bb.bollinger_mavg().iloc[-1])
        if price > bb_upper:
            bb_position = "ABOVE_UPPER"
        elif price < bb_lower:
            bb_position = "BELOW_LOWER"
        elif price > bb_mid:
            bb_position = "UPPER_HALF"
        else:
            bb_position = "LOWER_HALF"

        # ── Candlestick Patterns ──
        raw_patterns    = detect_candlestick_patterns(hist)
        candle_summary  = get_candlestick_summary(raw_patterns)

        # ── Support & Resistance ──
        sr = get_support_resistance(hist)

        # ── Composite Score ──
        rsi_bonus  = 0.2 if rsi_signal == "OVERSOLD" else -0.15 if rsi_signal == "OVERBOUGHT" else 0
        macd_bonus = 0.2 if macd_cross == "BULLISH" else -0.1
        candle_bonus = candle_summary["score"] * 0.3
        breakout_bonus = 0.5 if sr.get("is_breakout") else 0
        breakdown_penalty = -0.4 if sr.get("is_breakdown") else 0

        score = round(
            (abs(price_change) * 0.25) +
            (min(volume_spike, 5) * 0.20) +
            (1.0 if trend == "BULLISH" else 0.0) * 0.15 +
            rsi_bonus + macd_bonus +
            candle_bonus + breakout_bonus + breakdown_penalty,
            3
        )

        return {
            "symbol"          : symbol,
            "price"           : price,
            "change_pct"      : price_change,
            "volume_spike"    : volume_spike,
            "volume"          : volume,

            # Trend
            "trend"           : trend,
            "long_trend"      : long_trend,
            "ma5"             : round(ma5, 2),
            "ma20"            : round(ma20, 2),
            "ma50"            : round(ma50, 2),

            # Momentum
            "rsi"             : rsi,
            "rsi_signal"      : rsi_signal,
            "macd_signal"     : macd_cross,
            "macd_momentum"   : macd_momentum,

            # Volatility
            "bb_position"     : bb_position,
            "bb_upper"        : round(bb_upper, 2),
            "bb_lower"        : round(bb_lower, 2),

            # Candlesticks
            "candle_signal"   : candle_summary["signal"],
            "candle_score"    : candle_summary["score"],
            "candle_patterns" : candle_summary["patterns"],
            "candle_details"  : candle_summary["details"],

            # Support/Resistance
            "support"         : sr.get("nearest_support"),
            "resistance"      : sr.get("nearest_resistance"),
            "dist_to_support" : sr.get("dist_to_support"),
            "dist_to_resistance": sr.get("dist_to_resistance"),
            "is_breakout"     : sr.get("is_breakout", False),
            "is_breakdown"    : sr.get("is_breakdown", False),

            "score"           : score,
        }

    except Exception as e:
        return None

def run_data_agent():
    """
    DATA AGENT
    Scans NSE universe, applies technical analysis,
    returns top candidates for reasoning.
    """
    print("\n🤖 DATA AGENT: Starting stock discovery...\n")

    universe = get_nse_universe()
    scored   = []
    total    = len(universe)

    for i, symbol in enumerate(universe, 1):
        print(f"  [{i:>3}/{total}] {symbol:<25}", end="\r")
        result = analyse_stock(symbol)
        if result:
            scored.append(result)

    print(f"\n\n📊 {len(scored)} stocks passed filters out of {total} scanned")

    if not scored:
        print("⚠️  No stocks passed filters")
        return []

    # Sort by composite score
    top = sorted(scored, key=lambda x: x["score"], reverse=True)

    # Show top 15 in terminal
    display = top[:15]
    print(f"\n🏆 Top candidates:")
    for s in display:
        candle_str = (f" | 🕯️ {','.join(s['candle_patterns'][:2])}"
                      if s["candle_patterns"] else "")
        breakout_str = " 🚀BREAKOUT" if s["is_breakout"] else ""
        print(
            f"   {s['symbol']:<22} ₹{s['price']:<10.2f} "
            f"{s['change_pct']:>+.2f}%  "
            f"Vol:{s['volume_spike']:.2f}x  "
            f"RSI:{s['rsi']:.0f}  "
            f"{s['trend']:<8} "
            f"Score:{s['score']:.3f}"
            f"{candle_str}{breakout_str}"
        )

    return top[:TOP_N_PICKS * 3]

if __name__ == "__main__":
    candidates = run_data_agent()