import time
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from config import Config
from data_fetcher import BinanceDataFetcher
from brain import AITraderBrain
from executor import OrderExecutor


class TradingBot:
    def __init__(self):
        print("=== 5010 AI Sniper Bot Initializing (Final Scheduler Ver.) ===")
        self.fetcher = BinanceDataFetcher()
        self.brain = AITraderBrain()
        self.executor = OrderExecutor(self.fetcher.exchange)

        # 지도 데이터 상태
        self.cached_levels = {"support": 0, "resistance": 0, "gap": 0}

        # [추가] 포지션 상태 추적 플래그 (직전 루프에 포지션이 있었는가?)
        self.was_in_position = False

        # 스케줄러 초기화
        self.scheduler = BackgroundScheduler()

        # 초기 레버리지 설정
        self.executor.set_leverage()

    def update_map(self):
        """AI에게 1시간봉 지도를 요청 (스케줄러에 의해 호출됨)"""
        print(f"\n[{datetime.now().strftime('%H:%M:%S')}] 🗺️ Updating Map (Fetching 1H Data)...")

        try:
            # 지도 갱신 전 기존 주문 취소 (새로운 기준 적용을 위해)
            self.executor.cancel_all_orders()

            # 데이터 수집 (Raw Data 모드)
            df_1h = self.fetcher.fetch_ohlcv(timeframe='1h', limit=100)
            price_text = self.fetcher.get_price_text_for_clustering(df_1h, limit=100)

            # AI 분석
            result = self.brain.analyze_market(price_text)

            self.cached_levels['support'] = result.get('support_level', 0)
            self.cached_levels['resistance'] = result.get('resistance_level', 0)

            # 갭 계산
            sup = self.cached_levels['support']
            res = self.cached_levels['resistance']
            if sup > 0:
                self.cached_levels['gap'] = ((res - sup) / sup) * 100
            else:
                self.cached_levels['gap'] = 0

            print(f"✅ Map Updated: Sup {sup} | Res {res} | Gap {self.cached_levels['gap']:.2f}%")

        except Exception as e:
            print(f"❌ Map Update Error: {e}")

    def start_scheduler(self):
        """정해진 시간(0, 4, 8, 12, 16, 20시 정각)에 update_map 실행"""
        self.scheduler.add_job(
            self.update_map,
            'cron',
            hour='0,4,8,12,16,20',
            minute=0,
            second=5,
            id='map_updater'
        )
        self.scheduler.start()
        print("⏰ Scheduler Started: Will update map at 0, 4, 8, 12, 16, 20 o'clock.")

    def run(self):
        try:
            # 1. 시작 즉시 1회 실행
            print("🚀 First Run: Immediate Map Update...")
            self.update_map()

            # 2. 스케줄러 가동
            self.start_scheduler()

            # 3. 무한 루프
            while True:
                # [재시도 로직] 지지선이 0이면(실패 시) 1분 대기 후 재시도
                if self.cached_levels['support'] == 0:
                    print(f"\r⚠️ Invalid Map Data (Sup=0). Retrying in 60s... ({datetime.now().strftime('%H:%M:%S')})",
                          end="")
                    time.sleep(60)
                    print("\n🔄 Retrying Map Update...")
                    self.update_map()
                    continue

                # --- 포지션 확인 ---
                position = self.executor.get_open_position()

                # [핵심 추가] 포지션 종료 감지 및 청소 로직
                # 포지션이 없고(None) + 방금 전까지는 있었고(True) -> "방금 막 익절/손절 됨"
                if position is None and self.was_in_position:
                    print("\n🧹 Position Closed detected! Cleaning up lingering orders...")
                    self.executor.cancel_all_orders()  # 잔반(Stop Market) 처리
                    self.was_in_position = False  # 상태 초기화
                    print("✅ Cleanup Complete. Resuming Scan Mode.")

                # --- 포지션 관리 모드 ---
                if position:
                    self.was_in_position = True  # "나 포지션 있어" 라고 깃발 꽂음

                    # 신규 진입 금지 & 안전장치 확인
                    open_orders = self.executor.get_open_orders()

                    if len(open_orders) == 0:
                        print("\n🚨 Naked Position Detected! Installing Dynamic TP/SL...")
                        current_gap = self.cached_levels.get('gap', 0)
                        self.executor.place_tp_sl(
                            position['side'],
                            position['entry_price'],
                            position['amount'],
                            gap_percent=current_gap
                        )
                    else:
                        print(f"\r🛡️ Position Secure (PnL: {position['unrealized_pnl']:.2f} USDT) - Waiting...", end="")

                    time.sleep(3)
                    continue

                    # --- 매복 및 저격 (Ambush & Snipe) ---
                open_orders = self.executor.get_open_orders()
                if len(open_orders) > 0:
                    print(f"\r🔭 Ambush set ({len(open_orders)} orders). Waiting for trigger...", end="")
                    time.sleep(3)
                    continue

                # 1분봉 현재가 확인
                try:
                    ticker = self.fetcher.exchange.fetch_ticker(Config.SYMBOL)
                    current_price = ticker['last']
                except Exception as e:
                    print(f"\r⚠️ Ticker Error: {e}", end="")
                    time.sleep(3)
                    continue

                sup = self.cached_levels['support']
                res = self.cached_levels['resistance']

                # 거리 계산
                dist_to_sup = (current_price - sup) / current_price
                dist_to_res = (res - current_price) / current_price

                # 가변형 저격 범위
                current_gap = self.cached_levels.get('gap', 1.0)
                ADAPTIVE_THRESHOLD = min(Config.SNIPE_THRESHOLD, current_gap / 3)

                # 프론트 러닝 가격 계산
                buy_price = sup * (1 + Config.FRONT_RUN_PCT)
                sell_price = res * (1 - Config.FRONT_RUN_PCT)

                # [저격 로직]
                if -0.001 < dist_to_sup < ADAPTIVE_THRESHOLD:
                    print(f"\n⚡ Target in Range! Placing Buy Ambush at {buy_price:.2f} (Front-Run)")
                    self.executor.place_limit_order("LONG", buy_price)

                elif -0.001 < dist_to_res < ADAPTIVE_THRESHOLD:
                    print(f"\n⚡ Target in Range! Placing Sell Ambush at {sell_price:.2f} (Front-Run)")
                    self.executor.place_limit_order("SHORT", sell_price)

                else:
                    # 스캔 중임을 표시
                    print(
                        f"\rSCAN | Price: {current_price} | Sup: {sup}({dist_to_sup * 100:.2f}%) |  Res: {res}({dist_to_res * 100:.2f}%) | Gap: {current_gap:.2f}%",
                        end="")

                time.sleep(3)

        except KeyboardInterrupt:
            print("\n🛑 Bot Stopped by User.")
            self.scheduler.shutdown()
            self.executor.cancel_all_orders()


if __name__ == "__main__":
    bot = TradingBot()
    bot.run()