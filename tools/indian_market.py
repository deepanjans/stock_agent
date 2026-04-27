import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests
import yfinance as yf
from datetime import datetime
import pytz

IST = pytz.timezone("Asia/Kolkata")

def get_india_vix():
    """
    India VIX — fear index.
    < 15  : Low fear, markets calm
    15-20 : Moderate volatility
    > 20  : High fear, avoid intraday
    > 25  : Extreme fear, only hedge trades
    """
    try:
        vix    = yf.Ticker("^INDIAVIX")
        hist   = vix.history(period="2d")
        if hist.empty:
            return None
        value  = round(float(hist["Close"].iloc[-1]), 2)
        prev   = round(float(hist["Close"].iloc[-2]), 2) if len(hist) > 1 else value
        change = round(((value - prev) / prev) * 100, 2)

        if value < 15:
            label = "LOW"
            safe  = True
        elif value < 20:
            label = "MODERATE"
            safe  = True
        elif value < 25:
            label = "HIGH"
            safe  = False
        else:
            label = "EXTREME"
            safe  = False

        return {
            "value" : value,
            "change": change,
            "label" : label,
            "safe_to_trade": safe,
            "interpretation": (
                f"India VIX at {value} ({label}) — "
                f"{'Market calm, good for intraday' if safe else 'High volatility, avoid aggressive intraday'}"
            )
        }
    except Exception as e:
        print(f"  ⚠️  VIX fetch failed: {e}")
        return None


def get_nifty_trend():
    """
    Overall Nifty 50 trend — critical context for all trades.
    If Nifty is falling, don't buy anything.
    """
    try:
        nifty  = yf.Ticker("^NSEI")
        hist   = nifty.history(period="5d", interval="1d")
        if hist.empty:
            return None

        current  = float(hist["Close"].iloc[-1])
        prev     = float(hist["Close"].iloc[-2])
        week_ago = float(hist["Close"].iloc[0])

        day_change  = round(((current - prev) / prev) * 100, 2)
        week_change = round(((current - week_ago) / week_ago) * 100, 2)

        # Intraday trend from 1min data
        intraday = nifty.history(period="1d", interval="5m")
        if not intraday.empty:
            open_price   = float(intraday["Open"].iloc[0])
            current_live = float(intraday["Close"].iloc[-1])
            intraday_chg = round(((current_live - open_price) / open_price) * 100, 2)
        else:
            intraday_chg = day_change

        if day_change > 0.5 and week_change > 0:
            trend = "STRONGLY_BULLISH"
        elif day_change > 0:
            trend = "BULLISH"
        elif day_change > -0.5:
            trend = "FLAT"
        elif day_change > -1:
            trend = "BEARISH"
        else:
            trend = "STRONGLY_BEARISH"

        return {
            "current"      : current,
            "day_change"   : day_change,
            "week_change"  : week_change,
            "intraday_chg" : intraday_chg,
            "trend"        : trend,
            "interpretation": (
                f"Nifty {trend.replace('_',' ')} — "
                f"day: {day_change:+.2f}%, week: {week_change:+.2f}%"
            )
        }
    except Exception as e:
        print(f"  ⚠️  Nifty trend fetch failed: {e}")
        return None


def get_fii_dii_data():
    """
    FII/DII flow data from NSE.
    Most important Indian market signal.
    Net FII buying = bullish, Net FII selling = bearish.
    """
    try:
        headers = {
            "User-Agent"  : "Mozilla/5.0",
            "Referer"     : "https://www.nseindia.com",
            "Accept"      : "application/json",
        }
        session = requests.Session()
        session.get("https://www.nseindia.com", headers=headers, timeout=10)

        url      = "https://www.nseindia.com/api/fiidiiTradeReact"
        response = session.get(url, headers=headers, timeout=10)
        data     = response.json()

        if not data:
            return None

        # Latest entry
        latest   = data[0] if isinstance(data, list) else data

        fii_buy  = float(str(latest.get("buyValue",  "0")).replace(",", ""))
        fii_sell = float(str(latest.get("sellValue", "0")).replace(",", ""))
        fii_net  = round(fii_buy - fii_sell, 2)

        if fii_net > 1000:
            label = "STRONGLY_BULLISH"
        elif fii_net > 0:
            label = "BULLISH"
        elif fii_net > -1000:
            label = "BEARISH"
        else:
            label = "STRONGLY_BEARISH"

        return {
            "fii_buy"  : fii_buy,
            "fii_sell" : fii_sell,
            "fii_net"  : fii_net,
            "label"    : label,
            "interpretation": (
                f"FII net {'bought' if fii_net > 0 else 'sold'} "
                f"₹{abs(fii_net):,.0f} Cr — {label.replace('_',' ')}"
            )
        }
    except Exception as e:
        print(f"  ⚠️  FII/DII fetch failed: {e}")
        return None


def get_sector_trends():
    """
    Track NSE sectoral indices to know which sectors are hot.
    Indian market rotates sectors heavily.
    """
    sectors = {
        "IT"         : "^CNXIT",
        "Bank"       : "^NSEBANK",
        "Pharma"     : "^CNXPHARMA",
        "Auto"       : "^CNXAUTO",
        "FMCG"       : "^CNXFMCG",
        "Metal"      : "^CNXMETAL",
        "Energy"     : "^CNXENERGY",
        "Realty"     : "^CNXREALTY",
        "Infra"      : "^CNXINFRA",
        "MidCap"     : "^NSMIDCP",
    }

    trends = {}
    for name, ticker_sym in sectors.items():
        try:
            t    = yf.Ticker(ticker_sym)
            hist = t.history(period="2d")
            if not hist.empty and len(hist) >= 2:
                curr  = float(hist["Close"].iloc[-1])
                prev  = float(hist["Close"].iloc[-2])
                chg   = round(((curr - prev) / prev) * 100, 2)
                trends[name] = {
                    "change": chg,
                    "trend" : "BULLISH" if chg > 0 else "BEARISH"
                }
        except Exception:
            pass

    # Sort by performance
    if trends:
        best  = sorted(trends.items(), key=lambda x: x[1]["change"], reverse=True)
        worst = sorted(trends.items(), key=lambda x: x[1]["change"])

        return {
            "sectors"    : trends,
            "best_sector": best[0][0]  if best  else None,
            "worst_sector": worst[0][0] if worst else None,
            "interpretation": (
                f"Leading: {best[0][0]} ({best[0][1]['change']:+.2f}%) | "
                f"Lagging: {worst[0][0]} ({worst[0][1]['change']:+.2f}%)"
                if best and worst else "Sector data unavailable"
            )
        }

    return None


def get_market_context():
    """
    Full Indian market context in one call.
    Called once per cycle — results shared across all agents.
    """
    print("  📊 Fetching Indian market context...")

    vix     = get_india_vix()
    nifty   = get_nifty_trend()
    fii_dii = get_fii_dii_data()
    sectors = get_sector_trends()

    context = {
        "vix"    : vix,
        "nifty"  : nifty,
        "fii_dii": fii_dii,
        "sectors": sectors,
    }

    # Overall market verdict
    signals = []
    if vix and not vix["safe_to_trade"]:
        signals.append("HIGH_VIX")
    if nifty and "BEARISH" in nifty["trend"]:
        signals.append("NIFTY_BEARISH")
    if fii_dii and "BEARISH" in fii_dii["label"]:
        signals.append("FII_SELLING")

    if len(signals) >= 2:
        context["verdict"]         = "AVOID_AGGRESSIVE_TRADES"
        context["verdict_reason"]  = f"Multiple bearish signals: {', '.join(signals)}"
    elif len(signals) == 1:
        context["verdict"]         = "CAUTIOUS"
        context["verdict_reason"]  = f"One bearish signal: {signals[0]}"
    else:
        context["verdict"]         = "FAVORABLE"
        context["verdict_reason"]  = "Market conditions favorable for trading"

    # Print summary
    print(f"  🇮🇳 Market Context:")
    if vix:
        print(f"     VIX    : {vix['value']} ({vix['label']}) {vix['interpretation']}")
    if nifty:
        print(f"     Nifty  : {nifty['trend']} | Day: {nifty['day_change']:+.2f}%")
    if fii_dii:
        print(f"     FII/DII: {fii_dii['interpretation']}")
    if sectors:
        print(f"     Sectors: {sectors['interpretation']}")
    print(f"     Verdict: {context['verdict']} — {context['verdict_reason']}")

    return context


if __name__ == "__main__":
    ctx = get_market_context()
    print("\nFull context:", ctx)