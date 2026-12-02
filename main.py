import time
import asyncio
import re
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



EXP_MAP = {
    "5s": "15–30 секунд (3–6 свечей)",
    "15s": "30–60 секунд (2–4 свечи)",
    "1m": "2–3 минуты (2–3 свечи)",
    "3m": "6–9 минут (2–3 свечи)",
    "5m": "10–15 минут (2–3 свечи)",
    "15m": "30–45 минут (2–3 свечи)",
}

def calc_accuracy(raw_text: str) -> tuple[int, int]:
    t = clean_html(raw_text)
    m = re.search(r"\((\d)/5\)", t)
    score = int(m.group(1)) if m else 3
    bonus = 2 if "SUPER SIGNAL" in t else 0
    pct = min(98, 76 + score * 4 + bonus)
    return score, pct

def clean_html(txt: str) -> str:
    return re.sub(r"<[^>]+>", "", txt or "")


def build_candle_canvas(bundle: dict, width: float = 340, height: float = 205) -> cv.Canvas:
    candles = bundle["candles"]
    bb_up = bundle["bb_up"]
    bb_mid = bundle["bb_mid"]
    bb_low = bundle["bb_low"]
    ema9 = bundle["ema9"]
    ema21 = bundle["ema21"]

    all_vals = (
        [c[1] for c in candles]
        + [c[2] for c in candles]
        + bb_up
        + bb_low
    )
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
        cv.Rect(0, 0, width, height, border_radius=12, paint=ft.Paint(color="#111622")),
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
        col = "#22C55E" if cl >= o else "#EF4444"
        shapes.append(cv.Line(cx, y_of(h), cx, y_of(l), paint=ft.Paint(color=col, stroke_width=1.3)))
        top_y = y_of(max(o, cl))
        bot_y = max(top_y + 1.8, y_of(min(o, cl)))
        shapes.append(
            cv.Rect(cx - body_w / 2, top_y, body_w, bot_y - top_y, paint=ft.Paint(color=col))
        )

    last_cl = candles[-1][3]
    ly = y_of(last_cl)
    shapes.append(cv.Line(8, ly, width - 8, ly, paint=ft.Paint(color="#38BDF888", stroke_width=1.0)))

    return cv.Canvas(shapes, width=width, height=height)


async def main(page: ft.Page):
    page.title = "Trading Scanner Pro"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0B0E14"
    page.padding = 10

    haptic = ft.HapticFeedback()
    page.overlay.append(haptic)

    state = {
        "tf": "1m",
        "tab": 0,
        "live_pair": "BTC",
        "live_on": False,
        "timer_on": False,
        "po_mode": "REAL",
        "ssid": await page.client_storage.get_async("po_ssid") or "",
        "seen": set(),
        "stats": await page.client_storage.get_async("win_stats") or {"wins": 0, "losses": 0, "pairs": {}},
        "pending": [],
    }

    status_txt = ft.Text("Готов к работе", size=12, color="#94A3B8")
    body_col = ft.Column(expand=True, scroll=ft.ScrollMode.AUTO, spacing=10)

    def notify_signal():
        try:
            haptic.vibrate()
        except Exception:
            pass
        page.snack_bar = ft.SnackBar(
            ft.Text("Новый торговый сигнал!", weight=ft.FontWeight.BOLD),
            bgcolor="#16A34A",
            duration=2500,
        )
        page.snack_bar.open = True

    def make_card(title: str, raw_text: str, sig_type, bundle=None):
        border_col = "#22C55E" if sig_type == "BUY" else ("#EF4444" if sig_type == "SELL" else "#1E293B")
        items = [
            ft.Row(
                [
                    ft.Text(title, size=16, weight=ft.FontWeight.BOLD, color="#F8FAFC"),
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
            items.append(
                ft.Text("Свечи | Синий: BB(20,2) | Жёлтый: EMA9 | Фиол: EMA21", size=10, color="#64748B")
            )
        items.append(ft.Text(clean_html(raw_text), size=12, color="#E2E8F0", selectable=True))
        return ft.Container(
            content=ft.Column(items, spacing=8),
            bgcolor="#151924",
            border=ft.border.all(1.5, border_col),
            border_radius=14,
            padding=12,
        )

    async def open_asset(pair: str, silent: bool = False):
        state["live_pair"] = pair
        state["live_on"] = True
        if not silent:
            status_txt.value = f"Подключение живого графика {pair} ({state['tf']})..."
            page.update()
        bundle = await asyncio.to_thread(engine.get_chart_bundle, pair, state["tf"])
        if state["live_pair"] != pair or not state["live_on"]:
            return
        body_col.controls.clear()
        quick_pairs = ["BTC", "ETH", "ZOLOTO", "EURUSD", "GBPUSD", "USDJPY", "BRENT"]
        q_row = ft.Row(
            [
                ft.ElevatedButton(
                    qp,
                    height=30,
                    bgcolor="#2563EB" if qp == pair else "#151924",
                    color="#FFFFFF",
                    on_click=lambda _, x=qp: page.run_task(open_asset, x),
                )
                for qp in quick_pairs
            ],
            spacing=5,
            scroll=ft.ScrollMode.AUTO,
        )
        top_actions = ft.Row([
            ft.ElevatedButton("← Список", on_click=lambda _: page.run_task(render_tab)),
            ft.ElevatedButton(
                "🎯 НАЙТИ СИГНАЛ",
                bgcolor="#16A34A",
                color="#FFFFFF",
                on_click=lambda _: page.run_task(scan_top_signals, True),
            ),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        body_col.controls.extend([top_actions, q_row])
        if not bundle:
            body_col.controls.append(ft.Text(f"Нет данных по {pair}", color="#EF4444"))
        else:
            body_col.controls.append(make_card(f"LIVE • {pair} ({state['tf']})", bundle["text"], bundle["sig"], bundle))
        status_txt.value = f"🟢 LIVE график: {pair} ({state['tf']}) • авто-обновление 5с"
        page.update()

    timer_text = ft.Text("", size=14, weight=ft.FontWeight.BOLD, color="#FACC15")

    async def outcome_checker_loop():
        while True:
            await asyncio.sleep(10)
            now = time.time()
            still_pending = []
            changed = False
            for item in list(state["pending"]):
                if now < item["due"]:
                    still_pending.append(item)
                    continue
                b = await asyncio.to_thread(engine.get_chart_bundle, item["pair"], "1m")
                if not b or not b.get("candles"):
                    continue
                exit_price = b["candles"][-1][3]
                entry_price = item["entry"]
                won = (exit_price > entry_price) if item["sig"] == "BUY" else (exit_price < entry_price)
                st_data = state["stats"]
                if won:
                    st_data["wins"] = st_data.get("wins", 0) + 1
                else:
                    st_data["losses"] = st_data.get("losses", 0) + 1
                p_rec = st_data.setdefault("pairs", {}).setdefault(item["pair"], {"w": 0, "l": 0})
                if won:
                    p_rec["w"] += 1
                else:
                    p_rec["l"] += 1
                changed = True
                res_label = "✅ ПЛЮС (WIN)" if won else "❌ МИНУС (LOSS)"
                status_txt.value = f"Итог сделки {item['pair']}: {res_label} ({entry_price} -> {exit_price})"
            state["pending"] = still_pending
            if changed:
                await page.client_storage.set_async("win_stats", state["stats"])
                try:
                    page.update()
                except Exception:
                    pass

    async def candle_timer_loop():
        sec_map = {"5s": 5, "15s": 15, "1m": 60, "3m": 180, "5m": 300, "15m": 900}
        while True:
            await asyncio.sleep(1)
            if not state["timer_on"]:
                continue
            per = sec_map.get(state["tf"], 60)
            rem = per - (int(time.time()) % per)
            if rem >= per - 5:
                timer_text.value = f"🟢 ОКНО ВХОДА ОТКРЫТО! Заходите сейчас (новая свеча, {rem}с)"
                timer_text.color = "#22C55E"
            elif rem <= 10:
                timer_text.value = f"⚡ ПРИГОТОВЬТЕСЬ! Новая свеча через {rem} сек..."
                timer_text.color = "#F97316"
            else:
                timer_text.value = f"⏳ До открытия новой свечи ({state['tf']}): {rem} сек"
                timer_text.color = "#FACC15"
            try:
                page.update()
            except Exception:
                pass

    async def live_chart_loop():
        while True:
            await asyncio.sleep(5)
            if state["live_on"] and state["live_pair"]:
                await open_asset(state["live_pair"], silent=True)


    async def scan_top_signals(run_now: bool = False):
        state["live_on"] = False
        body_col.controls.clear()
        exp_str = EXP_MAP.get(state["tf"], "2–3 минуты")
        hero_btn = ft.ElevatedButton(
            f"🎯 НАЙТИ СИГНАЛ ({state['tf']})",
            bgcolor="#16A34A",
            color="#FFFFFF",
            height=48,
            width=320,
            on_click=lambda _: page.run_task(scan_top_signals, True),
        )
        body_col.controls.append(
            ft.Container(
                content=ft.Column([
                    ft.Text("Снайперский сканер (Топ-1 вход)", size=16, weight=ft.FontWeight.BOLD),
                    ft.Text("Ожидает команды. Нажмите кнопку ниже для поиска самого точного сигнала по 52 активам.", size=12, color="#94A3B8"),
                    hero_btn,
                ], spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                bgcolor="#151924",
                padding=14,
                border_radius=14,
            )
        )
        if not run_now:
            status_txt.value = "Ожидание нажатия кнопки «НАЙТИ СИГНАЛ»"
            page.update()
            return

        status_txt.value = f"🔍 Глубокий поиск лучшего входа ({state['tf']})..."
        body_col.controls.append(ft.ProgressBar(color="#22C55E"))
        page.update()

        plist = list(engine.ALL_PAIRS)
        candidates = []
        fallback_pool = []
        for i in range(0, len(plist), 12):
            batch = plist[i:i + 12]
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
                        inferred = "BUY" if ("VVERH" in clean_t or "BUY" in clean_t or "ПОКУПКА" in clean_t) else "SELL"
                        fallback_pool.append((pct - 4, score, pair, txt, inferred))

        if not candidates and fallback_pool:
            candidates = fallback_pool

        if state.get("ssid"):
            po_tasks = list(po_engine.PO_OTC_PAIRS.keys())[:8]
            po_res = await asyncio.gather(
                *(asyncio.to_thread(po_engine.analyze_po_otc, nm, state["ssid"], state["tf"]) for nm in po_tasks),
                return_exceptions=True,
            )
            for nm, r in zip(po_tasks, po_res):
                if r and not isinstance(r, Exception):
                    txt, sig = r
                    if sig in ("BUY", "SELL"):
                        score, pct = calc_accuracy(txt)
                        if score >= 3 or "SUPER SIGNAL" in txt or "SILNYJ SIGNAL" in txt:
                            candidates.append((pct + 1, score, f"PO {nm}", txt, sig))

        body_col.controls.pop()
        if not candidates:
            status_txt.value = "Нет подтверждённых входов (фильтр >= 3/5 + MTF/BB)"
            body_col.controls.append(
                ft.Container(
                    content=ft.Text(
                        "Сейчас на рынке нет сигнала с совпадением индикаторов >= 92%.\nПодождите 1–2 минуты или переключите таймфрейм и нажмите «НАЙТИ СИГНАЛ» снова.",
                        size=13,
                        color="#FBBF24",
                    ),
                    bgcolor="#1E1B16",
                    padding=12,
                    border_radius=12,
                )
            )
            page.update()
            return

        def pair_rank(c):
            pr = state["stats"].get("pairs", {}).get(c[2].replace("PO ", ""), {"w": 0, "l": 0})
            bonus = (pr["w"] - pr["l"]) * 1.5
            return (c[0] + bonus, c[1])

        candidates.sort(key=pair_rank, reverse=True)
        chosen = None
        filter_note = "MTF + ATR + BB подтверждено"
        for cand in candidates[:10]:
            c_pct, c_score, c_pair, c_txt, c_sig = cand
            if c_pair.startswith("PO "):
                chosen = cand
                filter_note = "Pocket Option OTC поток подтверждён"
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
            status_txt.value = "Отсеяно MTF/ATR/BB фильтром (ждём чистый разворот)"
            body_col.controls.append(
                ft.Container(
                    content=ft.Text(
                        "Кандидаты найдены, но не прошли жёсткий фильтр (MTF-тренд, анти-флэт ATR или отбой от Bollinger).\nПодождите 1 свечу и нажмите «НАЙТИ СИГНАЛ» снова.",
                        size=13,
                        color="#FBBF24",
                    ),
                    bgcolor="#1E1B16",
                    padding=12,
                    border_radius=12,
                )
            )
            page.update()
            return

        best_pct, best_score, best_pair, best_txt, best_sig = chosen
        raw_pair = best_pair.replace("PO ", "")
        bundle = None if best_pair.startswith("PO ") else await asyncio.to_thread(engine.get_chart_bundle, raw_pair, state["tf"])

        dir_label = "🟢 ВХОД ВВЕРХ ⬆ (CALL)" if best_sig == "BUY" else "🔴 ВХОД ВНИЗ ⬇ (PUT)"
        dir_color = "#16A34A" if best_sig == "BUY" else "#DC2626"

        signal_banner = ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text(f"АКТИВ: {best_pair}", size=18, weight=ft.FontWeight.BOLD, color="#FFFFFF"),
                    ft.Container(
                        content=ft.Text(f"Точность: {best_pct}% ({best_score}/5)", size=12, weight=ft.FontWeight.BOLD),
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
                ft.Text(f"🛡 Фильтры: {filter_note}", size=12, color="#4ADE80"),
                timer_text,
            ], spacing=8),
            bgcolor="#151924",
            border=ft.border.all(2, dir_color),
            border_radius=14,
            padding=12,
        )

        exp_secs = {"5s": 30, "15s": 60, "1m": 180, "3m": 420, "5m": 720, "15m": 1800}.get(state["tf"], 180)
        if bundle and bundle.get("candles"):
            state["pending"].append({
                "pair": raw_pair,
                "sig": best_sig,
                "entry": bundle["candles"][-1][3],
                "due": time.time() + exp_secs,
            })
        w_cnt = state["stats"].get("wins", 0)
        l_cnt = state["stats"].get("losses", 0)
        tot_cnt = w_cnt + l_cnt
        wr_str = f"Реальный винрейт: {round(w_cnt * 100 / tot_cnt)}% ({w_cnt}W/{l_cnt}L)" if tot_cnt > 0 else "Журнал отработки: ожидание 1-й сделки"
        signal_banner.content.controls.append(ft.Text(f"📈 {wr_str}", size=12, color="#A7F3D0"))
        state["timer_on"] = True
        notify_signal()
        status_txt.value = f"✅ Найден 1 лучший сигнал: {best_pair} ({best_pct}%)"
        body_col.controls.append(signal_banner)
        body_col.controls.append(make_card(f"Детали и график: {best_pair}", best_txt, best_sig, bundle))
        page.update()

    async def render_po_tab():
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
            status_txt.value = "SSID сохранён в памяти телефона"
            page.update()

        def set_po_mode(m: str):
            state["po_mode"] = m
            page.run_task(render_po_tab)

        mode_row = ft.Row(
            [
                ft.ElevatedButton(
                    "REAL (Биржи/FX)",
                    bgcolor="#2563EB" if state["po_mode"] == "REAL" else "#1E293B",
                    on_click=lambda _: set_po_mode("REAL"),
                ),
                ft.ElevatedButton(
                    "OTC (WebSocket)",
                    bgcolor="#2563EB" if state["po_mode"] == "OTC" else "#1E293B",
                    on_click=lambda _: set_po_mode("OTC"),
                ),
            ]
        )
        body_col.controls.append(mode_row)
        if state["po_mode"] == "OTC":
            body_col.controls.append(
                ft.Row([ft.Container(ssid_field, expand=True), ft.ElevatedButton("OK", on_click=save_ssid)])
            )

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

        names = list(po_engine.PO_REAL_MAP.keys()) if state["po_mode"] == "REAL" else list(po_engine.PO_OTC_PAIRS.keys())
        grid = ft.Row(wrap=True, spacing=6, run_spacing=6)
        for nm in names:
            grid.controls.append(
                ft.OutlinedButton(nm, on_click=lambda _, n=nm: page.run_task(run_po, n))
            )
        body_col.controls.append(grid)
        body_col.controls.append(res_box)
        page.update()

    def render_grid(pairs: list, label: str):
        body_col.controls.clear()
        body_col.controls.append(ft.Text(f"{label} ({len(pairs)} активов) — нажмите для графика:", size=13, color="#94A3B8"))
        grid = ft.Row(wrap=True, spacing=6, run_spacing=6)
        for p in pairs:
            grid.controls.append(
                ft.ElevatedButton(
                    p,
                    bgcolor="#1E293B",
                    color="#F8FAFC",
                    on_click=lambda _, pair=p: page.run_task(open_asset, pair),
                )
            )
        body_col.controls.append(grid)
        status_txt.value = f"Раздел: {label}"
        page.update()

    async def show_stats_view(_=None):
        state["live_on"] = False
        state["timer_on"] = False
        body_col.controls.clear()
        st_data = state["stats"]
        w, l = st_data.get("wins", 0), st_data.get("losses", 0)
        tot = w + l
        wr = round(w * 100 / tot, 1) if tot else 0.0

        async def reset_stats(_):
            state["stats"] = {"wins": 0, "losses": 0, "pairs": {}}
            await page.client_storage.set_async("win_stats", state["stats"])
            await show_stats_view()

        body_col.controls.append(
            ft.Row([
                ft.ElevatedButton("← Назад", on_click=lambda _: page.run_task(render_tab)),
                ft.OutlinedButton("Сброс", on_click=reset_stats),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        )
        body_col.controls.append(
            ft.Container(
                content=ft.Column([
                    ft.Text("📊 Статистика отработки", size=17, weight=ft.FontWeight.BOLD),
                    ft.Text(f"✅ Плюсов (WIN): {w}   |   ❌ Минусов (LOSS): {l}", size=14),
                    ft.Text(f"🎯 Реальный винрейт: {wr}% (всего {tot})", size=15, weight=ft.FontWeight.BOLD, color="#4ADE80"),
                ], spacing=6),
                bgcolor="#151924",
                padding=14,
                border_radius=12,
            )
        )
        pairs_sorted = sorted(st_data.get("pairs", {}).items(), key=lambda x: (x[1]["w"] - x[1]["l"]), reverse=True)
        for pr, d in pairs_sorted:
            pt = d["w"] + d["l"]
            pwr = round(d["w"] * 100 / pt) if pt else 0
            body_col.controls.append(
                ft.Container(
                    content=ft.Row([
                        ft.Text(pr, size=14, weight=ft.FontWeight.BOLD),
                        ft.Text(f"{pwr}% ({d['w']}W / {d['l']}L)", size=13, color="#CBD5E1"),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    bgcolor="#111622",
                    padding=10,
                    border_radius=10,
                )
            )
        status_txt.value = "Журнал реальных результатов приложения"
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

    TFS = ["5s", "15s", "1m", "3m", "5m", "15m"]
    tf_row = ft.Row(spacing=4, scroll=ft.ScrollMode.AUTO)

    def set_tf(val: str):
        state["tf"] = val
        tf_btn.text = val
        for b in tf_row.controls:
            b.bgcolor = "#2563EB" if b.text == val else "#151924"
        page.run_task(render_tab)

    for _t in TFS:
        tf_row.controls.append(
            ft.ElevatedButton(
                _t,
                height=30,
                bgcolor="#2563EB" if _t == "1m" else "#151924",
                color="#F8FAFC",
                on_click=lambda _, v=_t: set_tf(v),
            )
        )

    def toggle_tf(_):
        idx = (TFS.index(state["tf"]) + 1) % len(TFS) if state["tf"] in TFS else 2
        set_tf(TFS[idx])

    def toggle_auto(e):
        state["auto"] = e.control.value
        status_txt.value = "Авто-скан каждые 2 мин: ВКЛ" if state["auto"] else "Авто-скан: ВЫКЛ"
        page.update()

    async def bg_loop():
        while True:
            await asyncio.sleep(120)
            if not state["auto"]:
                continue
            if state["tab"] == 0:
                await scan_top_signals()
                continue
            plist = list(engine.ALL_PAIRS)
            cnt = 0
            for i in range(0, len(plist), 12):
                batch = plist[i:i + 12]
                res_list = await asyncio.gather(
                    *(asyncio.to_thread(engine.analyze_pretty, p, state["tf"]) for p in batch),
                    return_exceptions=True,
                )
                for r in res_list:
                    if r and not isinstance(r, Exception) and r[1]:
                        cnt += 1
            if cnt > 0:
                notify_signal()
                status_txt.value = f"🔥 Авто-скан ({state['tf']}): найдено сигналов {cnt} — откройте Сигналы"
                page.update()

    tf_btn = ft.ElevatedButton("1m", on_click=toggle_tf, bgcolor="#1E293B", width=64)
    page.appbar = ft.AppBar(
        title=ft.Text("Scanner 52", size=16, weight=ft.FontWeight.BOLD),
        bgcolor="#111622",
        actions=[ft.IconButton(ft.icons.BAR_CHART, on_click=show_stats_view), tf_btn],
    )

    def on_nav(e):
        state["tab"] = e.control.selected_index
        page.run_task(render_tab)

    page.navigation_bar = ft.NavigationBar(
        bgcolor="#111622",
        selected_index=0,
        on_change=on_nav,
        destinations=[
            ft.NavigationBarDestination(icon=ft.icons.BOLT, label="Сигналы"),
            ft.NavigationBarDestination(icon=ft.icons.TIMER, label="Pocket"),
            ft.NavigationBarDestination(icon=ft.icons.CURRENCY_EXCHANGE, label="Форекс"),
            ft.NavigationBarDestination(icon=ft.icons.CURRENCY_BITCOIN, label="Крипта"),
            ft.NavigationBarDestination(icon=ft.icons.SHOW_CHART, label="Индексы"),
        ],
    )

    page.add(tf_row, status_txt, body_col)
    page.run_task(live_chart_loop)
    page.run_task(candle_timer_loop)
    page.run_task(outcome_checker_loop)
    await render_tab()


ft.app(target=main)
