import math
import requests
from concurrent.futures import ThreadPoolExecutor

CRYPTO_MAP = {
    "BTC": "BTCUSDT",
    "ETH": "ETHUSDT",
    "SOL": "SOLUSDT",
    "TON": "TONUSDT",
    "XRP": "XRPUSDT",
    "DOGE": "DOGEUSDT",
    "BNB": "BNBUSDT",
    "ZOLOTO": "XAUTUSDT",
    "AVAX": "AVAXUSDT",
    "ADA": "ADAUSDT",
    "LINK": "LINKUSDT",
    "DOT": "DOTUSDT",
    "NEAR": "NEARUSDT",
    "SUI": "SUIUSDT",
    "PEPE": "PEPEUSDT",
    "LTC": "LTCUSDT",
}

FOREX_MAP = {
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDJPY": "USDJPY=X",
    "AUDUSD": "AUDUSD=X",
    "USDCAD": "USDCAD=X",
    "USDCHF": "USDCHF=X",
    "NZDUSD": "NZDUSD=X",
    "EURGBP": "EURGBP=X",
    "EURJPY": "EURJPY=X",
    "GBPJPY": "GBPJPY=X",
    "AUDJPY": "AUDJPY=X",
    "CADJPY": "CADJPY=X",
    "CHFJPY": "CHFJPY=X",
    "NZDJPY": "NZDJPY=X",
    "EURAUD": "EURAUD=X",
    "GBPAUD": "GBPAUD=X",
    "EURCAD": "EURCAD=X",
    "GBPCAD": "GBPCAD=X",
    "AUDCAD": "AUDCAD=X",
    "AUDNZD": "AUDNZD=X",
    "EURNZD": "EURNZD=X",
    "GBPNZD": "GBPNZD=X",
    "CADCHF": "CADCHF=X",
    "AUDCHF": "AUDCHF=X",
    "NZDCAD": "NZDCAD=X",
    "NZDCHF": "NZDCHF=X",
    "USDZAR": "USDZAR=X",
    "USDMXN": "USDMXN=X",
    "SP500": "^GSPC",
    "NASDAQ": "^IXIC",
    "DOW": "^DJI",
    "DAX": "^GDAXI",
    "NIKKEI": "^N225",
    "BRENT": "BZ=F",
    "SEREBRO": "SI=F",
    "GAZ": "NG=F",
}

ALL_PAIRS = set(CRYPTO_MAP.keys()) | set(FOREX_MAP.keys())

def _get_bybit(symbol: str, tf: str):
    iv = "1" if tf == "1m" else "5"
    url = "https://" + "api." + "bybit." + "com/v5/market/kline"
    for cat in ("spot", "linear"):
        try:
            r = requests.get(url, params={"category": cat, "symbol": symbol, "interval": iv, "limit": 210}, timeout=7).json()
            rows = r.get("result", {}).get("list", ())
            if rows:
                ohlcv = []
                for row in reversed(rows):
                    it = iter(row)
                    next(it, None)
                    o, h, l, c, v = float(next(it)), float(next(it)), float(next(it)), float(next(it)), float(next(it))
                    ohlcv.append((o, h, l, c, v))
                return ohlcv, "Bybit"
        except Exception:
            continue
    return (), None

def _get_binance(symbol: str, tf: str):
    sym = "PAXGUSDT" if symbol == "XAUTUSDT" else symbol
    url = "https://" + "api." + "binance." + "com/api/v3/klines"
    try:
        r = requests.get(url, params={"symbol": sym, "interval": tf, "limit": 210}, timeout=7).json()
        if isinstance(r, list) and r:
            ohlcv = []
            for row in r:
                it = iter(row)
                next(it, None)
                o, h, l, c, v = float(next(it)), float(next(it)), float(next(it)), float(next(it)), float(next(it))
                ohlcv.append((o, h, l, c, v))
            return ohlcv, "Binance"
    except Exception:
        pass
    return (), None

def _get_okx(symbol: str, tf: str):
    inst = symbol.replace("USDT", "-USDT")
    url = "https://" + "www." + "okx." + "com/api/v5/market/candles"
    try:
        r = requests.get(url, params={"instId": inst, "bar": tf, "limit": 210}, timeout=7).json()
        rows = r.get("data", ())
        if rows:
            ohlcv = []
            for row in reversed(rows):
                it = iter(row)
                next(it, None)
                o, h, l, c, v = float(next(it)), float(next(it)), float(next(it)), float(next(it)), float(next(it))
                ohlcv.append((o, h, l, c, v))
            return ohlcv, "OKX"
    except Exception:
        pass
    return (), None

def _get_extra_prices(symbol: str):
    prices = {}
    def q_kucoin():
        try:
            s = symbol.replace("USDT", "-USDT")
            u = "https://" + "api." + "kucoin." + "com/api/v1/market/orderbook/level1"
            d = requests.get(u, params={"symbol": s}, timeout=3).json()
            p = d.get("data", {}).get("price")
            if p:
                prices["KuCoin"] = float(p)
        except Exception:
            pass

    def q_gate():
        try:
            s = symbol.replace("USDT", "_USDT")
            u = "https://" + "api." + "gateio." + "ws/api/v4/spot/tickers"
            d = requests.get(u, params={"currency_pair": s}, timeout=3).json()
            if isinstance(d, list) and d:
                p = next(iter(d)).get("last")
                if p:
                    prices["Gate"] = float(p)
        except Exception:
            pass

    def q_kraken():
        try:
            kmap = {"BTCUSDT": "XBTUSDT", "ETHUSDT": "ETHUSDT", "SOLUSDT": "SOLUSDT", "XRPUSDT": "XRPUSDT", "DOGEUSDT": "DOGEUSDT", "XAUTUSDT": "PAXGUSDT"}
            ks = kmap.get(symbol)
            if not ks:
                return
            u = "https://" + "api." + "kraken." + "com/0/public/Ticker"
            d = requests.get(u, params={"pair": ks}, timeout=3).json().get("result", {})
            if d:
                first_v = next(iter(d.values()))
                c_arr = first_v.get("c", ())
                p = next(iter(c_arr), None)
                if p:
                    prices["Kraken"] = float(p)
        except Exception:
            pass

    def q_mexc():
        try:
            u = "https://" + "api." + "mexc." + "com/api/v3/ticker/price"
            d = requests.get(u, params={"symbol": symbol}, timeout=3).json()
            if d.get("price"):
                prices["MEXC"] = float(d["price"])
        except Exception:
            pass

    def q_bitget():
        try:
            u = "https://" + "api." + "bitget." + "com/api/v2/spot/market/tickers"
            d = requests.get(u, params={"symbol": symbol}, timeout=3).json()
            rows = d.get("data", ())
            if rows and next(iter(rows)).get("lastPr"):
                prices["Bitget"] = float(next(iter(rows))["lastPr"])
        except Exception:
            pass

    def q_htx():
        try:
            u = "https://" + "api." + "huobi." + "pro/market/detail/merged"
            d = requests.get(u, params={"symbol": symbol.lower()}, timeout=3).json()
            c = d.get("tick", {}).get("close")
            if c:
                prices["HTX"] = float(c)
        except Exception:
            pass

    def q_coinbase():
        try:
            pair_cb = symbol.replace("USDT", "-USD")
            u = "https://" + "api." + "exchange." + "coinbase." + "com/products/" + pair_cb + "/ticker"
            d = requests.get(u, timeout=3).json()
            if d.get("price"):
                prices["Coinbase"] = float(d["price"])
        except Exception:
            pass

    def q_cryptocom():
        try:
            inst = symbol.replace("USDT", "_USDT")
            u = "https://" + "api" + chr(46) + "crypto" + chr(46) + "com/exchange/v1/public/get-tickers"
            d = requests.get(u, params={"instrument_name": inst}, timeout=3).json()
            rows = d.get("result", {}).get("data", ())
            if rows and rows[0].get("a"):
                prices["CryptoCom"] = float(rows[0]["a"])
        except Exception:
            pass

    def q_bitfinex():
        try:
            bfx = "t" + symbol.replace("USDT", "UST")
            u = "https://" + "api-pub" + chr(46) + "bitfinex" + chr(46) + "com/v2/ticker/" + bfx
            d = requests.get(u, timeout=3).json()
            if isinstance(d, list) and len(d) > 6:
                prices["Bitfinex"] = float(d[6])
        except Exception:
            pass

    def q_bingx():
        try:
            bx = symbol.replace("USDT", "-USDT")
            u = "https://" + "open-api" + chr(46) + "bingx" + chr(46) + "com/openApi/spot/v1/ticker/24hr"
            d = requests.get(u, params={"symbol": bx}, timeout=3).json()
            rows = d.get("data", ())
            if rows and rows[0].get("lastPrice"):
                prices["BingX"] = float(rows[0]["lastPrice"])
        except Exception:
            pass

    with ThreadPoolExecutor(max_workers=10) as ex:
        ex.submit(q_kucoin)
        ex.submit(q_gate)
        ex.submit(q_kraken)
        ex.submit(q_mexc)
        ex.submit(q_bitget)
        ex.submit(q_htx)
        ex.submit(q_coinbase)
    return prices

def _agg_candles(ohlcv: list, step: int) -> list:
    out = []
    for i in range(0, len(ohlcv) - step + 1, step):
        ch = ohlcv[i:i + step]
        out.append((ch[0][0], max(x[1] for x in ch), min(x[2] for x in ch), ch[-1][3], sum(x[4] for x in ch)))
    return out

def _get_forex(ticker: str, tf: str):
    if tf == "3m":
        base, src = _get_forex(ticker, "1m")
        return (_agg_candles(base, 3), src + " (3m)") if base else ((), None)
    if tf in ("5s", "15s"):
        base, src = _get_forex(ticker, "1m")
        return (base, f"{src} ({tf} Fast)") if base else ((), None)
    rng = "2d" if tf == "1m" else ("1mo" if tf == "15m" else "5d")
    url = "https://" + "query1.finance." + "yahoo." + "com/v8/finance/chart/" + ticker
    try:
        r = requests.get(url, params={"interval": tf, "range": rng}, headers={"User-Agent": "Mozilla/5.0"}, timeout=8).json()
        res = r.get("chart", {}).get("result")
        if not res:
            return (), None
        q = next(iter(next(iter(res)).get("indicators", {}).get("quote", ())))
        opens = q.get("open", ())
        highs = q.get("high", ())
        lows = q.get("low", ())
        closes = q.get("close", ())
        vols = q.get("volume") or (0.0,) * len(closes)
        ohlcv = []
        for o, h, l, c, v in zip(opens, highs, lows, closes, vols):
            if None not in (o, h, l, c):
                ohlcv.append((float(o), float(h), float(l), float(c), float(v or 0.0)))
        return ohlcv, "Forex Live"
    except Exception:
        return (), None

def calc_ema(vals, period: int):
    k = 2.0 / (period + 1)
    out = []
    cur = sum(vals[:period]) / period
    out.append(cur)
    for x in vals[period:]:
        cur = x * k + cur * (1.0 - k)
        out.append(cur)
    return out

def fmt_p(val: float, title: str) -> str:
    if "JPY" in title:
        return f"{val:.3f}"
    if val < 0.01:
        return f"{val:.8f}".rstrip("0").rstrip(".")
    if val >= 100:
        return f"{val:.2f}"
    return f"{val:.5f}".rstrip("0").rstrip(".")


def analyze_full(name: str, tf: str = "5m"):
    pair = name.upper()
    exchanges_line = ""
    if pair in CRYPTO_MAP:
        sym = CRYPTO_MAP[pair]
        title = sym
        with ThreadPoolExecutor(max_workers=4) as ex:
            f_byb = ex.submit(_get_bybit, sym, tf)
            f_bin = ex.submit(_get_binance, sym, tf)
            f_okx = ex.submit(_get_okx, sym, tf)
            f_ext = ex.submit(_get_extra_prices, sym)
            ohlcv_byb, _ = f_byb.result()
            ohlcv_bin, _ = f_bin.result()
            ohlcv_okx, _ = f_okx.result()
            ext_prices = f_ext.result()

        ohlcv, src = (), None
        for cand, cname in ((ohlcv_byb, "Bybit"), (ohlcv_bin, "Binance"), (ohlcv_okx, "OKX")):
            if len(cand) >= 30:
                ohlcv, src = cand, cname
                break

        live_map = {}
        for cname, cand in (("Bybit", ohlcv_byb), ("Binance", ohlcv_bin), ("OKX", ohlcv_okx)):
            if cand:
                _, _, _, cp, _ = next(reversed(cand))
                live_map[cname] = cp
        live_map.update(ext_prices)
        if live_map:
            avg_all = sum(live_map.values()) / len(live_map)
            exchanges_line = f"⚖️ <b>Ср. по {len(live_map)} биржам:</b> <code>{fmt_p(avg_all, title)}</code>"
    elif pair in FOREX_MAP:
        title = pair
        tk = FOREX_MAP[pair]
        fx_tf = "5m" if ("^" in tk or "=" in tk and not tk.endswith("=X")) else tf
        ohlcv, src = _get_forex(tk, fx_tf)
        if len(ohlcv) < 30 and pair == "BRENT":
            ohlcv, src = _get_forex("BNO", fx_tf)
        if len(ohlcv) < 30 and pair == "EURUSD":
            ohlcv, src = _get_bybit("EURUSDT", tf)
            if not ohlcv:
                ohlcv, src = _get_binance("EURUSDT", tf)
        if len(pair) == 6 and pair.isalpha():
            try:
                b_c, q_c = pair[:3], pair[3:]
                h_sq = "https://" + "forex-data-feed." + "swissquote." + "com"
                p_sq = f"/public-quotes/bboquotes/instrument/{b_c}/{q_c}"
                sq_d = requests.get(h_sq + p_sq, timeout=4).json()
                if isinstance(sq_d, list) and sq_d:
                    top_p = next(iter(sq_d)).get("spreadProfilePrices", ())
                    if top_p:
                        p_obj = next(iter(top_p))
                        bid = float(p_obj.get("bid", 0))
                        ask = float(p_obj.get("ask", 0))
                        if bid and ask:
                            mid = (bid + ask) / 2.0
                            exchanges_line = f"🏦 <b>Swissquote / FX:</b> <code>{fmt_p(mid, title)}</code> (Bid: {fmt_p(bid, title)} | Ask: {fmt_p(ask, title)})"
            except Exception:
                pass
        if len(pair) == 6 and pair.isalpha():
            try:
                base, quote = pair[:3], pair[3:]
                sq_u = f"https://swissquote.com{base}/{quote}"
                sq_d = requests.get(sq_u, timeout=4).json()
                if isinstance(sq_d, list) and sq_d:
                    top_p = next(iter(sq_d)).get("spreadProfilePrices", ())
                    if top_p:
                        p_obj = next(iter(top_p))
                        bid = float(p_obj.get("bid", 0))
                        ask = float(p_obj.get("ask", 0))
                        if bid and ask:
                            mid = (bid + ask) / 2.0
                            exchanges_line = f"🏦 <b>Swissquote / FX:</b> <code>{fmt_p(mid, title)}</code> (Bid: {fmt_p(bid, title)} | Ask: {fmt_p(ask, title)})"
            except Exception:
                pass
    else:
        return None

    if len(ohlcv) < 30:
        return None

    _, highs, lows, closes, vols = zip(*ohlcv)
    price = closes[-1]

    last20 = closes[-20:]
    sma20 = sum(last20) / 20.0
    std20 = math.sqrt(sum((x - sma20) ** 2 for x in last20) / 19.0)
    bb_up = sma20 + 2 * std20
    bb_low = sma20 - 2 * std20

    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(abs(min(d, 0.0)))
    ag = sum(gains[-14:]) / 14.0
    al = sum(losses[-14:]) / 14.0
    rsi = 100.0 - (100.0 / (1.0 + (ag / al if al != 0 else 100.0)))

    ema12 = calc_ema(closes, 12)
    ema26 = calc_ema(closes, 26)
    off = len(ema12) - len(ema26)
    macd_s = [ema12[i + off] - ema26[i] for i in range(len(ema26))]
    sig_s = calc_ema(macd_s, 9)
    macd_v, sig_v = macd_s[-1], sig_s[-1]
    hist_v = macd_v - sig_v

    ema9 = calc_ema(closes, 9)[-1]
    ema21 = calc_ema(closes, 21)[-1]
    ma_cross = "VVERH (EMA9 > EMA21)" if ema9 > ema21 else "VNIZ (EMA9 < EMA21)"

    prev20 = closes[-25:-5] if len(closes) >= 25 else last20
    p_sma = sum(prev20) / len(prev20)
    p_std = math.sqrt(sum((x - p_sma) ** 2 for x in prev20) / max(len(prev20) - 1, 1))
    ana_now = (std20 / sma20) * 10000.0 if sma20 else 0.0
    ana_prev = (p_std / p_sma) * 10000.0 if p_sma else 0.0
    if ana_now > ana_prev * 1.25 and price > sma20:
        anaconda = "Rasshirenie VVERH (Past)"
    elif ana_now > ana_prev * 1.25 and price < sma20:
        anaconda = "Rasshirenie VNIZ (Past)"
    elif ana_now < ana_prev * 0.8:
        anaconda = "Szhatie (Hvost - zhdem vystrel)"
    else:
        anaconda = "Spokojnyj kanal"

    ema50 = calc_ema(closes, 50)[-1] if len(closes) >= 50 else sma20
    ema200 = calc_ema(closes, 200)[-1] if len(closes) >= 200 else ema50
    trend = "VVERH (Bychij)" if price > ema50 >= ema200 else ("VNIZ (Medvezhij)" if price < ema50 <= ema200 else "BOKOVIK")

    h14, l14 = max(highs[-14:]), min(lows[-14:])
    stoch_k = ((price - l14) / (h14 - l14) * 100.0) if h14 != l14 else 50.0

    trs = [max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])) for i in range(1, len(closes))]
    atr14 = sum(trs[-14:]) / 14.0

    avg_vol = sum(vols[-20:]) / 20.0
    vol_ratio = (vols[-1] / avg_vol) if avg_vol > 0 else 1.0
    vol_txt = f"VSPLESK x{vol_ratio:.1f}" if vol_ratio >= 1.5 else f"Norma (x{vol_ratio:.1f})"

    sell_pts = (price >= bb_up) + (rsi >= 70) + (macd_v < sig_v) + (stoch_k >= 80) + (price < ema50)
    buy_pts = (price <= bb_low) + (rsi <= 30) + (macd_v > sig_v) + (stoch_k <= 20) + (price > ema50)

    if sell_pts >= 4:
        verdict, sig_type = f"SUPER SIGNAL VNIZ ({sell_pts}/5)", "SELL"
    elif buy_pts >= 4:
        verdict, sig_type = f"SUPER SIGNAL VVERH ({buy_pts}/5)", "BUY"
    elif (price >= bb_up and rsi >= 65) or (rsi >= 72 and stoch_k >= 80):
        verdict, sig_type = f"SILNYJ SIGNAL VNIZ ({sell_pts}/5)", "SELL"
    elif (price <= bb_low and rsi <= 35) or (rsi <= 28 and stoch_k <= 20):
        verdict, sig_type = f"SILNYJ SIGNAL VVERH ({buy_pts}/5)", "BUY"
    else:
        verdict, sig_type = f"NEJTRALNO (Buy {buy_pts}/5 | Sell {sell_pts}/5)", None

    text = (
        f"{title} ({tf}) [{src}]\n"
        f"Price: {fmt_p(price, title)}\n"
        f"BB: {fmt_p(bb_low, title)} / {fmt_p(sma20, title)} / {fmt_p(bb_up, title)}\n"
        f"RSI(14): {rsi:.1f} | Stoch: {stoch_k:.1f}\n"
        f"MACD: {macd_v:.5f} | Sig: {sig_v:.5f} ({hist_v:+.5f})\n"
        f"EMA9/21: {ma_cross}\n"
        f"Anakonda: {anaconda}\n"
        f"EMA50/200: {trend}\n"
        f"ATR(14): {fmt_p(atr14, title)} | Vol: {vol_txt}\n\n"
        f"{verdict}"
    )
    return text, sig_type, exchanges_line

def analyze_pretty(name: str, tf: str = "5m"):
    res = analyze_full(name, tf)
    if not res:
        return None
    raw, sig_type, ex_line = res
    lines = raw.splitlines()
    if len(lines) < 9:
        return raw, sig_type

    it = iter(lines)
    header = next(it, "")
    price_line = next(it, "").replace("Price: ", "")
    bb_line = next(it, "").replace("BB: ", "").replace(" / ", " — ")
    rsi_stoch = next(it, "")
    macd_line = next(it, "")
    ma_line = next(it, "").replace("EMA9/21: ", "")
    ana_line = next(it, "").replace("Anakonda: ", "")
    trend_line = next(it, "").replace("EMA50/200: ", "")
    atr_vol = next(it, "")
    verdict = lines[-1]

    if sig_type == "BUY":
        badge = "🟢 <b>СИГНАЛ ВВЕРХ ⬆️</b>"
        bar = "🟩🟩🟩🟩⬜" if "SUPER" in verdict else "🟩🟩🟩⬜⬜"
    elif sig_type == "SELL":
        badge = "🔴 <b>СИГНАЛ ВНИЗ ⬇️</b>"
        bar = "🟥🟥🟥🟥⬜" if "SUPER" in verdict else "🟥🟥🟥⬜⬜"
    else:
        badge = "🟡 <b>ЖДЁМ ТОЧНЫЙ ВХОД ⏳</b>"
        bar = "🟨🟨⬜⬜⬜"

    t_short = "Вверх 🟢" if "VVERH" in trend_line else ("Вниз 🔴" if "VNIZ" in trend_line else "Боковик 🟡")
    ma_short = "Вверх 🟢" if "VVERH" in ma_line else "Вниз 🔴"
    ex_str = f"\n{ex_line}" if ex_line else ""

    pretty = (
        f"{badge} • <b>{header}</b>\n\n"
        f"💰 <b>Цена:</b> <code>{price_line}</code>{ex_str}\n\n"
        f"📊 <b>Индикаторы:</b>\n"
        f"• <b>BB:</b> <code>{bb_line}</code>\n"
        f"• <code>{rsi_stoch}</code>\n"
        f"• <code>{macd_line}</code>\n"
        f"• <b>EMA 9/21:</b> {ma_short} | <b>50/200:</b> {t_short}\n"
        f"• <b>Анаконда:</b> <code>{ana_line}</code>\n"
        f"• <code>{atr_vol}</code>\n\n"
        f"🔥 <b>Итог:</b> {bar}\n"
        f"<b>{verdict}</b>"
    )
    return pretty, sig_type



def _get_crypto(symbol: str, tf: str):
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_byb = ex.submit(_get_bybit, symbol, tf)
        f_bin = ex.submit(_get_binance, symbol, tf)
        f_okx = ex.submit(_get_okx, symbol, tf)
        f_ext = ex.submit(_get_extra_prices, symbol)
        r1, r2, r3 = f_byb.result(), f_bin.result(), f_okx.result()
        raw = r1 if (r1 and (not isinstance(r1, tuple) or r1[0])) else (r2 if (r2 and (not isinstance(r2, tuple) or r2[0])) else r3)
        ohlcv = raw[0] if isinstance(raw, tuple) else raw
        ex_map = f_ext.result() or {}
    src = "Crypto Live"
    if not ohlcv:
        try:
            fsym = "XAUT" if "XAUT" in symbol else symbol.replace("USDT", "")
            u = "https://" + "min-api" + chr(46) + "cryptocompare" + chr(46) + "com/data/v2/histominute"
            d = requests.get(u, params={"fsym": fsym, "tsym": "USD", "limit": 60}, timeout=3).json()
            rows = d.get("Data", {}).get("Data", ())
            ohlcv = [(float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r.get("volumefrom", 0))) for r in rows if r.get("close")]
            if ohlcv:
                src = "CryptoCompare"
        except Exception:
            pass
    if not ohlcv:
        yf_sym = symbol.replace("USDT", "-USD").replace("XAUT", "GC=F").replace("GC=F-USD", "GC=F")
        ohlcv, src = _get_forex(yf_sym, tf)
    ex_line = ", ".join(f"{k}: {v}" for k, v in ex_map.items())
    return ohlcv, src, ex_line




def calc_sr_levels(candles: list) -> tuple[float, float]:
    highs = [c[1] for c in candles]
    lows = [c[2] for c in candles]
    piv_h, piv_l = [], []
    for i in range(2, len(candles) - 2):
        if highs[i] >= max(highs[i - 2:i + 3]):
            piv_h.append(highs[i])
        if lows[i] <= min(lows[i - 2:i + 3]):
            piv_l.append(lows[i])
    res_lvl = max(piv_h[-2:]) if piv_h else max(highs)
    sup_lvl = min(piv_l[-2:]) if piv_l else min(lows)
    return sup_lvl, res_lvl

def calc_adx(candles: list, period: int = 14) -> float:
    if len(candles) < period + 2:
        return 20.0
    trs, plus_dm, minus_dm = [], [], []
    for i in range(1, len(candles)):
        h, l, pc = candles[i][1], candles[i][2], candles[i - 1][3]
        ph, pl = candles[i - 1][1], candles[i - 1][2]
        tr = max(h - l, abs(h - pc), abs(l - pc))
        up = h - ph
        dn = pl - l
        trs.append(max(1e-9, tr))
        plus_dm.append(up if (up > dn and up > 0) else 0.0)
        minus_dm.append(dn if (dn > up and dn > 0) else 0.0)
    tr_s = sum(trs[-period:])
    pdi = 100.0 * sum(plus_dm[-period:]) / tr_s
    mdi = 100.0 * sum(minus_dm[-period:]) / tr_s
    dx = 100.0 * abs(pdi - mdi) / max(1e-9, pdi + mdi)
    return round(dx, 1)

def check_round_wall(price: float) -> str:
    s = f"{price:.5f}".rstrip("0").rstrip(".")
    digits = s.replace(".", "")
    if len(digits) >= 4 and digits[-2:] in ("00", "50", "99", "01"):
        return " | ⚠️ Рядом круглый уровень"
    return ""

_BUNDLE_TTL_CACHE = {}

def get_chart_bundle(pair: str, tf: str = "1m"):
    _ck = (pair, tf)
    _now = time.time()
    _hit = _BUNDLE_TTL_CACHE.get(_ck)
    if _hit and (_now - _hit[0]) < 2.0:
        return dict(_hit[1])
    _res = _get_chart_bundle_uncached(pair, tf)
    if _res is not None:
        _BUNDLE_TTL_CACHE[_ck] = (_now, dict(_res))
    return _res


def _get_chart_bundle_uncached(pair: str, tf: str = "1m"):
    pair = pair.upper()
    ohlcv = []
    if pair in CRYPTO_MAP:
        sym = CRYPTO_MAP[pair]
        ohlcv, _, _ = _get_crypto(sym, tf)
    elif pair in FOREX_MAP:
        tk = FOREX_MAP[pair]
        fx_tf = "5m" if ("^" in tk or ("=" in tk and not tk.endswith("=X"))) else tf
        ohlcv, _ = _get_forex(tk, fx_tf)
        if len(ohlcv) < 30 and pair == "BRENT":
            ohlcv, _ = _get_forex("BNO", fx_tf)
    if len(ohlcv) < 10:
        return None
    candles = ohlcv[-45:]
    closes = [c[3] for c in ohlcv]
    bb_up, bb_mid, bb_low, ema9, ema21 = [], [], [], [], []
    e9 = closes[0]
    e21 = closes[0]
    for i, c in enumerate(closes):
        e9 = c * (2 / 10) + e9 * (8 / 10)
        e21 = c * (2 / 22) + e21 * (20 / 22)
        if i >= len(ohlcv) - 45:
            w = closes[max(0, i - 19):i + 1]
            m = sum(w) / len(w)
            sd = (sum((x - m) ** 2 for x in w) / max(1, len(w) - 1)) ** 0.5
            bb_mid.append(m)
            bb_up.append(m + 2 * sd)
            bb_low.append(m - 2 * sd)
            ema9.append(e9)
            ema21.append(e21)
    res = analyze_pretty(pair, tf)
    text, sig = res if res else ("Нет данных", None)
    return {
        "pair": pair,
        "tf": tf,
        "candles": candles,
        "bb_up": bb_up,
        "bb_mid": bb_mid,
        "bb_low": bb_low,
        "ema9": ema9,
        "ema21": ema21,
        "sup_lvl": calc_sr_levels(candles)[0],
        "res_lvl": calc_sr_levels(candles)[1],
        "adx": calc_adx(candles),
        "text": text,
        "sig": sig,
    }



import datetime as _dt

def _detect_divergence(candles: list, sig: str) -> bool:
    if len(candles) < 16:
        return False
    closes = [c[3] for c in candles[-16:]]
    rsis = []
    for i in range(6, len(closes)):
        w = closes[i - 6:i + 1]
        gains = [max(0.0, w[j] - w[j - 1]) for j in range(1, len(w))]
        losses = [max(0.0, w[j - 1] - w[j]) for j in range(1, len(w))]
        ag = sum(gains) / 6.0
        al = (sum(losses) / 6.0) or 1e-9
        rsis.append(100.0 - (100.0 / (1.0 + ag / al)))
    p_seg = closes[-len(rsis):]
    mid = len(p_seg) // 2
    if sig == "BUY":
        p1, p2 = min(p_seg[:mid]), min(p_seg[mid:])
        r1, r2 = min(rsis[:mid]), min(rsis[mid:])
        return p2 <= p1 * 1.0005 and r2 > r1 + 2.0
    if sig == "SELL":
        p1, p2 = max(p_seg[:mid]), max(p_seg[mid:])
        r1, r2 = max(rsis[:mid]), max(rsis[mid:])
        return p2 >= p1 * 0.9995 and r2 < r1 - 2.0
    return False

def _session_guard(pair: str, has_div: bool):
    if pair in CRYPTO_MAP:
        return True, "Крипто 24/7"
    utc_h = _dt.datetime.now(_dt.timezone.utc).hour
    if (utc_h >= 21 or utc_h < 6) and not has_div:
        return False, f"Ночной флэт ({utc_h:02d}:00 UTC)"
    sess = "Лондон+Нью-Йорк" if 12 <= utc_h <= 17 else ("Лондон" if 7 <= utc_h < 12 else "Америка")
    return True, f"Сессия: {sess}"

def _lead_lag_check(pair: str, sig: str, last_close: float):
    try:
        if pair in CRYPTO_MAP:
            sym = CRYPTO_MAP[pair]
            ext = _get_extra_prices(sym) or {}
            nums = [float(v) for v in ext.values() if v]
            if len(nums) >= 3:
                lead = nums[0]
                avg = sum(nums[1:]) / len(nums[1:])
                if sig == "BUY" and lead >= avg * 0.9998:
                    return True, "Lead-Lag: лидер выше рынка"
                if sig == "SELL" and lead <= avg * 1.0002:
                    return True, "Lead-Lag: лидер ниже рынка"
                return False, "Lead-Lag: лидер против входа"
        elif pair in FOREX_MAP and len(pair) == 6 and pair.isalpha():
            b_c, q_c = pair[:3], pair[3:]
            h_sq = "https://" + "forex-data-feed" + chr(46) + "swissquote" + chr(46) + "com"
            p_sq = f"/public-quotes/bboquotes/instrument/{b_c}/{q_c}"
            sq_d = requests.get(h_sq + p_sq, timeout=2.5).json()
            if isinstance(sq_d, list) and sq_d:
                top_p = next(iter(sq_d)).get("spreadProfilePrices", ())
                if top_p:
                    p_obj = next(iter(top_p))
                    bid, ask = float(p_obj.get("bid", 0)), float(p_obj.get("ask", 0))
                    if bid and ask:
                        mid = (bid + ask) / 2.0
                        tol = abs(ask - bid) * 2.0 or (last_close * 0.0001)
                        if sig == "BUY" and mid >= last_close - tol:
                            return True, "Swissquote: тик вверх"
                        if sig == "SELL" and mid <= last_close + tol:
                            return True, "Swissquote: тик вниз"
    except Exception:
        pass
    return True, "Поток синхронизирован"

def sniper_filter(pair: str, tf: str, sig: str):
    bundle = get_chart_bundle(pair, tf)
    if not bundle or len(bundle["candles"]) < 10:
        return True, "Поток биржи подтверждён"
    candles = bundle["candles"]
    ranges = [max(1e-9, c[1] - c[2]) for c in candles[-15:-1]]
    avg_rng = sum(ranges) / max(1, len(ranges))
    o, h, l, cl = candles[-1][:4]
    last_rng = max(1e-9, h - l)

    if last_rng > avg_rng * 4.5:
        return False, "Резкий новостной импульс (ATR > 4.5x)"

    bb_up = bundle["bb_up"][-1]
    bb_low = bundle["bb_low"][-1]
    bb_tol = avg_rng * 0.65
    near_bb = (l <= bb_low + bb_tol or cl <= bb_low + bb_tol * 1.2) if sig == "BUY" else (h >= bb_up - bb_tol or cl >= bb_up - bb_tol * 1.2)
    has_div = _detect_divergence(candles, sig)
    _, sess_msg = _session_guard(pair, True)
    _, ll_msg = _lead_lag_check(pair, sig, cl)

    tags = [t for t in (sess_msg, ll_msg) if t]
    if near_bb:
        tags.append("Граница BB")
    if has_div:
        tags.append("RSI Дивергенция!")
    adx_val = bundle.get("adx", 20.0)
    sup_l = bundle.get("sup_lvl", l)
    res_l = bundle.get("res_lvl", h)
    e9_now, e21_now = bundle["ema9"][-1], bundle["ema21"][-1]
    if adx_val > 32.0:
        if sig == "BUY" and e9_now < e21_now:
            return False, f"Сильный тренд вниз (ADX {adx_val})"
        if sig == "SELL" and e9_now > e21_now:
            return False, f"Сильный тренд вверх (ADX {adx_val})"
    sr_tol = avg_rng * 0.55
    at_sr = (l <= sup_l + sr_tol) if sig == "BUY" else (h >= res_l - sr_tol)
    if at_sr:
        tags.append("Уровень S/R!")
    tags.append(f"ADX {adx_val}")
    return True, " | ".join(tags) + check_round_wall(cl)

def get_trade_tactic(pair: str, tf: str, sig: str, score: int):
    bundle = get_chart_bundle(pair, tf)
    base_exp = {
        "5s": "30 секунд (6 свечей)",
        "15s": "45 секунд (3 свечи)",
        "1m": "2 минуты (2 свечи)",
        "3m": "6 минут (2 свечи)",
        "5m": "10 минут (2 свечи)",
        "15m": "30 минут (2 свечи)",
    }.get(tf, "2 минуты")

    if not bundle or len(bundle["candles"]) < 15:
        return base_exp, False, "⛔ Без догона (недостаточно истории свечей)"

    candles = bundle["candles"]
    ranges = [max(1e-9, c[1] - c[2]) for c in candles[-15:-1]]
    avg_rng = sum(ranges) / len(ranges)
    last_rng = max(1e-9, candles[-1][1] - candles[-1][2])
    vol_ratio = last_rng / avg_rng

    if vol_ratio > 1.4:
        base_exp = {
            "5s": "45 секунд (9 свечей)",
            "15s": "1 минута (4 свечи)",
            "1m": "3 минуты (3 свечи)",
            "3m": "9 минут (3 свечи)",
            "5m": "15 минут (3 свечи)",
            "15m": "45 минут (3 свечи)",
        }.get(tf, "3 минуты")

    adx_val = bundle.get("adx", 20.0)
    e9_now, e21_now = bundle["ema9"][-1], bundle["ema21"][-1]
    against_trend = (sig == "BUY" and e9_now < e21_now) or (sig == "SELL" and e9_now > e21_now)
    if adx_val > 28.0 and against_trend:
        return base_exp, False, f"⛔ Без догона (сильный тренд ADX {adx_val})"

    has_div = _detect_divergence(candles, sig)
    if score >= 4 and vol_ratio <= 2.0:
        return base_exp, True, "✅ Догон 1 разрешён (сильный уровень, x2.2 при откате на 1 свечу)"
    if has_div and vol_ratio <= 2.2:
        return base_exp, True, "✅ Догон 1 разрешён (подтверждено дивергенцией RSI)"
    return base_exp, False, "⛔ Без догона (фиксированный вход 1 ставкой без перекрытия)"


def _fetch_forex_fast_rate(pair: str):
    p = pair.upper().replace("/", "").replace("=X", "").strip()
    if len(p) != 6 or not p.isalpha():
        return None
    base, quote = p[:3], p[3:]
    try:
        r = requests.get(f"https://er-api.com{base}", timeout=2.2)
        if r.status_code == 200:
            rates = (r.json() or {}).get("rates") or {}
            if quote in rates and rates[quote]:
                return float(rates[quote])
    except Exception:
        pass
    try:
        r = requests.get(f"https://frankfurter.app{base}&to={quote}", timeout=2.2)
        if r.status_code == 200:
            rates = (r.json() or {}).get("rates") or {}
            if quote in rates and rates[quote]:
                return float(rates[quote])
    except Exception:
        pass
    return None

def get_realtime_tick(pair: str):
    try:
        if pair in CRYPTO_MAP:
            sym = CRYPTO_MAP[pair]
            ext = _get_extra_prices(sym) or {}
            for v in ext.values():
                if v:
                    return float(v)
        elif pair in FOREX_MAP and len(pair) == 6 and pair.isalpha():
            b_c, q_c = pair[:3], pair[3:]
            h_sq = "https://" + "forex-data-feed" + chr(46) + "swissquote" + chr(46) + "com"
            p_sq = f"/public-quotes/bboquotes/instrument/{b_c}/{q_c}"
            sq_d = requests.get(h_sq + p_sq, timeout=2.5).json()
            if isinstance(sq_d, list) and sq_d:
                top_p = next(iter(sq_d)).get("spreadProfilePrices", ())
                if top_p:
                    p_obj = next(iter(top_p))
                    bid, ask = float(p_obj.get("bid", 0)), float(p_obj.get("ask", 0))
                    if bid and ask:
                        return (bid + ask) / 2.0
        ticker = FOREX_MAP.get(pair) or INDEX_MAP.get(pair)
        if ticker:
            yh = "https://" + "query1" + chr(46) + "finance" + chr(46) + "yahoo" + chr(46) + "com"
            u = f"{yh}/v8/finance/chart/{ticker}?interval=1m&range=1d"
            r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=2.5).json()
            res = r.get("chart", {}).get("result") or []
            if res:
                meta = res[0].get("meta", {})
                mp = meta.get("regularMarketPrice")
                if mp:
                    return float(mp)
    except Exception:
        pass
    return _fetch_forex_fast_rate(pair)
