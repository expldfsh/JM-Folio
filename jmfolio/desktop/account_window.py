"""JM profile, daily check-in and calendar."""

import datetime
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from jmfolio.desktop.constants import STATUS_COLORS
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.links import open_web_page
from jmfolio.i18n import tr
from jmfolio.ui import dialogs, theme
from jmfolio.ui.dialogs import WrapLabel


# The JM account window: the details of the account that is logged in, its daily check-in on the site, its page on
# the website, and logging out. What it shows is read from the site when the window first needs it in a run, and
# again with Refresh and after a check-in; nothing of it is saved. The site counts its days by China's time (see
# jm_source.site_day), which is not the computer's day everywhere.
class AccountWindow:
    PARTS = ("profile", "calendar")

    def __init__(self, app):
        self.app = app
        self.window = None
        self.reset(None)

    def reset(self, session):
        """Forget what was read for another session. The answer to a login describes the account already."""
        self.session = session
        self.profile = getattr(session, "profile", None)
        self.profile_time = datetime.datetime.now().strftime("%H:%M:%S") if self.profile else ""
        self.calendar = None
        self.problem = {"profile": "", "calendar": ""}
        self.busy = set()
        self.result = ("", "")

    def open(self):
        return self.window is not None and self.window.winfo_exists()

    def show(self):
        """Open the window, or bring it to the front. What it has not read yet in this run is read now."""
        if self.session is not self.app.JM:
            self.reset(self.app.JM)
        if not self.open():
            self.build()
        if self.profile is None and "profile" not in self.busy:
            self.read("profile")
        if self.calendar is None and "calendar" not in self.busy:
            self.read("calendar")
        self.fill()
        # Shown with all it holds: it is placed in the middle of the screen at its whole size.
        self.window.deiconify()
        self.window.lift()
        self.window.focus_set()

    def session_changed(self):
        """Update the window when the user logs in or out."""
        if not self.app.JM.user:
            self.close()
            self.reset(None)
        elif self.open() and self.session is not self.app.JM:
            self.show()

    def close(self):
        if self.open():
            self.window.destroy()
        self.window = None

    def build(self):
        app = self.app
        window = self.window = dialogs.Window(app.root)
        window.title(tr("JMComic account"))
        window.resizable(False, False)
        window.transient(app.root)
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda _: self.close())
        self.bold = tkfont.nametofont("TkDefaultFont").copy()
        self.bold.configure(weight="bold")
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        # The account.
        self.values = {}
        for row, (name, label) in enumerate(
            (
                ("name", tr("Account")),
                ("level", tr("Level")),
                ("exp", tr("Experience")),
                ("coins", tr("Coins")),
                ("favorites", tr("Favorites")),
            )
        ):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=2, padx=(0, 12))
            self.values[name] = tk.StringVar(master=window)
            ttk.Label(frame, textvariable=self.values[name]).grid(row=row, column=1, sticky="w", pady=2)
        self.exp_bar = ttk.Progressbar(frame, mode="determinate", length=theme.px(140), maximum=100)
        self.exp_bar.grid(row=2, column=2, sticky="w", padx=(12, 0))
        self.when = tk.StringVar(master=window)
        WrapLabel(frame, 400, textvariable=self.when, justify="left", foreground=theme.color("muted")).grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )
        account_buttons = ttk.Frame(frame)
        account_buttons.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.refresh_button = ttk.Button(account_buttons, text=tr("Refresh"), command=self.refresh)
        self.refresh_button.pack(side="left")
        hint(
            self.refresh_button,
            tr("Read the account's details and this month's check-in from JMComic again."),
            lambda: tr("Reading from JMComic…"),
        )
        self.website_button = ttk.Button(
            account_buttons, text=tr("Open on JMComic's website"), command=self.open_website
        )
        self.website_button.pack(side="left", padx=6)
        hint(
            self.website_button,
            tr(
                "Open your page on JMComic's website in the browser. The browser logs in to the website on its own."
            ),
            lambda: tr("Finding JMComic's website…"),
        )
        more = ttk.Menubutton(account_buttons, text=tr("My JM activity"))
        menu = tk.Menu(more, tearoff=False)
        more.configure(menu=menu)
        more.pack(side="left")
        menu.add_command(label=tr("View JM profile…"), command=self.profile_card)
        menu.add_command(label=tr("JM viewing history"), command=lambda: self.feed("history"))
        menu.add_command(label=tr("Tracked series"), command=lambda: self.feed("tracking"))
        menu.add_command(label=tr("Favorite JM tags"), command=lambda: app.discovery.tags(True))
        ttk.Separator(frame).grid(row=7, column=0, columnspan=3, sticky="ew", pady=12)
        # The daily check-in.
        ttk.Label(frame, text=tr("Daily check-in"), font=self.bold).grid(row=8, column=0, columnspan=3, sticky="w")
        self.event = tk.StringVar(master=window)
        WrapLabel(frame, 400, textvariable=self.event, justify="left").grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(2, 6)
        )
        self.days = ttk.Frame(frame)
        self.days.grid(row=10, column=0, columnspan=3, sticky="w")
        WrapLabel(
            frame,
            400,
            justify="left",
            foreground=theme.color("muted"),
            text=tr("✓ checked in · – missed · ★ bonus day · the boxed day is today on JMComic"),
        ).grid(row=11, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.rewards = tk.StringVar(master=window)
        WrapLabel(frame, 400, textvariable=self.rewards, justify="left").grid(
            row=12, column=0, columnspan=3, sticky="w", pady=(6, 0)
        )
        check_row = ttk.Frame(frame)
        check_row.grid(row=13, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.check_button = ttk.Button(check_row, text=tr("Check in"), command=self.check_in)
        self.check_button.pack(side="left")
        hint(
            self.check_button,
            tr("Check in for today, for its coins and experience. The day is JMComic's, by China's time."),
            lambda: tr("Checking in…"),
        )
        self.result_text = tk.StringVar(master=window)
        self.result_label = WrapLabel(check_row, 300, textvariable=self.result_text, justify="left")
        self.result_label.pack(side="left", padx=(10, 0))
        ttk.Separator(frame).grid(row=14, column=0, columnspan=3, sticky="ew", pady=12)
        bottom = ttk.Frame(frame)
        bottom.grid(row=15, column=0, columnspan=3, sticky="ew")
        logout_button = ttk.Button(bottom, text=tr("Log out of JMComic"), command=app.account.log_out)
        logout_button.pack(side="left")
        hint(
            logout_button,
            tr(
                "End this JM session. An account and password you chose to remember stay available for the next login."
            ),
        )
        ttk.Button(bottom, text=tr("Log in again…"), command=lambda: app.account.log_in(again=True)).pack(
            side="left", padx=6
        )
        ttk.Button(bottom, text=tr("Close"), command=self.close).pack(side="right")

    def fill(self):
        """Show what is known of the account and of its check-in, and which buttons can be used."""
        if not self.open():
            return
        profile, dash = self.profile or {}, "—"
        known = lambda value: dash if value is None else str(value)
        self.values["name"].set(profile.get("username") or self.app.JM.user or dash)
        level, level_name = profile.get("level"), profile.get("level_name")
        self.values["level"].set(
            tr("{name} · Lv.{level}", name=level_name, level=level)
            if level_name and level is not None
            else level_name or (f"Lv.{level}" if level is not None else dash)
        )
        exp, next_exp, percent = profile.get("exp"), profile.get("next_exp"), profile.get("exp_percent")
        self.values["exp"].set(
            tr("{exp} of {next}", exp=exp, next=next_exp) if exp is not None and next_exp else known(exp)
        )
        if percent is None and exp is not None and next_exp:
            percent = 100 * exp / next_exp
        self.exp_bar.configure(value=max(0, min(100, percent or 0)))
        self.values["coins"].set(known(profile.get("coins")))
        favorites, limit = profile.get("favorites"), profile.get("favorites_max")
        self.values["favorites"].set(
            tr("{count} of at most {limit}", count=favorites, limit=limit)
            if favorites is not None and limit
            else known(favorites)
        )
        self.when.set(
            tr("Reading from JMComic…")
            if "profile" in self.busy
            else self.problem["profile"]
            or (tr("Updated at {time}", time=self.profile_time) if self.profile_time else "")
        )
        reading = any(part in self.busy for part in self.PARTS)
        self.refresh_button.configure(state="disabled" if reading else "normal")
        self.website_button.configure(state="disabled" if "website" in self.busy else "normal")
        self.check_button.configure(state="disabled" if "check" in self.busy else "normal")
        text, kind = self.result
        self.result_text.set(text)
        self.result_label.configure(foreground=theme.color(STATUS_COLORS[kind]) if kind else "")
        self.fill_calendar()

    def fill_calendar(self):
        """This month on the site, a week to a row from Monday: what the site says of each day, and today boxed.
        The month is drawn while the site is asked too, and the rewards always take three lines, so that the
        window keeps its size, and its place in the middle of the screen, when the answer comes."""
        for cell in self.days.winfo_children():
            cell.destroy()
        calendar, problem = self.calendar, self.problem["calendar"]
        if calendar is None:
            self.event.set(
                tr("Reading from JMComic…") if "calendar" in self.busy else problem or tr("This month's check-in")
            )
        else:
            self.event.set(problem or calendar["event"] or tr("This month's check-in"))
        today = self.app.jm_source.site_day()
        first = today.replace(day=1)
        length = ((first.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - first).days
        entries = {entry["day"]: entry for week in calendar["weeks"] for entry in week} if calendar else {}
        background = theme.color("frame")
        for column, name in enumerate(
            (tr("Mon"), tr("Tue"), tr("Wed"), tr("Thu"), tr("Fri"), tr("Sat"), tr("Sun"))
        ):
            tk.Label(self.days, text=name, width=4, fg=theme.color("muted"), bg=background).grid(
                row=0, column=column, padx=1
            )
        for day in range(1, length + 1):
            entry = entries.get(day, {})
            signed, bonus = entry.get("signed"), entry.get("bonus", False)
            mark = ("✓" if signed else "–" if signed is False else "") + ("★" if bonus else "")
            color = (
                theme.color("success")
                if signed
                else theme.color("muted")
                if signed is False
                else theme.color("text")
            )
            today_cell = day == today.day
            row, column = divmod(first.weekday() + day - 1, 7)
            if signed is False and day < today.day:
                missed = today.replace(day=day)
                link = tk.Label(self.days, text=f"{day}\n" + tr("Make up"), width=4, height=2,
                                cursor="hand2", fg=theme.color("accent"), bg=background)
                link.grid(row=row + 1, column=column, padx=1, pady=1)
                link.bind("<Button-1>", lambda _, target=missed: self.make_up(target))
                continue
            tk.Label(
                self.days,
                text=f"{day}\n{mark}",
                width=4,
                height=2,
                justify="center",
                fg=color,
                bg=theme.color("window") if today_cell else background,
                relief="solid" if today_cell else "flat",
                bd=1 if today_cell else 0,
                font=self.bold if today_cell else "TkDefaultFont",
            ).grid(row=row + 1, column=column, padx=1, pady=1)
        lines = ["", "", ""]
        if calendar and calendar["progress"]:
            lines[0] = tr("Progress: {progress}", progress=calendar["progress"])
        for line, (days, (coins, exp)) in enumerate(
            sorted(calendar["rewards"].items())[:2] if calendar else (), 1
        ):
            lines[line] = tr(
                "{days} days in a row: {coins} coins and {exp} experience", days=days, coins=coins, exp=exp
            )
        self.rewards.set("\n".join(lines))

    def refresh(self):
        for part in self.PARTS:
            if part not in self.busy:
                self.read(part)

    def read(self, part):
        """Read part, the account's details or the check-in, from the site in the background."""
        app = self.app
        session = app.JM
        self.busy.add(part)
        self.problem[part] = ""
        self.fill()
        future = app.session.jm_call(session.account if part == "profile" else session.calendar)

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            if session is not app.JM or session is not self.session:
                return
            self.busy.discard(part)
            try:
                value = future.result()
            except Exception as error:
                self.problem[part] = app.session.jm_message(error)
            else:
                if part == "profile":
                    self.profile, self.profile_time = value, datetime.datetime.now().strftime("%H:%M:%S")
                    app.account.keep_session(session)
                else:
                    self.calendar = value
            self.fill()

        app.root.after(150, finish)

    def feed(self, kind):
        self.close()
        self.app.discovery.show(kind)

    def profile_card(self):
        def show(data):
            from io import BytesIO
            from PIL import Image, ImageTk
            username = data["nickname"] or data["username"] or self.app.JM.user
            win, frame = self.app.jm_tools.panel(tr("View JM profile…"), username)
            if data.get("image"):
                try:
                    with Image.open(BytesIO(data["image"])) as avatar:
                        avatar.thumbnail((theme.px(96),) * 2, Image.Resampling.LANCZOS)
                        win.avatar = ImageTk.PhotoImage(avatar, master=win)
                        ttk.Label(frame, image=win.avatar).pack(anchor="w")
                except (ValueError, OSError, Image.DecompressionBombError):
                    pass
            ttk.Label(frame, wraplength=theme.px(360), text=data["description"] or data["intro"]
                      or tr("No profile bio.")).pack(anchor="w", pady=8)
        self.app.jm_tools.call("profile-details", lambda s: s.profile_details(), show, owner=self.window)

    @staticmethod
    def check_in_date(day):
        return tr("{year}-{month}-{day}", year=day.year, month=day.month, day=day.day)

    def make_up(self, day):
        session = self.session
        prompt = tr("Make up the missed check-in for {date}?", date=self.check_in_date(day))
        if messagebox.askokcancel(tr("Make up"), prompt, parent=self.window) and self.session is session:
            self.check_in(day)

    def check_in(self, day=None):
        """Check in today or make up the selected day. Keep its date through the async response."""
        app = self.app
        if "check" in self.busy:
            return
        session = app.JM
        self.busy.add("check")
        date = self.check_in_date(day) if day is not None else None
        self.result = (tr("Making up the check-in for {date}…", date=date) if date else tr("Checking in…"), "")
        self.fill()
        calendar_id = (self.calendar or {}).get("id")
        future = (app.session.jm_call(session.check_in, calendar_id) if day is None else
                  app.session.jm_call(lambda: session.check_in(calendar_id, day=day.isoformat())))

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            if session is not app.JM or session is not self.session:
                return
            self.busy.discard("check")
            try:
                outcome = future.result()
            except app.jm_source.CheckInFailed as error:
                # The site said why, in its own words.
                text = (tr("Make-up check-in failed for {date}. {reason}", date=date, reason=str(error))
                        if date else tr("The check-in did not work: {reason}", reason=str(error)))
                self.result = (text, "failed")
            except app.jm_source.LoggedOut:
                text = tr("Your JM login expired. Log in again before continuing.")
                if date:
                    text = tr("Make-up check-in failed for {date}. {reason}", date=date, reason=text)
                self.result = (text, "failed")
            except Exception:
                # A lost response does not tell us whether JM recorded the check-in.
                text = (tr("Could not confirm the check-in for {date}. Refresh the calendar to check.", date=date)
                        if date else tr("The check-in did not work. Try logging in again or check the network."))
                self.result = (text, "failed")
            else:
                if outcome["state"] == "done":
                    coins, exp = outcome["coins"], outcome["exp"]
                    if coins or exp:
                        text = (tr("Made up the check-in for {date}. {coins} coins and {exp} experience",
                                   date=date, coins=coins, exp=exp)
                                if date else tr("Checked in: {coins} coins and {exp} experience", coins=coins, exp=exp))
                    else:
                        text = tr("Made up the check-in for {date}.", date=date) if date else tr("Checked in")
                    self.result = (text, "ok")
                    self.read("profile")
                else:
                    text = tr("Already checked in for {date}.", date=date) if date else tr("Already checked in today")
                    self.result = (text, "stopped")
                self.read("calendar")
            if self.result[0]:
                app.footer.say(self.result[0], self.result[1])
            self.fill()

        app.root.after(150, finish)

    def open_website(self):
        """Open the account's page on JMComic's website in the browser; without its address, the website's home."""
        app = self.app
        if "website" in self.busy:
            return
        session = app.JM
        self.busy.add("website")
        app.footer.say(tr("Finding JMComic's website…"))
        self.fill()
        future = app.session.jm_call(session.website)

        def finish():
            if not future.done():
                app.root.after(150, finish)
                return
            app.jm_futures.discard(future)
            if session is not app.JM:
                return
            self.busy.discard("website")
            try:
                address = future.result()
            except Exception as error:
                home = app.jm_source.permanent_website()
                if home and open_web_page(app.root, home):
                    app.footer.say(
                        tr(
                            "Could not find the address of your page, so JMComic's website opened on its home page"
                        ),
                        "stopped",
                    )
                else:
                    app.footer.say(
                        tr("Could not open JMComic's website: {reason}", reason=app.session.jm_message(error)),
                        "failed",
                    )
            else:
                if open_web_page(app.root, address):
                    app.footer.say(tr("Opened your page on JMComic's website in the browser"), "ok")
                else:
                    app.footer.say(tr("Could not open the browser"), "failed")
            self.fill()

        app.root.after(150, finish)
