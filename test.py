import sys
import os
import json
import pandas as pd
from data_fetcher import BinanceDataFetcher
from brain import AITraderBrain
from config import Config


def run_test_analysis():
    LIMIT = 50
    TIMEFRAME = '1h'

    print("=== 🧪 5010 Strategy AI Analysis Test (Limit=20) ===")

    # 1. 모듈 초기화
    try:
        fetcher = BinanceDataFetcher()
        brain = AITraderBrain()
        print("✅ Modules Initialized.")
    except Exception as e:
        print(f"❌ Initialization Failed: {e}")
        return


    print(f"\n📡 Fetching {LIMIT} candles ({TIMEFRAME}) from Binance...")
    df = fetcher.fetch_ohlcv(timeframe=TIMEFRAME, limit=LIMIT)

    if df.empty:
        print("❌ Failed to fetch data.")
        return

    # 데이터 확인용 출력
    last_close = df.iloc[-1]['close']
    print(f"   Last Candle Time: {df.iloc[-1]['timestamp']}")
    print(f"   Current Price: {last_close}")
    print(f"   Data Range: {df.iloc[0]['timestamp']} ~ {df.iloc[-1]['timestamp']}")

    # 3. AI 전용 텍스트로 변환
    # data_fetcher.py의 get_price_text_for_clustering 함수가
    # 입력된 df의 길이에 맞춰 동적으로 처리하는지 확인 필요
    print("\n📝 Formatting data for AI...")
    price_text = fetcher.get_price_text_for_clustering(df, limit=LIMIT)

    print("-" * 40)
    print("[Prompt Preview sent to Gemini]")
    print(price_text.strip())
    print("-" * 40)

    # 4. AI 분석 요청
    print("\n🧠 Sending to Gemini Brain...")
    result = brain.analyze_market(price_text)

    # 5. 결과 출력
    print("\n=== 🎯 AI Analysis Result ===")
    print(json.dumps(result, indent=4, ensure_ascii=False))

    # 6. 결과 해석 가이드
    print("\n=== 🧐 Result Interpretation ===")
    support = result.get('support_level', 0)
    resistance = result.get('resistance_level', 0)

    if support == 0 or resistance == 0:
        print("❌ FAILED: AI could not find valid levels.")
    else:
        gap = (resistance - support) / support * 100
        print(f"✅ Box Range Detected: {gap:.2f}%")
        print(f"   Support: {support}")
        print(f"   Resistance: {resistance}")

        # 5010 전략 적합성 판단
        if gap < 0.5:
            print("⚠️ WARNING: Box is too tight (<0.5%). Risk of fakeouts.")
        else:
            print("👍 GOOD: Volatility is sufficient for 0.22% profit.")


if __name__ == "__main__":
    run_test_analysis()