const ccxt = require('ccxt');
const WebSocket = require('ws');
const fs = require('fs');

// قراءة الإعدادات
const config = JSON.parse(fs.readFileSync('../shared/config.json', 'utf8'));

// إعداد الاتصال بباينانس (Testnet)
const exchange = new ccxt.binance({
    'apiKey': config.binance.api_key,
    'secret': config.binance.api_secret,
    'options': { 'defaultType': 'spot' }
});
exchange.setSandboxMode(true); // تفعيل وضع التجريبي

// إعداد الاتصال بمحرك بايثون
const ws = new WebSocket(`ws://${config.server.host}:${config.server.port}`);

ws.on('open', () => {
    console.log('✅ تم الاتصال بمحرك التحليل (Python Brain)');
    startScanning();
});

ws.on('error', (err) => {
    console.log('⚠️ خطأ في الاتصال بالسيرفر، تأكد أن بايثون يعمل أولاً!');
});

async function startScanning() {
    console.log('🚀 بدء المسح في السوق التجريبي...');
    while (true) {
        try {
            // 1. جلب كل الأسواق
            const markets = await exchange.loadMarkets();
            const symbols = Object.keys(markets).filter(s => s.endsWith('/USDT')).slice(0, 50); // تجربة على 50 عملة للأداء

            for (let symbol of symbols) {
                // جلب شموع الساعة
                const ohlcv = await exchange.fetchOHLCV(symbol, '1h', undefined, 50);
                
                // تجهيز البيانات لإرسالها
                const payload = {
                    type: 'market_data',
                    symbol: symbol,
                    candles: ohlcv
                };

                if (ws.readyState === WebSocket.OPEN) {
                    ws.send(JSON.stringify(payload));
                    // تأخير بسيط لتجنب الحظر
                    await new Promise(r => setTimeout(r, 200)); 
                }
            }
            console.log('🔄 اكتملت دورة المسح، استراحة 10 ثواني...');
            await new Promise(r => setTimeout(r, 10000));

        } catch (e) {
            console.log(`❌ خطأ في المسح: ${e.message}`);
            await new Promise(r => setTimeout(r, 5000));
        }
    }
}
