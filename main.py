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
        "auto": False,
        "po_mode": "REAL",
        "ssid": await page.client_storage.get_async("po_ssid") or "",
        "seen": set(),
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

    async def open_asset(pair: str):
        status_txt.value = f"Загрузка графика {pair} ({state['tf']})..."
        page.update()
        bundle = await asyncio.to_thread(engine.get_chart_bundle, pair, state["tf"])
        body_col.controls.clear()
        body_col.controls.append(
            ft.Row([
                ft.ElevatedButton("← Назад", on_click=lambda _: page.run_task(render_tab)),
                ft.ElevatedButton("↻ Обновить график", bgcolor="#1E293B", on_click=lambda _: page.run_task(open_asset, pair)),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        )
        if not bundle:
            body_col.controls.append(ft.Text(f"Нет данных по {pair}", color="#EF4444"))
        else:
            body_col.controls.append(make_card(f"{pair} ({state['tf']})", bundle["text"], bundle["sig"], bundle))
        status_txt.value = f"Открыт актив: {pair}"
        page.update()

    async def scan_top_signals():
        body_col.controls.clear()
        status_txt.value = f"Сканирую 52 актива ({state['tf']})..."
        page.update()
        plist = list(engine.ALL_PAIRS)
        found = 0
        for i in range(0, len(plist), 12):
            batch = plist[i:i + 12]
            res_list = await asyncio.gather(
                *(asyncio.to_thread(engine.analyze_pretty, p, state["tf"]) for p in batch),
                return_exceptions=True,
            )
            for p, r in zip(batch, res_list):
                if r and not isinstance(r, Exception):
                    txt, sig = r
                    if sig:
                        found += 1
                        btn = ft.TextButton(
                            f"Открыть график {p} →",
                            on_click=lambda _, pair=p: page.run_task(open_asset, pair),
                        )
                        card = make_card(f"#{found} {p} ({state['tf']})", txt, sig)
                        card.content.controls.append(btn)
                        body_col.controls.append(card)
        if found == 0:
            body_col.controls.append(
                ft.Text("Сильных сигналов сейчас нет. Включите Авто-скан сверху.", color="#94A3B8")
            )
        else:
            notify_signal()
        status_txt.value = f"Найдено сигналов: {found}"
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

    async def render_tab():
        t = state["tab"]
        if t == 0:
            await scan_top_signals()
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
    auto_sw = ft.Switch(label="Авто", value=False, on_change=toggle_auto)

    page.appbar = ft.AppBar(
        title=ft.Text("Scanner 52", size=16, weight=ft.FontWeight.BOLD),
        bgcolor="#111622",
        actions=[tf_btn, auto_sw],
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
    page.run_task(bg_loop)
    await render_tab()


ft.app(target=main)
