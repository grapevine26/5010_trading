import os
from dotenv import load_dotenv

# .env 파일 로드 (API 키 보안)
load_dotenv()


class Config:
    # --- 5010 전략 상수 ---
    SYMBOL = 'ETH/USDT'
    TIMEFRAME = '1m'  # 실행 루프는 1분봉 기준 (스나이핑)
    LEVERAGE = 50  # 레버리지 50배

    # 수익/손실 설정
    TARGET_ROI = 0.0022  # 목표 수익 0.22% (순수익 약 10%+)
    STOP_LOSS = 0.0030  # 손절 0.30%

    # 자금 관리
    SEED_ALLOCATION = 0.25  # 잔고의 25%만 투입

    # 저격 설정 (Sniper Settings)
    # 지지/저항선에 0.3% 이내로 근접하면 미리 지정가 주문 설치
    SNIPE_THRESHOLD = 0.003

    # [추가] 프론트 러닝 설정 (지지선보다 0.05% 위에서 매수 / 저항선보다 0.05% 아래서 매도)
    FRONT_RUN_PCT = 0.0005

    # --- API KEYS ---
    BINANCE_API_KEY = os.getenv('BINANCE_API_KEY')
    BINANCE_SECRET = os.getenv('BINANCE_SECRET_KEY')
    GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')