import asyncio
import json
import math
from typing import Dict, Tuple, Optional

import ccxt.async_support as ccxt


CONFIG_PATH = "../shared/config.json"
EXCLUDED = {"USDT", "BTC"}  # لا نبيع هذولا


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def build_exchange(config: dict, sandbox: bool) -> ccxt.binance:
    ex = ccxt.binance({
        "apiKey": str(config["binance"]["api_key"]).strip(),
        "secret": str(config["binance"]["api_secret"]).strip(),
        "enableRateLimit": True,
        "timeout": 30000,
        "options": {
            "defaultType": "spot",
            "adjustForTimeDifference": True,
        },
    })
    if sandbox:
        ex.set_sandbox_mode(True)
    return ex


async def auth_probe(ex: ccxt.binance) -> Dict:
    """
    نستخدم fetch_balance كاختبار سريع لصحة المفاتيح + البيئة.
    """
    return await ex.fetch_balance()


def safe_float(x) -> float:
    try:
        return float(x)
    except Exception:
        return 0.0


async def get_usdt_btc(bal: Dict) -> Tuple[float, float]:
    free = bal.get("free", {}) or {}
    usdt = safe_float(free.get("USDT", 0.0))
    btc = safe_float(free.get("BTC", 0.0))
    return usdt, btc


async def try_get_last_price(ex: ccxt.binance, symbol: str) -> Optional[float]:
    try:
        t = await ex.fetch_ticker(symbol)
        last = t.get("last")
        if last is None:
            return None
        return float(last)
    except Exception:
        return None


async def try_sell_market(ex: ccxt.binance, symbol: str, amount: float) -> bool:
    """
    يبيع market مع محاولة احترام precision/minNotional قدر الإمكان.
    """
    if amount <= 0:
        return False

    # load_markets قد يفشل في بعض الإعدادات/البيئات،
    # لكن غالبًا يعمل طالما auth صحيح. بنحاول، ولو فشل نكمل بدونه.
    market = None
    try:
        if not getattr(ex, "markets", None):
            await ex.load_markets()
        market = ex.market(symbol)
    except Exception:
        market = None

    # precision
    try:
        amount = float(ex.amount_to_precision(symbol, amount))
    except Exception:
        pass

    if amount <= 0:
        return False

    # minAmount / minCost (إن توفرت)
    if market:
        min_amt = None
        min_cost = None
        limits = market.get("limits") or {}

        if limits.get("amount"):
            min_amt = limits["amount"].get("min")
        if limits.get("cost"):
            min_cost = limits["cost"].get("min")

        if min_amt is not None and amount < float(min_amt):
            print(f"  - تخطي: كمية قليلة (amount={amount} < minAmount={min_amt})")
            return False

        if min_cost is not None:
            last = await try_get_last_price(ex, symbol)
            if last is not None and (amount * last) < float(min_cost):
                print(f"  - تخطي: notional قليل (amount*price={amount*last:.6f} < minCost={min_cost})")
                return False

    # تنفيذ البيع
    order = await ex.create_order(symbol, "market", "sell", amount)
    oid = order.get("id")
    print(f"  ✅ تم البيع Market: {symbol} | amount={amount} | id={oid}")
    return True


async def sell_all_non_usdt_btc_to_usdt(ex: ccxt.binance) -> None:
    bal_before = await ex.fetch_balance()
    usdt_before, btc_before = await get_usdt_btc(bal_before)
    print(f"قبل: USDT={usdt_before:.8f} | BTC={btc_before:.8f}")

    free = bal_before.get("free", {}) or {}
    sold_any = False

    # نمر على كل العملات اللي عندك
    for coin, amt in free.items():
        coin = str(coin)
        amount = safe_float(amt)

        if coin in EXCLUDED:
            continue
        if amount <= 0:
            continue

        symbol = f"{coin}/USDT"

        # تأكد الزوج موجود (عمليًا) عن طريق ticker
        last = await try_get_last_price(ex, symbol)
        if last is None or last <= 0:
            # ما فيه زوج مباشر أو ممنوع
            continue

        print(f"🔸 محاولة بيع {coin} -> USDT عبر {symbol} | free={amount}")
        try:
            ok = await try_sell_market(ex, symbol, amount)
            sold_any = sold_any or ok
        except Exception as e:
            print(f"  ❌ فشل بيع {coin}: {e}")

        # تهدئة بسيطة لتجنب rate limits
        await asyncio.sleep(0.15)

    bal_after = await ex.fetch_balance()
    usdt_after, btc_after = await get_usdt_btc(bal_after)

    print("-" * 45)
    print(f"بعد: USDT={usdt_after:.8f} | BTC={btc_after:.8f}")
    if not sold_any:
        print("ملاحظة: ما لقيت عملات قابلة للبيع (غير USDT/BTC) أو كلها Dust/بدون زوج USDT.")


async def main():
    config = load_config()

    # نجرب sandbox=True ثم sandbox=False تلقائيًا
    for sandbox in (True, False):
        ex = build_exchange(config, sandbox=sandbox)
        try:
            bal = await auth_probe(ex)
            usdt, btc = await get_usdt_btc(bal)
            env_name = "TESTNET (sandbox=True)" if sandbox else "MAINNET (sandbox=False)"
            print(f"✅ تم التحقق من المفاتيح على: {env_name} | USDT={usdt:.4f} BTC={btc:.6f}")
            print("=" * 45)

            await sell_all_non_usdt_btc_to_usdt(ex)
            return  # انتهينا لو نجحت بيئة وحدة

        except ccxt.AuthenticationError as e:
            env_name = "TESTNET" if sandbox else "MAINNET"
            print(f"❌ فشل التوثيق على {env_name}: {e}")
            # جرّب البيئة الثانية

        finally:
            try:
                await ex.close()
            except Exception:
                pass

    print("\n❌ المفاتيح فشلت على TESTNET و MAINNET.")
    print("تحقق من api_key/secret + قيود IP + صلاحيات التداول.")


if __name__ == "__main__":
    asyncio.run(main())
