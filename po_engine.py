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
    "OTC: EUR/JPY": "EURJPY_otc",
    "OTC: GBP/JPY": "GBPJPY_otc",
    "OTC: ZOLOTO": "XAUUSD_otc",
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

def fetch_po_otc_closes(asset: str, ssid: str, tf: str = "1m"):
    period = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}.get(tf, 60)
    hosts = (
        "api-eu." + "po." + "market",
        "demo-api-eu." + "po." + "market",
        "api-l." + "po." + "market",
        "api-asia." + "po." + "market",
        "api-sc." + "po." + "market",
        "api-us-north." + "po." + "market",
    )
    ua = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0.0.0 Mobile Safari/537.36"
    orig = "https://" + "pocketoption." + "com"
    last_err = ""
    for h in hosts:
        ws_url = f"wss://{h}/socket.io/?EIO=4&transport=websocket"
        ws = None
        try:
            ws = websocket.create_connection(ws_url, timeout=6, origin=orig, header=[f"User-Agent: {ua}"])
            ws.settimeout(3.0)
            ws.recv()
            ws.send("40")
            while True:
                pkt = ws.recv()
                if isinstance(pkt, str) and pkt.startswith("40"):
                    break
            auth_msg = ssid if ssid.startswith("42") else f'42["auth",{{"session":"{ssid}","isDemo":1,"uid":0,"platform":2}}]'
            ws.send(auth_msg)
            time.sleep(0.8)
            ws.send(f'42["changeSymbol",{{"asset":"{asset}","period":{period}}}]')
            now = int(time.time())
            req = json.dumps(["loadHistoryPeriod", {"asset": asset, "index": now, "time": now, "offset": period * 80, "period": period}])
            ws.send("42" + req)
            closes = []
            deadline = time.time() + 5.0
            while time.time() < deadline:
                msg = ws.recv()
                if msg == "2":
                    ws.send("3")
                    continue
                if isinstance(msg, bytes):
                    msg = msg.decode("utf-8", errors="ignore")
                if isinstance(msg, str) and "{" in msg and ("candles" in msg or "history" in msg):
                    raw_json = msg[msg.index("{"):msg.rindex("}") + 1]
                    data = json.loads(raw_json)
                    candles = data.get("candles") or data.get("history") or ()
                    for row in candles:
                        if isinstance(row, (list, tuple)) and len(row) >= 5:
                            it = iter(row)
                            next(it, None)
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
                    if len(closes) >= 25:
                        return closes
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
    if not ssid:
        return "Введите токен SSID в поле выше\nи нажмите кнопку OK", None
    try:
        closes = fetch_po_otc_closes(asset, ssid, tf)
    except Exception as e:
        return f"Oshibka OTC WebSocket (proverte /ssid): {e}", None

    if len(closes) < 35:
        return "Net OTC svechej (vozmozhno ustarel /ssid ili para zakryta).", None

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

    exp = {"5s": "15-30 sec", "15s": "30-60 sec", "1m": "1-3 min", "3m": "3-5 min", "5m": "5-15 min", "15m": "15-30 min"}.get(tf, "1-3 min")
    if price >= bb_up and rsi >= 70:
        verdict = f"OTC SIGNAL: VNIZ ⬇️ (Ekspiraciya {exp})"
        sig_type = "SELL"
    elif price <= bb_low and rsi <= 30:
        verdict = f"OTC SIGNAL: VVERH ⬆️ (Ekspiraciya {exp})"
        sig_type = "BUY"
    else:
        verdict = "OTC: NEJTRALNO (Zhdem signal) ⏳"
        sig_type = None

    text = (
        f"{asset} ({tf}) [Pocket Option OTC]\n"
        f"Price: {fmt_p(price, asset)}\n"
        f"BB: {fmt_p(bb_low, asset)} / {fmt_p(sma20, asset)} / {fmt_p(bb_up, asset)}\n"
        f"RSI(14): {rsi:.1f}\n"
        f"MACD: {macd_v:.5f} | Sig: {sig_v:.5f}\n\n"
        f"{verdict}"
    )
    return text, sig_type
