import ccxt
import json
import os

# قراءة ملف الإعدادات للتأكد من أن المفاتيح صحيحة
config_path = '../shared/config.json'

if not os.path.exists(config_path):
    print("❌ خطأ: ملف config.json غير موجود!")
    exit()

with open(config_path) as f:
    config = json.load(f)

print("🔑 جاري الاتصال باستخدام المفاتيح المحفوظة...")

# إعداد الاتصال
exchange = ccxt.binance({
    'apiKey': config['binance']['api_key'],
    'secret': config['binance']['api_secret'],
})
exchange.set_sandbox_mode(True)  # تفعيل الوضع التجريبي

try:
    # جلب الرصيد
    balance = exchange.fetch_balance()
    
    # عرض رصيد USDT
    usdt_balance = balance['total'].get('USDT', 0)
    btc_balance = balance['total'].get('BTC', 0)
    
    print("-" * 30)
    print(f"💰 رصيدك في الحساب التجريبي:")
    print(f"💵 USDT: {usdt_balance}")
    print(f"🪙 BTC:  {btc_balance}")
    print("-" * 30)
    print("✅ الاتصال ناجح! النظام جاهز للتداول.")

except Exception as e:
    print(f"❌ فشل الاتصال: {e}")
    print("تأكد من أن المفاتيح في ملف config.json صحيحة.")
