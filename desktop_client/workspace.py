"""Native Tk desktop workspace for the existing Django forms and documents."""
from __future__ import annotations

import base64
import io
import queue
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

if __package__:
    from .workspace_protocol import Node, clean_text, fetch_page, form_errors, form_request, local_url, normalize_number_fields, parse_document
else:
    from workspace_protocol import Node, clean_text, fetch_page, form_errors, form_request, local_url, normalize_number_fields, parse_document

BG = "#f8f9fa"
WHITE = "#ffffff"
DARK = "#212529"
BLUE = "#0d6efd"
MUTED = "#6c757d"
SKIP = {"head", "script", "style", "nav", "template", "noscript", "svg", "meta", "link"}
INLINE = {"span", "strong", "b", "em", "i", "small", "code", "u"}


class Workspace(ttk.Frame):
    def __init__(self, app, api, role):
        super().__init__(app)
        self.app = app
        self.api = api
        self.base = api.base_url
        self.role = role
        self.current = self.base + "/"
        self.history = []
        self.pending = False
        self.results = queue.Queue()
        self.status = tk.StringVar(value="Подключение к серверу…")

        nav = tk.Frame(self, bg=DARK, height=60)
        nav.pack(fill="x")
        tk.Label(nav, text="EnergoCheck", bg=DARK, fg=WHITE,
                 font=("Segoe UI", 18, "bold")).pack(side="left", padx=24, pady=14)
        role_name = "Сотрудник" if role == "EMPLOYEE" else "Потребитель"
        tk.Label(nav, text=f"Desktop  •  {role_name}", bg=DARK, fg="#ced4da").pack(side="right", padx=24)

        shell = ttk.Frame(self)
        shell.pack(fill="both", expand=True)
        sidebar = tk.Frame(shell, bg=WHITE, width=220, highlightbackground="#dee2e6", highlightthickness=1)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Label(sidebar, text="РАЗДЕЛЫ", bg=WHITE, fg=MUTED,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(20, 10))
        self.menu = tk.Frame(sidebar, bg=WHITE)
        self.menu.pack(fill="x", padx=10)
        ttk.Button(sidebar, text="Выйти", command=self.logout).pack(side="bottom", fill="x", padx=12, pady=14)
        tk.Label(sidebar, text="Общая база данных", bg=WHITE, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="bottom", pady=6)

        main = ttk.Frame(shell, padding=(14, 12))
        main.pack(side="left", fill="both", expand=True)
        tools = ttk.Frame(main)
        tools.pack(fill="x", pady=(0, 10))
        ttk.Button(tools, text="← Назад", command=self.back).pack(side="left")
        ttk.Button(tools, text="Обновить", command=lambda: self.navigate(self.current, remember=False)).pack(side="left", padx=6)
        ttk.Label(tools, textvariable=self.status, foreground=MUTED).pack(side="right")

        self.canvas = tk.Canvas(main, bg=BG, highlightthickness=0)
        vertical = ttk.Scrollbar(main, orient="vertical", command=self.canvas.yview)
        horizontal = ttk.Scrollbar(main, orient="horizontal", command=self.canvas.xview)
        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.content = ttk.Frame(self.canvas, padding=(4, 4, 12, 14))
        self.window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", self.resize_scroll)
        self.canvas.bind("<Configure>", self.resize_scroll)
        self.bind("<Destroy>", self.on_destroy, add="+")
        self.canvas.bind_all("<MouseWheel>", self.wheel, add="+")
        self.poll_id = self.after(60, self.poll)

    def resize_scroll(self, _event=None):
        width = max(self.canvas.winfo_width(), self.content.winfo_reqwidth())
        self.canvas.itemconfigure(self.window, width=width)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def wheel(self, event):
        try:
            widget = self.winfo_containing(event.x_root, event.y_root)
            if widget and str(widget).startswith(str(self.content)):
                if widget.winfo_class() not in ("Text", "TCombobox"):
                    self.canvas.yview_scroll(-int(event.delta / 120), "units")
        except tk.TclError:
            pass

    def on_destroy(self, event):
        if event.widget is self:
            try:
                self.after_cancel(self.poll_id)
                self.canvas.unbind_all("<MouseWheel>")
            except tk.TclError:
                pass

    def logout(self):
        if not self.pending:
            self.app.do_logout()

    def back(self):
        if self.history and not self.pending:
            target = self.history.pop()
            self.navigate(target, remember=False)

    def navigate(self, target, *, remember=True):
        if self.pending:
            return
        try:
            url = local_url(self.base, self.current, target)
        except ValueError as error:
            messagebox.showerror("EnergoCheck", str(error))
            return
        self.run(urllib.request.Request(url), remember)

    def run(self, request, remember=True):
        if self.pending:
            return
        self.pending = True
        self.status.set("Запрос к серверу…")
        def worker():
            try:
                result = fetch_page(self.api.opener, self.base, request)
                self.results.put((result, remember, None))
            except Exception as error:
                self.results.put((None, remember, str(error)))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            result, remember, error = self.results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(60, self.poll)
            return
        self.pending = False
        self.status.set("Подключено")
        if error:
            self.status.set("Ошибка запроса")
            messagebox.showerror("EnergoCheck", error)
        elif result is not None:
            try:
                self.display(result, remember)
            except Exception as error:
                self.status.set("Ошибка отображения")
                messagebox.showerror("EnergoCheck", str(error))
        try:
            if self.winfo_exists():
                self.poll_id = self.after(60, self.poll)
        except tk.TclError:
            pass

    def display(self, page, remember):
        path = urllib.parse.urlsplit(page.url).path
        if path == "/accounts/login/":
            self.app.session_expired()
            return
        if page.content_type.startswith("image/"):
            self.show_image(page.data, "Фотография")
            return
        if page.content_type != "text/html":
            suffix = ".pdf" if page.content_type == "application/pdf" else ".csv" if page.content_type in ("text/csv", "application/csv") else ".bin"
            name = filedialog.asksaveasfilename(
                parent=self, title="Сохранить документ", defaultextension=suffix,
                initialfile="EnergoCheck" + suffix,
                filetypes=[("Документ", "*" + suffix), ("Все файлы", "*.*")],
            )
            if name:
                Path(name).write_bytes(page.data)
                self.status.set("Документ сохранён")
            return

        document = parse_document(page.data.decode("utf-8", errors="replace"))
        body = document.find("body") or document
        nav = body.find("nav")
        if remember and page.url != self.current:
            self.history.append(self.current)
        self.current = page.url
        self.status.set("Подключено" if page.status < 400 else f"Ответ сервера: {page.status}")

        for item in self.menu.winfo_children():
            item.destroy()
        if nav:
            for node in nav.walk():
                if node.tag == "a" and "nav-link" in node.attrs.get("class", ""):
                    name = clean_text(node.text())
                    target = node.attrs.get("href", "")
                    if name and target:
                        ttk.Button(self.menu, text=name, command=lambda href=target: self.navigate(href)).pack(fill="x", pady=3)

        for item in self.content.winfo_children():
            item.destroy()
        self.render_children(self.content, body.children)
        self.canvas.yview_moveto(0)
        self.canvas.xview_moveto(0)
        self.resize_scroll()

    def label(self, parent, text, *, size=11, bold=False, color=DARK, wrap=720):
        text = clean_text(text)
        if not text:
            return
        label = tk.Label(parent, text=text, bg=parent.cget("background") if isinstance(parent, tk.Frame) else BG,
                         fg=color, justify="left", anchor="w", wraplength=wrap,
                         font=("Segoe UI", size, "bold" if bold else "normal"))
        label.pack(fill="x", anchor="w", pady=3)

    def render_children(self, parent, children, state=None, wrap=720):
        buffer = []
        def flush():
            if buffer:
                self.label(parent, "".join(buffer), wrap=wrap)
                buffer.clear()
        for child in children:
            if isinstance(child, str):
                buffer.append(child)
            elif child.tag in INLINE and not any(n.tag in {"a", "img", "input", "button"} for n in child.walk()):
                buffer.append(child.text())
            else:
                flush()
                self.render_node(parent, child, state, wrap)
        flush()

    def render_node(self, parent, node, state=None, wrap=720):
        tag, attrs = node.tag, node.attrs
        classes = attrs.get("class", "").split()
        if tag in SKIP or "hidden" in attrs or "d-none" in classes:
            return
        if tag == "form":
            if urllib.parse.urlsplit(attrs.get("action", "")).path.rstrip("/") == "/accounts/logout":
                return
            self.render_form(parent, node, wrap)
            return
        # Bootstrap rows are rendered as a real responsive grid in the
        # native client as well.  Previously every column was packed one
        # below another, leaving a large unused area on the right side.
        if "row" in classes:
            self.render_grid_row(parent, node, state, wrap)
            return
        if "d-flex" in classes:
            children = [child for child in node.children if isinstance(child, Node)]
            if children and all(self.is_action(child) for child in children):
                self.render_actions(parent, children, state)
                return
        if tag in ("input", "textarea", "select", "button") and state is not None:
            self.control(parent, node, state)
            return
        if tag == "a":
            target = attrs.get("href", "")
            text = clean_text(node.text()) or next((n.attrs.get("alt", "") for n in node.walk() if n.tag == "img"), "") or "Открыть"
            if target and not target.startswith("#"):
                style = "Primary.TButton" if "btn-primary" in classes or "btn-success" in classes else "TButton"
                button = ttk.Button(parent, text=text, style=style, command=lambda href=target: self.navigate(href))
                if not getattr(parent, "action_row", False):
                    button.pack(anchor="w", fill="x" if wrap < 250 else "none", pady=3)
            return
        if tag == "img":
            source = attrs.get("src", "")
            if source.startswith("data:image/"):
                try:
                    data = base64.b64decode(source.split(",", 1)[1], validate=True)
                    ttk.Button(parent, text=attrs.get("alt", "Показать фото"), command=lambda data=data: self.show_image(data, "Фото OCR")).pack(anchor="w", pady=4)
                except (ValueError, IndexError):
                    self.label(parent, "Не удалось прочитать изображение.")
            elif source:
                ttk.Button(parent, text=attrs.get("alt", "Показать фото"), command=lambda: self.navigate(source)).pack(anchor="w", pady=4)
            return
        if tag == "table":
            self.table(parent, node)
            return
        if tag == "hr":
            ttk.Separator(parent).pack(fill="x", pady=8)
            return
        if tag == "br":
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.label(parent, node.text(), size=24 if tag == "h1" else 15, bold=True, wrap=wrap)
            return
        if tag == "label":
            self.label(parent, node.text(), bold=True, wrap=min(wrap, max(180, self.canvas.winfo_width() - 70)))
            # Some HTML labels contain their checkbox.
            for child in node.children:
                if isinstance(child, Node) and child.tag in ("input", "select", "textarea") and state is not None:
                    self.control(parent, child, state)
            return
        if "card" in classes or "alert" in classes or "errorlist" in classes:
            color = "#ffffff"
            if "alert-danger" in classes or "errorlist" in classes:
                color = "#f8d7da"
            elif "alert-warning" in classes:
                color = "#fff3cd"
            elif "alert-success" in classes:
                color = "#d1e7dd"
            elif "alert-info" in classes:
                color = "#cff4fc"
            panel = tk.Frame(parent, bg=color, highlightbackground="#dee2e6", highlightthickness=1, padx=12, pady=9)
            # Keep cards compact in the native client. Long empty horizontal
            # panels make detail pages harder to scan than the web layout.
            if getattr(parent, "grid_cell", False):
                panel.pack(fill="both", expand=True, pady=6)
            else:
                panel.pack(fill="x", pady=6)
            self.render_children(panel, node.children, state, wrap)
            return
        if tag in ("p", "li", "dt", "dd", "summary") or any(c.startswith("text-") for c in classes):
            if all(isinstance(n, str) or n.tag in INLINE for n in node.children):
                color = MUTED if ("text-muted" in classes or "text-body-secondary" in classes) else DARK
                self.label(parent, node.text(), bold=tag in ("dt", "summary"), color=color, wrap=wrap)
                return
        self.render_children(parent, node.children, state, wrap)

    def table(self, parent, node):
        rows = [n for n in node.walk() if n.tag == "tr"]
        if not rows:
            return
        count = max(sum(int(c.attrs.get("colspan", "1")) for c in row.children if isinstance(c, Node) and c.tag in ("td", "th")) for row in rows)
        wrap = max(105, min(200, (self.canvas.winfo_width() - 55) // max(count, 1)))
        viewport = ttk.Frame(parent)
        viewport.pack(fill="x", pady=8)
        canvas = tk.Canvas(viewport, width=1, height=1, bg=WHITE, highlightthickness=0)
        scrollbar = ttk.Scrollbar(viewport, orient="horizontal", command=canvas.xview)
        canvas.configure(xscrollcommand=scrollbar.set)
        canvas.pack(fill="x")
        table = tk.Frame(canvas, bg=WHITE, highlightbackground="#dee2e6", highlightthickness=1)
        window = canvas.create_window((0, 0), window=table, anchor="nw")

        def resize(_event=None):
            requested_width = table.winfo_reqwidth()
            width = max(canvas.winfo_width(), requested_width)
            canvas.itemconfigure(window, width=width)
            canvas.configure(height=table.winfo_reqheight(), scrollregion=(0, 0, width, table.winfo_reqheight()))
            if requested_width > canvas.winfo_width():
                scrollbar.pack(fill="x")
            else:
                scrollbar.pack_forget()
                canvas.xview_moveto(0)

        table.bind("<Configure>", resize)
        canvas.bind("<Configure>", resize)
        for col in range(count):
            table.columnconfigure(col, weight=1, minsize=wrap + 16)
        for ri, row in enumerate(rows):
            col = 0
            for cell in row.children:
                if not isinstance(cell, Node) or cell.tag not in ("th", "td"):
                    continue
                span = int(cell.attrs.get("colspan", "1"))
                background = DARK if cell.tag == "th" else (WHITE if ri % 2 else "#f1f3f5")
                frame = tk.Frame(table, bg=background, padx=7, pady=6)
                frame.grid(row=ri, column=col, columnspan=span, sticky="nsew", padx=1, pady=1)
                if cell.tag == "th":
                    self.label(frame, cell.text(), bold=True, color=WHITE, wrap=wrap * span)
                else:
                    self.render_children(frame, cell.children, wrap=wrap * span)
                col += span

    @staticmethod
    def is_action(node):
        return (node.tag == "a" and "btn" in node.attrs.get("class", "").split()
                or node.tag == "button" and node.attrs.get("type", "submit") == "submit")

    def render_grid_row(self, parent, node, state=None, wrap=720):
        """Render a Bootstrap-like row using Tk grid geometry."""
        columns = [child for child in node.children if isinstance(child, Node)]
        if not columns:
            return

        classes = [child.attrs.get("class", "") for child in columns]
        if any("col-lg-3" in value for value in classes):
            column_count = 4
        elif any("col-lg-6" in value or "col-sm-6" in value for value in classes):
            column_count = 2
        else:
            column_count = 1

        grid = tk.Frame(parent, bg=parent.cget("background") if isinstance(parent, tk.Frame) else BG)
        grid.pack(fill="x", expand=True, pady=4)
        for index in range(column_count):
            grid.columnconfigure(index, weight=1, uniform="dashboard-column")

        row = 0
        column = 0
        for child in columns:
            child_classes = child.attrs.get("class", "")
            span = 2 if ("col-lg-6" in child_classes or "col-sm-6" in child_classes) else 1
            span = min(span, column_count)
            if column + span > column_count:
                row += 1
                column = 0
            cell = tk.Frame(grid, bg=grid.cget("background"))
            cell.grid(row=row, column=column, columnspan=span, sticky="nsew", padx=6, pady=6)
            cell.grid_cell = True
            self.render_children(cell, child.children, state, wrap=max(220, wrap // column_count))
            column += span

    def render_actions(self, parent, nodes, state=None):
        row = ttk.Frame(parent)
        row.action_row = True
        row.pack(fill="x", pady=(5, 2))
        for node in nodes:
            self.render_node(row, node, state)

        # Keep action buttons visually aligned across the native client. A
        # shared width makes filter/action rows read like one control group.
        buttons = row.winfo_children()
        if buttons:
            widest = max(len(str(button.cget("text"))) for button in buttons)
            width = max(18, min(28, widest + 4))
            for button in buttons:
                button.configure(width=width)

        def reflow(event):
            column = line = used = 0
            available = min(event.width, max(self.canvas.winfo_width() - 42, 1))
            for button in row.winfo_children():
                width = button.winfo_reqwidth() + 8
                if used and used + width > available:
                    line += 1
                    column = used = 0
                button.grid(row=line, column=column, sticky="w", padx=(0, 8), pady=3)
                used += width
                column += 1

        row.bind("<Configure>", reflow)
        # Map the first row so Tk has a requested height before reflow.
        for i, button in enumerate(row.winfo_children()):
            button.grid(row=0, column=i, sticky="w", padx=(0, 8), pady=3)

    def render_form(self, parent, node, wrap):
        panel = tk.Frame(parent, bg=WHITE, highlightbackground="#dee2e6", highlightthickness=1, padx=12, pady=10)
        panel.pack(fill="x", pady=5)
        error_box = tk.Frame(panel, bg="#f8d7da", padx=10, pady=6)
        state = {"values": [], "files": [], "buttons": 0, "node": node, "error_box": error_box}
        children = [child for child in node.children if not isinstance(child, str) or child.strip()]
        actions = []
        while children and isinstance(children[-1], Node) and self.is_action(children[-1]):
            actions.insert(0, children.pop())
        self.render_children(panel, children, state, wrap)
        if actions:
            self.render_actions(panel, actions, state)
        if not state["buttons"]:
            ttk.Button(panel, text="Отправить", style="Primary.TButton",
                       command=lambda: self.submit(state)).pack(anchor="w", pady=5)

    def control(self, parent, node, state):
        tag, attrs = node.tag, node.attrs
        name = attrs.get("name", "")
        kind = attrs.get("type", "text").lower()
        if "disabled" in attrs:
            return
        if tag == "button" or (tag == "input" and kind == "submit"):
            if tag == "button" and kind in ("button", "reset"):
                return
            state["buttons"] += 1
            text = clean_text(node.text()) or attrs.get("value", "") or "Отправить"
            button = ttk.Button(parent, text=text, style="Primary.TButton",
                                command=lambda: self.submit(state, (name, attrs.get("value", "")) if name else None))
            if not getattr(parent, "action_row", False):
                button.pack(anchor="w", pady=5)
            return
        if not name:
            return
        if kind == "hidden":
            hidden_value = attrs.get("value", "")
            state["values"].append((name, lambda value=hidden_value: value))
            return
        if tag == "select":
            choices = [n for n in node.walk() if n.tag == "option" and "disabled" not in n.attrs]
            labels = [clean_text(n.text()) for n in choices]
            values = [n.attrs.get("value", n.text()) for n in choices]
            combo = ttk.Combobox(parent, values=labels, state="readonly")
            combo.pack(fill="x", pady=5)
            if choices:
                combo.current(next((i for i, n in enumerate(choices) if "selected" in n.attrs), 0))
            state["values"].append((name, lambda: values[combo.current()] if combo.current() >= 0 else ""))
            return
        if tag == "textarea":
            widget = tk.Text(parent, height=min(6, max(2, int(attrs.get("rows", "3")))), width=35,
                             font=("Segoe UI", 11), relief="solid", borderwidth=1)
            widget.insert("1.0", node.text())
            widget.pack(fill="x", pady=5)
            state["values"].append((name, lambda: widget.get("1.0", "end-1c")))
            return
        if kind == "checkbox":
            value = tk.BooleanVar(value="checked" in attrs)
            ttk.Checkbutton(parent, text=attrs.get("aria-label", "Да / включено"), variable=value,
                            style="Card.TCheckbutton").pack(anchor="w", pady=4)
            state["values"].append((name, lambda: attrs.get("value", "on") if value.get() else None))
            return
        if kind == "file":
            variable = tk.StringVar()
            display_name = tk.StringVar(value="Файл не выбран")
            def pick():
                filename = filedialog.askopenfilename(parent=self, title="Выберите фотографию",
                    filetypes=[("Изображения", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Все файлы", "*.*")])
                if filename:
                    variable.set(filename)
                    display_name.set(Path(filename).name)
            picker = ttk.Frame(parent)
            picker.pack(fill="x", pady=4)
            ttk.Button(picker, text="Выбрать файл…", command=pick).pack(side="left")
            ttk.Label(picker, textvariable=display_name, wraplength=270).pack(side="left", padx=8)
            state["files"].append((name, variable.get))
            return
        if attrs.get("placeholder"):
            self.label(parent, attrs["placeholder"], color=MUTED)
        if kind == "date":
            self.label(parent, "Формат: ГГГГ-ММ-ДД", size=9, color=MUTED)
        variable = tk.StringVar(value=attrs.get("value", ""))
        widget = ttk.Entry(parent, textvariable=variable, show="•" if kind == "password" else "")
        widget.pack(fill="x", pady=5)
        self.app.bind_editing(widget, secret=kind == "password")
        if "readonly" in attrs:
            widget.state(["readonly"])
        if kind == "password":
            visible = tk.BooleanVar()
            ttk.Checkbutton(parent, text="Показывать пароль", variable=visible, style="Card.TCheckbutton",
                            command=lambda: widget.configure(show="" if visible.get() else "•")).pack(anchor="w")
        state["values"].append((name, variable.get))

    def submit(self, state, button=None):
        if self.pending:
            return
        try:
            node = state["node"]
            url = local_url(self.base, self.current, node.attrs.get("action") or self.current)
            fields = normalize_number_fields(
                node, [(name, value) for name, getter in state["values"] if (value := getter()) is not None],
            )
            files = [(name, value) for name, getter in state["files"] if (value := getter())]
            errors = form_errors(node, fields, files)
            alert = state["error_box"]
            for child in alert.winfo_children():
                child.destroy()
            alert.pack_forget()
            if errors:
                self.label(alert, "Форма не отправлена", bold=True, color="#842029")
                for error in errors:
                    self.label(alert, error, color="#842029", wrap=480)
                alert.pack(fill="x", pady=(0, 8), before=alert.master.pack_slaves()[0])
                self.canvas.yview_moveto(0)
                return
            if button:
                fields.append(button)
            self.run(form_request(url, node.attrs.get("method", "get"), fields, files))
        except (ValueError, OSError) as error:
            messagebox.showerror("EnergoCheck", str(error))

    def show_image(self, data, title):
        try:
            from PIL import Image, ImageTk
            image = Image.open(io.BytesIO(data))
            image.thumbnail((950, 680))
            popup = tk.Toplevel(self)
            popup.title(title)
            photo = ImageTk.PhotoImage(image, master=popup)
            label = ttk.Label(popup, image=photo)
            label.image = photo
            label.pack(padx=10, pady=10)
        except (ImportError, OSError, tk.TclError):
            name = filedialog.asksaveasfilename(parent=self, title="Сохранить фотографию", defaultextension=".jpg")
            if name:
                Path(name).write_bytes(data)
