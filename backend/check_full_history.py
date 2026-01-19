import ccxt
import json
import time

# تحميل الإعدادات
with open('../shared/config.json') as f:
    config = json.load(f)

print("🕵️‍♂️ جاري الفحص العميق (جلب آخر 500 عملية لكل عملة)...")

exchange = ccxt.binance({
    'apiKey': config['binance']['api_key'],
    'secret': config['binance']['api_secret'],
})
exchange.set_sandbox_mode(True)

try:
    balance = exchange.fetch_balance()
    
    print("\n" + "="*60)
    print(f"{'العملة':<10} | {'عدد الصفقات':<12} | {'إجمالي المصروف ($)':<15}")
    print("="*60)

    total_spent_all = 0
    
    # قائمة العملات التي نملكها (لتسريع البحث)
    for coin, amount in balance['total'].items():
        # نتجاهل فقط العملات الصفرية تماماً
        if amount <= 0: continue
        if coin == 'USDT': continue

        try:
            symbol = f"{coin}/USDT"
            
            # --- التعديل الجوهري: رفع الحد إلى 500 عملية ---
            trades = exchange.fetch_my_trades(symbol, limit=500)
            
            coin_spent = 0
            trade_count = 0
            
            for trade in trades:
                if trade['side'] == 'buy':
                    coin_spent += trade['cost']
                    trade_count += 1
            
            if coin_spent > 0:
                print(f"{coin:<10} | {trade_count:<12} | ${coin_spent:<15.2f}")
                total_spent_all += coin_spent
                
            # تأخير بسيط جداً لمنع الحظر أثناء البحث العميق
            time.sleep(0.1)

        except Exception:
            continue

    print("="*60)
    
    current_usdt = balance['total']['USDT']
    print(f"💵 الرصيد الحالي (USDT):     ${current_usdt:.2f}")
    print(f"🗑️ إجمالي ما صرفه البوت:     ${total_spent_all:.2f}")
    print(f"🧮 المجموع (رصيد + مصروف):   ${current_usdt + total_spent_all:.2f}")
    
    diff = 10000 - (current_usdt + total_spent_all)
    if abs(diff) > 10:
        print(f"❓ فرق غير معروف (عمولات/خسارة سوقية): ${diff:.2f}")
    else:
        print("✅ الحسابات متطابقة 100%.")
        
    print("="*60)

except Exception as e:
    print(f"❌ حدث خطأ: {e}")
