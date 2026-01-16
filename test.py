import os
import time
import json
import logging
import ccxt
import talib
import numpy as np
from datetime import datetime
from dotenv import load_dotenv

# 스케줄러 및 Google GenAI 라이브러리
from apscheduler.schedulers.blocking import BlockingScheduler
from google import genai
from google.genai import types

# 1. 설정 및 초기화
load_dotenv()  # .env 파일에서 API 키 로드
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
BINANCE_API_KEY = os.getenv("BINANCE_ACCESS_KEY")  # (선택) 실제 매매 시 필요
BINANCE_SECRET = os.getenv("BINANCE_SECRET_KEY")  # (선택) 실제 매매 시 필요

# 로깅 설정
logging.basicConfig(level=logging.INFO, format='[%(asctime)s] %(message)s')
logger = logging.getLogger()


class GeniusTrader:
    def __init__(self):
        # Gemini 클라이언트 초기화 (google-genai 최신 라이브러리 사용)
        self.ai_client = genai.Client(api_key=GEMINI_API_KEY)

        # 거래소 초기화 (데이터 조회용으로 바이낸스 사용, 실제 매매는 Gemini 등 어디든 가능)
        self.exchange = ccxt.binance({
            'apiKey': BINANCE_API_KEY,
            'secret': BINANCE_SECRET,
            'enableRateLimit': True,
            'options': {'defaultType': 'future'}  # 선물 거래 기준
        })

        self.symbol = 'BTC/USDT'
        self.timeframe = '15m'
        self.limit = 200  # TA-Lib 계산을 위해 넉넉히 가져옴

    def fetch_market_data(self):
        """거래소에서 캔들 데이터(OHLCV) 가져오기"""
        try:
            ohlcv = self.exchange.fetch_ohlcv(self.symbol, self.timeframe, limit=self.limit)
            # numpy 배열로 변환 (TA-Lib 사용을 위해)
            closes = np.array([x[4] for x in ohlcv])
            highs = np.array([x[2] for x in ohlcv])
            lows = np.array([x[3] for x in ohlcv])
            volumes = np.array([x[5] for x in ohlcv])
            return ohlcv, closes, highs, lows, volumes
        except Exception as e:
            logger.error(f"데이터 수집 오류: {e}")
            return None, None, None, None, None

    def calculate_macro_indicators(self, closes, highs, lows, volumes):
        """Python이 담당하는 거시적 지표 계산 (ADX, MFI 추가)"""
        # 1. 추세 & 모멘텀
        ma200 = talib.SMA(closes, timeperiod=200)
        ma50 = talib.SMA(closes, timeperiod=50)
        rsi = talib.RSI(closes, timeperiod=14)

        # 2. [NEW] 추세 강도 (ADX)
        # ADX가 높을수록 추세가 강함 (25 이상: 추세장, 20 이하: 횡보장)
        adx = talib.ADX(highs, lows, closes, timeperiod=14)

        # 3. [NEW] 자금 흐름 (MFI)
        # 거래량이 실린 모멘텀 확인. RSI와 비교하여 다이버전스 포착용
        mfi = talib.MFI(highs, lows, closes, volumes, timeperiod=14)

        # 4. 변동성 (볼린저 밴드)
        upper, middle, lower = talib.BBANDS(closes, timeperiod=20, nbdevup=2, nbdevdn=2)

        # 5. 지지/저항
        recent_high = np.max(highs[-50:])
        recent_low = np.min(lows[-50:])

        return {
            "current_price": closes[-1],
            "ma200": ma200[-1],
            "ma50": ma50[-1],
            "rsi": rsi[-1],
            "adx": adx[-1],  # 추가됨
            "mfi": mfi[-1],  # 추가됨
            "bb_upper": upper[-1],
            "bb_lower": lower[-1],
            "resistance_level": recent_high,
            "support_level": recent_low,
            "trend": "UP" if closes[-1] > ma200[-1] else "DOWN"
        }

    def ask_gemini_brain(self, macro_data, recent_candles):
        """ADX와 MFI 정보를 포함하여 더 정교한 질문 던지기"""

        # 캔들 문자열 변환 로직은 기존과 동일...
        candle_str = ""
        for i, candle in enumerate(recent_candles):
            dt = datetime.fromtimestamp(candle[0]/1000).strftime('%H:%M')
            candle_str += f"[{i+1}] T:{dt}, O:{candle[1]}, H:{candle[2]}, L:{candle[3]}, C:{candle[4]}, V:{candle[5]}\n"

        # [업그레이드된 프롬프트]
        prompt = f"""
        당신은 데이터 간의 상관관계(Correlation)와 괴리(Divergence)를 분석하는 퀀트 전문가입니다.

        [거시적 지표 분석]
        1. 추세 강도 (ADX): {macro_data['adx']:.2f} 
           - (참고: 25 이하면 추세 약함/횡보, 30 이상이면 강한 추세 진행 중)
        2. 자금 흐름 (MFI): {macro_data['mfi']:.2f} vs RSI: {macro_data['rsi']:.2f}
           - (핵심: RSI는 높은데 MFI가 낮다면 '거래량 없는 가짜 상승' 가능성 의심)
        3. 현재가 위치: {macro_data['current_price']} (볼린저 상단: {macro_data['bb_upper']:.2f})
        
        [미시적 캔들 패턴 (최근 7개)]
        {candle_str}

        [분석 미션]
        1. ADX를 통해 현재 움직임이 '일시적 잡음'인지 '진짜 추세 시작'인지 평가하시오.
        2. RSI와 MFI 간의 다이버전스(괴리)가 있는지 확인하시오.
        3. 위 정보를 종합하여 매매 결정을 내리시오.

        반드시 아래 JSON 형식으로만 답변하시오:
        {{
            "decision": "BUY" or "SELL" or "WAIT",
            "confidence": <int 1-100>,
            "reason": "왜 이렇게 결론을 내렸는지 한 문장으로 요약",
            "take_profit": <float>,
            "stop_loss": <float>
        }}
        """

        try:
            for i in ['gemini-2.5-flash-lite', 'gemini-2.5-flash', 'gemini-3-flash-preview', 'gemini-3-pro-preview']:
                # Google GenAI 호출
                response = self.ai_client.models.generate_content(
                    model=i,  # 또는 gemini-1.5-pro (성능/속도 고려 선택)
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json"  # JSON 응답 강제
                    )
                )
                print(response.text)

            # 응답 파싱
            result = json.loads(response.text)
            return result
        except Exception as e:
            logger.error(f"Gemini API 호출 실패: {e}")
            return {"decision": "WAIT", "confidence": 0, "reason": "API Error"}

    def run_strategy(self):
        logger.info("=== 전략 실행 시작 ===")

        # 1. 데이터 수집
        ohlcv, closes, highs, lows, volumes = self.fetch_market_data()
        if ohlcv is None: return

        # 2. Python 거시 분석 (1차 필터)
        macro = self.calculate_macro_indicators(closes, highs, lows, volumes)

        # 3. 1차 필터링 로직 (API 절약의 핵심)
        # 예: RSI가 40~60 사이의 애매한 구간이면서 횡보장이면 굳이 AI에게 묻지 않고 패스
        is_volatile = (macro['current_price'] > macro['bb_upper'] * 0.995) or (
                    macro['current_price'] < macro['bb_lower'] * 1.005)
        is_rsi_extreme = macro['rsi'] > 65 or macro['rsi'] < 35

        # 3. [업그레이드된 필터링 로직]
        # 목표: "거래량이 실린 의미 있는 변동성"일 때만 AI 호출

        # 조건 A: 볼린저 밴드 이탈 (기존과 동일)
        bb_breakout = (macro['current_price'] > macro['bb_upper']) or (macro['current_price'] < macro['bb_lower'])

        # 조건 B: [NEW] 추세가 살아있거나(ADX>20) OR 과매수/과매도(RSI Extreme)
        meaningful_move = (macro['adx'] > 20) or (macro['rsi'] > 70 or macro['rsi'] < 30)

        print(f"adx : {macro['adx']}")
        print(f"rsi : {macro['rsi']}")
        print(f"mfi : {macro['mfi']}")

        # # 조건 A와 B가 모두 만족되지 않으면 횡보장으로 간주하고 AI 호출 생략
        # if not (bb_breakout or meaningful_move):
        #     logger.info(f"💤 횡보장/약한 추세 (ADX:{macro['adx']:.1f}, RSI:{macro['rsi']:.1f}). Pass.")
        #     return

        # logger.info(f"⭐ 의미있는 움직임 감지! Gemini에게 정밀 분석 요청... (RSI: {macro['rsi']:.1f})")

        # 4. AI 미시 분석 요청 (최근 7개 캔들만 전달)
        recent_candles = ohlcv[-7:]
        ai_decision = self.ask_gemini_brain(macro, recent_candles)

        # 5. 결과 출력 및 매매 실행 (여기서는 로그로 대체)
        logger.info(f"🤖 Gemini 판단: {ai_decision['decision']} (확신도: {ai_decision['confidence']}%)")
        logger.info(f"📝 이유: {ai_decision['reason']}")
        logger.info(f"📝 익절가: {ai_decision['take_profit']}")
        logger.info(f"📝 손절가: {ai_decision['stop_loss']}")

        # # 실제 매매 로직 예시 (확신도 80% 이상일 때만)
        # if ai_decision['decision'] == "BUY" and ai_decision['confidence'] >= 80:
        #     logger.info(f"🚀 [매수 실행] 손절가: {ai_decision['stop_loss']}")
        #     # self.exchange.create_market_buy_order(...)
        # elif ai_decision['decision'] == "SELL" and ai_decision['confidence'] >= 80:
        #     logger.info(f"📉 [매도 실행] 손절가: {ai_decision['stop_loss']}")
        # # self.exchange.create_market_sell_order(...)


# 메인 실행부
if __name__ == "__main__":
    trader = GeniusTrader()

    # 스케줄러 설정: 매 15분마다 (00, 15, 30, 45분) 실행
    sched = BlockingScheduler()
    # 주의: 15분봉이 마감되는 시간보다 약 5초 뒤에 실행되도록 설정 (데이터 갱신 대기)
    sched.add_job(trader.run_strategy, 'cron', minute='0,15,30,45', second='5')

    logger.info("비트코인 AI 트레이딩 봇 가동 시작... (Ctrl+C로 종료)")

    # 최초 1회 즉시 실행 (테스트용)
    trader.run_strategy()

    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        pass