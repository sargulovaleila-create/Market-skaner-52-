import json
import math
import time
import websocket
from engine import analyze_pretty as analyze_full, calc_ema, fmt_p

PO_REAL_MAP = {
    "PO: EUR/USD": "EURUSD",
    "PO: GBP/USD": "GBPUSD",
    "PO: USD/JPY": "USDJPY",
    "PO: AUD/USD": "AUDUSD",
    "PO: USD/CAD": "USDCAD",
    "PO: EUR/JPY": "EURJPY",
    "PO: GBP/JPY": "GBPJPY",
    "PO: ZOLOTO": "ZOLOTO",
    "PO: BTC": "BTC",
    "PO: ETH": "ETH",
}

PO_OTC_PAIRS = {
    "OTC: EUR/USD": "EURUSD_otc",
    "OTC: GBP/USD": "GBPUSD_otc",
    "OTC: USD/JPY": "USDJPY_otc",
    "OTC: AUD/USD": "AUDUSD_otc",
    "OTC: USD/CAD": "USDCAD_otc",
    "OTC: USD/CHF": "USDCHF_otc",
    "OTC: NZD/USD": "NZDUSD_otc",
    "OTC: EUR/JPY": "EURJPY_otc",
    "OTC: GBP/JPY": "GBPJPY_otc",
    "OTC: AUD/JPY": "AUDJPY_otc",
    "OTC: CAD/JPY": "CADJPY_otc",
    "OTC: CHF/JPY": "CHFJPY_otc",
    "OTC: NZD/JPY": "NZDJPY_otc",
    "OTC: EUR/GBP": "EURGBP_otc",
    "OTC: EUR/AUD": "EURAUD_otc",
    "OTC: EUR/CAD": "EURCAD_otc",
    "OTC: EUR/CHF": "EURCHF_otc",
    "OTC: EUR/NZD": "EURNZD_otc",
    "OTC: GBP/AUD": "GBPAUD_otc",
    "OTC: GBP/CAD": "GBPCAD_otc",
    "OTC: GBP/CHF": "GBPCHF_otc",
    "OTC: AUD/CAD": "AUDCAD_otc",
    "OTC: AUD/CHF": "AUDCHF_otc",
    "OTC: AUD/NZD": "AUDNZD_otc",
    "OTC: ZOLOTO": "XAUUSD_otc",
    "OTC: SEREBRO": "XAGUSD_otc",
    "OTC: BRENT": "UKBrent_otc",
    "OTC: WTI": "USCrude_otc",
    "OTC: BTC": "BTCUSD_otc",
    "OTC: ETH": "ETHUSD_otc",
    "OTC: SOL": "SOLUSD_otc",
    "OTC: TON": "TONUSD_otc",
    "OTC: XRP": "XRPUSD_otc",
    "OTC: DOGE": "DOGEUSD_otc",
}

def analyze_po_real(btn_name: str, tf: str = "1m"):
    base_pair = PO_REAL_MAP.get(btn_name)
    if not base_pair:
        return None
    res = analyze_full(base_pair, tf)
    if not res:
        return None
    raw_text, sig_type = res
    exp = {"5s": "15-30 sec", "15s": "30-60 sec", "1m": "1-3 min", "3m": "3-5 min", "5m": "5-15 min", "15m": "15-30 min"}.get(tf, "1-3 min")
    if sig_type == "BUY":
        po_dir = f"🟢 <b>POCKET OPTION: ВВЕРХ ⬆️</b> (Ekspiraciya {exp})"
    elif sig_type == "SELL":
        po_dir = f"🔴 <b>POCKET OPTION: ВНИЗ ⬇️</b> (Ekspiraciya {exp})"
    else:
        po_dir = "🟡 <b>POCKET OPTION: ЖДЁМ ВХОД ⏳</b>"
    return f"{btn_name} | {po_dir}\n\n{raw_text}", sig_type

_LAST_GOOD_HOST = None

def _normalize_ssid(raw_ssid: str) -> str:
    s = (raw_ssid or "").strip().strip('"').strip("'")
    if not s:
        return ""
    if s.startswith("42["):
        return s
    return f'42["auth",{{"session":"{s}","isDemo":1,"uid":0,"platform":2}}]'

def fetch_po_otc_closes(asset: str, ssid: str, tf: str = "1m"):
    global _LAST_GOOD_HOST
    period = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}.get(tf, 60)
    base_hosts = [
        "api-eu." + "po." + "market",
        "demo-api-eu." + "po." + "market",
        "api-l." + "po." + "market",
        "api-asia." + "po." + "market",
        "api-sc." + "po." + "market",
        "api-us-north." + "po." + "market",
    ]
    hosts = ([_LAST_GOOD_HOST] + [h for h in base_hosts if h != _LAST_GOOD_HOST]) if _LAST_GOOD_HOST else base_hosts
    ua = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36"
    orig = "https://" + "pocketoption." + "com"
    auth_msg = _normalize_ssid(ssid)
    last_err = ""

    for h in hosts:
        ws_url = f"wss://{h}/socket.io/?EIO=4&transport=websocket"
        ws = None
        try:
            ws = websocket.create_connection(ws_url, timeout=3.5, origin=orig, header=[f"User-Agent: {ua}"])
            ws.settimeout(2.5)
            ws.recv()
            ws.send("40")
            handshake_ok = False
            hs_deadline = time.time() + 3.0
            while time.time() < hs_deadline:
                pkt = ws.recv()
                if isinstance(pkt, bytes):
                    pkt = pkt.decode("utf-8", errors="ignore")
                if isinstance(pkt, str) and pkt.startswith("40"):
                    handshake_ok = True
                    break
            if not handshake_ok:
                raise RuntimeError("Нет ответа 40 от сокета")

            ws.send(auth_msg)
            time.sleep(0.5)
            ws.send(f'42["changeSymbol",{{"asset":"{asset}","period":{period}}}]')
            now = int(time.time())
            req = json.dumps(["loadHistoryPeriod", {"asset": asset, "index": now, "time": now, "offset": period * 90, "period": period}])
            ws.send("42" + req)

            closes = []
            deadline = time.time() + 4.5
            while time.time() < deadline:
                msg = ws.recv()
                if msg == "2":
                    ws.send("3")
                    continue
                if isinstance(msg, bytes):
                    msg = msg.decode("utf-8", errors="ignore")
                if isinstance(msg, str) and "{" in msg and ("candles" in msg or "history" in msg):
                    raw_json = msg[msg.index("{"):msg.rfind("}") + 1]
                    data = json.loads(raw_json)
                    candles = data.get("candles") or data.get("history") or ()
                    for row in candles:
                        if isinstance(row, (list, tuple)) and len(row) >= 5:
                            it = iter(row)
                            next(it, None)
                            c_val = next(it, None)
                            if c_val is not None:
                                closes.append(float(c_val))
                        elif isinstance(row, (list, tuple)) and len(row) == 2:
                            it = iter(row)
                            next(it, None)
                            c_val = next(it, None)
                            if c_val is not None:
                                closes.append(float(c_val))
                    if len(closes) >= 35:
                        _LAST_GOOD_HOST = h
                        return closes
            last_err = f"{h}: пустая история"
        except Exception as e:
            last_err = f"{h}: {e}"
            continue
        finally:
            if ws:
                try:
                    ws.close()
                except Exception:
                    pass
    if last_err:
        raise RuntimeError(last_err)
    return ()

def analyze_po_otc(btn_name: str, ssid: str, tf: str = "1m"):
    asset = PO_OTC_PAIRS.get(btn_name)
    if not asset:
        return None
    if not ssid or not ssid.strip():
        return "Введите токен SSID в поле выше и нажмите кнопку OK", None
    try:
        closes = fetch_po_otc_closes(asset, ssid, tf)
    except Exception as e:
        return f"Ошибка OTC WebSocket (проверьте SSID): {e}", None

    if len(closes) < 35:
        return "Недостаточно OTC свечей (возможно, устарел SSID или пара закрыта).", None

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

    ema9 = calc_ema(closes, 9)[-1]
    ema21 = calc_ema(closes, 21)[-1]
    ema12 = calc_ema(closes, 12)
    ema26 = calc_ema(closes, 26)
    off = len(ema12) - len(ema26)
    macd_s = [ema12[i + off] - ema26[i] for i in range(len(ema26))]
    sig_s = calc_ema(macd_s, 9)
    macd_v, sig_v = macd_s[-1], sig_s[-1]

    exp = {"5s": "15-30 сек", "15s": "30-60 сек", "1m": "1-3 мин", "3m": "3-5 мин", "5m": "5-15 мин", "15m": "15-30 мин"}.get(tf, "1-3 мин")
    if (price >= bb_up and rsi >= 68) or (rsi >= 74 and macd_v < sig_v):
        verdict = f"OTC СИГНАЛ: ВНИЗ ⬇️ (Экспирация {exp})"
        sig_type = "SELL"
    elif (price <= bb_low and rsi <= 32) or (rsi <= 26 and macd_v > sig_v):
        verdict = f"OTC СИГНАЛ: ВВЕРХ ⬆️ (Экспирация {exp})"
        sig_type = "BUY"
    else:
        verdict = "OTC: НЕЙТРАЛЬНО (Ждём сигнал) ⏳"
        sig_type = None

    trend_tag = "EMA9 > EMA21 (рост)" if ema9 > ema21 else "EMA9 < EMA21 (снижение)"
    text = (
        f"{asset} ({tf}) [Pocket Option OTC]" + chr(10)
        + f"Цена: {fmt_p(price, asset)}" + chr(10)
        + f"BB: {fmt_p(bb_low, asset)} / {fmt_p(sma20, asset)} / {fmt_p(bb_up, asset)}" + chr(10)
        + f"RSI(14): {rsi:.1f} | {trend_tag}" + chr(10)
        + f"MACD: {macd_v:.5f} | Sig: {sig_v:.5f}" + chr(10) + chr(10)
        + f"{verdict}"
    )
    return text, sig_type


def get_po_chart_bundle(btn_name: str, ssid: str, tf: str = "1m"):
    clean_name = btn_name if btn_name in PO_OTC_PAIRS else ("OTC: " + btn_name.replace("PO ", "", 1).replace("OTC: ", "", 1))
    asset = PO_OTC_PAIRS.get(clean_name)
    if not asset or not ssid or not ssid.strip():
        return None
    try:
        closes = list(fetch_po_otc_closes(asset, ssid, tf))
    except Exception:
        return None
    if len(closes) < 25:
        return None
    closes = closes[-45:]
    candles = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i > 0 else c
        h = max(o, c)
        l = min(o, c)
        candles.append([o, h, l, c])

    bb_mid, bb_up, bb_low = [], [], []
    for i in range(len(closes)):
        win = closes[max(0, i - 19):i + 1]
        m = sum(win) / len(win)
        sd = math.sqrt(sum((x - m) ** 2 for x in win) / max(1, len(win) - 1)) if len(win) > 1 else 0.0
        bb_mid.append(m)
        bb_up.append(m + 2.0 * sd)
        bb_low.append(m - 2.0 * sd)

    ema9 = calc_ema(closes, 9)
    ema21 = calc_ema(closes, 21)
    while len(ema9) < len(closes):
        ema9.insert(0, closes[0])
    while len(ema21) < len(closes):
        ema21.insert(0, closes[0])

    res_obj = analyze_po_otc(clean_name, ssid, tf)
    txt = res_obj[0] if isinstance(res_obj, tuple) else f"{asset} ({tf}) OTC"
    sig = res_obj[1] if isinstance(res_obj, tuple) else None
    sup_l = min(c[2] for c in candles[-20:])
    res_l = max(c[1] for c in candles[-20:])
    return {
        "candles": candles,
        "bb_mid": bb_mid,
        "bb_up": bb_up,
        "bb_low": bb_low,
        "ema9": ema9,
        "ema21": ema21,
        "sup_lvl": sup_l,
        "res_lvl": res_l,
        "adx": 22.0,
        "sig": sig,
        "text": txt,
    }

def get_po_realtime_tick(btn_name: str, ssid: str, tf: str = "1m"):
    clean_name = btn_name if btn_name in PO_OTC_PAIRS else ("OTC: " + btn_name.replace("PO ", "", 1).replace("OTC: ", "", 1))
    asset = PO_OTC_PAIRS.get(clean_name)
    if not asset or not ssid or not ssid.strip():
        return None
    try:
        closes = fetch_po_otc_closes(asset, ssid, tf)
        if closes:
            return float(closes[-1])
    except Exception:
        pass
    return None
