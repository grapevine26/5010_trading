import math
from config import Config


class OrderExecutor:
    def __init__(self, exchange_instance):
        self.exchange = exchange_instance

    def set_leverage(self):
        try:
            self.exchange.set_leverage(Config.LEVERAGE, Config.SYMBOL)
            self.exchange.set_margin_mode('isolated', Config.SYMBOL)
            print(f"[Setup] Leverage {Config.LEVERAGE}x & Isolated Mode Set.")
        except Exception as e:
            print(f"[Setup Warning] {e}")

    def get_open_position(self):
        """현재 포지션 조회"""
        try:
            positions = self.exchange.fetch_positions([Config.SYMBOL])
            for p in positions:
                if float(p['contracts']) > 0:
                    return {
                        'side': 'LONG' if p['side'] == 'long' else 'SHORT',
                        'amount': float(p['contracts']),
                        'entry_price': float(p['entryPrice']),
                        'unrealized_pnl': float(p['unrealizedPnl'])
                    }
            return None
        except Exception as e:
            print(f"⚠️ Pos Check Error: {e}")
            return None

    def get_open_orders(self):
        """미체결 주문 조회"""
        try:
            return self.exchange.fetch_open_orders(Config.SYMBOL)
        except:
            return []

    def cancel_all_orders(self):
        """
        일반 주문(Limit)과 알고리즘 주문(Stop Market)을 모두 취소하는 'Total Clean-up'
        """
        # 1. 일반 대기 주문(Limit) 취소
        try:
            self.exchange.cancel_all_orders(Config.SYMBOL)
            print("✅ Normal Orders Canceled.")
        except Exception as e:
            print(f"⚠️ Normal Cancel Error: {e}")

        # 2. [사용자 검증 완료] 알고리즘 주문(Stop Market) 일괄 취소
        try:
            # 심볼 포맷 변경 (BTC/USDT -> BTCUSDT)
            market_id = Config.SYMBOL.replace('/', '')

            # [수정됨] 사용자님이 확인해주신 메서드명 사용
            response = self.exchange.fapiPrivateDeleteAlgoOpenOrders({'symbol': market_id})

            print(f"✅ All Algo Orders (STOP MARKET) Cleared via Batch API.")

        except Exception as e:
            # "No order to cancel" 등의 메시지는 무시
            if "No order" in str(e) or "code" in str(e):
                pass
            else:
                print(f"⚠️ Algo Cancel Error: {e}")

    def calculate_quantity(self, entry_price):
        """자금 관리: 잔고 25% 투입"""
        try:
            balance = self.exchange.fetch_balance()['USDT']['free']
        except:
            balance = 0

        if balance <= 0: return 0.0

        margin = balance * Config.SEED_ALLOCATION
        qty = (margin * Config.LEVERAGE) / entry_price
        # 소수점 3자리 내림 (BTC 기준)
        return math.floor(qty * 1000) / 1000.0

    def place_limit_order(self, side, price):
        """저격용 지정가 주문"""
        qty = self.calculate_quantity(price)
        if qty <= 0:
            print("❌ Insufficient Balance")
            return

        print(f"🎯 Placing LIMIT {side} Order | Price: {price} | Qty: {qty}")
        try:
            if side == "LONG":
                self.exchange.create_limit_buy_order(Config.SYMBOL, qty, price)
            else:
                self.exchange.create_limit_sell_order(Config.SYMBOL, qty, price)
        except Exception as e:
            print(f"❌ Order Failed: {e}")

    def place_tp_sl(self, side, entry_price, amount, gap_percent=None):
        """
        동적 TP/SL 설정
        """
        # 1. 목표 수익률(ROI) 계산
        base_roi = Config.TARGET_ROI  # 0.0022 (0.22%)

        final_roi = base_roi
        if gap_percent:
            # 박스권의 25%를 목표로 하되, 최소 0.22%는 보장
            dynamic_roi = (gap_percent / 100) * 0.25
            final_roi = max(base_roi, dynamic_roi)
            # 안전장치: 최대 1.0% 제한
            final_roi = min(final_roi, 0.01)

        print(f"💰 Dynamic TP Logic: Box Gap {gap_percent:.2f}% -> Target ROI {final_roi * 100:.2f}%")

        # 2. 가격 계산
        if side == "LONG":
            tp_price = entry_price * (1 + final_roi)
            sl_price = entry_price * (1 - Config.STOP_LOSS)
            tp_side, sl_side = 'sell', 'sell'
        else:
            tp_price = entry_price * (1 - final_roi)
            sl_price = entry_price * (1 + Config.STOP_LOSS)
            tp_side, sl_side = 'buy', 'buy'

        # 3. 주문 전송
        try:
            if side == "LONG":
                self.exchange.create_limit_sell_order(Config.SYMBOL, amount, tp_price, {'reduceOnly': True})
            else:
                self.exchange.create_limit_buy_order(Config.SYMBOL, amount, tp_price, {'reduceOnly': True})
            print(f"✅ TP Set: {tp_price:.1f} (+{final_roi * 100:.2f}%)")
        except Exception as e:
            print(f"❌ TP Failed: {e}")

        try:
            self.exchange.create_order(
                Config.SYMBOL, 'STOP_MARKET', sl_side, amount, None,
                {'stopPrice': sl_price, 'reduceOnly': True}
            )
            print(f"✅ SL Set: {sl_price:.1f}")
        except Exception as e:
            print(f"❌ SL Failed: {e}")