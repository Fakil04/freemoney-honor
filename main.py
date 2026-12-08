import os
import sqlite3
import json
import urllib.request
from datetime import datetime
import flet as ft

EXPENSE_CATS = {
    "Продукты": 650.0, "Жилье и коммуналка": 250.0, "Транспорт": 120.0,
    "Кафе и доставка": 180.0, "Здоровье и аптека": 100.0, "Одежда и обувь": 150.0,
    "Связь и интернет": 60.0, "Развлечения и хобби": 120.0, "Дом и быт": 100.0,
    "Подарки": 80.0, "Прочее": 90.0
}
INCOME_CATS = ["Зарплата", "Аванс", "Подработка / Премия", "Кэшбэк / Возврат", "Прочее"]
METHODS = ["Карта", "Наличные", "ЕРИП", "Перевод"]


def get_db():
    base = (
        os.environ.get("FLET_APP_STORAGE_DATA")
        or os.environ.get("LOCALAPPDATA")
        or os.path.abspath(".")
    )
    folder = os.path.join(base, "FreeMoneyFlet")
    os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(os.path.join(folder, "freemoney.db"), check_same_thread=False)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS operations ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, tx_type TEXT, "
        "category TEXT, amount REAL, method TEXT, comment TEXT, synced INTEGER DEFAULT 0)"
    )
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT OR IGNORE INTO settings VALUES ('server_url', 'http://192.168.91.141:5000')")
    conn.commit()
    return conn


def main(page: ft.Page):
    page.title = "Свободные деньги (BYN)"
    page.theme_mode = ft.ThemeMode.DARK
    page.bgcolor = "#0f172a"
    page.padding = 14
    page.scroll = ft.ScrollMode.AUTO

    conn = get_db()
    cur_month = datetime.now().strftime("%Y-%m")

    lbl_inc = ft.Text("0.00 BYN", size=18, weight=ft.FontWeight.BOLD)
    lbl_exp = ft.Text("0.00 BYN", size=18, weight=ft.FontWeight.BOLD)
    lbl_free = ft.Text("0.00 BYN", size=22, weight=ft.FontWeight.BOLD, color="#34d399")
    lbl_tot = ft.Text("0.00 BYN", size=18, weight=ft.FontWeight.BOLD)

    server_input = ft.TextField(
        label="Адрес ПК дома (для синхронизации)",
        value=conn.execute("SELECT value FROM settings WHERE key='server_url'").fetchone()[0],
        height=45, text_size=13
    )

    type_dd = ft.Dropdown(
        label="Тип", value="Расход", width=120,
        options=[ft.dropdown.Option("Расход"), ft.dropdown.Option("Доход")]
    )
    cat_dd = ft.Dropdown(
        label="Категория", value="Продукты", expand=True,
        options=[ft.dropdown.Option(c) for c in EXPENSE_CATS.keys()]
    )

    def on_type_change(e):
        items = list(EXPENSE_CATS.keys()) if type_dd.value == "Расход" else INCOME_CATS
        cat_dd.options = [ft.dropdown.Option(c) for c in items]
        cat_dd.value = items[0]
        page.update()

    type_dd.on_change = on_type_change

    amt_field = ft.TextField(label="Сумма (BYN)", keyboard_type=ft.KeyboardType.NUMBER, width=130)
    method_dd = ft.Dropdown(
        label="Оплата", value="Карта", width=130,
        options=[ft.dropdown.Option(m) for m in METHODS]
    )
    note_field = ft.TextField(label="Комментарий", expand=True)
    ops_col = ft.Column(spacing=6)

    def refresh():
        rows = conn.execute(
            "SELECT id, date, tx_type, category, amount, method, comment, synced "
            "FROM operations WHERE date LIKE ? ORDER BY date DESC, id DESC",
            (f"{cur_month}%",)
        ).fetchall()

        inc = sum(r[4] for r in rows if r[2] == "Доход")
        exp = sum(r[4] for r in rows if r[2] == "Расход")
        tot = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN tx_type='Доход' THEN amount ELSE -amount END), 0) FROM operations"
        ).fetchone()[0]

        free = inc - exp
        lbl_inc.value = f"{inc:.2f} BYN"
        lbl_exp.value = f"{exp:.2f} BYN"
        lbl_free.value = f"{free:.2f} BYN"
        lbl_free.color = "#f87171" if free < 0 else "#34d399"
        lbl_tot.value = f"{tot:.2f} BYN"

        ops_col.controls.clear()
        for r in rows:
            is_inc = r[2] == "Доход"
            sign = "+" if is_inc else "−"
            clr = "#34d399" if is_inc else "#f87171"
            sync_mark = "✓" if r[7] == 1 else "⏳"

            def make_del(op_id):
                def _del(e):
                    conn.execute("DELETE FROM operations WHERE id=?", (op_id,))
                    conn.commit()
                    refresh()
                return _del

            ops_col.controls.append(
                ft.Container(
                    bgcolor="#1e293b", padding=10, border_radius=8,
                    content=ft.Row([
                        ft.Column([
                            ft.Text(f"{r[3]} ({r[1]}) {sync_mark}", weight=ft.FontWeight.BOLD, size=13),
                            ft.Text(f"{r[5]} {('• ' + r[6]) if r[6] else ''}", size=11, color="#94a3b8")
                        ], expand=True, spacing=2),
                        ft.Text(f"{sign}{r[4]:.2f} BYN", color=clr, weight=ft.FontWeight.BOLD, size=14),
                        ft.IconButton(ft.Icons.DELETE_OUTLINE, icon_color="#f87171", on_click=make_del(r[0]))
                    ])
                )
            )
        page.update()

    def add_op(e):
        try:
            val = round(float((amt_field.value or "").replace(",", ".")), 2)
            if val <= 0:
                raise ValueError
        except ValueError:
            page.snack_bar = ft.SnackBar(ft.Text("Введите корректную сумму!"))
            page.snack_bar.open = True
            page.update()
            return

        today = datetime.now().strftime("%Y-%m-%d")
        conn.execute(
            "INSERT INTO operations (date, tx_type, category, amount, method, comment, synced) "
            "VALUES (?, ?, ?, ?, ?, ?, 0)",
            (today, type_dd.value, cat_dd.value, val, method_dd.value, (note_field.value or "").strip())
        )
        conn.commit()
        amt_field.value = ""
        note_field.value = ""
        refresh()

    def sync_with_pc(e):
        url = server_input.value.strip().rstrip("/")
        conn.execute("INSERT OR REPLACE INTO settings VALUES ('server_url', ?)", (url,))
        conn.commit()
        unsynced = conn.execute("SELECT id, date, tx_type, category, amount, method, comment FROM operations WHERE synced = 0").fetchall()
        payload = json.dumps({"items": [{"date": r[1], "tx_type": r[2], "category": r[3], "amount": r[4], "method": r[5], "comment": r[6]} for r in unsynced]}).encode("utf-8")
        try:
            req = urllib.request.Request(f"{url}/api/sync", data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=4) as resp:
                if resp.status == 200:
                    conn.executemany("UPDATE operations SET synced = 1 WHERE id = ?", [(r[0],) for r in unsynced])
                    conn.commit()
                    refresh()
                    server_input.helper_text = f"Успешно! Отправлено записей: {len(unsynced)}"
        except Exception as ex:
            server_input.helper_text = f"Ошибка связи: {ex}"
        page.update()

    def kpi_box(title, val_ctrl, bg="#1e293b"):
        return ft.Container(
            bgcolor=bg, padding=12, border_radius=10, expand=True,
            content=ft.Column([ft.Text(title, size=10, color="#cbd5e1", weight=ft.FontWeight.BOLD), val_ctrl], spacing=4)
        )

    page.add(
        ft.Row([kpi_box("СВОБОДНЫЕ ДЕНЬГИ", lbl_free, "#065f46"), kpi_box("ВСЕГО НАКОПЛЕНО", lbl_tot)]),
        ft.Row([kpi_box("ПОСТУПИЛО", lbl_inc), kpi_box("ПОТРАЧЕНО", lbl_exp)]),
        ft.Container(
            bgcolor="#18222f", padding=12, border_radius=10,
            content=ft.Column([
                ft.Text("Новая запись", color="#34d399", weight=ft.FontWeight.BOLD),
                ft.Row([type_dd, cat_dd]),
                ft.Row([amt_field, method_dd]),
                note_field,
                ft.Button(
                    "+ Добавить запись", bgcolor="#10b981", color="white",
                    width=400, height=42, on_click=add_op
                )
            ], spacing=8)
        ),
        ft.Container(
            bgcolor="#18222f", padding=12, border_radius=10,
            content=ft.Column([
                server_input,
                ft.Button(
                    "Синхронизировать с ПК (вечером дома)", bgcolor="#2563eb", color="white",
                    width=400, height=40, on_click=sync_with_pc
                )
            ], spacing=8)
        ),
        ft.Text(f"Операции за {cur_month} (✓ — на ПК, ⏳ — ждет синхронизации):", color="#34d399", weight=ft.FontWeight.BOLD),
        ops_col
    )
    refresh()


ft.run(main)

