import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yfinance as yf
from datetime import datetime, timedelta

def get_fundamentals(symbol):
    """
    Fetch fundamental data for swing trade evaluation.
    Uses yfinance — free, no API key needed.
    """
    try:
        ticker = yf.Ticker(symbol)
        info   = ticker.info or {}

        # ── Valuation ──
        pe_ratio     = info.get("trailingPE")
        pb_ratio     = info.get("priceToBook")
        ev_ebitda    = info.get("enterpriseToEbitda")

        # ── Growth ──
        revenue_growth  = info.get("revenueGrowth")
        earnings_growth = info.get("earningsGrowth")
        eps             = info.get("trailingEps")
        eps_forward     = info.get("forwardEps")

        # ── Quality ──
        roe             = info.get("returnOnEquity")
        roa             = info.get("returnOnAssets")
        profit_margins  = info.get("profitMargins")
        gross_margins   = info.get("grossMargins")

        # ── Financial Health ──
        debt_to_equity  = info.get("debtToEquity")
        current_ratio   = info.get("currentRatio")
        free_cashflow   = info.get("freeCashflow")

        # ── Ownership (critical for Indian markets) ──
        promoter_holding = info.get("heldPercentInsiders")
        fii_holding      = info.get("heldPercentInstitutions")

        # ── Market data ──
        market_cap      = info.get("marketCap")
        fifty_two_high  = info.get("fiftyTwoWeekHigh")
        fifty_two_low   = info.get("fiftyTwoWeekLow")
        current_price   = info.get("currentPrice") or info.get("regularMarketPrice")

        # ── Distance from 52-week levels ──
        dist_from_high = (
            round(((current_price - fifty_two_high) / fifty_two_high) * 100, 2)
            if current_price and fifty_two_high else None
        )
        dist_from_low = (
            round(((current_price - fifty_two_low) / fifty_two_low) * 100, 2)
            if current_price and fifty_two_low else None
        )

        # ── Earnings calendar ──
        is_near_earnings = False
        days_to_earnings = None
        try:
            calendar = ticker.calendar
            if calendar is not None and not calendar.empty:
                earnings_date = calendar.iloc[0].get("Earnings Date")
                if earnings_date:
                    if hasattr(earnings_date, 'date'):
                        earnings_date = earnings_date.date()
                    days_to_earnings = (earnings_date - datetime.now().date()).days
                    is_near_earnings = abs(days_to_earnings) <= 3
        except Exception:
            pass

        # ── Fundamental score (Indian market weighted) ──
        score = 0.0
        flags = []

        # Revenue growth (most important for India)
        if revenue_growth is not None:
            if revenue_growth > 0.20:
                score += 2.0
                flags.append(f"Strong revenue growth {revenue_growth*100:.1f}%")
            elif revenue_growth > 0.10:
                score += 1.0
                flags.append(f"Moderate revenue growth {revenue_growth*100:.1f}%")
            elif revenue_growth < 0:
                score -= 1.5
                flags.append(f"Revenue declining {revenue_growth*100:.1f}%")

        # PE ratio (penalise overvalued)
        if pe_ratio is not None:
            if pe_ratio < 15:
                score += 1.5
                flags.append(f"Attractive PE {pe_ratio:.1f}")
            elif pe_ratio > 40:
                score -= 1.0
                flags.append(f"Expensive PE {pe_ratio:.1f}")

        # Debt (very important for Indian companies)
        if debt_to_equity is not None:
            if debt_to_equity < 30:
                score += 1.0
                flags.append(f"Low debt D/E {debt_to_equity:.1f}")
            elif debt_to_equity > 100:
                score -= 1.5
                flags.append(f"High debt D/E {debt_to_equity:.1f}")

        # ROE (business quality)
        if roe is not None:
            if roe > 0.20:
                score += 1.5
                flags.append(f"High ROE {roe*100:.1f}%")
            elif roe < 0.08:
                score -= 0.5
                flags.append(f"Low ROE {roe*100:.1f}%")

        # Promoter holding (critical India signal)
        if promoter_holding is not None:
            if promoter_holding > 0.50:
                score += 1.0
                flags.append(f"High promoter holding {promoter_holding*100:.1f}%")
            elif promoter_holding < 0.30:
                score -= 1.0
                flags.append(f"Low promoter holding {promoter_holding*100:.1f}%")

        # Near earnings — risky
        if is_near_earnings:
            score -= 2.0
            flags.append(f"⚠️ Earnings in {days_to_earnings} days — HIGH RISK")

        # Fundamental label
        if score >= 3.0:
            fund_label = "STRONG"
        elif score >= 1.0:
            fund_label = "GOOD"
        elif score >= -1.0:
            fund_label = "NEUTRAL"
        elif score >= -2.0:
            fund_label = "WEAK"
        else:
            fund_label = "AVOID"

        return {
            "symbol"          : symbol,
            "pe_ratio"        : round(pe_ratio, 2)        if pe_ratio        else None,
            "pb_ratio"        : round(pb_ratio, 2)        if pb_ratio        else None,
            "revenue_growth"  : round(revenue_growth*100, 2) if revenue_growth else None,
            "earnings_growth" : round(earnings_growth*100, 2) if earnings_growth else None,
            "eps"             : eps,
            "roe"             : round(roe*100, 2)         if roe             else None,
            "debt_to_equity"  : round(debt_to_equity, 2) if debt_to_equity  else None,
            "profit_margins"  : round(profit_margins*100, 2) if profit_margins else None,
            "promoter_holding": round(promoter_holding*100, 2) if promoter_holding else None,
            "fii_holding"     : round(fii_holding*100, 2) if fii_holding     else None,
            "market_cap"      : market_cap,
            "dist_from_52h"   : dist_from_high,
            "dist_from_52l"   : dist_from_low,
            "is_near_earnings": is_near_earnings,
            "days_to_earnings": days_to_earnings,
            "fund_score"      : round(score, 2),
            "fund_label"      : fund_label,
            "fund_flags"      : flags,
        }

    except Exception as e:
        print(f"  ⚠️  Fundamentals failed for {symbol}: {e}")
        return {
            "symbol"   : symbol,
            "fund_score": 0.0,
            "fund_label": "UNKNOWN",
            "fund_flags": [],
        }