import sys
import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import requests
import re
import json
from datetime import datetime
from groq import Groq
from config import GROQ_API_KEY, GROQ_MODEL, NEWS_SOURCES

client = Groq(api_key=GROQ_API_KEY)

def fetch_rss_headlines(url, source_name):
    """Fetch headlines from RSS feed"""
    try:
        headers  = {"User-Agent": "Mozilla/5.0"}
        response = requests.get(url, headers=headers, timeout=10)
        content  = response.text

        titles = re.findall(r"<title><!\[CDATA\[(.*?)\]\]></title>", content)
        if not titles:
            titles = re.findall(r"<title>(.*?)</title>", content)

        clean = []
        for t in titles:
            t = re.sub(r"<[^>]+>", "", t).strip()
            t = (t.replace("&amp;", "&")
                  .replace("&lt;", "<")
                  .replace("&gt;", ">")
                  .replace("&quot;", '"'))
            if len(t) > 20 and len(t) < 300:
                clean.append(t)

        return clean

    except Exception as e:
        print(f"  ⚠️  RSS failed for {source_name}: {e}")
        return []

def fetch_all_headlines():
    """Fetch from all Indian financial news sources"""
    all_headlines = []

    for source in NEWS_SOURCES:
        headlines = fetch_rss_headlines(source["url"], source["name"])
        all_headlines.extend(headlines)
        print(f"  📰 {source['name']}: {len(headlines)} headlines")

    # Deduplicate
    seen   = set()
    unique = []
    for h in all_headlines:
        if h not in seen:
            seen.add(h)
            unique.append(h)

    print(f"\n  📋 Total unique headlines: {len(unique)}")
    return unique

def analyse_sentiment_with_groq(headlines, candidates):
    """
    Use Groq LLM to analyse sentiment for all candidates at once.
    Far superior to FinBERT for Indian market terminology.
    One API call for all stocks — efficient.
    """
    symbols      = [c["symbol"].replace(".NS", "") for c in candidates]
    symbols_str  = ", ".join(symbols)
    headlines_str = "\n".join([f"- {h}" for h in headlines[:80]])

    prompt = f"""You are an expert Indian stock market analyst with deep knowledge of NSE/BSE.

Analyze these news headlines for sentiment about these specific stocks: {symbols_str}

Headlines:
{headlines_str}

Instructions:
- Score each stock mentioned from -1.0 (very bearish) to +1.0 (very bullish)
- Only include stocks that have relevant headlines
- Apply Indian market context:
  * FII net buying = bullish, FII net selling = bearish
  * RBI rate hike = bearish for banks/realty, bullish for rupee
  * SEBI action/penalty = bearish
  * Strong quarterly results (PAT up, revenue up) = bullish
  * Missed estimates = bearish
  * Promoter buying = bullish, promoter pledging/selling = bearish
  * Circuit breaker hit = extreme volatility signal
  * Broker "Buy" rating = mild bullish (+0.3 to +0.5)
  * Broker "Accumulate" = mild bullish (+0.2 to +0.4)
  * Broker "Reduce/Sell" = bearish (-0.3 to -0.6)
  * Order wins, contract awards = bullish
  * Debt default, NPA rise = bearish
  * Management commentary (positive guidance) = bullish
  * Regulatory approval (USFDA, SEBI) = bullish for pharma

Return ONLY valid JSON, no explanation:
{{
  "SYMBOL": {{
    "score": 0.0,
    "label": "BULLISH" or "BEARISH" or "NEUTRAL",
    "headline": "most relevant headline",
    "reason": "one line explanation"
  }}
}}
Only include symbols with relevant headlines. Skip others entirely."""

    try:
        response = client.chat.completions.create(
            model       = GROQ_MODEL,
            messages    = [{"role": "user", "content": prompt}],
            temperature = 0.1,
        )
        raw = response.choices[0].message.content.strip()

        # Extract JSON
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        if match:
            return json.loads(match.group())
        return {}

    except Exception as e:
        print(f"  ⚠️  Groq sentiment failed: {e}")
        return {}

def run_sentiment_agent(candidates):
    """
    SENTIMENT AGENT (Groq-powered, Indian market aware)
    No FinBERT — Groq understands Indian financial context natively.
    """
    print("\n🤖 SENTIMENT AGENT: Analysing Indian market news...\n")
    timestamp     = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    all_headlines = fetch_all_headlines()

    print(f"\n  🤖 Sending to Groq for Indian market sentiment analysis...")
    sentiment_map = analyse_sentiment_with_groq(all_headlines, candidates)

    enriched = []
    for stock in candidates:
        symbol     = stock["symbol"]
        short_name = symbol.replace(".NS", "").upper()

        sent_data = sentiment_map.get(short_name, {})

        score     = sent_data.get("score", 0.0)
        label     = sent_data.get("label", "NEUTRAL")
        headline  = sent_data.get("headline", "")
        reason    = sent_data.get("reason", "")

        # Validate score range
        score = max(-1.0, min(1.0, float(score)))

        # Relabel based on score if needed
        if score > 0.1:
            label = "BULLISH"
        elif score < -0.1:
            label = "BEARISH"
        else:
            label = "NEUTRAL"

        enriched_stock = {
            **stock,
            "sentiment_score"    : score,
            "sentiment_label"    : label,
            "sentiment_headline" : headline,
            "sentiment_reason"   : reason,
            "headlines"          : [headline] if headline else [],
            "headlines_found"    : 1 if headline else 0,
            "sentiment_timestamp": timestamp,
        }
        enriched.append(enriched_stock)

        emoji = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "⚪"}.get(label, "⚪")
        print(f"  {emoji} {symbol:<24} "
              f"Score: {score:>+.3f} ({label})")
        if headline:
            print(f"      📰 {headline[:80]}")
        if reason:
            print(f"      💡 {reason}")

    print(f"\n✅ Sentiment complete for {len(enriched)} stocks")
    return enriched

if __name__ == "__main__":
    test_candidates = [
        {"symbol": "RELIANCE.NS",  "price": 2800},
        {"symbol": "INFY.NS",      "price": 1840},
        {"symbol": "HDFCBANK.NS",  "price": 1650},
        {"symbol": "AXISBANK.NS",  "price": 1100},
        {"symbol": "TATAMOTORS.NS","price": 950},
    ]
    results = run_sentiment_agent(test_candidates)
    for r in results:
        print(f"  {r['symbol']} → {r['sentiment_label']} ({r['sentiment_score']:+.3f})")