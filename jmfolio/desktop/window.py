"""Main window events, menu choices and keyboard shortcuts."""

from tkinter import messagebox, ttk

from jmfolio.desktop.constants import (
    COMIC_PAGE_FORMATS,
    FAVORITE_SORTS,
    JM_SORTS,
    MENU_EXPORT,
    MENU_SWITCH,
    MENU_TRASH,
    SORTS,
    VIEW_LABELS,
)
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.help_text import hint
from jmfolio.desktop.metadata import canon
from jmfolio.i18n import tr
from jmfolio.library.library_store import image_threads, read_settings, write_settings
from jmfolio.library.tags import NONE as NO_TAGS
from jmfolio.ui import dialogs, menus, theme, toolbar
from jmfolio.ui.dialogs import WrapLabel


class MainWindow(Controller):
    def set_actions(self):
        app = self.app
        busy = app.import_running or app.switch_pending
        app.library_menu.entryconfigure(MENU_SWITCH, state="disabled" if app.switch_pending else "normal")
        app.library_menu.entryconfigure(MENU_EXPORT, state="disabled" if busy else "normal")
        app.library_menu.entryconfigure(MENU_TRASH, state="disabled" if busy else "normal")
        app.language_box.configure(state="disabled" if busy else "readonly")
        app.import_button.configure(state="disabled" if busy else "normal")
        app.selection.update_download_panel()

    def download_settings(self):
        app = self.app
        window = dialogs.Window(app.root)
        window.title(tr("Download settings…"))
        window.transient(app.root)
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=tr("Images to download at once")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        box = ttk.Combobox(frame, values=(4, 8, 12, 16), width=6)
        box.set(str(app.download_threads))
        box.grid(row=0, column=1, sticky="e")
        help_text = tr("Choose a preset or enter a number from 1 to 32. It applies from the next comic.")
        hint(box, help_text)
        WrapLabel(frame, 340, text=help_text, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=8
        )
        ttk.Label(frame, text=tr("Allowed image extensions")).grid(row=2, column=0, sticky="w")
        extensions = ttk.Entry(frame, width=19)
        extensions.insert(0, ", ".join(app.download_suffixes))
        extensions.grid(row=2, column=1, sticky="e")
        WrapLabel(frame, 340, text=tr("Leave blank for all. Example JPG, PNG, WebP. If any page is excluded, the download stops to avoid an incomplete book.")).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=8)
        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e")

        def save_limit(_=None):

            value = image_threads(box.get())
            if value is None:
                messagebox.showinfo(window.title(), help_text, parent=window)
                box.focus_set()
                return
            allowed = tuple(dict.fromkeys(v.strip().lower().lstrip(".") for v in
                            extensions.get().replace("，", ",").split(",") if v.strip()))
            if not set(allowed) <= {ext[1:] for ext in COMIC_PAGE_FORMATS}:
                messagebox.showinfo(window.title(), tr("Use comma-separated image extensions, such as JPG, PNG, WebP."), parent=window)
                return
            try:
                write_settings(app.library, {**read_settings(app.library), "image_threads": value, "download_suffixes": allowed})
            except OSError as error:
                messagebox.showerror(tr("Could not save the changes"), str(error), parent=window)
                return
            app.download_threads = value
            app.download_suffixes = allowed
            window.destroy()

        ttk.Button(buttons, text=tr("Cancel"), command=window.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text=tr("OK"), command=save_limit).pack(side="left")
        window.bind("<Return>", save_limit)
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()
        box.focus_set()

    def show_import_menu(self, button):
        toolbar.actions(
            button,
            [
                (
                    tr("Import files…"),
                    self.app.imports.choose,
                    tr(
                        "Add ZIPs, CBZs, an Excel catalog or listing screenshots to the library. The originals stay where they are."
                    ),
                ),
                (
                    tr("Recognize clipboard screenshot"),
                    self.app.imports.paste_screenshot,
                    tr(
                        "Copy a listing screenshot first, or paste it with {shortcut}.",
                        shortcut="Command+V" if self.app.WINDOWING == "aqua" else "Ctrl+V",
                    ),
                ),
            ],
        )

    def show_tools_menu(self, button):
        reason = self.app.help_text.library_check_reason()
        toolbar.actions(
            button,
            [
                (
                    tr("Update all comics from JM…"),
                    None if reason else lambda: self.app.review.verify_selected(whole=True),
                    reason
                    or tr(
                        "Check details and matching ZIPs for every comic, including hidden comics. Review the scope before starting."
                    ),
                ),
                (
                    tr("JM connection and routes…"),
                    self.app.account.test_connection,
                    tr("View response times, check the connection or choose a preferred route."),
                ),
            ],
        )

    def arrange_header(self, _=None):
        """Wrap actions instead of narrowing the account name or clipping the tools menu."""
        app = self.app
        if app.closing:
            return
        width = app.header.winfo_width() - 28
        if width <= 0:
            return
        brand_width = app.brand.winfo_reqwidth()
        account = app.login_button.winfo_reqwidth() + 12
        files = app.file_actions.winfo_reqwidth()
        if brand_width + files + account <= width:
            app.login_button.grid(row=0, column=1, columnspan=1)
            app.file_actions.grid(row=0, column=2, columnspan=1)
        elif files + account <= width:
            app.login_button.grid(row=1, column=0, columnspan=2)
            app.file_actions.grid(row=1, column=2, columnspan=1)
        else:
            separate = brand_width + account > width
            app.login_button.grid(row=int(separate), column=0 if separate else 1, columnspan=3 if separate else 2)
            app.file_actions.grid(row=2 if separate else 1, column=0, columnspan=3)

    def show_display(self, button):
        app = self.app
        mode = app.search_mode.get()
        direction = ""
        if mode == "jm":
            orders, current = JM_SORTS, app.jm_sort
        elif mode == "favorites":
            orders, current = FAVORITE_SORTS, app.favorite_view["order"]
        else:
            orders, current = SORTS, app.sort_column
            direction = " ▼" if app.sort_descending else " ▲"
        return toolbar.display(
            button,
            VIEW_LABELS,
            app.view_var,
            app.catalog.set_view,
            orders,
            current,
            self.choose_sort,
            direction=direction,
            busy=mode == "jm" and app.jm_results["busy"],
        )

    def choose_sort(self, order):

        app = self.app
        mode = app.search_mode.get()
        if mode == "favorites":
            if order != app.favorite_view["order"]:
                app.favorite_view["order"] = order
                app.browser.show_favorites()
        elif mode == "jm":
            if order != app.jm_sort and not app.jm_results["busy"]:
                app.jm_sort = order
                if app.jm_results["text"] and not canon(app.jm_results["text"]):
                    app.browser.run_jm_search(again=True)
        else:
            app.catalog.sort_catalog(order)

    def arrange_tabs(self, _=None):
        """Keep the connection text and action together, even at larger interface zooms."""
        app = self.app
        if app.closing:
            return
        width = app.tabs.winfo_width()
        # Measure one line even after wrapping, so resizing doesn't alternate between the layouts.
        tabs_width = sum(tab.winfo_reqwidth() for tab in app.tab_buttons if tab.winfo_manager())
        narrow = width < tabs_width + app.jm_controls.winfo_reqwidth()
        side = "bottom" if narrow else "right"
        if app.jm_controls.pack_info()["side"] != side:
            app.jm_controls.pack_configure(side=side, pady=(0, 4) if narrow else 0)

        if app.favorites_tab.winfo_manager():
            wrapped = app.favorites_tab.pack_info()["side"] == "bottom"
            if width < tabs_width and not wrapped:
                app.favorites_tab.pack_configure(side="bottom", anchor="w", before=app.tab_buttons[0])
            elif width >= tabs_width and wrapped:
                app.favorites_tab.pack_configure(side="left", anchor="center", after=app.tab_buttons[1])

    def arrange_search(self, _=None):
        app = self.app
        if app.closing:
            return
        narrow = (
            app.search_row.winfo_width()
            < app.order_controls.winfo_reqwidth() + app.filter_controls.winfo_reqwidth() + theme.px(180)
        )
        side = "bottom" if narrow else "right"
        if app.order_controls.pack_info()["side"] != side:
            app.order_controls.pack_configure(side=side, pady=(4, 0) if narrow else 0)

    def paste_into_search(self, event):
        if self.app.imports.paste_screenshot(event) != "break":
            self.app.search_box.event_generate("<<Paste>>")
        return "break"

    def click_tag(self, event):
        """A click on a tag, not the end of dragging a selection over it."""
        app = self.app
        if app.info_text.tag_ranges("sel") or app.search_mode.get() != "library":
            return
        name = next(
            (each[4:] for each in app.info_text.tag_names(f"@{event.x},{event.y}") if each.startswith("tag:")),
            None,
        )
        if name is not None:
            app.filters.toggle_tag(name)

    def info_scrolled(self, first, last):
        self.app.info_bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.app.info_bar.grid_remove()
        else:
            self.app.info_bar.grid()

    def select_info(self, _=None):
        self.app.info_text.tag_add("sel", "details", "end-1c")
        return "break"

    def info_context(self, event):
        app = self.app
        app.info_text.focus_set()
        app.info_menu.entryconfigure(0, state="normal" if app.info_text.tag_ranges("sel") else "disabled")
        # Over a tag of a library comic, the menu also hides the comics that have it.
        if app.info_menu.index("end") > 1:
            app.info_menu.delete(2, "end")
        name = next(
            (each[4:] for each in app.info_text.tag_names(f"@{event.x},{event.y}") if each.startswith("tag:")),
            None,
        )
        if name and name != NO_TAGS and app.search_mode.get() == "library":
            start, end = app.info_text.tag_ranges("tag:" + name)[:2]
            spelling = app.info_text.get(start, end)
            app.info_menu.add_separator()
            app.info_menu.add_command(
                label=tr("Hide comics tagged “{tag}”", tag=spelling),
                command=lambda: app.filters.toggle_hidden(name, spelling),
            )
        app.info["menu"] = menus.popup(app.info_menu, event.x_root, event.y_root)
        return "break"

    def wheel_scrolls_info(self, widget):
        widget.bindtags(("InfoWheel",) + widget.bindtags())
        for child in widget.winfo_children():
            if child not in (self.app.info_text, self.app.info_bar):
                self.wheel_scrolls_info(child)

    def copy_jm(self, event):
        """A click on a JM number copies it, when the click selected just that row."""
        app = self.app
        if (
            app.tree.identify_region(event.x, event.y) != "cell"
            or app.tree.column(app.tree.identify_column(event.x), "id") != "JM"
        ):
            return
        row = app.tree.identify_row(event.y)
        if row and app.tree.selection() == (row,):
            key = app.tree.set(row, "JM")
            app.root.clipboard_clear()
            app.root.clipboard_append(key)
            app.footer.say(tr("Copied {key}", key=key), "ok")
