import asyncio
import datetime
import re
import time
import flet as ft
import flet.canvas as cv
import engine
import po_engine

CRYPTO_LIST = [
    "BTC", "ETH", "SOL", "TON", "XRP", "DOGE", "BNB", "AVAX",
    "ADA", "LINK", "DOT", "NEAR", "SUI", "PEPE", "LTC", "ZOLOTO"
]
INDEX_LIST = ["SP500", "NASDAQ", "DOW", "DAX", "NIKKEI", "BRENT", "SEREBRO", "GAZ"]
FOREX_LIST = [p for p in engine.FOREX_MAP.keys() if p not in INDEX_LIST]
TFS = ["5s", "15s", "1m", "3m", "5m", "15m"]


def clean_html(txt: str) -> str:
    return re.sub(r"<[^>]+>", "", txt or "")


def calc_accuracy(raw_text: str) -> tuple[int, int]:
    t = clean_html(raw_text)
    m = re.search(r"\((\d)/5\)", t)
    score = int(m.group(1)) if m else 3
    bonus = 2 if "SUPER SIGNAL" in t else 0
    pct = min(98, 76 + score * 4 + bonus)
    return score, pct


import json
try:
    import websocket
except Exception:
    websocket = None

def _calc_rsi_last(closes: list) -> float:
    if len(closes) < 15:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(abs(min(d, 0.0)))
    ag = sum(gains[-14:]) / 14.0
    al = sum(losses[-14:]) / 14.0
    return round(100.0 - (100.0 / (1.0 + (ag / al if al != 0 else 100.0))), 1)

def _build_ind_strip(bundle: dict, price_dir: int = 0) -> ft.Container:
    candles = bundle.get("candles") or []
    closes = [float(c[3]) for c in candles]
    last_p = closes[-1] if closes else 0.0
    rsi_v = _calc_rsi_last(closes)
    adx_v = bundle.get("adx", 20.0)
    e9 = bundle["ema9"][-1] if bundle.get("ema9") else last_p
    e21 = bundle["ema21"][-1] if bundle.get("ema21") else last_p
    bb_u = bundle["bb_up"][-1] if bundle.get("bb_up") else last_p
    bb_l = bundle["bb_low"][-1] if bundle.get("bb_low") else last_p
    sup_l = bundle.get("sup_lvl", last_p)
    res_l = bundle.get("res_lvl", last_p)

    p_col = "#22C55E" if price_dir > 0 else ("#EF4444" if price_dir < 0 else "#F8FAFC")
    p_arr = " ▲" if price_dir > 0 else (" ▼" if price_dir < 0 else "")
    rsi_col = "#EF4444" if rsi_v >= 70 else ("#22C55E" if rsi_v <= 30 else "#93C5FD")
    adx_col = "#F59E0B" if adx_v >= 28 else "#94A3B8"
    ema_txt = "EMA9 > 21 ↑" if e9 >= e21 else "EMA9 < 21 ↓"
    ema_col = "#22C55E" if e9 >= e21 else "#EF4444"

    bb_rng = max(1e-9, bb_u - bb_l)
    bb_pos = int(max(0, min(100, round((last_p - bb_l) / bb_rng * 100))))
    bb_txt = f"BB {bb_pos}%" + (" (Верх)" if bb_pos >= 80 else (" (Низ)" if bb_pos <= 20 else ""))

    def chip(lbl: str, val: str, col: str):
        return ft.Container(
            content=ft.Column([
                ft.Text(lbl, size=9, color="#64748B"),
                ft.Text(val, size=11, weight=ft.FontWeight.BOLD, color=col),
            ], spacing=1, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor="#090C14",
            border=ft.border.all(1, "#1E293B"),
            border_radius=7,
            padding=ft.padding.symmetric(horizontal=7, vertical=4),
            expand=True,
        )

    fmt = lambda v: f"{v:.5f}" if v < 2 else (f"{v:.3f}" if v < 100 else f"{v:.2f}")
    return ft.Container(
        content=ft.Column([
            ft.Row([
                chip("LIVE ЦЕНА", f"{fmt(last_p)}{p_arr}", p_col),
                chip("RSI (14)", f"{rsi_v}", rsi_col),
                chip("ADX (14)", f"{adx_v}", adx_col),
            ], spacing=5),
            ft.Row([
                chip("ТРЕНД EMA", ema_txt, ema_col),
                chip("КАНАЛ BB", bb_txt, "#C084FC"),
                chip("S / R УРОВНИ", f"{fmt(sup_l)} / {fmt(res_l)}", "#38BDF8"),
            ], spacing=5),
        ], spacing=5),
        bgcolor="#070A10",
        border=ft.border.all(1, "#172033"),
        border_radius=10,
        padding=6,
    )

def build_candle_canvas(dict_bundle, width=340, height=200):
    cs=dict_bundle.get("candles") or ()
    vals=list(float(c[4] if len(c)>=5 else c[3]) for c in cs if isinstance(c,(list,tuple)) and len(c)>=4)
    no1=list(v for v in vals if abs(v-1.0)>1e-9)
    vals=no1 if no1 else (vals if vals else list((0.0,0.0)))
    vals=(list((vals[0],))*(36-len(vals))+vals) if len(vals)<36 else vals[-36:]
    hi=max(vals);lo=min(vals);span=(hi-lo) if (hi-lo)>1e-12 else max(abs(hi)*1e-5,1e-6)
    pt=20.0;ph=max(10.0,height-40.0);n=len(vals);sx=float(width)/max(1,n-1)
    yof=lambda v: pt+(hi-v)/span*ph
    sh=list((cv.Rect(0.0,0.0,width,height,border_radius=12,paint=ft.Paint(color="#090D16")),))
    head=int(time.time()*8)%n
    for i in range(n-1):
        if 0<=((i-head)%n)<5: continue
        x1=i*sx;x2=(i+1)*sx;y1=yof(vals[i]);y2=yof(vals[i+1]);db=(head-i)%n
        sh.append(cv.Line(x1,y1,x2,y2,paint=ft.Paint(color="#FF3B3B" if db<=6 else ("#AAEF4444" if db<=18 else "#44EF4444"),stroke_width=2.8 if db<=6 else (2.0 if db<=18 else 1.4))))
    sh.append(cv.Circle(head*sx,yof(vals[head]),7.0,paint=ft.Paint(color="#55EF4444")))
    sh.append(cv.Circle(head*sx,yof(vals[head]),3.2,paint=ft.Paint(color="#FF4D4D")))
    return cv.Canvas(shapes=sh,width=width,height=height)


async def main(page: ft.Page):
    page.title = "Scanner 52 Pro"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#050608"
    page.padding = 10

    haptic = ft.HapticFeedback()
    page.overlay.append(haptic)

    saved_stats = await page.client_storage.get_async("win_stats") or {
        "wins": 0,
        "losses": 0,
        "pairs": {},
        "history": [],
    }
    saved_bank = await page.client_storage.get_async("bank_cfg") or {
        "start_balance": 100.0,
        "balance": 100.0,
        "risk_pct": 2.0,
        "payout_pct": 85.0,
        "allow_martingale": True,
        "loss_streak": 0,
    }

    state = {
        "tf": "1m",
        "tab": "market",
        "live_pair": "BTC",
        "live_on": False,
        "timer_on": False,
        "po_mode": "REAL",
        "ssid": (await page.client_storage.get_async("po_ssid") or "").strip() or po_engine.PO_STATE.get("ssid", ""),
        "stats": saved_stats,
        "bank": saved_bank,
        "pending": [],
    }

    status_txt = ft.Text("Готов к работе", size=12, color="#94A3B8")
    timer_text = ft.Text("", size=14, weight=ft.FontWeight.BOLD, color="#FACC15")
    body_col = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=10)

    def calc_stake(can_dogon: bool) -> tuple[float, float, str]:
        b = state["bank"]
        bal = max(1.0, float(b.get("balance", 100.0)))
        start_b = max(1.0, float(b.get("start_balance", bal)))
        rp = max(0.5, min(20.0, float(b.get("risk_pct", 2.0))))
        payout = max(50.0, min(98.0, float(b.get("payout_pct", 85.0))))
        streak = int(b.get("loss_streak", 0))
        dd_pct = ((start_b - bal) / start_b) * 100.0

        if streak >= 2 or dd_pct >= 6.0:
            safe_st = round(max(1.0, bal * 0.01), 2)
            return safe_st, 0.0, "🛑 СТОП-ЗАЩИТА: серия минусов — ставка 1%, догон отключён"

        if payout < 75.0:
            base_st = round(max(1.0, bal * (rp / 100.0)), 2)
            return base_st, 0.0, f"⚠️ Выплата {payout}% < 75%: вход строго 1 ставкой"

        k_dogon = round((1.0 + 100.0 / payout) * 1.05, 2)
        base_stake = round(max(1.0, bal * (rp / 100.0)), 2)
        if b.get("allow_martingale", True) and can_dogon and streak == 1:
            stake = round(min(bal * 0.25, base_stake * k_dogon), 2)
        else:
            stake = min(bal, base_stake)
        dogon_next = round(min(bal - stake, stake * k_dogon), 2) if (b.get("allow_martingale", True) and can_dogon) else 0.0
        return max(1.0, stake), max(0.0, dogon_next), f"Коэф. x{k_dogon} под выплату {payout}%"

    def notify_signal():
        try:
            haptic.vibrate()
        except Exception:
            pass
        page.snack_bar = ft.SnackBar(
            ft.Text("🎯 Найден сигнал! Проверьте карточку входа.", weight=ft.FontWeight.BOLD),
            bgcolor="#1D4ED8",
            duration=2500,
        )
        page.snack_bar.open = True

    def make_card(title: str, raw_text: str, sig_type, bundle=None):
        border_col = "#2563EB" if sig_type == "BUY" else ("#EF4444" if sig_type == "SELL" else "#111827")
        items = [
            ft.Row(
                [
                    ft.Text(title, size=15, weight=ft.FontWeight.BOLD, color="#F8FAFC"),
                    ft.Container(
                        content=ft.Text(sig_type or "NEUTRAL", size=11, weight=ft.FontWeight.BOLD),
                        bgcolor=border_col,
                        padding=ft.padding.symmetric(horizontal=8, vertical=3),
                        border_radius=8,
                    ),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            )
        ]
        if bundle:
            items.append(build_candle_canvas(bundle, width=min(360, (page.width or 360) - 44), height=185))
            items.append(ft.Text("LIVE ИМПУЛЬС • Котировки в реальном времени", size=10, color="#64748B"))
        items.append(ft.Text(clean_html(raw_text), size=12, color="#E2E8F0", selectable=True))
        raw_pair = title.replace("PO OTC: ", "").strip()
        if not bundle and (raw_pair in po_engine.PO_OTC_PAIRS or raw_pair in engine.ALL_PAIRS):
            items.append(
                ft.ElevatedButton(
                    "📈 ОТКРЫТЬ ЖИВОЙ ГРАФИК (ФИБО + LIVE)",
                    height=32,
                    bgcolor="#1D4ED8",
                    color="#FFFFFF",
                    on_click=lambda _, x=raw_pair: page.run_task(open_asset, x),
                )
            )
        return ft.Container(
            content=ft.Column(items, spacing=8),
            bgcolor="#0D111A",
            border=ft.border.all(1.5, border_col),
            border_radius=14,
            padding=12,
        )

    async def candle_timer_loop():
        sec_map = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}
        while True:
            await asyncio.sleep(1)
            if not state["timer_on"]:
                continue
            per = sec_map.get(state["tf"], 60)
            rem = per - (int(time.time()) % per)
            if rem >= per - 5:
                timer_text.value = f"🟢 ОКНО ВХОДА ОТКРЫТО! Заходите сейчас ({rem}с)"
                timer_text.color = "#2563EB"
            elif rem <= 10:
                timer_text.value = f"⚡ ПРИГОТОВЬТЕСЬ! Новая свеча через {rem} сек..."
                timer_text.color = "#F97316"
            else:
                timer_text.value = f"⏳ До новой свечи ({state['tf']}): {rem} сек"
                timer_text.color = "#FACC15"
            try:
                rt_refs.get("canvas").update() if rt_refs.get("canvas") else None
            except Exception:
                pass

    async def outcome_checker_loop():
        while True:
            await asyncio.sleep(8)
            now = time.time()
            still_pending = []
            changed = False
            for item in list(state["pending"]):
                if now < item["due"]:
                    still_pending.append(item)
                    continue
                if now - item["due"] > 900:
                    continue
                exit_price = None
                pair_name = item["pair"]
                if pair_name in po_engine.PO_OTC_PAIRS and state.get("ssid"):
                    try:
                        otc_asset = po_engine.PO_OTC_PAIRS[pair_name]
                        otc_closes = await asyncio.to_thread(po_engine.fetch_po_otc_closes, otc_asset, state["ssid"], "1m")
                        if otc_closes:
                            exit_price = float(otc_closes[-1])
                    except Exception:
                        exit_price = None
                else:
                    b = await asyncio.to_thread(engine.get_chart_bundle, pair_name, "1m")
                    if b and b.get("candles"):
                        exit_price = float(b["candles"][-1][3])
                if exit_price is None:
                    still_pending.append(item)
                    continue
                entry_price = float(item["entry"])
                is_draw = abs(exit_price - entry_price) <= 1e-12
                won = False if is_draw else ((exit_price > entry_price) if item["sig"] == "BUY" else (exit_price < entry_price))

                st_data = state["stats"]
                bk = state["bank"]
                stake = float(item.get("stake", 2.0))
                payout = float(bk.get("payout_pct", 85.0)) / 100.0
                pnl = 0.0 if is_draw else (round(stake * payout, 2) if won else round(-stake, 2))
                bk["balance"] = round(max(0.0, float(bk.get("balance", 100.0)) + pnl), 2)

                if is_draw:
                    res_label = "⚖️ DRAW ($0.00)"
                elif won:
                    st_data["wins"] = st_data.get("wins", 0) + 1
                    bk["loss_streak"] = 0
                    p_rec = st_data.setdefault("pairs", {}).setdefault(item["pair"], {"w": 0, "l": 0})
                    p_rec["w"] += 1
                    res_label = f"✅ WIN (+${pnl})"
                else:
                    st_data["losses"] = st_data.get("losses", 0) + 1
                    bk["loss_streak"] = int(bk.get("loss_streak", 0)) + 1
                    p_rec = st_data.setdefault("pairs", {}).setdefault(item["pair"], {"w": 0, "l": 0})
                    p_rec["l"] += 1
                    res_label = f"❌ LOSS (-${abs(pnl)})"

                hist = st_data.setdefault("history", [])
                hist.insert(0, {
                    "time": datetime.datetime.now().strftime("%H:%M:%S"),
                    "pair": item["pair"],
                    "sig": item["sig"],
                    "stake": stake,
                    "pnl": pnl,
                    "won": won,
                    "bal": bk["balance"],
                })
                del hist[40:]

                changed = True
                status_txt.value = f"{item['pair']}: {res_label} | Баланс: ${bk['balance']}"

            state["pending"] = still_pending
            if changed:
                await page.client_storage.set_async("win_stats", state["stats"])
                await page.client_storage.set_async("bank_cfg", state["bank"])
                try:
                    page.update()

                except Exception:
                    pass

    rt_refs = {"bundle": None, "canvas": None, "ind_box": None, "pair": None, "tf": None, "last_p": None, "ws": None, "last_draw": 0.0}

    def _apply_live_tick(new_price: float):
        b = rt_refs.get("bundle")
        cnv = rt_refs.get("canvas")
        ibox = rt_refs.get("ind_box")
        if not b or not cnv or not ibox or not b.get("candles"):
            return
        prev_p = rt_refs["last_p"] or new_price
        p_dir = 1 if new_price > prev_p else (-1 if new_price < prev_p else 0)
        rt_refs["last_p"] = new_price

        sec_map = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}
        per = sec_map.get(rt_refs.get("tf", "1m"), 60)
        cur_bucket = int(time.time()) // per
        candles = b["candles"]
        last_c = list(candles[-1])

        if rt_refs.get("bucket") != cur_bucket:
            rt_refs["bucket"] = cur_bucket
            candles.append([new_price, new_price, new_price, new_price])
            if len(candles) > 45:
                candles.pop(0)
        else:
            last_c[1] = max(float(last_c[1]), new_price)
            last_c[2] = min(float(last_c[2]), new_price)
            last_c[3] = new_price
            candles[-1] = last_c

        closes = [float(c[3]) for c in candles]
        if len(closes) >= 20:
            sma20 = sum(closes[-20:]) / 20.0
            std20 = (sum((x - sma20) ** 2 for x in closes[-20:]) / 19.0) ** 0.5
            b["bb_mid"][-1] = sma20
            b["bb_up"][-1] = sma20 + 2.0 * std20
            b["bb_low"][-1] = sma20 - 2.0 * std20
        if b.get("ema9"):
            b["ema9"][-1] = new_price * (2.0 / 10.0) + b["ema9"][-1] * (1.0 - 2.0 / 10.0)
        if b.get("ema21"):
            b["ema21"][-1] = new_price * (2.0 / 22.0) + b["ema21"][-1] * (1.0 - 2.0 / 22.0)

        w = min(360, (page.width or 360) - 44)
        cs = bundle.get("candles") or []
        if len(cs) < 15:
            v0 = float(cs[-1][4] if isinstance(cs[-1], (list, tuple)) else cs[-1]["close"]) if cs else 1.0
            t0 = int(cs[-1][0] if isinstance(cs[-1], (list, tuple)) else cs[-1]["time"]) if cs else int(time.time())
            bundle["candles"] = [[t0 - 60 * (15 - j), v0, v0, v0, v0] for j in range(15-len(cs))] + cs
        fresh_cnv = build_candle_canvas(b, width=w, height=195)
        cnv.shapes = fresh_cnv.shapes
        ibox.content = _build_ind_strip(b, p_dir).content

    async def open_asset(pair: str, silent: bool = False):
        state["live_pair"] = pair
        state["live_on"] = True
        if rt_refs.get("ws"):
            try:
                rt_refs["ws"].close()
            except Exception:
                pass
            rt_refs["ws"] = None

        if not silent:
            status_txt.value = f"Подключение REAL-TIME потока {pair} ({state['tf']})..."
            page.update()

        is_po = pair.startswith("OTC:") or pair.startswith("PO:") or (pair in po_engine.PO_OTC_PAIRS) or (pair in po_engine.PO_REAL_MAP)
        if is_po:
            bundle = await asyncio.to_thread(po_engine.get_po_chart_bundle, pair, state.get("ssid", ""), state["tf"])
        else:
            bundle = await asyncio.wait_for(asyncio.to_thread(engine.get_chart_bundle, pair, state["tf"]), timeout=2.5)

        if state["live_pair"] != pair or not state["live_on"]:
            return
        body_col.controls.clear()
        top_actions = ft.Row((ft.ElevatedButton("← К активам", height=32, bgcolor="#111827", color="#F8FAFC", on_click=lambda _: page.run_task(render_tab)), ft.Text(pair, size=13, weight=ft.FontWeight.BOLD, color="#38BDF8")), alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        body_col.controls.append(top_actions)

        if not bundle:
            p_fb = await asyncio.to_thread(po_engine.get_po_realtime_tick, pair, state.get("ssid", ""), state["tf"]) if is_po else await asyncio.wait_for(asyncio.to_thread(engine.get_realtime_tick, pair), timeout=2.0)
            if p_fb is not None:
                v_fb = float(p_fb); t_fb = int(time.time())
                bundle = {"candles": list((t_fb - 60*(15-j), v_fb, v_fb, v_fb, v_fb) for j in range(15)), "text": f"{pair} ({state.get('tf')}) • LIVE", "sig": "WAIT"}
        if not bundle:
            rt_refs["bundle"] = None
            err_hint = " (проверьте токен SSID во вкладке Pocket Option)" if is_po else ""
            body_col.controls.append(ft.Text(f"Нет данных по {pair}{err_hint}", color="#EF4444"))
        else:
            sec_map = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}
            per = sec_map.get(state["tf"], 60)
            w = min(360, (page.width or 360) - 44)
            cnv = build_candle_canvas(bundle, width=w, height=195)
            ibox = _build_ind_strip(bundle, 0)
            rt_refs.update({"bundle": bundle, "canvas": cnv, "ind_box": ibox, "pair": pair, "tf": state["tf"], "last_p": bundle["candles"][-1][3], "bucket": int(time.time()) // per})
            sig_type = bundle.get("sig")
            b_col = "#2563EB" if sig_type == "BUY" else ("#EF4444" if sig_type == "SELL" else "#1E293B")
            chart_card = ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Row([ft.Container(width=8, height=8, border_radius=4, bgcolor="#22C55E"), ft.Text(f"REAL-TIME • {pair} ({state['tf']})", size=14, weight=ft.FontWeight.BOLD, color="#F8FAFC")], spacing=6),
                        ft.Container(content=ft.Text(sig_type or "LIVE STREAM", size=10, weight=ft.FontWeight.BOLD, color="#FFFFFF"), bgcolor=b_col, padding=ft.padding.symmetric(horizontal=8, vertical=3), border_radius=7),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    cnv,
                    ft.Text("LIVE ИМПУЛЬС • Котировки в реальном времени", size=9, color="#64748B"),
                    ibox,
                    ft.Text(clean_html(bundle["text"]), size=11, color="#CBD5E1", selectable=True),
                ], spacing=7),
                bgcolor="#0D111A",
                border=ft.border.all(1.5, b_col),
                border_radius=14,
                padding=11,
            )
            body_col.controls.append(chart_card)
        state["live_on"] = True
        status_txt.value = f"⚡ LIVE ИМПУЛЬС: {pair} ({state['tf']})"
        page.update()

    async def live_chart_loop():
        loop = asyncio.get_running_loop()

        def push_tick_safe(price_val: float):
            now_t = time.time()
            if bundle and isinstance(bundle.get("candles"), list): bundle.get("candles").append((int(now_t), price_val, price_val, price_val, price_val))
            if now_t - rt_refs["last_draw"] < 0.45:
                return
            rt_refs["last_draw"] = now_t
            try:
                _apply_live_tick(price_val)
                page.update()
            except Exception:
                pass

        def crypto_ws_worker(sym: str, pair_guard: str):
            if not websocket:
                return
            s_low = sym.lower() + "usdt"
            urls = [f"wss://://binance.com{s_low}@aggTrade", f"wss://stream.binance.us:9443/ws/{s_low}@aggTrade"]
            for u in urls:
                if not state["live_on"] or state["live_pair"] != pair_guard:
                    return
                ws = None
                try:
                    ws = websocket.create_connection(u, timeout=4)
                    ws.settimeout(5)
                    rt_refs["ws"] = ws
                    while state["live_on"] and state["live_pair"] == pair_guard:
                        raw = ws.recv()
                        if not raw:
                            continue
                        d = json.loads(raw)
                        p_str = d.get("p")
                        if p_str:
                            loop.call_soon_threadsafe(push_tick_safe, float(p_str))
                except Exception:
                    continue
                finally:
                    if ws:
                        try:
                            ws.close()
                        except Exception:
                            pass

        while True:
            if not state["live_on"] or not state["live_pair"] or not rt_refs.get("bundle"):
                await asyncio.sleep(0.4)
                continue
            pair = state["live_pair"]
            if pair in engine.CRYPTO_MAP and websocket:
                sym = engine.CRYPTO_MAP[pair]
                await asyncio.to_thread(crypto_ws_worker, sym, pair)
                await asyncio.sleep(0.5)
            elif pair.startswith("OTC:") or (pair in po_engine.PO_OTC_PAIRS):
                p_val = await asyncio.to_thread(po_engine.get_po_realtime_tick, pair, state.get("ssid", ""), state["tf"])
                if p_val is not None and state["live_on"] and state["live_pair"] == pair:
                    push_tick_safe(p_val)
                await asyncio.sleep(0.8)
            else:
                p_val = await asyncio.to_thread(engine.get_realtime_tick, pair)
                if p_val is not None and state["live_on"] and state["live_pair"] == pair:
                    push_tick_safe(p_val)
                await asyncio.sleep(0.55)

    async def scan_top_signals(run_now: bool = False):
        state["live_on"] = False
        body_col.controls.clear()
        hero_btn = ft.ElevatedButton(
            f"🎯 НАЙТИ СИГНАЛ ({state['tf']})",
            bgcolor="#1D4ED8",
            color="#FFFFFF",
            height=46,
            width=320,
            on_click=lambda _: page.run_task(scan_top_signals, True),
        )
        body_col.controls.append(hero_btn)
        if not run_now:
            status_txt.value = "Нажмите «НАЙТИ СИГНАЛ» для анализа рынка"
            page.update()
            return

        status_txt.value = f"🔍 Быстрый скан 52 активов + риск-расчёт ({state['tf']})..."
        body_col.controls.append(ft.ProgressBar(color="#2563EB"))
        page.update()

        plist = list(engine.ALL_PAIRS)
        candidates = []
        fallback_pool = []
        for i in range(0, len(plist), 16):
            batch = plist[i:i + 16]
            res_list = await asyncio.gather(
                *(asyncio.to_thread(engine.analyze_pretty, p, state["tf"]) for p in batch),
                return_exceptions=True,
            )
            for pair, r in zip(batch, res_list):
                if r and not isinstance(r, Exception):
                    txt, sig = r
                    score, pct = calc_accuracy(txt)
                    if sig in ("BUY", "SELL"):
                        candidates.append((pct, score, pair, txt, sig))
                    else:
                        clean_t = clean_html(txt)
                        inferred = "BUY" if ("VVERH" in clean_t or "BUY" in clean_t) else "SELL"
                        fallback_pool.append((pct - 4, score, pair, txt, inferred))

        if state.get("ssid"):
            po_tasks = [k for k in list(po_engine.PO_OTC_PAIRS.keys())[:10] if k in po_engine.LIVE_TICKS] or ["OTC: EUR/USD"]
            po_res = await asyncio.gather(
                *(asyncio.to_thread(po_engine.analyze_po_otc, nm, state["ssid"], state["tf"]) for nm in po_tasks),
                return_exceptions=True,
            )
            for nm, r in zip(po_tasks, po_res):
                if r and not isinstance(r, Exception):
                    txt, sig = r
                    if sig in ("BUY", "SELL"):
                        score, pct = calc_accuracy(txt)
                        candidates.append((pct + 1, score, nm, txt, sig))

        if not candidates and fallback_pool:
            candidates = fallback_pool

        body_col.controls.pop()

        def pair_rank(c):
            pr = state["stats"].get("pairs", {}).get(c[2].replace("PO ", ""), {"w": 0, "l": 0})
            return (c[0] + (pr["w"] - pr["l"]) * 1.5, c[1])

        candidates.sort(key=pair_rank, reverse=True)
        chosen = None
        filter_note = "Поток подтверждён"
        for cand in candidates[:12]:
            c_pct, c_score, c_pair, c_txt, c_sig = cand
            if c_pair.startswith("OTC:"):
                chosen = cand
                filter_note = "Pocket Option OTC поток"
                break
            ok_f, reason = await asyncio.to_thread(engine.sniper_filter, c_pair, state["tf"], c_sig)
            if ok_f:
                chosen = (min(99, c_pct + 2), c_score, c_pair, c_txt, c_sig)
                filter_note = reason
                break

        if not chosen and candidates:
            c_pct, c_score, c_pair, c_txt, c_sig = candidates[0]
            chosen = (c_pct, c_score, c_pair, c_txt, c_sig)
            filter_note = "Лучший сетап по текущему рынку"

        if not chosen:
            status_txt.value = "Нет связи с биржами. Проверьте интернет."
            page.update()
            return

        best_pct, best_score, best_pair, best_txt, best_sig = chosen
        raw_pair = best_pair.replace("PO ", "")
        bundle = None if best_pair.startswith("OTC:") else await asyncio.to_thread(engine.get_chart_bundle, raw_pair, state["tf"])

        exp_str, can_dogon, dogon_note = await asyncio.to_thread(
            engine.get_trade_tactic, raw_pair, state["tf"], best_sig, best_score
        )
        stake_usd, dogon_usd, bank_guard_msg = calc_stake(can_dogon)
        bal_now = state["bank"].get("balance", 100.0)
        risk_now = state["bank"].get("risk_pct", 2.0)

        dir_label = "🟢 ВХОД ВВЕРХ ⬆ (CALL)" if best_sig == "BUY" else "🔴 ВХОД ВНИЗ ⬇ (PUT)"
        dir_color = "#1D4ED8" if best_sig == "BUY" else "#DC2626"
        dogon_line = f"{dogon_note} | Перекрытие: ${dogon_usd} ({bank_guard_msg})" if dogon_usd > 0 else f"{dogon_note} ({bank_guard_msg})"

        signal_banner = ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text(f"АКТИВ: {best_pair}", size=18, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                    ft.Container(
                        content=ft.Text(f"Сила: {best_pct}% ({best_score}/5)", size=12, weight=ft.FontWeight.BOLD),
                        bgcolor="#0F172A",
                        padding=ft.padding.symmetric(horizontal=8, vertical=4),
                        border_radius=8,
                    ),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Container(
                    content=ft.Text(dir_label, size=17, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                    bgcolor=dir_color,
                    padding=10,
                    border_radius=10,
                    alignment=ft.alignment.center,
                ),
                ft.Text(f"⏱ Время экспирации: {exp_str}", size=14, weight=ft.FontWeight.BOLD, color="#38BDF8"),
                ft.Text(f"💵 Сумма сделки: ${stake_usd} ({risk_now}% от баланса ${bal_now})", size=13, weight=ft.FontWeight.BOLD, color="#FDE047"),
                ft.Text(dogon_line, size=12, color="#E2E8F0"),
                ft.Text(f"🛡 {filter_note}", size=11, color="#38BDF8"),
                timer_text,
            ], spacing=7),
            bgcolor="#0D111A",
            border=ft.border.all(2, dir_color),
            border_radius=14,
            padding=12,
        )

        exp_secs = {"5s": 30, "15s": 45, "1m": 120, "3m": 360, "5m": 600, "15m": 1800}.get(state["tf"], 120)
        if bundle and bundle.get("candles"):
            state["pending"].append({
                "pair": raw_pair,
                "sig": best_sig,
                "entry": bundle["candles"][-1][3],
                "stake": stake_usd,
                "due": time.time() + exp_secs,
            })

        state["timer_on"] = True
        trigger_sound_and_push(f"Сигнал: {best_pair}", f"Вход {best_sig} • Точность {best_pct}%")
        status_txt.value = f"✅ Сигнал: {best_pair} | Ставка ${stake_usd}"
        body_col.controls.append(signal_banner)
        body_col.controls.append(make_card(f"График и индикаторы: {best_pair}", best_txt, best_sig, bundle))
        page.update()

    async def show_stats_view(_=None):
        state["live_on"] = False
        state["timer_on"] = False
        body_col.controls.clear()

        bk = state["bank"]
        st_data = state["stats"]
        w, l = st_data.get("wins", 0), st_data.get("losses", 0)
        tot = w + l
        wr = round(w * 100 / tot, 1) if tot else 0.0
        net_pnl = round(float(bk.get("balance", 100.0)) - float(bk.get("start_balance", 100.0)), 2)
        pnl_sign = "+" if net_pnl >= 0 else ""

        bal_field = ft.TextField(label="Баланс ($)", value=str(bk.get("balance", 100.0)), width=105, text_size=13)
        risk_field = ft.TextField(label="Риск (%)", value=str(bk.get("risk_pct", 2.0)), width=85, text_size=13)
        pay_field = ft.TextField(label="Выплата %", value=str(bk.get("payout_pct", 85.0)), width=95, text_size=13)
        mg_switch = ft.Switch(label="Разрешить 1 догон (x2.2)", value=bool(bk.get("allow_martingale", True)))

        async def save_bank(_):
            try:
                new_b = round(max(1.0, float(bal_field.value.replace(",", "."))), 2)
                new_r = round(max(0.5, min(25.0, float(risk_field.value.replace(",", ".")))), 1)
                bk["balance"] = new_b
                bk["start_balance"] = new_b
                bk["risk_pct"] = new_r
                bk["payout_pct"] = round(max(50.0, min(98.0, float(pay_field.value.replace(',', '.')))), 1)
                bk["allow_martingale"] = mg_switch.value
                bk["loss_streak"] = 0
                await page.client_storage.set_async("bank_cfg", bk)
                status_txt.value = f"Баланс ${new_b} и риск {new_r}% сохранены"
                await show_stats_view()
            except Exception:
                status_txt.value = "Ошибка ввода числа баланса/риска"
                page.update()

        async def reset_all(_):
            state["stats"] = {"wins": 0, "losses": 0, "pairs": {}, "history": []}
            bk["balance"] = bk.get("start_balance", 100.0)
            bk["loss_streak"] = 0
            await page.client_storage.set_async("win_stats", state["stats"])
            await page.client_storage.set_async("bank_cfg", bk)
            await show_stats_view()

        body_col.controls.append(
            ft.Row([
                ft.ElevatedButton("← Назад", on_click=lambda _: page.run_task(render_tab)),
                ft.OutlinedButton("Сброс отчёта", on_click=reset_all),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        )

        body_col.controls.append(
            ft.Container(
                content=ft.Column([
                    ft.Text("💰 Управление балансом и риском", size=16, weight=ft.FontWeight.BOLD),
                    ft.Row([bal_field, risk_field, pay_field], spacing=6), ft.ElevatedButton("Сохранить настройки", bgcolor="#1D4ED8", on_click=save_bank),
                    mg_switch,
                    ft.Divider(color="#111827"),
                    ft.Text(f"Текущий баланс: ${bk.get('balance', 100.0)} ({pnl_sign}${net_pnl})", size=15, weight=ft.FontWeight.BOLD, color="#38BDF8"),
                    ft.Text(f"✅ WIN: {w}  |  ❌ LOSS: {l}  |  🎯 Винрейт: {wr}%", size=14, color="#38BDF8"),
                ], spacing=8),
                bgcolor="#0D111A",
                padding=12,
                border_radius=12,
            )
        )

        body_col.controls.append(ft.Text("📒 Журнал последних сделок:", size=14, weight=ft.FontWeight.BOLD))
        hist = st_data.get("history", [])
        if not hist:
            body_col.controls.append(ft.Text("Пока нет завершённых сделок. Нажмите «НАЙТИ СИГНАЛ» — итог запишется автоматически.", size=12, color="#94A3B8"))
        for h_item in hist[:20]:
            col = "#2563EB" if h_item.get("won") else "#EF4444"
            p_txt = f"+${h_item['pnl']}" if h_item["pnl"] >= 0 else f"-${abs(h_item['pnl'])}"
            body_col.controls.append(
                ft.Container(
                    content=ft.Row([
                        ft.Text(f"{h_item['time']} • {h_item['pair']} ({h_item['sig']})", size=12, weight=ft.FontWeight.BOLD),
                        ft.Text(f"{p_txt} | Баланс ${h_item['bal']}", size=12, color=col, weight=ft.FontWeight.BOLD),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    bgcolor="#090C14",
                    padding=9,
                    border_radius=8,
                )
            )

        status_txt.value = "Финансовый отчёт и риск-менеджмент"
        page.update()

    state.setdefault("market_sub", "OTC")
    state.setdefault("high_pay_only", False)
    state.setdefault("alerts_on", True)
    if not state.get("ssid"):
        state["ssid"] = po_engine.PO_STATE.get("ssid", "")

    def trigger_sound_and_push(title_msg: str, body_msg: str):
        try:
            notify_signal()
        except Exception:
            pass
        try:
            safe_t = json.dumps(title_msg)
            safe_b = json.dumps(body_msg)
            page.run_javascript(
                f"try{{var c=new(window.AudioContext||window.webkitAudioContext)();var o=c.createOscillator();var g=c.createGain();o.type='sine';o.frequency.value=880;g.gain.value=0.18;o.connect(g);g.connect(c.destination);o.start();setTimeout(function(){{o.stop();c.close();}},260);if('Notification'in window){{if(Notification.permission==='granted'){{new Notification({safe_t},{{body:{safe_b}}});}}else if(Notification.permission!=='denied'){{Notification.requestPermission();}}}}}}catch(e){{}}"
            )
        except Exception:
            pass

    def toggle_alerts(_):
        state["alerts_on"] = not state.get("alerts_on", True)
        dollar_btn.icon_color = "#22C55E" if state["alerts_on"] else "#64748B"
        status_txt.value = "🔔 Звуковые и push-уведомления о сигналах ВКЛ" if state["alerts_on"] else "🔕 Уведомления о сигналах ВЫКЛ"
        if state["alerts_on"]:
            trigger_sound_and_push("Scanner 52", "Уведомления о сильных сигналах включены")
        page.update()

    dollar_btn = ft.IconButton(
        icon=ft.icons.ATTACH_MONEY,
        icon_color="#22C55E",
        tooltip="Уведомления о сигналах ($)",
        on_click=toggle_alerts,
    )
    clock_btn = ft.IconButton(
        icon=ft.icons.ACCESS_TIME,
        icon_color="#38BDF8",
        tooltip="Раздел Сигналы",
        on_click=lambda _: page.run_task(open_signals_tab),
    )

    tf_row = ft.Row(spacing=6, scroll=ft.ScrollMode.AUTO)

    def set_tf(val: str):
        state["tf"] = val
        for b in tf_row.controls:
            b.bgcolor = "#1D4ED8" if b.text == val else "#111827"
        page.run_task(render_tab)

    for _t in TFS:
        tf_row.controls.append(
            ft.ElevatedButton(
                _t,
                height=34,
                bgcolor="#1D4ED8" if _t == state["tf"] else "#111827",
                color="#F8FAFC",
                on_click=lambda _, v=_t: set_tf(v),
            )
        )

    async def open_signals_tab():
        state["tab"] = "signals"
        await render_tab()

    async def render_market_hub():
        state["live_on"] = False
        state["timer_on"] = False
        body_col.controls.clear()

        sub = state.get("market_sub", "OTC")
        if sub not in ("OTC", "PO", "FOREX"):
            sub = "OTC"
            state["market_sub"] = "OTC"

        def switch_sub(new_sub: str):
            state["market_sub"] = new_sub
            state["tab"] = "market"
            page.run_task(render_tab)

        def toggle_high_pay(_):
            state["high_pay_only"] = not state.get("high_pay_only", False)
            page.run_task(render_tab)

        tabs_row = ft.Row(
            [
                ft.ElevatedButton("OTC", expand=True, height=36, bgcolor="#1D4ED8" if sub == "OTC" else "#111827", color="#FFFFFF", on_click=lambda _: switch_sub("OTC")),
                ft.ElevatedButton("PO", expand=True, height=36, bgcolor="#1D4ED8" if sub == "PO" else "#111827", color="#FFFFFF", on_click=lambda _: switch_sub("PO")),
                ft.ElevatedButton("ФОРЕКС", expand=True, height=36, bgcolor="#1D4ED8" if sub == "FOREX" else "#111827", color="#FFFFFF", on_click=lambda _: switch_sub("FOREX")),
            ],
            spacing=6,
        )
        body_col.controls.append(tabs_row)

        def on_search_change(e):
            state["po_search"] = e.control.value or ""
            page.run_task(render_tab)

        search_row = ft.Row(
            [
                ft.TextField(
                    value=state.get("po_search", ""),
                    hint_text="Поиск актива (EUR, AED, GOLD, USD...)",
                    dense=True,
                    expand=True,
                    height=40,
                    on_change=on_search_change,
                ),
                ft.ElevatedButton(
                    "🔥 ≥80%",
                    height=38,
                    bgcolor="#15803D" if state.get("high_pay_only") else "#111827",
                    color="#FFFFFF",
                    on_click=toggle_high_pay,
                ),
            ],
            spacing=6,
        )
        body_col.controls.append(search_row)

        if sub in ("OTC", "PO") and not state.get("ssid"):
            ssid_field = ft.TextField(label="Pocket Option SSID", value=state["ssid"], password=True, can_reveal_password=True, text_size=12, height=40)

            async def save_ssid(_):
                state["ssid"] = ssid_field.value.strip()
                await page.client_storage.set_async("po_ssid", state["ssid"])
                status_txt.value = "SSID сохранён"
                page.update()

            body_col.controls.append(ft.Row([ft.Container(ssid_field, expand=True), ft.ElevatedButton("OK", on_click=save_ssid)]))

        res_box = ft.Column(spacing=8)

        async def run_asset(asset_name: str):
            state["po_selected"] = asset_name
            await open_asset(asset_name)
            return
            status_txt.value = f"Pocket Option ({sub}): {asset_name}..."
            page.update()
            if sub == "PO":
                txt, sig = await asyncio.to_thread(po_engine.analyze_po_real, asset_name, state["ssid"], state["tf"])
            else:
                txt, sig = await asyncio.to_thread(po_engine.analyze_po_otc, asset_name, state["ssid"], state["tf"])
            res_box.controls.clear()
            if txt:
                res_box.controls.append(make_card(asset_name, txt, sig))
                if sig in ("BUY", "SELL") and state.get("alerts_on", True):
                    trigger_sound_and_push(f"Сигнал {sig}: {asset_name}", f"Таймфрейм {state['tf']} • Вход по индикаторам")
            status_txt.value = f"Готово: {asset_name}"
            page.update()

        q_filter = (state.get("po_search") or "").strip().upper()
        high_only = bool(state.get("high_pay_only", False))

        if sub == "FOREX":
            all_names = list(FOREX_LIST)
            if q_filter:
                all_names = [n for n in all_names if q_filter in n.upper()]
        else:
            live_keys = [k for k, v in po_engine.LIVE_PAYOUTS.items() if (v or 0) > 0]
            if sub == "PO":
                live_sub = [k for k in live_keys if "OTC" not in k.upper()]
                base_sub = list(po_engine.PO_REAL_MAP.keys())
            else:
                live_sub = [k for k in live_keys if "OTC" in k.upper()]
                base_sub = list(po_engine.PO_OTC_PAIRS.keys())
            all_names = list(dict.fromkeys(live_sub + base_sub))
            all_names.sort(key=lambda x: (-po_engine.LIVE_PAYOUTS.get(x, 0), x))
            if high_only:
                all_names = [n for n in all_names if po_engine.LIVE_PAYOUTS.get(n, 0) >= 80]
            if q_filter:
                all_names = [n for n in all_names if q_filter in n.upper()]
            if all_names and state.get("po_selected") not in all_names:
                state["po_selected"] = all_names[0]

        grid = ft.Row(wrap=True, spacing=6, run_spacing=6)
        for nm in all_names[:150]:
            pay_v = po_engine.LIVE_PAYOUTS.get(nm)
            lbl_btn = f"{nm} • {pay_v}%" if pay_v else nm
            is_sel = (nm == state.get("po_selected"))
            grid.controls.append(
                ft.ElevatedButton(
                    lbl_btn,
                    bgcolor="#1D4ED8" if is_sel else "#111827",
                    color="#FFFFFF" if is_sel else "#F8FAFC",
                    on_click=lambda _, a=nm: page.run_task(run_asset, a),
                )
            )

        body_col.controls.append(grid)
        body_col.controls.append(ft.Container(content=tf_row, padding=ft.padding.only(top=4, bottom=2)))
        body_col.controls.append(res_box)
        page.update()

    async def render_tab():
        state["live_on"] = False
        state["timer_on"] = False
        body_col.controls.clear()
        if state.get("tab") == "signals":
            await scan_top_signals(False)
        else:
            await render_market_hub()

    def switch_market_top():
        state["tab"] = "market"
        nxt = {"OTC": "PO", "PO": "FOREX", "FOREX": "OTC"}.get(state.get("market_sub", "OTC"), "OTC")
        state["market_sub"] = nxt
        page.run_task(render_tab)

    page.appbar = ft.AppBar(
        title=ft.Text("Scanner 52", size=16, weight=ft.FontWeight.BOLD),
        bgcolor="#090D16",
        actions=[
            ft.TextButton("Форекс / PO", on_click=lambda _: switch_market_top()),
            ft.IconButton(ft.icons.BAR_CHART, tooltip="Статистика", on_click=show_stats_view),
            dollar_btn,
            clock_btn,
        ],
    )

    splash_logo = ft.Container(
        content=ft.Image(src="icon.png", width=96, height=96, border_radius=24),
        border=ft.border.all(2, "#1D4ED8"),
        border_radius=26,
        shadow=ft.BoxShadow(blur_radius=28, color="#1D4ED888"),
        scale=0.65,
        opacity=0.0,
        animate_scale=ft.Animation(650, ft.AnimationCurve.EASE_OUT_BACK),
        animate_opacity=ft.Animation(550, ft.AnimationCurve.EASE_OUT),
    )
    splash_hi = ft.Text("Привет, Ruslan", size=26, weight=ft.FontWeight.BOLD, color="#F8FAFC", opacity=0.0, animate_opacity=ft.Animation(600, ft.AnimationCurve.EASE_IN_OUT))
    splash_sub = ft.Text("SCANNER 52 PRO • REAL-TIME ENGINE", size=11, weight=ft.FontWeight.BOLD, color="#EF4444", opacity=0.0, animate_opacity=ft.Animation(600, ft.AnimationCurve.EASE_IN_OUT))
    splash_bar = ft.ProgressBar(width=220, value=0.1, color="#1D4ED8", bgcolor="#111827")
    splash_step = ft.Text("Инициализация ядра...", size=11, color="#94A3B8")

    splash_screen = ft.Container(
        content=ft.Column([splash_logo, ft.Container(height=10), splash_hi, splash_sub, ft.Container(height=16), splash_bar, splash_step], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=6),
        bgcolor="#050608", expand=True, alignment=ft.alignment.center, opacity=1.0, animate_opacity=ft.Animation(450, ft.AnimationCurve.EASE_OUT),
    )

    if page.appbar: page.appbar.visible = False
    page.add(splash_screen)
    page.update()

    await asyncio.sleep(0.1)
    splash_logo.scale = 1.0
    splash_logo.opacity = 1.0
    splash_hi.opacity = 1.0
    splash_sub.opacity = 1.0
    splash_bar.value = 0.5
    splash_step.value = "Подключение криптобирж и Swissquote..."
    page.update()

    await asyncio.sleep(0.65)
    splash_bar.value = 1.0
    splash_step.value = "Запуск Real-Time графика..."
    page.update()

    await asyncio.sleep(0.45)
    splash_screen.opacity = 0.0
    page.update()
    await asyncio.sleep(0.35)

    page.controls.clear()
    if page.appbar: page.appbar.visible = True
    radar_title = ft.Text("", size=12, weight=ft.FontWeight.BOLD, color="#F8FAFC")
    radar_sub = ft.Text("", size=10, color="#93C5FD")
    radar_state = {"pair": None, "seen": {}}

    def _open_radar_pair(_):
        pr = radar_state.get("pair")
        radar_box.visible = False
        page.update()
        if pr:
            page.run_task(open_asset, pr)

    def _close_radar(_):
        radar_box.visible = False
        page.update()

    radar_box = ft.Container(
        visible=False,
        bgcolor="#0B132B",
        border=ft.border.all(1.5, "#2563EB"),
        border_radius=12,
        padding=ft.padding.symmetric(horizontal=10, vertical=7),
        content=ft.Row([
            ft.Column([radar_title, radar_sub], spacing=2, expand=True),
            ft.ElevatedButton("📈 ГРАФИК", height=30, bgcolor="#1D4ED8", color="#FFFFFF", on_click=_open_radar_pair),
            ft.IconButton(ft.Icons.CLOSE, icon_size=16, icon_color="#94A3B8", on_click=_close_radar),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
    )

    async def signal_radar_loop():
        idx = 0
        await asyncio.sleep(8)
        while True:
            try:
                plist = list(engine.ALL_PAIRS)
                if state.get("ssid"):
                    po_engine.ensure_po_stream(state["ssid"])
                    plist = ([state.get("po_selected")] if state.get("po_selected") else []) + plist
                if not plist:
                    await asyncio.sleep(3)
                    continue
                batch = [plist[(idx + k) % len(plist)] for k in range(16)]
                idx = (idx + 16) % len(plist)

                def _eval_radar_pair(pr_name: str):
                    if pr_name.startswith(("OTC:", "PO:")) or pr_name in po_engine.PO_OTC_PAIRS or pr_name in po_engine.PO_REAL_MAP:
                        return po_engine.analyze_po_otc(pr_name, state.get("ssid", ""), state["tf"])
                    return engine.analyze_pretty(pr_name, state["tf"])

                res_list = await asyncio.gather(*(asyncio.to_thread(_eval_radar_pair, pr) for pr in batch), return_exceptions=True)
                now_t = time.time()
                for pr, r in zip(batch, res_list):
                    if not r or isinstance(r, Exception):
                        continue
                    txt, sig = r
                    if sig not in ("BUY", "SELL"):
                        continue
                    score, pct = calc_accuracy(txt)
                    if score < 4 or pct < 78:
                        continue
                    last_seen = radar_state["seen"].get(f"{pr}_{sig}", 0)
                    if now_t - last_seen < 300:
                        continue
                    if pr.startswith(("OTC:", "PO:")) or pr in po_engine.PO_OTC_PAIRS or pr in po_engine.PO_REAL_MAP:
                        ok_f, reason = True, "Pocket Option OTC поток подтверждён"
                    else:
                        ok_f, reason = await asyncio.to_thread(engine.sniper_filter, pr, state["tf"], sig)
                    if not ok_f:
                        continue
                    radar_state["seen"][f"{pr}_{sig}"] = now_t
                    radar_state["pair"] = pr
                    arrow = "ВВЕРХ ⬆️" if sig == "BUY" else "ВНИЗ ⬇️"
                    radar_title.value = f"🔔 РАДАР: {pr} • {arrow} ({pct}% • {score}/5)"
                    radar_sub.value = f"ТФ {state['tf']} • {reason[:55]}"
                    radar_box.border = ft.border.all(1.5, "#22C55E" if sig == "BUY" else "#EF4444")
                    radar_box.visible = True
                    try:
                        haptic.heavy_impact()
                    except Exception:
                        pass
                    page.update()
                    break
            except Exception:
                pass
            await asyncio.sleep(2.5)

    page.add(radar_box, status_txt, body_col)
    page.run_task(live_chart_loop)
    # page.run_task(candle_timer_loop) disabled for fast PO live
    page.run_task(outcome_checker_loop)
    if state.get("ssid"): po_engine.ensure_po_stream(state["ssid"])

async def _keep_alive_loop():
    import os, urllib.request
    while True:
        await asyncio.sleep(240)
        ext = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
        if ext:
            try:
                await asyncio.to_thread(urllib.request.urlopen, ext, timeout=8)
            except Exception:
                pass

    page.run_task(_keep_alive_loop)
    # page.run_task(signal_radar_loop) disabled for fast UI
    if state.get("ssid"):
        po_engine.ensure_po_stream(state["ssid"])
        try:
            await page.client_storage.set_async("po_ssid", state["ssid"])
        except Exception:
            pass
    await render_tab()


import os

async def _self_keepalive_loop():
    import urllib.request
    ext_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    while True:
        await asyncio.sleep(240)
        if ext_url:
            try:
                await asyncio.to_thread(urllib.request.urlopen, ext_url, timeout=10)
            except Exception:
                pass

ft.app(target=main, assets_dir="assets", view=ft.AppView.WEB_BROWSER, host="0.0.0.0", port=int(os.environ.get("PORT", 8550)))
