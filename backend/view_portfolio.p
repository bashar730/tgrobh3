import ccxt
import json

# تحميل الإعدادات
with open('../shared/config.json') as f:
    config = json.load(f)

print("🔍 جاري تصفية المحفظة وعزل تداولات البوت الحقيقية...")

exchange = ccxt.binance({
    'apiKey': config['binance']['api_key'],
    'secret': config['binance']['api_secret'],
})
exchange.set_sandbox_mode(True)

try:
    balance = exchange.fetch_balance()
    tickers = exchange.fetch_tickers()
    
    # رأس المال الأساسي (للمقارنة)
    starting_balance = 10000 
    current_usdt = balance['total']['USDT']
    
    print("\n" + "="*60)
    print(f"{'العملة':<10} | {'الكمية':<12} | {'القيمة ($)':<10} | {'الحالة'}")
    print("="*60)

    total_invested = 0

    for coin, amount in balance['total'].items():
        # تجاهل العملات الصفرية
        if amount <= 0: continue
        
        # 1. فلتر الزبالة: تجاهل أرقام التست نت المشهورة
        is_spam = abs(amount - 18446) < 1 # هل الرقم قريب من 18446؟
        
        # استثناء العملات الرئيسية حتى لو كانت من النظام
        if coin in ['BTC', 'BNB', 'ETH', 'USDT']:
            is_spam = False

        if not is_spam:
            price = 0
            if coin == 'USDT':
                price = 1.0
            else:
                symbol = f"{coin}/USDT"
                if symbol in tickers:
                    price = tickers[symbol]['last']
            
            value = amount * price
            
            # تمييز العملات التي اشتراها البوت
            status = "💰 كاش" if coin == 'USDT' else "🤖 شراء بوت"
            if coin == 'BTC' or coin == 'ETH': status = "🎁 هدية نظام"
            
            print(f"{coin:<10} | {amount:<12.4f} | ${value:<9.2f} | {status}")
            
            if coin != 'USDT':
                total_invested += value

    print("="*60)
    print(f"💵 الكاش المتبقي (USDT):   ${current_usdt:.2f}")
    print(f"🏗️ قيمة العملات المشتراة:    ${total_invested:.2f}")
    print(f"📊 المجموع الكلي (الحقيقي): ${current_usdt + total_invested:.2f}")
    print("="*60)

except Exception as e:
    print(f"❌ حدث خطأ: {e}")
