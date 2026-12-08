"""Administrative dashboard (Tkinter) for the Expense Tracker.

Run it with:  python admin_dashboard.py   (the Django server must be running)
Log in with an administrator account. Create one once with:  python manage.py createsuperuser

An administrator manages ACCOUNTS: see how many accounts exist, search them, activate / deactivate an account and
email a password-reset link. An administrator can NOT see anything financial: no income, expenses, categories,
budget plans or totals (not even system-wide ones), and never sees or sets a password. The admin API
(tracker/admin_api.py) never sends that data, so this window could not show it even if it tried.

This file is standalone. It never opens the database: every action goes through /api/admin/..., which only
accepts staff users. Normal users use the website.
"""
import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

import requests

API = "http://127.0.0.1:8000/api"  # change this if the server address changes

# Same palette as the website (tracker/static/tracker/style.css): one pastel blue, red only for warnings.
BG, CARD, INK, MUTED, LINE, WASH = "#eef2fa", "#ffffff", "#26354b", "#64738b", "#e1e8f2", "#eef2f9"
ACCENT, ACCENT_DARK = "#5a73ab", "#465e94"      # buttons and links
TONE, TONE_WASH = "#7f98cf", "#e6ecf8"          # bars and their light wash
RED, RED_WASH = "#c0505e", "#fdeaec"
FONT = ("Segoe UI", 10)
BOLD = ("Segoe UI", 10, "bold")
DISPLAY = "Segoe UI Semibold"                   # headings and big numbers
GAP = 6                                         # half of the space between two boxes; every box uses it


class ApiError(Exception):
    pass


class Client:
    def __init__(self):
        self.token = None
        self.username = ""
        self.email = ""
        self.on_expired = None  # set by the app: called when the server says the login is no longer valid

    def clear(self):
        """Forget everything about the logged-in account (used on log out and when the session expires)."""
        self.token, self.username, self.email = None, "", ""

    def call(self, method, path, **kwargs):
        headers = {"Authorization": f"Token {self.token}"} if self.token else {}
        try:
            resp = requests.request(method, API + path, headers=headers, timeout=10, **kwargs)
        except requests.RequestException:
            raise ApiError("Cannot reach the server. Is `python manage.py runserver` running?")
        if resp.status_code == 204:
            return {}
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code == 401 and self.token:  # token expired (8 hours) or account no longer valid
            if self.on_expired:
                self.on_expired()
            raise ApiError("Your session has ended. Please log in again.")
        if resp.status_code >= 400:
            if "errors" in data:
                lines = [f"{k}: {'; '.join(v)}" for k, v in data["errors"].items()]
                raise ApiError("\n".join(lines))
            raise ApiError(data.get("detail", f"Request failed ({resp.status_code})."))
        return data



def guard(fn):
    """Run fn and show API errors in a message box instead of crashing. Returns None on error."""
    try:
        return fn()
    except ApiError as exc:
        messagebox.showerror("Error", str(exc))
        return None


def apply_theme(root):
    root.configure(bg=BG)
    root.option_add("*Font", FONT)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=INK, font=FONT)
    s.configure("TFrame", background=BG)
    s.configure("Card.TFrame", background=CARD)
    s.configure("TLabel", background=BG, foreground=INK)
    s.configure("Card.TLabel", background=CARD)
    s.configure("Muted.TLabel", background=BG, foreground=MUTED)
    s.configure("CardMuted.TLabel", background=CARD, foreground=MUTED)
    s.configure("Title.TLabel", background=BG, font=(DISPLAY, 20))
    s.configure("Heading.TLabel", background=CARD, font=(DISPLAY, 12))
    s.configure("Big.TLabel", background=CARD, font=(DISPLAY, 18))
    s.configure("BigRed.TLabel", background=CARD, foreground=RED, font=(DISPLAY, 18))
    s.configure("Over.TLabel", background=CARD, foreground=RED, font=BOLD)
    s.configure("Good.TLabel", background=BG, foreground="#465e94", font=BOLD)
    s.configure("Bad.TLabel", background=BG, foreground=RED, font=BOLD)
    s.configure("TButton", padding=(14, 6), background=ACCENT, foreground="white", borderwidth=0, focusthickness=0,
                font=("Segoe UI", 10, "bold"))
    s.map("TButton", background=[("active", ACCENT_DARK)], foreground=[("disabled", "#8793a8")])
    s.configure("Secondary.TButton", background=WASH, foreground=INK)
    s.map("Secondary.TButton", background=[("active", "#d8e1f4")])
    s.configure("Danger.TButton", background=RED, foreground="white")
    s.map("Danger.TButton", background=[("active", "#a3414e")])
    s.configure("TEntry", padding=5, fieldbackground="white", bordercolor="#d3ddeb", lightcolor="#d3ddeb", darkcolor="#d3ddeb")
    s.map("TEntry", bordercolor=[("focus", TONE)], lightcolor=[("focus", TONE)])
    s.configure("TCombobox", padding=5, fieldbackground="white", bordercolor="#d3ddeb", arrowcolor=INK)
    s.configure("Treeview", background="white", fieldbackground="white", rowheight=30, borderwidth=0)
    s.configure("Treeview.Heading", background="#e6ecf8", foreground=MUTED, font=("Segoe UI", 9, "bold"), relief="flat", padding=(6, 5))
    s.map("Treeview", background=[("selected", "#e6ecf8")], foreground=[("selected", INK)])


def card(parent):
    """A white box with a thin border. Returns (outer, inner): pack/grid outer, put widgets in inner."""
    outer = tk.Frame(parent, bg=LINE)
    inner = ttk.Frame(outer, style="Card.TFrame", padding=12)
    inner.pack(fill="both", expand=True, padx=1, pady=1)
    return outer, inner


# ---------------------------------------------------------------- login


# ---------------------------------------------------------------- login


class AdminLogin(ttk.Frame):
    def __init__(self, master, client, on_success):
        super().__init__(master)
        self.client, self.on_success = client, on_success
        outer, box = card(self)
        outer.place(relx=0.5, rely=0.5, anchor="center")
        box.configure(padding=28)
        box.columnconfigure(0, weight=1)
        ttk.Label(box, text="Administrator", style="Heading.TLabel", font=(DISPLAY, 18)).grid(row=0, column=0, sticky="w")
        ttk.Label(box, text="Expense Tracker · accounts only", style="CardMuted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(0, 16))
        self.user, self.pw = tk.StringVar(), tk.StringVar()
        ttk.Label(box, text="Username", style="Card.TLabel").grid(row=2, column=0, sticky="w")
        user_entry = ttk.Entry(box, textvariable=self.user, width=32)
        user_entry.grid(row=3, column=0, sticky="ew", pady=(2, 10))
        ttk.Label(box, text="Password", style="Card.TLabel").grid(row=4, column=0, sticky="w")
        pw_entry = ttk.Entry(box, textvariable=self.pw, show="•", width=32)
        pw_entry.grid(row=5, column=0, sticky="ew", pady=(2, 0))
        pw_entry.bind("<Return>", lambda _e: self.submit())
        user_entry.bind("<Return>", lambda _e: pw_entry.focus())
        ttk.Button(box, text="Log in", command=self.submit).grid(row=6, column=0, sticky="ew", pady=(18, 0))
        ttk.Label(box, text="Administrator accounts only.", style="CardMuted.TLabel").grid(
            row=7, column=0, sticky="w", pady=(12, 0))
        user_entry.focus()

    def submit(self):
        try:
            data = self.client.call("POST", "/login/", json={"username": self.user.get(), "password": self.pw.get()})
        except ApiError as exc:
            messagebox.showerror("Login failed", str(exc))
            return
        if not data.get("is_staff"):
            messagebox.showerror("Login failed", "This account is not an administrator.\n"
                                 "Normal accounts use the website.")
            return
        self.client.token = data["token"]
        self.client.username = data.get("username", "")
        self.client.email = data.get("email", "")
        self.on_success()


# ---------------------------------------------------------------- shell (top bar + pages)


class AdminShell(ttk.Frame):
    PAGES = [("overview", "Overview"), ("users", "Users")]

    def __init__(self, master, client, on_logout):
        super().__init__(master)
        self.client, self.on_logout = client, on_logout
        self.current = None
        self._build_bar()
        self.body = ttk.Frame(self, padding=(20, 16))
        self.body.pack(fill="both", expand=True)
        self.pages = {"overview": OverviewPage(self.body, self), "users": UsersPage(self.body, self)}
        self.go("overview")

    def _build_bar(self):
        bar = tk.Frame(self, bg=CARD)
        bar.pack(fill="x")
        tk.Frame(self, bg=LINE, height=1).pack(fill="x")
        tk.Label(bar, text="Expense Tracker", bg=CARD, fg=INK, font=(DISPLAY, 14)).pack(side="left", padx=(20, 8), pady=14)
        tk.Label(bar, text="ADMIN", bg=TONE_WASH, fg=ACCENT_DARK, font=("Segoe UI", 8, "bold"), padx=7, pady=2).pack(
            side="left", padx=(0, 20))
        self.links = {}
        for key, label in self.PAGES:
            cell = tk.Frame(bar, bg=CARD)
            cell.pack(side="left", fill="y")
            lab = tk.Label(cell, text=label, bg=CARD, fg=MUTED, font=FONT, cursor="hand2", padx=12)
            lab.pack(pady=(16, 0))
            underline = tk.Frame(cell, bg=CARD, height=3)
            underline.pack(fill="x", side="bottom")
            for w in (lab, cell):
                w.bind("<Button-1>", lambda _e, k=key: self.go(k))
            lab.bind("<Enter>", lambda _e, w=lab: w.config(fg=INK))
            lab.bind("<Leave>", lambda _e, w=lab, k=key: w.config(fg=INK if k == self.current else MUTED))
            self.links[key] = (lab, underline)
        self.account = tk.Label(bar, text=f"{self.client.username or 'Account'}  ▾", bg=CARD, fg=INK, font=FONT,
                                cursor="hand2", padx=12)
        self.account.pack(side="right", padx=12, pady=14)
        self.account.bind("<Button-1>", self.open_account_menu)

    def open_account_menu(self, _event=None):
        menu = tk.Menu(self, tearoff=0, bg=CARD, fg=INK, activebackground=TONE_WASH, activeforeground=ACCENT_DARK,
                       disabledforeground=INK, bd=1, relief="solid", font=FONT)
        menu.add_command(label=self.client.username or "Account", state="disabled", font=BOLD)
        menu.add_command(label="Administrator", state="disabled")
        menu.add_separator()
        menu.add_command(label="Log out", command=self.on_logout)
        x = self.account.winfo_rootx() + self.account.winfo_width() - 170
        y = self.account.winfo_rooty() + self.account.winfo_height()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def go(self, key):
        if self.current:
            self.pages[self.current].pack_forget()
        self.current = key
        self.pages[key].pack(fill="both", expand=True)
        for k, (lab, underline) in self.links.items():
            lab.config(fg=INK if k == key else MUTED, font=BOLD if k == key else FONT)
            underline.config(bg=INK if k == key else CARD)
        self.pages[key].refresh()


class Page(ttk.Frame):
    def __init__(self, master, shell):
        super().__init__(master)
        self.shell, self.client = shell, shell.client

    def refresh(self):
        guard(self.load)

    def load(self):  # each page overrides this
        pass

    def header(self, text):
        """Title on the left. Returns the frame so the page can pack buttons on the right."""
        head = ttk.Frame(self)
        head.pack(fill="x", pady=(0, 12))
        ttk.Label(head, text=text, style="Title.TLabel").pack(side="left")
        return head


# ---------------------------------------------------------------- overview


class OverviewPage(Page):
    """Six equal boxes on top, two equal boxes below, one full-width note. All share the same 6-column grid,
    so the left and right edges of every box line up and every gap is the same width (2 x GAP)."""

    KPIS = [("users", "Accounts"), ("active_users", "Active"), ("inactive_users", "Deactivated"),
            ("admins", "Administrators"), ("new_users_30d", "New (30 days)"), ("logged_in_30d", "Logged in (30 days)")]
    COLS = 6

    def __init__(self, master, shell):
        super().__init__(master, shell)
        self.data = None
        head = self.header("Overview")
        ttk.Button(head, text="Refresh", style="Secondary.TButton", command=self.refresh).pack(side="right")

        grid = ttk.Frame(self)
        grid.pack(fill="both", expand=True)
        for c in range(self.COLS):
            grid.columnconfigure(c, weight=1, uniform="col")
        grid.rowconfigure(1, weight=1)

        self.kpi = {}
        for i, (key, label) in enumerate(self.KPIS):
            outer, inner = card(grid)
            outer.grid(row=0, column=i, sticky="nsew", **self.pad(i, 1))
            ttk.Label(inner, text=label, style="CardMuted.TLabel").pack(anchor="w")
            self.kpi[key] = ttk.Label(inner, style="Big.TLabel", text="–")
            self.kpi[key].pack(anchor="w", pady=(2, 0))

        outer, inner = card(grid)
        outer.grid(row=1, column=0, columnspan=3, sticky="nsew", **self.pad(0, 3, top=True))
        ttk.Label(inner, text="New accounts per month", style="Heading.TLabel").pack(anchor="w")
        self.monthly = tk.Canvas(inner, bg=CARD, highlightthickness=0, height=200)
        self.monthly.pack(fill="both", expand=True, pady=(8, 0))
        self.monthly.bind("<Configure>", lambda _e: self.draw_monthly())

        outer, inner = card(grid)
        outer.grid(row=1, column=3, columnspan=3, sticky="nsew", **self.pad(3, 3, top=True))
        ttk.Label(inner, text="Account status", style="Heading.TLabel").pack(anchor="w")
        self.status = tk.Canvas(inner, bg=CARD, highlightthickness=0, height=200)
        self.status.pack(fill="both", expand=True, pady=(8, 0))
        self.status.bind("<Configure>", lambda _e: self.draw_status())

        outer, inner = card(grid)
        outer.grid(row=2, column=0, columnspan=self.COLS, sticky="nsew", **self.pad(0, self.COLS, top=True))
        ttk.Label(inner, text="Privacy", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(inner, style="CardMuted.TLabel", wraplength=900, justify="left", text=(
            "Administrators manage accounts only. This dashboard never shows anyone's income, expenses, categories, "
            "budget plan or spending totals, and it never shows or sets a password. Those stay private to each user.")
                  ).pack(anchor="w", pady=(4, 0))

    def pad(self, col, span, top=False):
        """Same spacing for every box: GAP on each inner side, none on the outer edges of the grid."""
        left = 0 if col == 0 else GAP
        right = 0 if col + span >= self.COLS else GAP
        return {"padx": (left, right), "pady": (GAP * 2 if top else 0, 0)}

    def load(self):
        d = self.data = self.client.call("GET", "/admin/overview/")
        for key, _label in self.KPIS:
            self.kpi[key].config(text=f"{d[key]:,}")
        self.draw_monthly()
        self.draw_status()

    def draw_monthly(self):
        c = self.monthly
        c.delete("all")
        if not self.data:
            return
        w, h = c.winfo_width(), c.winfo_height()
        if w < 120 or h < 80:
            return
        series = self.data["series"]
        top, bottom = 24, h - 28
        biggest = max([s["new_accounts"] for s in series] + [1])
        slot = w / len(series)
        bar_w = min(54, slot * 0.55)
        c.create_line(0, bottom, w, bottom, fill=LINE, width=2)
        for i, s in enumerate(series):
            cx = slot * i + slot / 2
            height = max(s["new_accounts"] / biggest * (bottom - top), 2)
            c.create_rectangle(cx - bar_w / 2, bottom - height, cx + bar_w / 2, bottom, fill=TONE, outline="")
            c.create_text(cx, bottom - height - 10, text=str(s["new_accounts"]), fill=MUTED, font=("Segoe UI", 9))
            month_name = date(int(s["month"][:4]), int(s["month"][5:]), 1).strftime("%b")
            c.create_text(cx, bottom + 14, text=month_name, fill=INK, font=("Segoe UI", 9))

    def draw_status(self):
        c = self.status
        c.delete("all")
        if not self.data:
            return
        w, h = c.winfo_width(), c.winfo_height()
        if w < 80 or h < 80:
            return
        d = self.data
        rows = [("Active", d["active_users"], TONE), ("Deactivated", d["inactive_users"], RED),
                ("Administrators", d["admins"], ACCENT_DARK)]
        total = max(d["users"], 1)
        step = min(56, (h - 8) / len(rows))
        for i, (label, value, color) in enumerate(rows):
            y = 4 + i * step
            c.create_text(0, y, text=label, anchor="nw", fill=INK, font=BOLD)
            c.create_text(w, y, text=f"{value:,} of {d['users']:,}", anchor="ne", fill=MUTED, font=("Segoe UI", 9))
            c.create_rectangle(0, y + 24, w, y + 34, fill=TONE_WASH, outline="")
            if value:
                c.create_rectangle(0, y + 24, w * value / total, y + 34, fill=color, outline="")


# ---------------------------------------------------------------- users


class UsersPage(Page):
    COLS = (("username", "Username", 150), ("email", "Email", 240), ("status", "Status", 100), ("role", "Role", 90),
            ("joined", "Joined", 100), ("last_login", "Last login", 100))

    def __init__(self, master, shell):
        super().__init__(master, shell)
        self.loaded = {}
        self.search = tk.StringVar()
        head = self.header("Users")
        ttk.Button(head, text="Send reset link", style="Secondary.TButton", command=self.send_reset).pack(side="right", padx=(GAP, 0))
        self.toggle = ttk.Button(head, text="Deactivate", command=self.toggle_active)
        self.toggle.pack(side="right")

        outer, inner = card(self)
        outer.pack(fill="x", pady=(0, GAP * 2))
        inner.columnconfigure(0, weight=1)
        ttk.Label(inner, text="Search username or email", style="CardMuted.TLabel").grid(row=0, column=0, sticky="w")
        entry = ttk.Entry(inner, textvariable=self.search)
        entry.grid(row=1, column=0, sticky="ew")
        entry.bind("<Return>", lambda _e: self.refresh())
        ttk.Button(inner, text="Search", command=self.refresh).grid(row=1, column=1, padx=(GAP, 0))
        ttk.Button(inner, text="Clear", style="Secondary.TButton", command=self.clear).grid(row=1, column=2, padx=(GAP, 0))

        outer, inner = card(self)
        outer.pack(fill="both", expand=True)
        keys = [c[0] for c in self.COLS]
        self.tree = ttk.Treeview(inner, columns=keys, show="headings", height=14)
        for key, label, width in self.COLS:
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, anchor="w", stretch=key == "email")
        self.tree.tag_configure("off", foreground=RED)
        scroll = ttk.Scrollbar(inner, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.update_toggle())
        self.count = ttk.Label(self, style="Muted.TLabel")
        self.count.pack(anchor="w", pady=(GAP, 0))

    def clear(self):
        self.search.set("")
        self.refresh()

    def load(self):
        data = self.client.call("GET", "/admin/users/", params={"q": self.search.get()})
        self.tree.delete(*self.tree.get_children())
        self.loaded = {str(u["id"]): u for u in data["users"]}
        for u in data["users"]:
            self.tree.insert("", "end", iid=str(u["id"]), tags=() if u["is_active"] else ("off",), values=(
                u["username"], u["email"] or "(none)", "Active" if u["is_active"] else "Deactivated",
                "Admin" if u["is_staff"] else "User", u["date_joined"], u["last_login"] or "never"))
        n = len(data["users"])
        self.count.config(text=f"{n} account{'s' if n != 1 else ''}. Only account details are shown, never anyone's finances.")
        self.update_toggle()

    def selected_user(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Users", "Select a user first.")
            return None
        return self.loaded[sel[0]]

    def update_toggle(self):
        sel = self.tree.selection()
        user = self.loaded.get(sel[0]) if sel else None
        self.toggle.config(text="Activate" if user and not user["is_active"] else "Deactivate")

    def toggle_active(self):
        user = self.selected_user()
        if not user:
            return
        make_active = not user["is_active"]
        question = f"{'Activate' if make_active else 'Deactivate'} “{user['username']}”?"
        if not make_active:
            question += "\nThey will not be able to log in until you activate the account again."
        if messagebox.askyesno("Users", question):
            guard(lambda: self.client.call("PUT", f"/admin/users/{user['id']}/", json={"is_active": make_active}))
            self.refresh()

    def send_reset(self):
        user = self.selected_user()
        if not user:
            return
        result = guard(lambda: self.client.call("POST", f"/admin/users/{user['id']}/reset-link/"))
        if result:
            messagebox.showinfo("Reset link", f"A password-reset link was emailed to {result['sent_to']}.\n\n"
                                "With the default settings the email is printed in the terminal that runs the server.")


# ---------------------------------------------------------------- app


class AdminApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Expense Tracker - Administrative Dashboard")
        apply_theme(self)
        self.client = Client()
        self.client.on_expired = lambda: self.after_idle(self.show_login)
        self.frame = None
        self.show_login()

    def center(self, width, height):
        x = max((self.winfo_screenwidth() - width) // 2, 0)
        y = max((self.winfo_screenheight() - height) // 2 - 20, 0)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def swap(self, frame):
        if self.frame:
            self.frame.destroy()
        self.frame = frame
        self.frame.pack(fill="both", expand=True)

    def show_login(self):
        self.client.clear()
        self.minsize(400, 360)
        self.center(460, 400)
        self.swap(AdminLogin(self, self.client, self.show_main))

    def show_main(self):
        self.minsize(900, 600)
        self.center(1080, 720)
        self.swap(AdminShell(self, self.client, self.show_login))


if __name__ == "__main__":
    AdminApp().mainloop()
