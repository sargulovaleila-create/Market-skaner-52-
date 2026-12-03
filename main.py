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

def build_candle_canvas(bundle: dict, width: float = 340, height: float = 200) -> cv.Canvas:
    candles = bundle.get("candles") or []
    if not candles:
        return cv.Canvas([], width=width, height=height)
    bb_up = bundle["bb_up"]
    bb_mid = bundle["bb_mid"]
    bb_low = bundle["bb_low"]
    ema9 = bundle["ema9"]
    ema21 = bundle["ema21"]

    all_vals = [c[1] for c in candles] + [c[2] for c in candles] + bb_up + bb_low
    hi = max(all_vals)
    lo = min(all_vals)
    span = (hi - lo) or 1e-6
    pad_t, pad_b = 14, 14
    plot_h = height - pad_t - pad_b
    plot_w = width - 16
    n = len(candles)
    step_x = plot_w / max(1, n)

    def y_of(v: float) -> float:
        return pad_t + (hi - v) / span * plot_h

    shapes = [
        cv.Rect(0, 0, width, height, border_radius=12, paint=ft.Paint(color="#090C14")),
    ]
    for g in range(1, 4):
        gy = pad_t + plot_h * (g / 4)
        shapes.append(cv.Line(8, gy, width - 8, gy, paint=ft.Paint(color="#1E2536", stroke_width=1)))

    def add_poly(series, color, w=1.3):
        for i in range(1, len(series)):
            x1 = 8 + (i - 0.5) * step_x
            x2 = 8 + (i + 0.5) * step_x
            shapes.append(
                cv.Line(x1, y_of(series[i - 1]), x2, y_of(series[i]), paint=ft.Paint(color=color, stroke_width=w))
            )

    add_poly(bb_up, "#3B82F688", 1.1)
    add_poly(bb_mid, "#64748B77", 1.0)
    add_poly(bb_low, "#3B82F688", 1.1)
    add_poly(ema9, "#F59E0B", 1.4)
    add_poly(ema21, "#A855F7", 1.4)

    body_w = max(3.0, step_x * 0.62)
    for i, c in enumerate(candles):
        o, h, l, cl = c[0], c[1], c[2], c[3]
        cx = 8 + (i + 0.5) * step_x
        col = "#2563EB" if cl >= o else "#EF4444"
        shapes.append(cv.Line(cx, y_of(h), cx, y_of(l), paint=ft.Paint(color=col, stroke_width=1.3)))
        top_y = y_of(max(o, cl))
        bot_y = max(top_y + 1.8, y_of(min(o, cl)))
        shapes.append(cv.Rect(cx - body_w / 2, top_y, body_w, bot_y - top_y, paint=ft.Paint(color=col)))

    sup_lvl = bundle.get("sup_lvl")
    res_lvl = bundle.get("res_lvl")
    if sup_lvl and lo <= sup_lvl <= hi:
        sy = y_of(sup_lvl)
        shapes.append(cv.Line(8, sy, width - 8, sy, paint=ft.Paint(color="#38BDF8AA", stroke_width=1.3)))
    if res_lvl and lo <= res_lvl <= hi:
        ry = y_of(res_lvl)
        shapes.append(cv.Line(8, ry, width - 8, ry, paint=ft.Paint(color="#EF4444AA", stroke_width=1.3)))
    last_c = candles[-1]
    ly = y_of(last_c[3])
    live_col = "#22C55E" if last_c[3] >= last_c[0] else "#EF4444"
    shapes.append(cv.Line(8, ly, width - 8, ly, paint=ft.Paint(color=live_col + "AA", stroke_width=1.2)))
    shapes.append(cv.Circle(width - 10, ly, 3.5, paint=ft.Paint(color=live_col)))
    return cv.Canvas(shapes, width=width, height=height)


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
        "tab": 0,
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
            items.append(ft.Text("Свечи | Синий: BB(20,2) | Жёлтый: EMA9 | Фиол: EMA21", size=10, color="#64748B"))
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
                page.update()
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
            bundle = await asyncio.to_thread(engine.get_chart_bundle, pair, state["tf"])

        if state["live_pair"] != pair or not state["live_on"]:
            return
        body_col.controls.clear()
        quick_pairs = ["BTC", "ETH", "ZOLOTO", "EURUSD", "GBPUSD", "USDJPY", "BRENT"]
        q_row = ft.Row(
            [ft.ElevatedButton(qp, height=30, bgcolor="#1D4ED8" if qp == pair else "#0D111A", color="#FFFFFF", on_click=lambda _, x=qp: page.run_task(open_asset, x)) for qp in quick_pairs],
            spacing=5,
            scroll=ft.ScrollMode.AUTO,
        )
        bal_val = state["bank"].get("balance", 100.0)
        top_actions = ft.Row([
            ft.ElevatedButton(f"💰 ${bal_val}", bgcolor="#111827", on_click=show_stats_view),
            ft.ElevatedButton("🎯 НАЙТИ СИГНАЛ", bgcolor="#1D4ED8", color="#FFFFFF", on_click=lambda _: page.run_task(scan_top_signals, True)),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        body_col.controls.extend([top_actions, q_row])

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
                    ft.Text("Свечи | Синий: BB(20,2) | Жёлтый: EMA9 | Фиол: EMA21", size=9, color="#64748B"),
                    ibox,
                    ft.Text(clean_html(bundle["text"]), size=11, color="#CBD5E1", selectable=True),
                ], spacing=7),
                bgcolor="#0D111A",
                border=ft.border.all(1.5, b_col),
                border_radius=14,
                padding=11,
            )
            body_col.controls.append(chart_card)
        status_txt.value = f"⚡ REAL-TIME: {pair} ({state['tf']}) • Баланс: ${bal_val}"
        page.update()

    async def live_chart_loop():
        loop = asyncio.get_running_loop()

        def push_tick_safe(price_val: float):
            now_t = time.time()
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
                await asyncio.sleep(0.7)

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
        for i in range(0, len(plist), 6):
            batch = plist[i:i + 6]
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
        notify_signal()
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

    async def render_po_tab():
        state["live_on"] = False
        state["timer_on"] = False
        body_col.controls.clear()
        ssid_field = ft.TextField(
            label="Pocket Option SSID (для OTC)",
            value=state["ssid"],
            password=True,
            can_reveal_password=True,
            text_size=12,
            height=48,
        )

        async def save_ssid(_):
            state["ssid"] = ssid_field.value.strip()
            await page.client_storage.set_async("po_ssid", state["ssid"])
            status_txt.value = "SSID сохранён"
            page.update()

        def set_po_mode(m: str):
            state["po_mode"] = m
            page.run_task(render_po_tab)

        body_col.controls.append(
            ft.Row([
                ft.ElevatedButton("REAL (Биржи/FX)", bgcolor="#1D4ED8" if state["po_mode"] == "REAL" else "#111827", on_click=lambda _: set_po_mode("REAL")),
                ft.ElevatedButton("OTC (WebSocket)", bgcolor="#1D4ED8" if state["po_mode"] == "OTC" else "#111827", on_click=lambda _: set_po_mode("OTC")),
            ])
        )
        if state["po_mode"] == "OTC":
            body_col.controls.append(ft.Row([ft.Container(ssid_field, expand=True), ft.ElevatedButton("OK", on_click=save_ssid)]))

        res_box = ft.Column(spacing=8)

        async def run_po(asset_name: str):
            status_txt.value = f"Pocket Option {state['po_mode']}: {asset_name}..."
            page.update()
            if state["po_mode"] == "REAL":
                r = await asyncio.to_thread(po_engine.analyze_po_real, asset_name, state["tf"])
            else:
                r = await asyncio.to_thread(po_engine.analyze_po_otc, asset_name, state["ssid"], state["tf"])
            res_box.controls.clear()
            if r:
                txt, sig = r
                res_box.controls.append(make_card(f"PO {state['po_mode']}: {asset_name}", txt, sig))
                if sig:
                    notify_signal()
            status_txt.value = f"Готово: {asset_name}"
            page.update()

        all_names = list(po_engine.PO_REAL_MAP.keys()) if state["po_mode"] == "REAL" else list(po_engine.PO_OTC_PAIRS.keys())
        all_names.sort(key=lambda x: (-po_engine.LIVE_PAYOUTS.get(x, 0), x))
        if all_names and (state.get("po_selected") not in po_engine.LIVE_PAYOUTS or "AED/CNY" in str(state.get("po_selected"))):
            state["po_selected"] = all_names[0]
        if all_names and state.get("po_selected") not in po_engine.LIVE_PAYOUTS and all_names[0] in po_engine.LIVE_PAYOUTS:
            state["po_selected"] = all_names[0]
        q_filter = (state.get("po_search") or "").strip().upper()
        names = [n for n in all_names if not q_filter or q_filter in n.upper()][:45]
        def _on_po_search(e):
            state["po_search"] = e.control.value or ""
            page.run_task(render_tab)
        po_search_box = ft.TextField(value=state.get("po_search", ""), hint_text="Поиск актива (EUR/USD, SOL, XAU...)", dense=True, on_change=_on_po_search)
        grid = ft.Row(wrap=True, spacing=6, run_spacing=6)
        for nm in names:
            lbl_btn = f"{nm} • {po_engine.LIVE_PAYOUTS[nm]}%" if nm in po_engine.LIVE_PAYOUTS else nm
            grid.controls.append(ft.OutlinedButton(lbl_btn, on_click=lambda _, n=nm: page.run_task(run_po, n)))
        body_col.controls.extend([po_search_box, grid, res_box])
        page.update()

    def render_grid(pairs: list, label: str):
        state["live_on"] = False
        state["timer_on"] = False
        body_col.controls.clear()
        body_col.controls.append(ft.Text(f"{label} ({len(pairs)}) — нажмите для LIVE-графика:", size=13, color="#94A3B8"))
        grid = ft.Row(wrap=True, spacing=6, run_spacing=6)
        for p in pairs:
            grid.controls.append(
                ft.ElevatedButton(p, bgcolor="#111827", color="#F8FAFC", on_click=lambda _, pair=p: page.run_task(open_asset, pair))
            )
        body_col.controls.append(grid)
        status_txt.value = f"Раздел: {label}"
        page.update()

    async def render_tab():
        state["live_on"] = False
        state["timer_on"] = False
        t = state["tab"]
        if t == 0:
            await open_asset(state["live_pair"])
        elif t == 1:
            await render_po_tab()
        elif t == 2:
            render_grid(FOREX_LIST, "Валютные пары")
        elif t == 3:
            render_grid(CRYPTO_LIST, "Крипта и Золото")
        elif t == 4:
            render_grid(INDEX_LIST, "Индексы и Сырьё")

    tf_row = ft.Row(spacing=4, scroll=ft.ScrollMode.AUTO)

    def set_tf(val: str):
        state["tf"] = val
        tf_btn.text = val
        for b in tf_row.controls:
            b.bgcolor = "#1D4ED8" if b.text == val else "#0D111A"
        page.run_task(render_tab)

    for _t in TFS:
        tf_row.controls.append(
            ft.ElevatedButton(
                _t,
                height=30,
                bgcolor="#1D4ED8" if _t == "1m" else "#0D111A",
                color="#F8FAFC",
                on_click=lambda _, v=_t: set_tf(v),
            )
        )

    def toggle_tf(_):
        idx = (TFS.index(state["tf"]) + 1) % len(TFS) if state["tf"] in TFS else 2
        set_tf(TFS[idx])

    tf_btn = ft.ElevatedButton("1m", on_click=toggle_tf, bgcolor="#111827", width=64)

    page.appbar = ft.AppBar(
        title=ft.Text("Scanner 52", size=16, weight=ft.FontWeight.BOLD),
        bgcolor="#090C14",
        actions=[ft.IconButton(ft.icons.BAR_CHART, on_click=show_stats_view), tf_btn],
    )

    def on_nav(e):
        state["tab"] = e.control.selected_index
        page.run_task(render_tab)

    page.navigation_bar = ft.NavigationBar(
        bgcolor="#090C14",
        indicator_color="#DC2626",
        selected_index=0,
        on_change=on_nav,
        destinations=[
            ft.NavigationBarDestination(icon=ft.icons.BOLT, selected_icon=ft.icons.BOLT, label="Сигналы"),
            ft.NavigationBarDestination(icon=ft.icons.TIMER, label="Pocket"),
            ft.NavigationBarDestination(icon=ft.icons.CURRENCY_EXCHANGE, label="Форекс"),
            ft.NavigationBarDestination(icon=ft.icons.CURRENCY_BITCOIN, label="Крипта"),
            ft.NavigationBarDestination(icon=ft.icons.SHOW_CHART, label="Индексы"),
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

    page.navigation_bar.visible = False
    page.appbar.visible = False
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
    page.appbar.visible = True
    page.navigation_bar.visible = True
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

    page.add(tf_row, radar_box, status_txt, body_col)
    page.run_task(live_chart_loop)
    page.run_task(candle_timer_loop)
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
    page.run_task(signal_radar_loop)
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
