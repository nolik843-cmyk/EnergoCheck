from __future__ import annotations

import json
import urllib.error
import urllib.request
import webbrowser
from datetime import date
from http.cookiejar import CookieJar
import tkinter as tk
from tkinter import messagebox, ttk


class ApiError(Exception):
    pass


class DesktopApi:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.cookies = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies)
        )
        self.csrf_token = ""

    def _request(self, path: str, *, method: str = "GET", payload: dict | None = None):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if method != "GET" and self.csrf_token:
            headers["X-CSRFToken"] = self.csrf_token

        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with self.opener.open(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                payload = json.loads(error.read().decode("utf-8"))
                message = payload.get("error", f"HTTP {error.code}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                message = f"Ошибка сервера: HTTP {error.code}"
            raise ApiError(message) from error
        except urllib.error.URLError as error:
            raise ApiError(
                "Не удалось подключиться к серверу EnergoCheck. "
                "Проверьте, что Docker запущен и адрес сервера указан верно."
            ) from error

    def refresh_csrf(self):
        payload = self._request("/desktop-api/csrf/")
        self.csrf_token = payload["csrfToken"]

    def login(self, username: str, password: str):
        self.refresh_csrf()
        result = self._request(
            "/desktop-api/login/",
            method="POST",
            payload={"username": username, "password": password},
        )
        # Django rotates the CSRF secret after login.
        self.refresh_csrf()
        return result

    def logout(self):
        if not self.csrf_token:
            self.refresh_csrf()
        return self._request("/desktop-api/logout/", method="POST", payload={})

    def dashboard(self):
        return self._request("/desktop-api/dashboard/")

    def submit_reading(self, meter_id: int, reading_date: str, value: str):
        return self._request(
            "/desktop-api/readings/",
            method="POST",
            payload={
                "meter_id": meter_id,
                "reading_date": reading_date,
                "value": value,
            },
        )


class EnergoCheckDesktop(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("EnergoCheck — desktop-клиент")
        self.geometry("1100x740")
        self.minsize(850, 600)

        self.server_var = tk.StringVar(value="http://127.0.0.1:8000")
        self.username_var = tk.StringVar()
        self.password_var = tk.StringVar()
        self.status_var = tk.StringVar(value="")
        self.api: DesktopApi | None = None
        self.dashboard_data: dict = {}

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.configure(background="#f8f9fa")
        self.option_add("*Font", "Segoe UI 11")
        self.setup_styles()
        self.show_login()

    def setup_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 11), background="#f8f9fa", foreground="#212529")
        style.configure("TFrame", background="#f8f9fa")
        style.configure("Card.TFrame", background="#ffffff")
        style.configure("Card.TLabel", background="#ffffff", foreground="#212529")
        style.configure("Muted.Card.TLabel", background="#ffffff", foreground="#6c757d")
        style.configure("Error.Card.TLabel", background="#ffffff", foreground="#b02a37")
        style.configure("Card.TCheckbutton", background="#ffffff", foreground="#212529")
        style.map("Card.TCheckbutton", background=[("active", "#ffffff")])
        style.configure("TButton", padding=(14, 9), background="#ffffff", foreground="#212529")
        style.map("TButton", background=[("active", "#e9ecef")])
        style.configure("Primary.TButton", background="#0d6efd", foreground="#ffffff", borderwidth=0, padding=(18, 12))
        style.map("Primary.TButton", background=[("pressed", "#0a58ca"), ("active", "#0b5ed7")], foreground=[("disabled", "#dce8ff"), ("!disabled", "#ffffff")])
        style.configure("TEntry", padding=9, fieldbackground="#ffffff", bordercolor="#ced4da")
        style.configure("TCombobox", padding=7)
        style.configure("TLabelframe", background="#ffffff", bordercolor="#dee2e6", padding=12)
        style.configure("TLabelframe.Label", background="#f8f9fa", foreground="#495057", font=("Segoe UI", 11, "bold"))
        style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff", rowheight=36, borderwidth=0)
        style.configure("Treeview.Heading", background="#212529", foreground="#ffffff", padding=9, font=("Segoe UI", 10, "bold"))
        style.map("Treeview.Heading", background=[("active", "#343a40")])
        style.map("Treeview", background=[("selected", "#cfe2ff")], foreground=[("selected", "#084298")])
        style.configure("TNotebook", background="#f8f9fa", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(22, 10))
        style.map("TNotebook.Tab", background=[("selected", "#ffffff")], foreground=[("selected", "#0d6efd")])

    def bind_editing(self, entry, *, secret=False):
        # Windows virtual key codes work with both Cyrillic and Latin layouts.
        def shortcut(event):
            key = event.keysym.lower()
            code = event.keycode
            action = {"a": "select", "v": "paste", "c": "copy", "x": "cut",
                      "ф": "select", "м": "paste", "с": "copy", "ч": "cut"}.get(key)
            if self.tk.call("tk", "windowingsystem") == "win32":
                action = {65: "select", 86: "paste", 67: "copy", 88: "cut"}.get(code, action)
            if action == "select":
                entry.selection_range(0, "end")
                entry.icursor("end")
            elif action == "paste":
                entry.event_generate("<<Paste>>")
            elif action in ("copy", "cut"):
                if not secret:
                    entry.event_generate("<<Copy>>" if action == "copy" else "<<Cut>>")
            else:
                return None
            return "break"

        entry.bind("<Control-KeyPress>", shortcut)
        entry.bind("<Shift-Insert>", lambda _event: (entry.event_generate("<<Paste>>"), "break")[1])
        menu = tk.Menu(entry, tearoff=False)
        menu.add_command(label="Вставить", command=lambda: entry.event_generate("<<Paste>>"))
        if not secret:
            menu.add_command(label="Копировать", command=lambda: entry.event_generate("<<Copy>>"))
        menu.add_command(label="Выделить всё", command=lambda: entry.selection_range(0, "end"))
        entry.bind("<Button-3>", lambda event: menu.tk_popup(event.x_root, event.y_root))

    def clear(self):
        for widget in self.winfo_children():
            widget.destroy()

    def show_login(self):
        self.clear()
        shell = tk.Frame(self, bg="#f8f9fa")
        shell.grid(row=0, column=0, sticky="nsew")
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(1, weight=1)

        nav = tk.Frame(shell, bg="#212529", height=62)
        nav.grid(row=0, column=0, sticky="ew")
        nav.grid_propagate(False)
        tk.Label(nav, text="EnergoCheck", bg="#212529", fg="white",
                 font=("Segoe UI", 17, "bold")).pack(side="left", padx=30, pady=14)
        tk.Label(nav, text="Учёт электроэнергии  /  Desktop", bg="#212529",
                 fg="#ced4da", font=("Segoe UI", 10)).pack(side="right", padx=30)

        body = tk.Frame(shell, bg="#f8f9fa")
        body.grid(row=1, column=0, sticky="nsew")
        card = tk.Frame(body, bg="#ffffff", highlightbackground="#dee2e6", highlightthickness=1)
        card.place(relx=0.5, rely=0.48, anchor="center", width=470)
        frame = ttk.Frame(card, style="Card.TFrame", padding=(32, 27))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Вход в систему", style="Card.TLabel",
                  font=("Segoe UI", 23, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Кабинет потребителя и панель сотрудника",
                  style="Muted.Card.TLabel", wraplength=400).pack(anchor="w", pady=(5, 23))

        def field(label, variable, *, secret=False):
            ttk.Label(frame, text=label, style="Card.TLabel").pack(anchor="w", pady=(0, 5))
            entry = ttk.Entry(frame, textvariable=variable, show="•" if secret else "")
            entry.pack(fill="x", pady=(0, 13))
            self.bind_editing(entry, secret=secret)
            return entry

        username = field("Логин", self.username_var)
        password = field("Пароль", self.password_var, secret=True)
        show_password = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Показывать пароль", variable=show_password,
                        style="Card.TCheckbutton",
                        command=lambda: password.configure(show="" if show_password.get() else "•")).pack(anchor="w")
        ttk.Button(frame, text="Войти", style="Primary.TButton",
                   command=self.do_login).pack(fill="x", pady=(20, 12))
        ttk.Label(frame, textvariable=self.status_var, style="Error.Card.TLabel",
                  wraplength=395).pack(anchor="w", fill="x")
        ttk.Separator(frame).pack(fill="x", pady=15)
        ttk.Label(frame, text="Адрес сервера", style="Muted.Card.TLabel").pack(anchor="w", pady=(0, 5))
        server = ttk.Entry(frame, textvariable=self.server_var)
        server.pack(fill="x")
        self.bind_editing(server)
        username.bind("<Return>", lambda _event: password.focus_set())
        password.bind("<Return>", lambda _event: self.do_login())
        username.focus_set()
        tk.Label(shell, text="EnergoCheck  •  Единая информационная система",
                 bg="#f8f9fa", fg="#6c757d", font=("Segoe UI", 10)).grid(row=2, column=0, pady=15)

    def do_login(self):
        if not self.username_var.get().strip() or not self.password_var.get():
            self.status_var.set("Введите логин и пароль.")
            return
        self.status_var.set("Подключение...")
        self.update_idletasks()
        try:
            self.api = DesktopApi(self.server_var.get().strip())
            self.api.login(self.username_var.get().strip(), self.password_var.get())
            self.password_var.set("")
            self.status_var.set("")
            self.show_dashboard()
        except ApiError as error:
            self.status_var.set(str(error))
            messagebox.showerror("EnergoCheck", str(error))

    def show_dashboard(self):
        if self.api is None:
            return
        try:
            self.dashboard_data = self.api.dashboard()
        except ApiError as error:
            messagebox.showerror("EnergoCheck", str(error))
            self.show_login()
            return

        self.clear()
        role = self.dashboard_data.get("role")
        if role == "CONSUMER":
            self.show_consumer_dashboard()
        elif role == "EMPLOYEE":
            self.show_employee_dashboard()
        else:
            messagebox.showerror("EnergoCheck", "Неизвестная роль пользователя.")
            self.show_login()

    def header(self, parent, title: str, subtitle: str):
        nav = tk.Frame(parent, bg="#212529")
        nav.pack(fill="x", pady=(0, 22))
        tk.Label(nav, text="EnergoCheck", bg="#212529", fg="white", font=("Segoe UI", 16, "bold")).pack(side="left", padx=18, pady=14)
        tk.Label(nav, text="Desktop  •  Общая база данных", bg="#212529", fg="#ced4da").pack(side="right", padx=18)
        top = ttk.Frame(parent)
        top.pack(fill="x", pady=(0, 18))
        left = ttk.Frame(top)
        left.pack(side="left", fill="x", expand=True)
        ttk.Label(left, text=title, font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ttk.Label(left, text=subtitle).pack(anchor="w")

        ttk.Button(top, text="Обновить", command=self.show_dashboard).pack(
            side="right", padx=4
        )
        ttk.Button(top, text="Открыть web-клиент", command=self.open_web).pack(
            side="right", padx=4
        )
        ttk.Button(top, text="Выйти", command=self.do_logout).pack(
            side="right", padx=4
        )

    def show_consumer_dashboard(self):
        data = self.dashboard_data
        consumer = data["consumer"]

        root = ttk.Frame(self, padding=24)
        root.grid(row=0, column=0, sticky="nsew")
        self.header(
            root,
            "Кабинет потребителя",
            f'{consumer["full_name"]} · Лицевой счёт {consumer["account_number"]}',
        )

        info = ttk.LabelFrame(root, text="Данные потребителя", padding=14)
        info.pack(fill="x", pady=(0, 14))
        ttk.Label(
            info,
            text=(
                f'Адрес: {consumer["address"]}\n'
                f'Договор: {consumer["contract_number"]}\n'
                f'Телефон: {consumer["phone"] or "не указан"}'
            ),
        ).pack(anchor="w")

        actions = ttk.Frame(root)
        actions.pack(fill="x", pady=(0, 14))
        ttk.Button(
            actions,
            text="Передать показание",
            style="Primary.TButton",
            command=self.open_reading_dialog,
        ).pack(side="left")

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True)

        invoice_tab = ttk.Frame(notebook, padding=8)
        reading_tab = ttk.Frame(notebook, padding=8)
        notebook.add(invoice_tab, text="Счета")
        notebook.add(reading_tab, text="Показания")

        invoice_tree = ttk.Treeview(
            invoice_tab,
            columns=("period", "amount", "status", "due"),
            show="headings",
        )
        for key, title, width in (
            ("period", "Период", 130),
            ("amount", "Сумма, ₽", 130),
            ("status", "Статус", 180),
            ("due", "Оплатить до", 140),
        ):
            invoice_tree.heading(key, text=title)
            invoice_tree.column(key, width=width, anchor="center")
        for invoice in data.get("invoices", []):
            invoice_tree.insert(
                "",
                "end",
                values=(
                    invoice["period"],
                    invoice["amount"],
                    invoice["status"],
                    invoice["due_date"],
                ),
            )
        invoice_tree.pack(fill="both", expand=True)

        reading_tree = ttk.Treeview(
            reading_tab,
            columns=("date", "meter", "value", "status"),
            show="headings",
        )
        for key, title, width in (
            ("date", "Дата", 140),
            ("meter", "Прибор", 150),
            ("value", "Показание, кВт·ч", 180),
            ("status", "Статус", 180),
        ):
            reading_tree.heading(key, text=title)
            reading_tree.column(key, width=width, anchor="center")
        for reading in data.get("readings", []):
            reading_tree.insert(
                "",
                "end",
                values=(
                    reading["date"],
                    reading["meter"],
                    reading["value"],
                    reading["status"],
                ),
            )
        reading_tree.pack(fill="both", expand=True)

    def show_employee_dashboard(self):
        employee = self.dashboard_data["employee"]
        root = ttk.Frame(self, padding=24)
        root.grid(row=0, column=0, sticky="nsew")
        self.header(
            root,
            "Панель сотрудника",
            f'Пользователь: {employee["username"]}',
        )

        cards = ttk.Frame(root)
        cards.pack(fill="x", pady=20)
        values = (
            ("Активные потребители", employee["active_consumers"]),
            ("Показания на проверке", employee["pending_readings"]),
            ("Неоплаченные счета", employee["unpaid_invoices"]),
        )
        for index, (title, value) in enumerate(values):
            card = ttk.LabelFrame(cards, text=title, padding=20)
            card.grid(row=0, column=index, padx=8, sticky="nsew")
            cards.columnconfigure(index, weight=1)
            ttk.Label(card, text=str(value), font=("Segoe UI", 24, "bold")).pack()

        ttk.Label(
            root,
            text=(
                "Desktop-клиент использует тот же Django backend и ту же PostgreSQL, "
                "что и web-клиент. Полные операции сотрудника доступны в web-интерфейсе."
            ),
            wraplength=800,
        ).pack(anchor="w", pady=20)

    def open_reading_dialog(self):
        meters = self.dashboard_data.get("meters", [])
        if not meters:
            messagebox.showwarning(
                "EnergoCheck",
                "У потребителя нет активного прибора учёта.",
            )
            return

        dialog = tk.Toplevel(self)
        dialog.title("Передать показание")
        dialog.geometry("570x340")
        dialog.transient(self)
        dialog.grab_set()

        frame = ttk.Frame(dialog, padding=20)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        meter_values = [
            f'{meter["serial_number"]} — {meter["model_name"] or "без модели"}'
            for meter in meters
        ]
        meter_var = tk.StringVar(value=meter_values[0])
        date_var = tk.StringVar(value=date.today().isoformat())
        value_var = tk.StringVar()

        ttk.Label(frame, text="Прибор").grid(row=0, column=0, sticky="w", pady=8)
        combo = ttk.Combobox(
            frame,
            textvariable=meter_var,
            values=meter_values,
            state="readonly",
        )
        combo.grid(row=0, column=1, sticky="ew", pady=8)

        ttk.Label(frame, text="Дата (ГГГГ-ММ-ДД)").grid(
            row=1, column=0, sticky="w", pady=8
        )
        date_entry = ttk.Entry(frame, textvariable=date_var)
        date_entry.grid(row=1, column=1, sticky="ew", pady=8)
        self.bind_editing(date_entry)

        ttk.Label(frame, text="Показание, кВт·ч").grid(
            row=2, column=0, sticky="w", pady=8
        )
        value_entry = ttk.Entry(frame, textvariable=value_var)
        value_entry.grid(row=2, column=1, sticky="ew", pady=8)
        self.bind_editing(value_entry)

        def submit():
            if self.api is None:
                return
            try:
                index = meter_values.index(meter_var.get())
                result = self.api.submit_reading(
                    meters[index]["id"],
                    date_var.get().strip(),
                    value_var.get().strip(),
                )
            except (ApiError, ValueError) as error:
                messagebox.showerror("EnergoCheck", str(error), parent=dialog)
                return

            reading = result["reading"]
            messagebox.showinfo(
                "EnergoCheck",
                f'Показание принято. Статус: {reading["status"]}.',
                parent=dialog,
            )
            dialog.destroy()
            self.show_dashboard()

        ttk.Button(frame, text="Передать", style="Primary.TButton", command=submit).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(20, 0)
        )

    def open_web(self):
        base_url = self.api.base_url if self.api else self.server_var.get().rstrip("/")
        webbrowser.open(f"{base_url}/")

    def do_logout(self):
        if self.api is not None:
            try:
                self.api.logout()
            except ApiError:
                pass
        self.api = None
        self.password_var.set("")
        self.status_var.set("")
        self.show_login()


if __name__ == "__main__":
    EnergoCheckDesktop().mainloop()
