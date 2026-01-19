import asyncio
import json
import time
import math
import logging
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import pandas as pd
import websockets
import ccxt.async_support as ccxt

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

with open('../shared/config.json') as f:
    config = json.load(f)


class TradingBrain:
    def __init__(self):
        # تنفيذ على testnet
        self.exchange = ccxt.binance({
            "apiKey": config["binance"]["api_key"],
            "secret": config["binance"]["api_secret"],
            "enableRateLimit": True,
            "options": {
                "defaultType": "spot",
                "adjustForTimeDifference": True,
            },
        })
        self.exchange.set_sandbox_mode(True)

        # تحليل BTC من الحقيقي
        self.public_market = ccxt.binance({
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        })

        self.btc_trend_cache = True
        self.last_btc_check = 0

        self.markets_loaded = False

        # ====== Telegram + Logs (لا تغير الاستراتيجية) ======
        tg_cfg = config.get("telegram", {}) if isinstance(config, dict) else {}

        # يقرأ من config أولاً، ثم ENV كاحتياط
        self.tg_token = (tg_cfg.get("token") or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
        self.tg_chat_id = str(tg_cfg.get("chat_id") or os.getenv("TELEGRAM_CHAT_ID", "")).strip()

        # ملف واحد للأحداث كلها (signal / executed)
        self.events_log_file = (
            tg_cfg.get("events_log_file")
            or os.getenv("EVENTS_LOG_FILE", "signals_and_trades.jsonl")
        )

        logging.info("🧠 Brain online (real BTC analysis + testnet execution)")

    async def close(self):
        try:
            await self.exchange.close()
        except Exception:
            pass
        try:
            await self.public_market.close()
        except Exception:
            pass

    async def load_markets_once(self):
        if self.markets_loaded:
            return
        logging.info("⏳ Loading markets...")
        await self.exchange.load_markets()
        await self.public_market.load_markets()
        self.markets_loaded = True
        logging.info("✅ Markets loaded.")

    @staticmethod
    def _atr(df: pd.DataFrame, period: int = 14) -> float:
        high = df["high"]
        low = df["low"]
        close = df["close"]
        prev_close = close.shift(1)
        tr = pd.concat([
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)
        atr = tr.rolling(period).mean().iloc[-1]
        return float(atr) if pd.notna(atr) else float("nan")

    async def get_btc_trend(self):
        now = time.time()
        if now - self.last_btc_check < 60:
            return self.btc_trend_cache

        try:
            ohlcv = await self.public_market.fetch_ohlcv("BTC/USDT", "4h", limit=220)
            df = pd.DataFrame(ohlcv, columns=["t", "open", "high", "low", "close", "vol"])
            df["ma99"] = df["close"].rolling(99).mean()

            price = df["close"].iloc[-1]
            ma99 = df["ma99"].iloc[-1]
            ma99_prev = df["ma99"].iloc[-2]

            # اتجاه + ميل
            trend_up = (price > ma99) and (ma99 > ma99_prev)

            self.btc_trend_cache = bool(trend_up)
            self.last_btc_check = now

            status = "إيجابي ✅" if trend_up else "سلبي ❌"
            logging.info(
                f"📊 BTC real | price={price:.2f} ma99={ma99:.2f} "
                f"slope={'up' if ma99 > ma99_prev else 'down'} | {status}"
            )
            return trend_up

        except Exception as e:
            logging.warning(f"⚠️ BTC analysis failed: {e}. Fallback=True")
            return True

    def analyze_symbol(self, symbol: str, candles: list):
        """
        candles expected: [[ts, open, high, low, close, vol], ...]
        """
        if not candles or len(candles) < 60:
            return {"ok": False, "reason": "not_enough_data"}

        df = pd.DataFrame(candles, columns=["t", "open", "high", "low", "close", "vol"])

        # تنظيف/تحقق
        df = df.dropna()
        if len(df) < 60:
            return {"ok": False, "reason": "nan_data"}

        # مؤشرات
        df["ma7"] = df["close"].rolling(7).mean()
        df["ma25"] = df["close"].rolling(25).mean()

        # RSI بسيط
        delta = df["close"].diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / loss.replace(0, float("nan"))
        df["rsi"] = 100 - (100 / (1 + rs))

        current = float(df["close"].iloc[-1])

        # فلتر سيولة (متوسط حجم آخر 24 شمعة)
        avg_vol = float(df["vol"].tail(24).mean())
        if avg_vol <= 0:
            return {"ok": False, "reason": "no_volume"}

        # ATR% فلتر تذبذب
        atr = self._atr(df, 14)
        if math.isnan(atr):
            return {"ok": False, "reason": "atr_nan"}
        atr_pct = atr / current * 100.0
        if not (1.0 <= atr_pct <= 6.0):
            return {"ok": False, "reason": f"atr_out_of_range({atr_pct:.2f}%)"}

        # فيبوناتشي على آخر 50
        high = float(df["high"].tail(50).max())
        low = float(df["low"].tail(50).min())
        diff = high - low
        if diff <= 0:
            return {"ok": False, "reason": "flat_range"}

        fib50 = low + 0.5 * diff
        fib618 = low + 0.618 * diff

        # تقاطع MA7/MA25 (إشارة أولية)
        ma7_now, ma25_now = df["ma7"].iloc[-1], df["ma25"].iloc[-1]
        ma7_prev, ma25_prev = df["ma7"].iloc[-2], df["ma25"].iloc[-2]
        cross_up = (ma7_now > ma25_now) and (ma7_prev <= ma25_prev)

        # قنص: Pullback داخل منطقة + تأكيد زخم
        in_fib_zone = (current <= fib618 * 1.01) and (current >= fib50 * 0.98)
        rsi_ok = float(df["rsi"].iloc[-1]) >= 50

        # تأكيد شمعة: close أعلى من high السابقة
        candle_confirm = current > float(df["high"].iloc[-2])

        should_buy = cross_up and in_fib_zone and rsi_ok and candle_confirm

        return {
            "ok": True,
            "symbol": symbol,
            "price": current,
            "cross_up": bool(cross_up),
            "in_fib_zone": bool(in_fib_zone),
            "rsi": float(df["rsi"].iloc[-1]) if pd.notna(df["rsi"].iloc[-1]) else None,
            "atr_pct": atr_pct,
            "avg_vol": avg_vol,
            "should_buy": bool(should_buy),
        }

    # ==================== Logging + Telegram helpers ====================

    def _append_event(self, payload: dict) -> None:
        try:
            with open(self.events_log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception as e:
            logging.warning(f"⚠️ Failed to write events log: {e}")

    async def _send_telegram(self, text: str) -> bool:
        # لو ما في إعدادات، لا نكسر النظام
        if not self.tg_token or not self.tg_chat_id:
            return False

        url = f"https://api.telegram.org/bot{self.tg_token}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": self.tg_chat_id,
            "text": text,
            "disable_web_page_preview": "true"
        }).encode("utf-8")

        def _post():
            req = urllib.request.Request(url, data=data, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", errors="ignore")
                return resp.status, body

        try:
            status, body = await asyncio.to_thread(_post)
            if status == 200:
                return True
            logging.warning(f"⚠️ Telegram send failed: HTTP {status} | {body[:200]}")
            return False
        except Exception as e:
            logging.warning(f"⚠️ Telegram error: {e}")
            return False

    async def record_signal_success(self, result: dict) -> None:
        """
        نجاح الإشارة = should_buy=True (حتى قبل تنفيذ الصفقة)
        """
        ts = datetime.now(timezone.utc).isoformat()
        payload = {
            "event": "signal_success",
            "ts_utc": ts,
            "symbol": result.get("symbol"),
            "price": result.get("price"),
            "rsi": result.get("rsi"),
            "atr_pct": result.get("atr_pct"),
            "avg_vol": result.get("avg_vol"),
        }
        self._append_event(payload)

        msg = (
            "📈 SIGNAL SUCCESS\n"
            f"• Symbol: {payload['symbol']}\n"
            f"• Price: {payload['price']}\n"
            f"• RSI: {payload['rsi']}\n"
            f"• ATR%: {payload['atr_pct']}\n"
            f"• AvgVol: {payload['avg_vol']}\n"
            f"• Time(UTC): {payload['ts_utc']}"
        )
        await self._send_telegram(msg)

    async def record_trade_executed(self, result: dict, order: dict) -> None:
        """
        نجاح التنفيذ = أمر شراء فعليًا تم إنشاءه
        """
        ts = datetime.now(timezone.utc).isoformat()
        payload = {
            "event": "trade_executed",
            "ts_utc": ts,
            "symbol": result.get("symbol"),
            "price": result.get("price"),
            "order_id": order.get("id") if isinstance(order, dict) else None,
        }
        self._append_event(payload)

        msg = (
            "✅ TRADE EXECUTED\n"
            f"• Symbol: {payload['symbol']}\n"
            f"• Price: {payload['price']}\n"
            f"• OrderID: {payload['order_id']}\n"
            f"• Time(UTC): {payload['ts_utc']}"
        )
        await self._send_telegram(msg)

    # ==================== Trading / Execution ====================

    async def _format_amount(self, symbol: str, amount: float, price: float) -> float:
        """
        احترم stepSize/precision/minNotional قدر الإمكان.
        """
        market = self.exchange.market(symbol)
        # تقريب حسب precision إن وجد
        precision = market.get("precision", {}).get("amount", None)
        if precision is not None:
            amount = float(self.exchange.amount_to_precision(symbol, amount))

        # تحقق minNotional إن وجد
        limits = market.get("limits", {})
        cost_min = None
        # بعض البورصات تخزنها في info/filters، لكن نبدأ بالlimits
        if limits and "cost" in limits and limits["cost"]:
            cost_min = limits["cost"].get("min", None)

        if cost_min is not None and (amount * price) < cost_min:
            # ارفع الكمية لتتجاوز الحد الأدنى
            amount = cost_min / price
            if precision is not None:
                amount = float(self.exchange.amount_to_precision(symbol, amount))

        return amount

    async def execute_trade(self, symbol: str, price: float, usdt_size: float = 20.0):
        """
        نفس التنفيذ السابق، لكن الآن يرجع order لو نجح (عشان نسجل نجاح التنفيذ)
        """
        try:
            raw_amount = usdt_size / price
            amount = await self._format_amount(symbol, raw_amount, price)

            if amount <= 0:
                logging.warning(f"❌ amount invalid for {symbol}")
                return None

            logging.info(f"🚀 BUY {symbol} | approx={usdt_size}$ | amount={amount}")

            order = await self.exchange.create_order(symbol, "market", "buy", amount)
            logging.info(f"✅ BOUGHT {symbol} | order_id={order.get('id')}")
            logging.info("-" * 40)
            return order

        except Exception as e:
            logging.error(f"❌ Buy failed {symbol}: {e}")
            return None

    async def handle_connection(self, websocket):
        async for message in websocket:
            try:
                data = json.loads(message)
                if data.get("type") != "market_data":
                    continue

                symbol = data.get("symbol")
                candles = data.get("candles")

                # 1) BTC trend gate
                if not await self.get_btc_trend():
                    continue

                # 2) analyze
                result = self.analyze_symbol(symbol, candles)
                if not result.get("ok"):
                    continue

                if result["cross_up"]:
                    logging.info(
                        f"👀 {symbol} cross_up | price={result['price']:.6f} "
                        f"fib={result['in_fib_zone']} rsi={result['rsi']:.1f} atr%={result['atr_pct']:.2f}"
                    )

                # 3) signal success + trade execution (بدون تغيير الاستراتيجية)
                if result["should_buy"]:
                    logging.info(f"💎 SNIPED {symbol} ✅")

                    # (A) سجل/ارسل نجاح الإشارة (حتى لو فشل التنفيذ لاحقًا)
                    await self.record_signal_success(result)

                    # (B) نفّذ الصفقة ثم سجل/ارسل نجاح التنفيذ لو نجحت
                    order = await self.execute_trade(symbol, result["price"])
                    if order:
                        await self.record_trade_executed(result, order)

            except Exception as e:
                logging.warning(f"⚠️ WS handler error: {e}")

    async def start(self):
        await self.load_markets_once()

        host = "0.0.0.0"
        port = int(os.getenv("PORT", str(config["server"]["port"])))

        async with websockets.serve(
            self.handle_connection,
            host,
            port,
            ping_interval=20,
            ping_timeout=20,
            max_size=2_000_000,
        ):
            logging.info(f"✅ WS server ready on {host}:{port}.")
            await asyncio.Future()

if __name__ == "__main__":
    brain = TradingBrain()
    try:
        asyncio.run(brain.start())
    except KeyboardInterrupt:
        print("\n🛑 Exit.")
    finally:
        try:
            asyncio.run(brain.close())
        except Exception:
            pass
