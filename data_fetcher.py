import ccxt
import pandas as pd
from config import Config


class BinanceDataFetcher:
    def __init__(self):
        self.exchange = ccxt.binance({
            'apiKey': Config.BINANCE_API_KEY,
            'secret': Config.BINANCE_SECRET,
            'options': {'defaultType': 'future'},
            'enableRateLimit': True
        })

    def fetch_ohlcv(self, timeframe=Config.TIMEFRAME, limit=100):
        """
        [수정됨] 미완성 캔들 제거 로직 추가
        """
        try:
            # 바이낸스는 '현재 진행 중인 캔들'까지 포함해서 줍니다.
            # 그래서 limit + 1개를 요청해서 넉넉하게 받습니다.
            bars = self.exchange.fetch_ohlcv(Config.SYMBOL, timeframe=timeframe, limit=limit + 1)

            df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

            # [핵심 수정] 마지막 행(진행 중인 캔들) 삭제
            # 이렇게 하면 항상 'Close(종가)'가 확정된 캔들만 남습니다.
            if not df.empty:
                df = df.iloc[:-1]

            return df

        except Exception as e:
            print(f"⚠️ [Data Error] Fetch failed: {e}")
            return pd.DataFrame()

    def get_price_text_for_clustering(self, df, limit=100):
        """
        [수정됨] Raw OHLCV 모드
        가공 없이 시간순 데이터를 그대로 텍스트로 변환하여 AI에게 전달
        """
        if df.empty: return ""

        recent_df = df.tail(limit)

        # 헤더 생성
        data_text = "Timestamp | Open | High | Low | Close | Volume\n"
        data_text += "-" * 60 + "\n"

        # 데이터 한 줄씩 변환
        for index, row in recent_df.iterrows():
            # 보기 좋게 포맷팅
            ts = row['timestamp'].strftime('%Y-%m-%d %H:%M')
            # 소수점 및 정수 정리
            o = round(row['open'], 1)
            h = round(row['high'], 1)
            l = round(row['low'], 1)
            c = round(row['close'], 1)
            v = int(row['volume'])

            line = f"{ts} | {o} | {h} | {l} | {c} | {v}\n"
            data_text += line

        current_price = df.iloc[-1]['close']

        prompt_text = f"""
        [Market Data Context]
        Symbol: {Config.SYMBOL}
        Last Closed Price: {current_price}

        [Raw OHLCV Data (Chronological Order)]
        {data_text}
        """
        return prompt_text