import ccxt
import json
import time

# تحميل الإعدادات
with open('../shared/config.json') as f:
    config = json.load(f)

print("🕵️‍♂️ جاري فحص سجلات التداول لمعرفة ماذا اشترى البوت...")

exchange = ccxt.binance({
    'apiKey': config['binance']['api_key'],
    'secret': config['binance']['api_secret'],
})
exchange.set_sandbox_mode(True)

try:
    # 1. جلب العملات التي نملكها أولاً (لتقليل البحث)
    balance = exchange.fetch_balance()
    
    print("\n" + "="*50)
    print(f"{'العملة':<10} | {'الكمية المشتراة':<15} | {'التكلفة ($)':<10}")
    print("="*50)

    total_spent = 0
    found_trades = False

    # 2. البحث في تاريخ كل عملة
    for coin, amount in balance['total'].items():
        # تجاهل العملات الصفرية والعملات السبام (18446)
        if amount <= 0 or abs(amount - 18446) < 1: 
            continue
            
        if coin == 'USDT': continue

        try:
            symbol = f"{coin}/USDT"
            # جلب آخر التداولات لهذه العملة
            trades = exchange.fetch_my_trades(symbol, limit=10)
            
            bot_bought_amount = 0
            bot_cost = 0
            
            for trade in trades:
                # نحسب فقط عمليات الشراء (buy)
                if trade['side'] == 'buy':
                    bot_bought_amount += trade['amount']
                    bot_cost += trade['cost']
            
            if bot_bought_amount > 0:
                found_trades = True
                print(f"{coin:<10} | {bot_bought_amount:<15.4f} | ${bot_cost:<9.2f}")
                total_spent += bot_cost
                
        except Exception as e:
            # بعض العملات قد لا يكون لها زوج USDT مباشر
            continue

    print("="*50)
    if found_trades:
        print(f"💵 إجمالي ما صرفه البوت: ${total_spent:.2f}")
    else:
        print("🤷‍♂️ لم يتم العثور على عمليات شراء مسجلة بعد.")
    print("="*50)

except Exception as e:
    print(f"❌ حدث خطأ: {e}")
