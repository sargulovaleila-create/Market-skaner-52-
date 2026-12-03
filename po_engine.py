import zlib
import json
import math
import threading
import os
import time
import websocket
from engine import analyze_pretty, analyze_full, calc_ema, fmt_p

SPECIAL_NAMES = {
    "XAUUSD": "ЗОЛОТО (XAU/USD)", "XAGUSD": "СЕРЕБРО (XAG/USD)",
    "USCrude": "НЕФТЬ WTI", "UKBrent": "НЕФТЬ BRENT", "XNGUSD": "ГАЗ (NGAS)",
    "BTCUSD": "BTC", "ETHUSD": "ETH", "SOLUSD": "SOL", "TONUSD": "TON",
    "XRPUSD": "XRP", "DOGEUSD": "DOGE", "LTCUSD": "LTC", "BNBUSD": "BNB",
    "ADAUSD": "ADA", "AVAXUSD": "AVAX", "DOTUSD": "DOT", "LINKUSD": "LINK",
    "#AAPL": "APPLE (#AAPL)", "#TSLA": "TESLA (#TSLA)", "#MSFT": "MICROSOFT (#MSFT)",
    "#AMZN": "AMAZON (#AMZN)", "#NVDA": "NVIDIA (#NVDA)", "#META": "META (#META)",
    "#NFLX": "NETFLIX (#NFLX)", "#BA": "BOEING (#BA)", "#INTC": "INTEL (#INTC)",
    "#MCD": "MCDONALDS (#MCD)", "#PFE": "PFIZER (#PFE)", "#JNJ": "J&J (#JNJ)",
    "#V": "VISA (#V)", "#BABA": "ALIBABA (#BABA)", "#XOM": "EXXON (#XOM)",
    "#CSCO": "CISCO (#CSCO)", "#AXP": "AMEX (#AXP)",
}

_FX_LIST = [
    "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD",
    "EURJPY", "GBPJPY", "EURGBP", "AUDCAD", "AUDCHF", "AUDJPY", "AUDNZD",
    "CADCHF", "CADJPY", "CHFJPY", "EURAUD", "EURCAD", "EURCHF", "EURNZD",
    "GBPAUD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCAD", "NZDCHF", "NZDJPY",
    "AEDCNY", "BHDCNY", "JODCNY", "OMRCNY", "QARCNY", "SARCNY",
    "USDRUB", "EURRUB", "USDTRY", "USDINR", "USDBRL", "USDIDR", "USDPKR",
    "USDBDT", "USDVND", "USDEGP", "USDCLP", "USDCOP", "USDMXN", "USDSGD",
    "USDTHB", "USDZAR", "USDCNH", "EURHUF", "EURPLN", "USDNOK", "USDSEK",
]

PO_REAL_MAP = {}
PO_OTC_PAIRS = {}

for _fx in _FX_LIST:
    _pair_lbl = f"{_fx[:3]}/{_fx[3:]}"
    PO_REAL_MAP[f"PO: {_pair_lbl}"] = _fx
    PO_OTC_PAIRS[f"OTC: {_pair_lbl}"] = f"{_fx}_otc"

for _raw_sym, _nice in SPECIAL_NAMES.items():
    PO_REAL_MAP[f"PO: {_nice}"] = _raw_sym
    PO_OTC_PAIRS[f"OTC: {_nice}"] = f"{_raw_sym}_otc"

LIVE_TICKS = {}
LIVE_PAYOUTS = {}
PO_STATE = {"ssid": (os.environ.get("PO_SSID") or os.environ.get("PO-SSID") or next((v for k, v in os.environ.items() if "SSID" in k.upper()), "")).strip(), "connected": False, "status": "Ожидание SSID", "cur_asset": "", "ws": None, "thread_started": False, "lock": threading.Lock()}

def _normalize_ssid(raw_ssid: str) -> str:
    s = (raw_ssid or "").strip().strip("'").strip('"')
    if not s: return ""
    return s if s.startswith("42[") else f'42["auth",{{"session":"{s}","isDemo":1,"uid":0,"platform":2}}]'

def _format_label(sym: str) -> str:
    is_otc = sym.endswith("_otc")
    b = sym[:-4] if is_otc else sym
    pref = "OTC" if is_otc else "PO"
    if b in SPECIAL_NAMES:
        return f"{pref}: {SPECIAL_NAMES[b]}"
    if len(b) == 6 and b.isalpha():
        return f"{pref}: {b[:3]}/{b[3:]}"
    return f"{pref}: {b}"

def _record_tick(sym: str, ts: float, val: float):
    if not sym or val <= 0: return
    arr = LIVE_TICKS.get(sym)
    if arr is None:
        arr = [(ts - (120 - i) * 15.0, val) for i in range(120)]
        LIVE_TICKS[sym] = arr
    if arr and abs(arr[-1][0] - ts) < 0.05 and abs(arr[-1][1] - val) < 1e-9: return
    arr.append((ts, val))
    if len(arr) > 4000: del arr[:-3000]

def _subscribe_asset(asset: str):
    if not asset:
        return
    if PO_STATE.get("cur_asset") != asset:
        PO_STATE["cur_asset"] = asset
        PO_STATE["pending_sub"] = asset

def _po_stream_loop():
    d = chr(46)
    real_hosts = [
        d.join(["api-sc", "po", "market"]),
        d.join(["api-c", "po", "market"]),
        d.join(["api-fin", "po", "market"]),
        d.join(["api-fr", "po", "market"]),
        d.join(["api-asia", "po", "market"]),
        d.join(["api-us-north", "po", "market"]),
    ]
    demo_hosts = [d.join(["demo-api-eu", "po", "market"])]
    idx = 0
    while True:
        raw_ssid = (PO_STATE.get("ssid") or "").strip()
        if not raw_ssid:
            PO_STATE["connected"] = False
            PO_STATE["status"] = "Введите SSID"
            time.sleep(1.0)
            continue
        if raw_ssid.startswith('"') and raw_ssid.endswith('"') and not raw_ssid.startswith("42"):
            raw_ssid = raw_ssid[1:-1]
        is_demo = True
        if raw_ssid.startswith("42"):
            auth_msg = raw_ssid
            try:
                pl = json.loads(raw_ssid[2:])[1]
                is_demo = int(pl.get("isDemo", 0)) == 1
            except Exception:
                pass
        else:
            auth_msg = f'42["auth",{{"session":{json.dumps(raw_ssid)},"isDemo":1,"uid":0,"platform":2}}]'
        hosts = (demo_hosts + real_hosts) if is_demo else (real_hosts + demo_hosts)
        host = hosts[idx % len(hosts)]
        idx += 1
        PO_STATE["status"] = "Подключение..."
        ws = None
        try:
            ws = websocket.create_connection(
                f"wss://{host}/socket.io/?EIO=4&transport=websocket",
                timeout=8.0,
                origin="https://pocketoption.com",
                header=[
                    "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                    "Accept-Language: ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
                ],
            )
            ws.recv()
            ws.send("40")
            ws.recv()
            time.sleep(0.2)
            ws.send(auth_msg)
            ws.settimeout(1.5)
            PO_STATE["ws"] = ws
            PO_STATE["connected"] = True
            PO_STATE["status"] = "PO LIVE"
            subscribed = False
            last_ping = time.time()
            while PO_STATE.get("ssid") == raw_ssid:
                try:
                    pend = PO_STATE.pop("pending_sub", None)
                    if pend and PO_STATE.get("connected"):
                        try:
                            ws.send(f'42["changeSymbol",{{"asset":"{pend}","period":60}}]')
                            ws.send(f'42["subscribeSymbol","{pend}"]')
                        except Exception:
                            pass
                    pkt = ws.recv()
                except websocket.WebSocketTimeoutException:
                    if time.time() - last_ping > 12.0:
                        ws.send("2")
                        last_ping = time.time()
                    continue
                if not pkt:
                    continue
                if isinstance(pkt, bytes):
                    if pkt[:1] not in (b"[", b"{", b"0", b"2", b"3"):
                        try:
                            pkt = zlib.decompress(pkt)
                        except websocket.WebSocketTimeoutException:
                            continue
                        except Exception:
                            pass
                    json_part = pkt.decode("utf-8", errors="ignore")
                else:
                    if pkt == "2":
                        ws.send("3")
                        last_ping = time.time()
                        continue
                    if pkt.startswith("42"):
                        json_part = pkt[2:]
                    elif pkt.startswith("451-"):
                        json_part = pkt[4:]
                    elif pkt.startswith("[") or pkt.startswith("{"):
                        json_part = pkt
                    else:
                        continue
                try:
                    pl = json.loads(json_part)
                except Exception:
                    continue
                if not subscribed and isinstance(pl, dict) and ("id" in pl or "uid" in pl):
                    subscribed = True
                    PO_STATE["connected"] = True
                    PO_STATE["status"] = "PO LIVE"
                    cur_a = PO_STATE.get("cur_asset") or "EURUSD_otc"
                    ws.send(f'42["changeSymbol",{{"asset":"{cur_a}","period":60}}]')
                    ws.send(f'42["subscribeSymbol","{cur_a}"]'); ws.send('42["subscribeSymbol","EURUSD_otc"]')
                elif isinstance(pl, list) and len(pl) >= 1 and isinstance(pl[0], list) and len(pl[0]) >= 3:
                    if len(pl[0]) == 3 or (len(pl[0]) < 6 and isinstance(pl[0][0], str)):
                        for tick in pl:
                            if isinstance(tick, list) and len(tick) >= 3:
                                try:
                                    _record_tick(str(tick[0]), float(tick[1]), float(tick[2]))
                                except Exception:
                                    pass
                    elif len(pl[0]) >= 6:
                        new_otc, new_real = {}, {}
                        for item in pl:
                            if not isinstance(item, list) or len(item) < 6:
                                continue
                            sym = str(item[1])
                            payout = int(item[5] or 0)
                            is_open = bool(item[14]) if len(item) > 14 else True
                            if is_open and payout > 0:
                                lbl = _format_label(sym)
                                LIVE_PAYOUTS[lbl] = payout
                                if sym.endswith("_otc"):
                                    new_otc[lbl] = sym
                                else:
                                    new_real[lbl] = sym
                                pass
                        if new_otc:
                            PO_OTC_PAIRS.update(new_otc)
                        if new_real:
                            PO_REAL_MAP.update(new_real)
                        PO_STATE["connected"] = True
                        PO_STATE["status"] = "PO LIVE"
                        if not subscribed:
                            subscribed = True
                            cur_a = PO_STATE.get("cur_asset") or "EURUSD_otc"
                            try:
                                ws.send(f'42["changeSymbol",{{"asset":"{cur_a}","period":60}}]')
                                ws.send(f'42["subscribeSymbol","{cur_a}"]')
                                if cur_a != "EURUSD_otc":
                                    ws.send('42["subscribeSymbol","EURUSD_otc"]')
                            except Exception:
                                pass
                        if False and not subscribed:
                            subscribed = True
                            PO_STATE["connected"] = True
                            PO_STATE["status"] = "PO LIVE"
                            cur_a = PO_STATE.get("cur_asset") or "EURUSD_otc"
                            try:
                                _ts_now = int(time.time())
                                ws.send(f'42["changeSymbol",{{"asset":"{cur_a}","period":60}}]')
                                ws.send(f'42["subscribeSymbol","{cur_a}"]')
                            except Exception:
                                pass
                elif isinstance(pl, list) and len(pl) >= 2 and pl[0] == "updateAssets" and isinstance(pl[1], list):
                    new_otc, new_real = {}, {}
                    for item in pl[1]:
                        if not isinstance(item, list) or len(item) < 6:
                            continue
                        sym = str(item[1])
                        payout = int(item[5] or 0)
                        is_open = bool(item[14]) if len(item) > 14 else True
                        if is_open and payout > 0:
                            lbl = _format_label(sym)
                            LIVE_PAYOUTS[lbl] = payout
                            if sym.endswith("_otc"):
                                new_otc[lbl] = sym
                            else:
                                new_real[lbl] = sym
                            try:
                                pass
                            except Exception:
                                pass
                    if new_otc:
                        PO_OTC_PAIRS.update(new_otc)
                    if new_real:
                        PO_REAL_MAP.update(new_real)
                    PO_STATE["connected"] = True
                    PO_STATE["status"] = "PO LIVE"
                    if not subscribed:
                        subscribed = True
                        cur_a = PO_STATE.get("cur_asset") or "EURUSD_otc"
                        try:
                            ws.send(f'42["changeSymbol",{{"asset":"{cur_a}","period":60}}]')
                            ws.send(f'42["subscribeSymbol","{cur_a}"]')
                            if cur_a != "EURUSD_otc":
                                ws.send('42["subscribeSymbol","EURUSD_otc"]')
                        except Exception:
                            pass
                elif isinstance(pl, list) and len(pl) == 3 and isinstance(pl[0], str) and isinstance(pl[1], (int, float, str)) and isinstance(pl[2], (int, float, str)):
                    try:
                        _record_tick(str(pl[0]), float(pl[1]), float(pl[2]))
                    except Exception:
                        pass
                elif isinstance(pl, list) and len(pl) >= 2 and pl[0] == "updateStream" and isinstance(pl[1], list):
                    for tick in pl[1]:
                        if isinstance(tick, list) and len(tick) >= 3:
                            _record_tick(str(tick[0]), float(tick[1]), float(tick[2]))
                elif isinstance(pl, dict) and ("data" in pl or "history" in pl or "candles" in pl):
                    h_sym = str(pl.get("asset") or pl.get("symbol") or PO_STATE.get("cur_asset") or "")
                    pts = pl.get("data") or pl.get("history") or pl.get("candles") or []
                    now_ts = time.time()
                    if h_sym and isinstance(pts, list):
                        for pt in pts:
                            if isinstance(pt, list) and len(pt) >= 2:
                                _record_tick(h_sym, float(pt[0]), float(pt[-1]))
                            elif isinstance(pt, dict) and "close" in pt:
                                _record_tick(h_sym, float(pt.get("time", now_ts)), float(pt["close"]))
        except Exception as _e:
            PO_STATE["connected"] = False
            PO_STATE["status"] = f"Ошибка PO: {type(_e).__name__}: {str(_e)[:45]}"
        finally:
            PO_STATE["ws"] = None
            if ws:
                try:
                    ws.close()
                except Exception:
                    pass
            time.sleep(0.5)

_STREAM_LOCK = threading.Lock()
_STREAM_THREAD = None

def ensure_po_stream(ssid: str):
    global _STREAM_THREAD
    ssid = (ssid or "").strip()
    if ssid:
        PO_STATE["ssid"] = ssid
    with _STREAM_LOCK:
        if _STREAM_THREAD is not None and _STREAM_THREAD.is_alive():
            return
        _STREAM_THREAD = threading.Thread(target=_po_stream_loop, daemon=True)
        _STREAM_THREAD.start()

def _build_candles_from_ticks(asset: str, tf: str = "1m", limit: int = 60):
    sec = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}.get(tf, 60)
    ticks = LIVE_TICKS.get(asset) or []
    if not ticks: return []
    buckets = {}
    for ts, val in ticks:
        b = int(ts // sec) * sec
        if b not in buckets: buckets[b] = [val, val, val, val]
        else:
            c = buckets[b]
            if val > c[1]: c[1] = val
            if val < c[2]: c[2] = val
            c[3] = val
    return [buckets[k] for k in sorted(buckets.keys())[-limit:]]

def fetch_po_otc_closes(asset: str, ssid: str, tf: str = "1m"):
    ensure_po_stream(ssid)
    _subscribe_asset(asset)
    for _ in range(10):
        candles = _build_candles_from_ticks(asset, tf, 75)
        if len(candles) >= 2:
            return [c[3] for c in candles]
        tks = LIVE_TICKS.get(asset) or []
        if tks:
            return [float(tks[-1][1])] * 25
        time.sleep(0.2)
    raise RuntimeError("Ожидание живых тиков PO LIVE...")

def _resolve_po_asset(btn_name: str):
    if btn_name in PO_OTC_PAIRS: return PO_OTC_PAIRS[btn_name], True
    if btn_name in PO_REAL_MAP: return PO_REAL_MAP[btn_name], False
    base = btn_name.replace("PO: ", "").replace("OTC: ", "")
    if f"OTC: {base}" in PO_OTC_PAIRS: return PO_OTC_PAIRS[f"OTC: {base}"], True
    if f"PO: {base}" in PO_REAL_MAP: return PO_REAL_MAP[f"PO: {base}"], False
    return btn_name, btn_name.endswith("_otc")

def _analyze_po_asset(btn_name: str, ssid: str, tf: str = "1m"):
    ssid = (ssid or PO_STATE.get("ssid", "")).strip()
    ensure_po_stream(ssid)
    asset, is_otc = _resolve_po_asset(btn_name)
    if not ssid or not ssid.strip():
        return "Введите токен SSID в поле выше и нажмите кнопку OK", None
    _subscribe_asset(asset)
    candles = _build_candles_from_ticks(asset, tf, 75)
    if len(candles) < 25 and PO_STATE.get("connected"):
        time.sleep(1.2)
        candles = _build_candles_from_ticks(asset, tf, 75)
    if len(candles) < 25:
        tks = LIVE_TICKS.get(asset) or []
        if tks:
            vals = [float(t[1]) for t in tks[-40:]]
            while len(vals) < 25:
                vals.insert(0, vals[0])
            candles = [[vals[i-1], max(vals[i-1], vals[i]), min(vals[i-1], vals[i]), vals[i]] for i in range(1, len(vals))]
            candles.append([vals[-1], vals[-1], vals[-1], vals[-1]])
        else:
            return f"{btn_name}\n⏳ {PO_STATE.get('status', 'Подключение...')} • Ожидание тика PO LIVE...", None

    closes = [c[3] for c in candles]; highs = [c[1] for c in candles]; lows = [c[2] for c in candles]
    price = closes[-1]; last20 = closes[-20:]
    sma20 = sum(last20) / 20.0
    std20 = math.sqrt(sum((x - sma20) ** 2 for x in last20) / 19.0)
    bb_up, bb_low = sma20 + 2.0 * std20, sma20 - 2.0 * std20
    bb_width = bb_up - bb_low
    trs = [max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])) for i in range(1, len(candles))]
    atr = sum(trs[-14:]) / max(1, len(trs[-14:]))

    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [abs(min(closes[i] - closes[i - 1], 0.0)) for i in range(1, len(closes))]
    ag, al = sum(gains[-14:]) / 14.0, sum(losses[-14:]) / 14.0
    rsi = 100.0 - (100.0 / (1.0 + (ag / al if al != 0 else 100.0)))
    h14, l14 = max(highs[-14:]), min(lows[-14:])
    stoch = ((price - l14) / (h14 - l14) * 100.0) if h14 > l14 else 50.0

    ema9, ema21 = calc_ema(closes, 9)[-1], calc_ema(closes, 21)[-1]
    ema50 = calc_ema(closes, min(50, len(closes)))[-1]
    ema12, ema26 = calc_ema(closes, 12), calc_ema(closes, 26)
    off = len(ema12) - len(ema26)
    macd_s = [ema12[i + off] - ema26[i] for i in range(len(ema26))]
    macd_v, sig_v = macd_s[-1], calc_ema(macd_s, 9)[-1]

    sup, res = min(lows[-20:-1]), max(highs[-20:-1])
    tol = atr * 0.25
    near_sup, near_res = price <= sup + tol, price >= res - tol
    room_up, room_dn = (res - price) > atr * 0.30 or price > res, (price - sup) > atr * 0.30 or price < sup

    call_hits, put_hits = 0, 0
    reasons_up, reasons_dn = [], []
    if price > ema50: call_hits += 2; reasons_up.append("Тренд > EMA50")
    elif price < ema50: put_hits += 2; reasons_dn.append("Тренд < EMA50")
    if ema9 > ema21: call_hits += 1
    elif ema9 < ema21: put_hits += 1
    if near_sup: call_hits += 2; reasons_up.append(f"Отбой от S {fmt_p(sup, asset)}")
    if near_res: put_hits += 2; reasons_dn.append(f"Отбой от R {fmt_p(res, asset)}")
    if price <= bb_low + tol: call_hits += 1; reasons_up.append("Нижняя BB")
    if price >= bb_up - tol: put_hits += 1; reasons_dn.append("Верхняя BB")
    if rsi < 38 or (price > ema50 and 45 <= rsi <= 66): call_hits += 1; reasons_up.append(f"RSI {rsi:.0f}")
    if rsi > 62 or (price < ema50 and 34 <= rsi <= 55): put_hits += 1; reasons_dn.append(f"RSI {rsi:.0f}")
    if stoch < 28: call_hits += 1; reasons_up.append(f"Stoch {stoch:.0f}")
    if stoch > 72: put_hits += 1; reasons_dn.append(f"Stoch {stoch:.0f}")
    if macd_v > sig_v: call_hits += 1
    elif macd_v < sig_v: put_hits += 1
    if closes[-1] > candles[-1][0]: call_hits += 1
    elif closes[-1] < candles[-1][0]: put_hits += 1
    if not room_up and not near_sup: call_hits -= 1
    if not room_dn and not near_res: put_hits -= 1

    is_flat = bb_width < atr * 0.90
    exp = {"5s": "15-30 сек", "15s": "30-60 сек", "1m": "1-3 мин", "3m": "3-5 мин", "5m": "5-10 мин", "15m": "15-30 мин"}.get(tf, "1-3 мин")
    payout = LIVE_PAYOUTS.get(asset, 85)
    badge = "🟢 PO LIVE" if PO_STATE.get("connected") else "🟡 SYNC"
    mtag = "OTC" if is_otc else "REAL PO"

    if is_flat and not (near_sup or near_res):
        verdict, sig_type = f"⏸ БОКОВИК (середина канала) • Ждём границу S/R ({max(call_hits, put_hits)}/10)", None
    elif call_hits >= 6 and (call_hits - put_hits) >= 2 and (price > ema50 or near_sup):
        verdict, sig_type = f"🟢 СИГНАЛ: ВВЕРХ ⬆️ (Экспирация {exp}) [{call_hits}/10]\nПричина: {' • '.join(reasons_up[:3]) or 'Тройное слияние'}", "BUY"
    elif put_hits >= 6 and (put_hits - call_hits) >= 2 and (price < ema50 or near_res):
        verdict, sig_type = f"🔴 СИГНАЛ: ВНИЗ ⬇️ (Экспирация {exp}) [{put_hits}/10]\nПричина: {' • '.join(reasons_dn[:3]) or 'Тройное слияние'}", "SELL"
    else:
        verdict, sig_type = f"⏳ АНАЛИЗ ({max(call_hits, put_hits)}/10) • Ждём точного совпадения", None

    ttag = "EMA9 > EMA21 > EMA50 (рост)" if (ema9 > ema21 and price > ema50) else ("EMA9 < EMA21 < EMA50 (снижение)" if (ema9 < ema21 and price < ema50) else "Смешанный / откат")
    return f"{asset} ({tf}) [{mtag} • {payout}%] {badge}\nЦена: {fmt_p(price, asset)} | S: {fmt_p(sup, asset)} / R: {fmt_p(res, asset)}\nBB: {fmt_p(bb_low, asset)} / {fmt_p(sma20, asset)} / {fmt_p(bb_up, asset)}\nRSI(14): {rsi:.1f} | Stoch: {stoch:.0f} | {ttag}\n{verdict}", sig_type

def analyze_po_otc(btn_name: str, ssid: str, tf: str = "1m"):
    return _analyze_po_asset(btn_name, ssid, tf)

def analyze_po_real(btn_name: str, ssid: str = "", tf: str = "1m"):
    return _analyze_po_asset(btn_name, ssid or PO_STATE.get("ssid", ""), tf)

def get_po_chart_bundle(btn_name: str, ssid: str, tf: str = "1m"):
    ssid = (ssid or PO_STATE.get("ssid", "")).strip()
    ensure_po_stream(ssid)
    asset, _ = _resolve_po_asset(btn_name)
    _subscribe_asset(asset)
    candles = _build_candles_from_ticks(asset, tf, 60)
    if len(candles) < 25:
        tks = LIVE_TICKS.get(asset) or []
        if tks:
            vals = [float(t[1]) for t in tks[-40:]]
            while len(vals) < 25:
                vals.insert(0, vals[0])
            candles = [[vals[i-1], max(vals[i-1], vals[i]), min(vals[i-1], vals[i]), vals[i]] for i in range(1, len(vals))]
            candles.append([vals[-1], vals[-1], vals[-1], vals[-1]])
        else:
            candles = [[1.0, 1.0, 1.0, 1.0] for _ in range(25)]
    txt, sig = analyze_po_otc(btn_name, ssid, tf)
    closes = [c[3] for c in candles]
    ema9 = [calc_ema(closes[:i + 1], 9) for i in range(len(closes))]
    ema21 = [calc_ema(closes[:i + 1], 21) for i in range(len(closes))]
    bb_up, bb_lo = [], []
    for i in range(len(closes)):
        w = closes[max(0, i - 19):i + 1]
        m = sum(w) / len(w)
        std = math.sqrt(sum((x - m) ** 2 for x in w) / len(w)) if len(w) > 1 else 0.0
        bb_up.append(m + 2 * std)
        bb_lo.append(m - 2 * std)
    return {
        "candles": candles,
        "ema9": ema9,
        "ema21": ema21,
        "bb_up": bb_up,
        "bb_lo": bb_lo,
        "text": txt,
        "sig": sig,
    }

def get_po_realtime_tick(btn_name: str, ssid: str, tf: str = "1m"):
    ssid = (ssid or PO_STATE.get("ssid", "")).strip()
    ensure_po_stream(ssid)
    asset, _ = _resolve_po_asset(btn_name)
    _subscribe_asset(asset)
    tks = LIVE_TICKS.get(asset)
    return float(tks[-1][1]) if tks else None
