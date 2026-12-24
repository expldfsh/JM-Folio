"""Construction of menus, search controls, panels and the task footer."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING

from PIL import Image, ImageTk

from jmfolio import i18n
from jmfolio.app_paths import FROZEN, VERSION, resource_dir
from jmfolio.desktop.constants import (
    BROWSE_LABELS,
    COLUMN_LABELS,
    PANEL_WRAP,
    SIDE_WIDTH,
    THEMES,
    VIEW_LABELS,
    ZOOMS,
)
from jmfolio.desktop.help_text import hint, online_read_hint
from jmfolio.desktop.metadata import natural
from jmfolio.desktop.progress import task_operation
from jmfolio.desktop.table import Catalog, Checkboxes, trade_column_widths
from jmfolio.i18n import LANGUAGES, tr
from jmfolio.library.tags import TagOptions
from jmfolio.ui import dialogs, menus, task_feedback, theme, toolbar
from jmfolio.ui.card_view import CardView
from jmfolio.ui.dialogs import Tooltip, WrapLabel
from jmfolio.ui.library_panel import LibraryPanel
from jmfolio.ui.tag_panel import TagPanel
from jmfolio.updates import updater

if TYPE_CHECKING:
    from jmfolio.desktop.app import Application


def build_menus(app: Application):
    # Occasional library actions live in the Library menu; the toolbar keeps the two ways to add comics.
    app.menubar = tk.Menu(app.root)
    app.library_menu = tk.Menu(app.menubar, tearoff=False)
    app.library_menu.add_command(label=tr("Switch library…"), command=app.startup.switch_library)
    app.library_menu.add_command(label=tr("Export to Excel…"), command=app.imports.export)
    app.library_menu.add_command(label=tr("Recently Deleted…"), command=app.files.recently_deleted)
    app.library_menu.add_command(label=tr("Task list…"), command=app.task_list.show)
    app.library_menu.add_command(label=tr("Download settings…"), command=app.window.download_settings)
    app.library_menu.add_separator()
    app.library_menu.add_command(label=tr("Connect to database…"), command=app.cloud.show)
    app.library_menu.add_command(label=tr("Show in folder"), command=lambda: app.files.open_folder(app.library))
    app.library_menu.add_separator()
    app.library_menu.add_command(
        label=tr("About JMFolio…"),
        command=lambda: messagebox.showinfo(
            tr("About JMFolio"),
            tr("JMFolio is an open-source project for technical research and discussion, released under the MIT License.")
            + "\n\n"
            + tr(
                "The software is provided “as is”, without warranty of any kind, express or implied. "
                "See {file} for the full license and disclaimer.",
                file="licenses/JMFolio-LICENSE.txt" if FROZEN else "LICENSE",
            )
            + "\n\n"
            + tr("Version {version}", version=VERSION),
            parent=app.root,
        ),
    )
    # View: how the list looks, and the zoom of the whole interface, from half the usual size to twice.
    app.view_menu = tk.Menu(app.menubar, tearoff=False)
    app.view_var = tk.StringVar(value=app.view_mode)
    app.zoom_var = tk.StringVar(value=str(theme.zoom))
    for mode, label in VIEW_LABELS.items():
        app.view_menu.add_radiobutton(
            label=tr(label),
            variable=app.view_var,
            value=mode,
            command=lambda: app.catalog.set_view(app.view_var.get()),
        )
    app.view_menu.add_separator()
    app.view_menu.add_command(label=tr("Zoom (the window opens again)"), state="disabled")
    for zoom in ZOOMS:
        app.view_menu.add_radiobutton(
            label=f"{zoom:.0%}", variable=app.zoom_var, value=str(zoom), command=app.startup.change_zoom
        )
    if menus.OWN:
        # The system's menu bar cannot follow the appearance: a row of JMFolio's own stands in for it, with the same menus.
        app.menu_row = menus.MenuBar(app.root)
        app.menu_row.pack(fill="x")
        app.menu_row.add(tr("Library"), app.library_menu)
        app.menu_row.add(tr("View"), app.view_menu)
    else:
        app.menubar.add_cascade(label=tr("Library"), menu=app.library_menu)
        app.menubar.add_cascade(label=tr("View"), menu=app.view_menu)
        app.root.configure(menu=app.menubar)


def build_header(app: Application):
    app.header = ttk.Frame(app.root, padding=14)
    app.header.pack(fill="x")
    app.header.columnconfigure(0, weight=1)
    app.brand = ttk.Frame(app.header)
    app.brand.grid(row=0, column=0, sticky="w")
    # The name is set in Comic Sans MS where the system has it, as Windows and macOS do, else in the serif it had.
    heading_family = "Comic Sans MS" if "Comic Sans MS" in tkfont.families() else "Georgia"
    app.heading_font = tkfont.Font(family=heading_family, size=14, weight="bold")
    # The program's icon stands before its name, as tall as the name's line.
    try:
        with Image.open(resource_dir() / "assets" / "JMFolio-128.png") as picture:
            app.heading_icon = ImageTk.PhotoImage(
                picture.convert("RGBA").resize(
                    (app.heading_font.metrics("linespace"),) * 2, Image.Resampling.LANCZOS
                )
            )
    except OSError:
        app.heading_icon = None
    if app.heading_icon is not None:
        ttk.Label(app.brand, image=app.heading_icon).pack(side="left", padx=(0, 8))
    app.heading = ttk.Label(app.brand, text="JMFolio", font=app.heading_font)
    app.heading.pack(side="left")

    app.file_actions = ttk.Frame(app.header)
    app.file_actions.grid(row=0, column=2, sticky="e")
    app.import_button = toolbar.button(app.file_actions, tr("Import"), app.window.show_import_menu)
    app.tools_button = toolbar.button(app.file_actions, tr("Library tools"), app.window.show_tools_menu)
    app.import_button.pack(side="left", padx=3)
    app.tools_button.pack(side="left", padx=3)
    app.login_button = ttk.Button(app.header, text=tr("Open JM connection page"), command=app.browser.open_explore, width=0)
    app.login_button.grid(row=0, column=1, padx=6, sticky="e")

    app.header.bind("<Configure>", app.window.arrange_header)


def build_search(app: Application):
    app.query = tk.StringVar()
    app.status = tk.StringVar()
    app.details = tk.StringVar()
    app.search = ttk.Frame(app.root, padding=(14, 0))
    app.search.pack(fill="x")
    # Two tabs above the search box say where it searches. My library filters the catalog while you type and
    # never goes online; Explore JMComic searches on Enter or with the button. The current tab is bold and underlined.
    app.tabs = ttk.Frame(app.search)
    app.tabs.pack(fill="x", pady=(0, 8))
    # Pack the connection controls first so they can wrap below the tabs on narrow windows.
    app.jm_controls = ttk.Frame(app.tabs)
    app.jm_controls.pack(side="right", anchor="e")
    app.jm_status_font = tkfont.nametofont("TkDefaultFont").copy()
    app.jm_status_font.configure(weight="bold")
    app.jm_status = ttk.Label(app.jm_controls, font=app.jm_status_font, cursor="hand2", takefocus=True)
    app.jm_status.pack(side="left")
    for key in ("<Button-1>", "<Return>", "<space>"):
        app.jm_status.bind(key, lambda _: app.route_panel.show())
    hint(app.jm_status, lambda: app.browser.connection_hint() + "\n" + tr("Click to view JM connection and routes."))
    app.disconnect_button = ttk.Button(
        app.jm_controls, text=tr("Disconnect from JMComic"), command=app.session.disconnect
    )
    hint(app.disconnect_button, tr("Stop using JMComic for now. Your saved login stays in this library."))
    app.tab_choices = ttk.Frame(app.tabs)
    app.tab_choices.pack(side="left")
    # Large enough to be seen as the two places to look in, not as a caption of the box.
    app.tab_font = tkfont.nametofont("TkDefaultFont").copy()
    app.tab_font.configure(size=app.tab_font.cget("size") + 5)
    app.current_tab_font = app.tab_font.copy()
    app.current_tab_font.configure(weight="bold", underline=True)
    app.style.layout(
        "Tab.TRadiobutton",
        [("Radiobutton.padding", {"sticky": "nswe", "children": [("Radiobutton.label", {"sticky": "nswe"})]})],
    )
    app.style.configure(
        "Tab.TRadiobutton", font=app.tab_font, padding=(0, 4, 32, 6), foreground=theme.color("muted")
    )
    app.style.map(
        "Tab.TRadiobutton",
        font=[("selected", app.current_tab_font)],
        foreground=[("selected", theme.color("strong")), ("active", theme.color("strong"))],
    )
    app.search_mode = tk.StringVar(value="library")
    app.tab_buttons = []
    for value, label in (
        ("library", tr("My library")),
        ("jm", tr("Explore JMComic")),
        ("favorites", tr("My favorites")),
    ):
        # The current tab is bold, which is wider: each tab has the room of its bold name, so that none is cut short.
        app.tab_buttons.append(
            ttk.Radiobutton(
                app.tab_choices,
                text=label,
                value=value,
                variable=app.search_mode,
                command=app.browser.set_search_mode,
                style="Tab.TRadiobutton",
                cursor="hand2",
                width=-(-app.current_tab_font.measure(label) // max(app.tab_font.measure("0"), 1)) + 1,
            )
        )
        if value != "favorites":
            app.tab_buttons[-1].pack(side="left")
    # Shown while an account is logged in (see update_login_button).
    app.favorites_tab = app.tab_buttons[-1]
    for row in (app.tabs, app.tab_choices, app.jm_controls):
        row.bind("<Configure>", app.window.arrange_tabs)
    app.search_row = ttk.Frame(app.search)
    app.search_row.pack(fill="x", pady=(0, 4))
    # Keep view and sort together. On narrow windows they can move below the search field.
    app.order_controls = ttk.Frame(app.search_row)
    app.order_controls.pack(side="right", anchor="e")
    app.multi_select = tk.BooleanVar(value=False)
    app.multi_button = ttk.Checkbutton(
        app.order_controls, text=tr("Multi-select"), variable=app.multi_select, command=app.browser.show_checkboxes
    )
    app.multi_button.pack(side="right", padx=(12, 0))

    app.display_button = toolbar.button(app.order_controls, tr("View & sort"), app.window.show_display)
    app.display_button.pack(side="right", padx=(8, 0))
    app.filter_controls = ttk.Frame(app.search_row)
    app.filter_controls.pack(side="right")
    app.tag_panel = TagPanel(
        app.root,
        app.library,
        TagOptions(app.tag_filter, app.hidden_tags, app.tag_counts, app.hidden_counts),
        lambda: len(app.sort_data),
        app.filters.toggle_tag,
        app.filters.toggle_hidden,
        app.filters.clear_tags,
        lambda: app.filters.set_hidden_tags({}),
        natural,
        hint,
    )
    app.filter_button = toolbar.button(app.filter_controls, tr("Filter"), app.filters.show_filters)
    app.filter_button.pack(side="left", padx=(8, 0))
    app.random_button = toolbar.random_button(app.filter_controls, app.catalog.pick_random)
    app.random_button.pack(side="left", padx=(8, 0))
    app.style.configure("Chip.TButton", padding=(6, 1), width=0)
    app.tag_row = ttk.Frame(app.search, height=1)
    app.tag_row.bind("<Configure>", app.filters.flow_tags)

    # Next to the box in the JMComic tab only.
    app.search_button = ttk.Button(
        app.filter_controls, text=tr("Search JMComic"), command=app.browser.run_jm_search
    )
    # The box is what this row is for: taller than a plain entry, with room above and below what is typed.
    app.style.configure("Search.TEntry", padding=(theme.px(8), theme.px(8)))
    app.search_box = ttk.Entry(app.search_row, textvariable=app.query, style="Search.TEntry")
    app.search_box.pack(side="left", fill="x", expand=True)
    for controls in (app.search_row, app.filter_controls, app.order_controls):
        controls.bind("<Configure>", app.window.arrange_search)
    dialogs.set_placeholder(app.search_box, app.query, tr("Title, author, tag or JM number · filters as you type"))
    app.search_box.bind("<Return>", app.browser.run_jm_search)
    app.root.bind(f"<{app.MOD}-v>", app.imports.paste_screenshot)

    app.search_box.bind(f"<{app.MOD}-v>", app.window.paste_into_search)
    app.body = ttk.Frame(app.root, padding=14)
    app.body.pack(fill="both", expand=True)

    # While disconnected, replace the entire results area, including the details and search controls.
    app.connect_page = ttk.Frame(app.root)
    canvas = tk.Canvas(app.connect_page, highlightthickness=0, background=theme.color("frame"))
    scroll = ttk.Scrollbar(app.connect_page, command=canvas.yview)
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    panel = ttk.Frame(canvas, padding=theme.px(8))
    content = canvas.create_window(0, 0, anchor="n", window=panel)
    wrap = min(470, int(755 / theme.zoom))

    def arrange_prompt(_):
        if app.closing:
            return
        width, height = canvas.winfo_width(), canvas.winfo_height()
        needed = panel.winfo_reqheight()
        canvas.coords(content, width // 2, max(0, (height - needed) // 2))
        canvas.configure(scrollregion=(0, 0, width, max(height, needed)))
        if needed > height and not scroll.winfo_manager():
            scroll.pack(side="right", fill="y", before=canvas)
        elif needed <= height and scroll.winfo_manager():
            scroll.pack_forget()

    canvas.bind("<Configure>", arrange_prompt)
    panel.bind("<Configure>", arrange_prompt)
    app.connect_title = ttk.Label(panel, font=app.current_tab_font)
    app.connect_title.pack(pady=(0, theme.px(10)))
    WrapLabel(
        panel, wrap,
        text=tr("Connect to search JMComic, read online or access your favorites. Local comics are always available."),
        justify="center",
    ).pack()
    app.route_panel.build_selector(panel, wrap)
    app.connect_button = ttk.Button(panel, style="Read.TButton", command=app.session.connect)
    app.connect_button.pack(pady=theme.px(16))
    WrapLabel(
        panel, wrap, style="Empty.TLabel", justify="center",
        text=tr("JMFolio will contact JMComic directly. A saved login will be checked after connecting."),
    ).pack()
    app.connect_error = WrapLabel(panel, wrap, justify="center", foreground=theme.color("error"))

    def reveal(event):
        if scroll.winfo_manager():
            top = event.widget.winfo_rooty() - panel.winfo_rooty()
            margin = max(0, (canvas.winfo_height() - event.widget.winfo_height()) // 2)
            canvas.yview_moveto(max(0, top - margin) / max(1, panel.winfo_reqheight()))

    for control in (app.route_panel.selector, app.route_panel.settings, app.connect_button):
        control.bind("<FocusIn>", reveal, add="+")
    for widget in (canvas, panel, *panel.winfo_children()):
        widget.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        if app.WINDOWING == "x11" and tk.TkVersion < 9:
            widget.bind("<Button-4>", lambda _: canvas.yview_scroll(-1, "units"))
            widget.bind("<Button-5>", lambda _: canvas.yview_scroll(1, "units"))


def build_details(app: Application):
    app.side = ttk.Frame(app.body, width=theme.px(SIDE_WIDTH), padding=8)
    app.side.pack(side="right", fill="y")
    app.side.pack_propagate(False)
    # The side is one read-only text that scrolls as a whole when it does not fit: at its top the buttons of one library
    # comic, of several, or of a JM search result (one of three panels, in a frame put into the text), below them the
    # cover and the details. The details can be selected and copied. details and result_details keep the same words for
    # whoever reads them back.
    app.info_frame = ttk.Frame(app.side)
    app.info_frame.pack(fill="both", expand=True)
    app.info = {"shown": None, "key": None, "photo": None, "menu": None}
    app.info_text = tk.Text(
        app.info_frame,
        wrap="word",
        width=1,
        height=1,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        padx=0,
        pady=0,
        font="TkDefaultFont",
        background=app.style.lookup("TFrame", "background"),
        takefocus=False,
        state="disabled",
    )
    # Over the buttons the pointer is a window's, not the text's.
    app.panels = ttk.Frame(
        app.info_text, padding=(0, 0, 0, 10), cursor="left_ptr" if app.WINDOWING == "x11" else "arrow"
    )
    app.panels.columnconfigure(0, weight=1)
    app.single_panel = LibraryPanel(
        app.panels,
        {
            "read": app.reading.read,
            "download": app.selection.download_one,
            "save": app.selection.save_one,
            "import": lambda: app.imports.import_zip_for(app.catalog.current()),
            "comments": lambda: (
                app.selection.show_comments(
                    app.catalog.current()[2:], app.catalog.comic_title(app.catalog.current())
                )
                if app.catalog.current()
                else None
            ),
            "edit": app.catalog.edit,
            "verify": app.review.verify_selected,
            "manage": app.files.manage_files,
            "delete": app.files.delete_entry,
            "review": app.review.review_ocr,
            "upload": lambda: (
                app.remote.upload_selected([app.catalog.current()])
                if app.catalog.current() and app.catalog.selection_for(app.catalog.current()).can_write
                else None
            ),
            "compare": app.remote.resolve_editions,
        },
        PANEL_WRAP,
    )
    app.multi_panel = ttk.Frame(app.panels)
    app.multi_text = tk.StringVar()
    WrapLabel(app.multi_panel, PANEL_WRAP, textvariable=app.multi_text, justify="left").pack(
        anchor="w", pady=(0, 8)
    )
    # Each batch action takes the selection of the moment it is clicked.
    app.multi_download = ttk.Button(app.multi_panel, command=lambda: app.selection.download_selected())
    app.multi_download.pack(fill="x", pady=2)
    app.multi_upload = ttk.Button(
        app.multi_panel,
        text=tr("Upload selected to cloud"),
        command=lambda: app.remote.upload_selected(app.catalog.selected_keys()),
    )
    app.multi_upload.pack(fill="x", pady=2)
    # Shown while some of the selected comics have different editions here and in the cloud.
    app.multi_use_cloud = ttk.Button(
        app.multi_panel, command=lambda: app.remote.use_cloud_editions(app.catalog.selected_keys())
    )
    app.multi_use_local = ttk.Button(
        app.multi_panel, command=lambda: app.remote.use_local_editions(app.catalog.selected_keys())
    )
    hint(
        app.multi_use_cloud,
        tr(
            "Download the cloud's editions that are not on this computer, then move the ones here that the cloud "
            "does not have to Recently Deleted."
        ),
        app.help_text.waiting_reason,
    )
    hint(
        app.multi_use_local,
        tr(
            "Upload the editions on this computer that the cloud does not have, then delete the cloud's editions "
            "that are not here from R2, for everyone who uses the bucket."
        ),
        lambda: (
            tr("Connect with cloud write access to upload.")
            if not app.cloud.writable
            else app.help_text.waiting_reason()
        ),
    )
    app.multi_verify = ttk.Button(app.multi_panel, command=app.review.verify_selected)
    app.multi_verify.pack(fill="x", pady=2)
    app.multi_export = ttk.Button(
        app.multi_panel,
        text=tr("Export selected to Excel…"),
        command=lambda: app.imports.export(app.catalog.selected_keys()),
    )
    app.multi_export.pack(fill="x", pady=2)
    app.multi_trash = ttk.Button(
        app.multi_panel,
        text=tr("Move selected to Recently Deleted"),
        command=lambda: app.files.delete_entries(app.catalog.selected_keys()),
    )
    app.multi_trash.pack(fill="x", pady=2)
    app.result_panel = ttk.Frame(app.panels)
    app.result_actions = ttk.Frame(app.result_panel)
    app.result_actions.pack(fill="x")
    app.result_choices = [ttk.Button(app.result_actions) for _ in range(10)]
    app.result_state = tk.StringVar()
    app.result_details = tk.StringVar()
    app.result_feedback = ttk.Frame(app.result_panel)
    app.transfer_label = WrapLabel(
        app.result_feedback, PANEL_WRAP, textvariable=app.result_state, justify="left", font="TkHeadingFont"
    )
    app.transfer_label.pack(anchor="w", pady=(theme.px(4), theme.px(4)))
    app.transfer_bar = task_feedback.ProgressBar(app.result_feedback)
    # The panels stay at the top of the text, as wide as it; show_info replaces what follows the mark details.
    app.info_text.configure(state="normal")
    app.info_text.window_create("1.0", window=app.panels)
    app.info_text.insert("end", "\n")
    app.info_text.mark_set("details", "end-1c")
    app.info_text.mark_gravity("details", "left")
    app.info_text.configure(state="disabled")
    app.info_text.bind("<Configure>", lambda event: app.panels.columnconfigure(0, minsize=event.width), add="+")
    app.info_text.tag_configure("cover", justify="center", spacing3=8)
    # A tag in the details filters the library by it when clicked; the ones the filter has are underlined.
    app.info_text.tag_configure("tag", foreground=theme.color("accent"))
    app.info_text.tag_configure("tag-on", underline=True)
    # The color of a part of the text is not an option of the widget, so the change of appearance is told here.
    theme.listeners.append(lambda: app.info_text.tag_configure("tag", foreground=theme.color("accent")))
    app.info_text.tag_bind("tag", "<Enter>", lambda _: app.info_text.configure(cursor="hand2"))
    app.info_text.tag_bind("tag", "<Leave>", lambda _: app.info_text.configure(cursor=""))
    app.info_text.tag_bind("tag", "<ButtonRelease-1>", app.window.click_tag)
    # A thin bar without arrows, shown only while there is more than fits. Its place stays reserved, so the text
    # does not wrap differently when it appears.
    app.style.layout(
        "Info.Vertical.TScrollbar",
        [
            (
                "Vertical.Scrollbar.trough",
                {"sticky": "ns", "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]},
            )
        ],
    )
    app.style.configure("Info.Vertical.TScrollbar", arrowsize=8, gripcount=0)
    app.info_bar = ttk.Scrollbar(app.info_frame, style="Info.Vertical.TScrollbar", command=app.info_text.yview)
    app.info_text.configure(yscrollcommand=app.window.info_scrolled)
    app.info_text.grid(row=0, column=0, sticky="nsew")
    app.info_bar.grid(row=0, column=1, sticky="ns", padx=(2, 0))
    app.info_bar.grid_remove()
    app.info_frame.columnconfigure(0, weight=1)
    app.info_frame.columnconfigure(1, minsize=app.info_bar.winfo_reqwidth() + 2)
    app.info_frame.rowconfigure(0, weight=1)
    app.info_menu = tk.Menu(app.info_text, tearoff=False)
    app.info_menu.add_command(label=tr("Copy"), command=lambda: app.info_text.event_generate("<<Copy>>"))
    app.info_menu.add_command(label=tr("Select all"), command=app.window.select_info)
    # Tk gives a read-only text the focus on a click on Windows only; without it the selection does not show
    # and the copy shortcut goes elsewhere.
    app.info_text.bind("<Button-1>", lambda _: app.info_text.focus_set(), add="+")
    for key_event in (f"<{app.MOD}-a>", f"<{app.MOD}-A>"):
        app.info_text.bind(key_event, app.window.select_info)
    for button_event in ("<Button-3>",) + (
        ("<Button-2>", "<Control-Button-1>") if app.WINDOWING == "aqua" else ()
    ):
        app.info_text.bind(button_event, app.window.info_context)
    # The wheel scrolls the side from anywhere on it, over its buttons too.
    app.root.bind_class(
        "InfoWheel", "<MouseWheel>", lambda event: app.info_text.event_generate("<MouseWheel>", delta=event.delta)
    )
    if tk.TkVersion >= 9:
        app.root.bind_class(
            "InfoWheel",
            "<TouchpadScroll>",
            lambda event: app.info_text.event_generate("<TouchpadScroll>", delta=event.delta),
        )
    elif app.WINDOWING == "x11":
        app.root.bind_class("InfoWheel", "<Button-4>", lambda _: app.info_text.yview_scroll(-3, "units"))
        app.root.bind_class("InfoWheel", "<Button-5>", lambda _: app.info_text.yview_scroll(3, "units"))
    app.window.wheel_scrolls_info(app.side)
    app.window.wheel_scrolls_info(app.panels)


def build_results(app: Application):
    # Above the list in JM mode.
    app.result_bar = ttk.Frame(app.body)
    app.result_text = tk.StringVar()
    ttk.Button(app.result_bar, text=tr("Back to library"), command=lambda: app.catalog.go_to_library(None)).pack(
        side="right"
    )
    app.more_button = ttk.Button(app.result_bar, text=tr("More results"), command=app.browser.more_results)
    # Each list is loaded only when explicitly selected.
    app.browse_choice = tk.StringVar()
    for kind, label in BROWSE_LABELS.items():
        hint(
            ttk.Radiobutton(
                app.result_bar,
                text=tr(label),
                value=kind,
                variable=app.browse_choice,
                style="Toolbutton",
                command=lambda: app.browser.browse_jm(app.browse_choice.get()),
            ),
            tr(
                {
                    "day": "The comics viewed most on JMComic today.",
                    "week": "The comics viewed most on JMComic this week.",
                    "month": "The comics viewed most on JMComic this month.",
                    "latest": "The comics added to JMComic last.",
                }[kind]
            ),
            lambda: tr("A search is running. Wait for it to finish."),
        ).pack(side="left", padx=(0, 4))
    app.refresh_button = ttk.Button(
        app.result_bar, text=tr("Refresh"), command=lambda: app.browser.browse_jm(again=True)
    )
    app.refresh_button.pack(side="left", padx=(4, 10))
    hint(
        app.refresh_button,
        tr("Ask JMComic for this list again."),
        lambda: tr("Only JMComic's own lists are refreshed. To search again, press Enter in the search box."),
    )
    app.result_label = ttk.Label(app.result_bar, textvariable=app.result_text)
    app.result_label.pack(side="left")
    # Which hidden tags a search left out, while the pointer rests on what it found.
    Tooltip(
        app.result_label,
        lambda: (
            tr(
                "JMComic left out the comics with these hidden tags: {tags}. Rankings and the newest uploads "
                "are not filtered.",
                tags="、".join(app.jm_results["exclude"]),
            )
            if app.search_mode.get() == "jm" and app.jm_results["text"] and app.jm_results["exclude"]
            else ""
        ),
    )
    # Above the list in My favorites.
    app.favorite_bar = ttk.Frame(app.body)
    app.favorite_text = tk.StringVar()
    ttk.Button(app.favorite_bar, text=tr("Back to library"), command=lambda: app.catalog.go_to_library(None)).pack(
        side="right"
    )
    app.favorite_more = ttk.Button(app.favorite_bar, text=tr("Load all"), command=app.browser.favorite_action)
    hint(
        app.favorite_more,
        lambda: {
            tr("Load the rest"): tr("Try the page that failed again. Scrolling down goes on from there."),
            tr("Stop loading"): tr("Stop after the page that is on its way."),
            tr("Load all"): tr(
                "Fetch every favorite that is not loaded yet, a page after another. With many favorites "
                "this asks JMComic many times."
            ),
        }.get(str(app.favorite_more.cget("text")), ""),
    )
    # The account's folders, shown once it is known to have any (see show_favorite_bar).
    app.folder_label = ttk.Label(app.favorite_bar, text=tr("Folder:"))
    app.folder_box = ttk.Combobox(app.favorite_bar, state="readonly", width=18)
    app.folder_box.bind("<<ComboboxSelected>>", app.browser.choose_folder)
    hint(app.folder_box, tr("Show one of the account's folders of favorites, or all favorites."))
    app.favorite_relogin = ttk.Button(
        app.favorite_bar, text=tr("Log in again…"), command=lambda: app.account.log_in(again=True)
    )
    app.favorite_refresh = ttk.Button(
        app.favorite_bar, text=tr("Refresh"), command=lambda: app.browser.show_favorites(reload_page=1)
    )
    app.favorite_refresh.pack(side="left", padx=(0, 6))
    ttk.Button(app.favorite_bar, text=tr("Manage JM folders…"),
               command=app.jm_tools.folders).pack(side="left", padx=(0, 8))
    hint(app.favorite_refresh, tr("Ask JMComic for your favorites again."))
    ttk.Label(app.favorite_bar, textvariable=app.favorite_text).pack(side="left")
    # The column of boxes that Multi-select shows is the last one, so the values of the others keep their places.
    app.tree = Catalog(
        app.body,
        columns=(*COLUMN_LABELS, "check"),
        displaycolumns=tuple(COLUMN_LABELS),
        show="headings",
        selectmode="extended",
    )
    app.scroll = ttk.Scrollbar(app.body, command=app.tree.yview)
    app.scroll.pack(side="right", fill="y")
    app.tree.configure(yscrollcommand=app.browser.list_scrolled)
    # The window's width goes to the title and the author; the JM number and the status keep theirs.
    for c, w, narrowest in zip(COLUMN_LABELS, (100, 225, 112, 85, 126), (80, 90, 50, 70, 98)):
        app.tree.heading(c, text=tr(COLUMN_LABELS[c]), command=lambda name=c: app.catalog.sort_catalog(name))
        app.tree.column(c, width=theme.px(w), minwidth=theme.px(narrowest), stretch=c in ("Title", "Author"))
    app.list_boxes = Checkboxes(app.tree)
    trade_column_widths(app.tree, fixed=("check",))

    app.tree.bind("<ButtonRelease-1>", app.window.copy_jm, add="+")
    app.tree.bind("<<TreeviewSelect>>", app.catalog.detail, add="+")
    # The same rows as cards or as a grid of covers, in place of the table (see set_view).
    app.cards = CardView(
        app.body,
        app.tree,
        app.catalog.card_about,
        app.catalog.card_picture,
        app.reading.open_selected,
        app.files.delete_selection,
        app.catalog.select_all,
        app.MOD,
    )
    app.cards.scrolled = app.browser.list_scrolled
    app.tree.watcher = app.cards
    app.tree.bind(
        "<Double-1>", lambda event: app.reading.open_selected() if app.tree.identify_row(event.y) else None
    )
    app.tree.bind("<Return>", app.reading.open_selected)
    app.tree.bind(f"<{app.MOD}-a>", app.catalog.select_all)
    app.tree.bind(f"<{app.MOD}-A>", app.catalog.select_all)
    app.tree.bind("<Delete>", app.files.delete_selection)
    # Shown over the list when it is empty (see show_empty_state).
    app.style.configure("Empty.TLabel", background=theme.color("window"), foreground=theme.color("muted"))
    app.empty_label = WrapLabel(app.body, 440, style="Empty.TLabel", anchor="center", justify="center", padding=12)
    app.jm_hint = ttk.Button(app.body)


def build_footer(app: Application):
    # Placed before the list, so a short window shrinks the list and keeps the footer.
    app.footer_frame = ttk.Frame(app.root, padding=(6, 6))
    app.footer_frame.pack(side="bottom", fill="x", before=app.body)
    # Clip long status text to the space left by the settings. Keep room for two lines of feedback at every zoom.
    app.status_area = ttk.Frame(
        app.footer_frame,
        width=theme.px(220),
        height=tkfont.nametofont("TkDefaultFont").metrics("linespace") * 2 + theme.px(14),
    )
    app.status_area.pack(side="left", fill="both", expand=True, padx=(0, theme.px(8)))
    app.status_area.pack_propagate(False)
    app.status_font = tkfont.nametofont("TkDefaultFont").copy()
    app.status_font.configure(size=round(app.status_font.cget("size") * 1.5))
    app.status_label = ttk.Label(app.status_area, textvariable=app.status, padding=8, font=app.status_font)
    app.status_label.pack(fill="both", expand=True)
    app.status_notice = WrapLabel(
        app.root,
        360,
        font=app.status_font,
        anchor="center",
        justify="center",
        takefocus=False,
        background=theme.color("tooltip"),
        relief="solid",
        borderwidth=1,
        padding=(theme.px(20), theme.px(10)),
    )
    app.status_notice_timer = None

    app.status.trace_add("write", app.footer.show_status)
    # Reserve the same space while idle. Register this side first so long settings cannot hide progress.
    app.task_summary = task_feedback.TaskStrip(
        app.status_area, app.task_list.show, app.progress.task_status, task_operation
    )
    # Updates come from the signed list on the releases page (see updater.py). A newer version downloads
    # in the background and installs when JMFolio restarts; copies that cannot update themselves open the page.
    app.updates = {
        "found": None,
        "ready": updater.pending(),
        "error": "",
        "progress": None,
        "busy": False,
        "checked": False,
        "window": None,
    }

    app.update_button = ttk.Button(app.footer_frame, text=tr("Check for updates"), command=app.footer.open_updates)
    app.update_button.pack(side="right", padx=8, pady=4)
    app.version_label = ttk.Label(app.footer_frame, text=tr("Version {version}", version=VERSION))
    app.version_label.pack(side="right")
    # The language is saved in the library; the window reopens to show it.
    app.language_choice = tk.StringVar(value=LANGUAGES[i18n.language])
    app.language_box = ttk.Combobox(
        app.footer_frame,
        textvariable=app.language_choice,
        values=list(LANGUAGES.values()),
        state="readonly",
        width=8,
    )
    app.language_box.pack(side="right", padx=(0, 10))
    app.language_label = ttk.Label(app.footer_frame, text=tr("Language:"))
    app.language_label.pack(side="right", padx=(0, 4))
    app.language_box.bind("<<ComboboxSelected>>", app.startup.change_language)
    # The appearance is saved in the library too, and changes at once: light, dark, or whichever the system uses.
    app.theme_choice = tk.StringVar(value=tr(THEMES[app.theme_setting]))
    app.theme_box = ttk.Combobox(
        app.footer_frame,
        textvariable=app.theme_choice,
        values=[tr(label) for label in THEMES.values()],
        state="readonly",
        width=12,
    )
    app.theme_box.pack(side="right", padx=(0, 10))
    app.theme_label = ttk.Label(app.footer_frame, text=tr("Appearance:"))
    app.theme_label.pack(side="right", padx=(0, 4))

    app.footer_frame.bind("<Configure>", app.footer.arrange_footer, add="+")
    app.theme_box.bind("<<ComboboxSelected>>", app.footer.change_theme)
    app.root.bind("<FocusIn>", app.footer.follow_system, add="+")


def bind_hints(app: Application):
    hint(app.tools_button, tr("Check all comics for JM updates or test the JM connection."))
    hint(
        app.import_button,
        lambda: (
            tr("Import files or recognize a screenshot from the clipboard.")
            + (" " + tr("You can also drag files into the window.") if app.DROPS else "")
        ),
        app.help_text.busy_reason,
    )
    hint(
        app.login_button,
        lambda: (
            tr("Open Explore to connect to JMComic. This does not send a request.")
            if not app.session.connected else
            tr(
                "Your JMComic account: its level and coins, the daily check-in, its page on the website, and logging out."
            )
            if app.JM.user
            else tr("Log in for account-only comics. You can keep your login in this library.")
        ),
    )
    for button in app.single_panel.buttons.values():
        hint(button, why=app.help_text.action_reason)
    hint(
        app.single_panel.buttons["read"],
        lambda: (
            tr("Open the reader on this comic, at the page you stopped at.")
            if app.catalog.current() and app.catalog.readable().get(app.catalog.current())
            else online_read_hint()
        ),
    )
    hint(
        app.single_panel.buttons["review"],
        tr("Go through what was recognized from the screenshot where it differs from the saved details."),
    )
    for button in app.single_panel.controls + app.result_choices:
        hint(button, why=app.help_text.waiting_reason)
    hint(
        app.multi_download,
        tr(
            "Download every selected comic that has no file yet. Those that can be read or are downloading are skipped."
        ),
        app.help_text.missing_reason,
    )
    hint(
        app.multi_verify,
        tr("Check the details and ZIPs of each selected comic, one after another."),
        app.help_text.waiting_reason,
    )
    hint(app.multi_export, why=app.help_text.busy_reason)
    hint(app.multi_trash, why=app.help_text.busy_reason)
    hint(app.search_button, why=app.help_text.search_reason)
    hint(
        app.filter_button,
        tr("Filter by tags, storage location or status. Saved hidden tags stay visible below the search box."),
    )
    hint(
        app.random_button,
        app.catalog.random_hint,
        tr("No comics to pick from. Import a comic or adjust your search and filters."),
    )
    hint(
        app.multi_button,
        tr(
            "Tick several comics to act on them together: a click on a comic ticks or unticks it. Without it, hold {key} and click, "
            "or hold Shift and click to select a range.",
            key="Command" if app.WINDOWING == "aqua" else "Ctrl",
        ),
        lambda: tr("Results on JMComic are handled one at a time."),
    )
    hint(
        app.display_button,
        lambda: (
            tr("The order of the results. JMComic does the sorting, so another order searches again.")
            if app.search_mode.get() == "jm"
            else tr("The order of your favorites. JMComic does the sorting, so another order loads them again.")
            if app.search_mode.get() == "favorites"
            else tr("Choose a view and sort order. Select the same order again to reverse it.")
        ),
    )
    for button, words in zip(
        app.tab_buttons,
        (
            tr("Your own comics. Typing in the box filters them, and nothing goes online."),
            tr("Connect to JMComic here, then search or choose a list to browse."),
            tr(
                "The comics that the account you are logged in with has marked as favorites on JMComic. This tab goes online."
            ),
        ),
    ):
        hint(button, words)
    hint(
        app.language_box,
        tr("The language of the interface. The window opens again in it."),
        app.help_text.busy_reason,
    )
    hint(app.theme_box, tr("Light or dark colors, or whichever the system uses."))
    Tooltip(app.status_label, app.footer.status_hint)
    app.help_text.explain(app.root)
    # A window that opens later gets its hints when it comes on screen.
    app.root.bind_class(
        "Toplevel",
        "<Map>",
        lambda event: app.help_text.explain(event.widget) if isinstance(event.widget, tk.Toplevel) else None,
        add="+",
    )
