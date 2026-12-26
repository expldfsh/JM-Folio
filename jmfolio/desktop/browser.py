"""Tab navigation, JM search, rankings and favorites."""

from jmfolio.desktop.constants import BROWSE_LABELS, COLUMN_LABELS, FAVORITES_PAUSE
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.metadata import canon
from jmfolio.i18n import tr
from jmfolio.ui import dialogs, task_feedback, theme


# The JM side of the search bar and the details. A tab that is not the library lists comics of JMComic in the
# library's place: Explore JMComic, and My favorites for an account that is logged in. Each of the two has a state
# of its own, so that one goes on loading and keeps what it shows while the other is looked at. jm_results is the
# state of the tab on screen, or of the one seen last while the library shows.
def empty_jm_results(details=None):
    # exclude: the hidden tags a search by words asked JMComic to leave out.
    return {
        "text": "",
        "items": [],
        "total": 0,
        "page": 0,
        "busy": False,
        "error": "",
        "login": False,
        "details": {} if details is None else details,
        "order": "latest",
        "browse": "",
        "exclude": [],
    }


class Browser(Controller):
    def new_jm_results(self):
        """Fresh states for the two tabs. What was looked up about a comic holds in both, so they share it."""

        looked_up = {}
        self.app.explore_results, self.app.favorite_results = (
            empty_jm_results(looked_up),
            empty_jm_results(looked_up),
        )

    def online_tab(self):
        """Whether the list shows comics of JMComic, in Explore JMComic or in My favorites, and not the library."""
        return self.app.search_mode.get() != "library"

    def in_use(self, results):
        """Whether results is still the state of a tab: another account starts with new ones."""
        return results is self.app.explore_results or results is self.app.favorite_results

    def result_status(self, key):
        """The status column of a comic of JMComic, in Explore's results or in My favorites: where its download
        is, or whether the library has it, and has its file."""
        app = self.app
        cloud_status = app.progress.cloud_task_status(key)
        if cloud_status:
            return cloud_status
        state = app.tasks.state(key)
        if state in ("running", "waiting", "cancelling"):
            return task_feedback.reader_caption(app.tasks.of(key), False)[0]
        listed = app.catalog.in_library(key)
        if listed and app.catalog.readable().get(key):
            return tr("In library")
        if state == "failed":
            return tr("Download failed")
        # The library may have a comic's details alone: it says No file there too, and the comic cannot be read from it yet.
        return (
            tr("Ready")
            if app.cloud.books.get(key, {}).get("editions") and app.cloud.verified
            else tr("No file")
            if listed
            else tr("On JMComic")
        )

    def open_explore(self):
        self.app.search_mode.set("jm")
        self.set_search_mode()

    def connection_hint(self):
        app = self.app
        if app.session.connected:
            if app.JM.user:
                return tr("Logged in to JMComic as {name}", name=app.JM.user)
            return tr("Connected as a guest. Log in to JMComic to see your favorites.")
        if app.session.connecting:
            return tr("Connecting to JMComic…")
        return app.session.error or tr("Open Explore to connect to JMComic. This does not send a request.")

    def show_connection(self):
        """Keep JM status visible on every tab. Only online tabs replace the results with a prompt."""
        app = self.app
        app.route_panel.refresh()
        if app.session.connected:
            label, role = tr("JM connected"), "success"
            route = tr("Automatic routing")
            if app.session.applied:
                route = (tr("Preferred route") if app.session.applied == app.JM.routes.service
                         else tr("Backup route"))
            label += " · " + route
            app.disconnect_button.pack(side="right", padx=(theme.px(10), 0))
        else:
            app.disconnect_button.pack_forget()
            if app.session.connecting:
                label, role = tr("Connecting to JM…"), "warning"
            elif app.session.error:
                label, role = tr("JM connection failed"), "error"
            else:
                label, role = tr("JM disconnected"), "muted"
        app.jm_status.configure(text="● " + label, foreground=theme.color(role))

        if not self.online_tab() or app.session.connected:
            if app.connect_page.winfo_manager():
                app.connect_page.pack_forget()
                app.search_row.pack(fill="x", pady=(0, 4), after=app.tabs)
                app.body.pack(fill="both", expand=True)
            app.discovery.chips()
            return
        app.jm_chips.pack_forget()
        app.search_row.pack_forget()
        app.body.pack_forget()
        app.connect_page.pack(fill="both", expand=True)
        busy, error = app.session.connecting, app.session.error
        app.connect_title.configure(text=tr("Could not connect to JMComic") if error else tr("Explore JMComic"))
        app.connect_button.configure(
            text=tr("Connecting to JMComic…") if busy else tr("Retry connection") if error else tr("Connect to JMComic"),
            state="disabled" if busy else "normal",
        )
        if error:
            app.connect_error.set(error)
            app.connect_error.pack(pady=(8, 0))
        else:
            app.connect_error.pack_forget()
        if not busy:
            app.connect_button.focus_set()

    def set_search_mode(self):
        """Show the chosen tab. What is typed in the search box stays."""
        app = self.app

        jm, favorites = app.search_mode.get() == "jm", app.search_mode.get() == "favorites"
        online = jm or favorites
        if online:
            app.jm_results = app.favorite_results if favorites else app.explore_results
        # What the box does is said inside it, in gray, until something is typed.
        dialogs.set_placeholder(
            app.search_box,
            app.query,
            tr("JM number or keywords · press Enter to search online")
            if jm
            else tr("Filter your favorites by title, author or JM number")
            if favorites
            else tr("Title, author, tag or JM number · filters as you type"),
        )
        self.update_search_button()
        app.tree.configure(selectmode="browse" if online else "extended")
        if online:
            app.tag_panel.close()
            app.filter_button.pack_forget()
            app.random_button.pack_forget()
            app.multi_button.pack_forget()
        else:
            app.filter_button.pack(side="left", padx=(8, 0))
            app.random_button.pack(side="left", padx=(8, 0))
            app.multi_button.pack(side="right", padx=(12, 0), before=app.display_button)
        self.show_checkboxes()
        app.filters.show_tag_row()
        # Above the list: Explore's lists, with its search button beside the box, or the row of the favorites.
        for bar, shown in ((app.result_bar, jm), (app.favorite_bar, favorites)):
            if shown:
                bar.pack(side="top", fill="x", pady=(0, 6), before=app.side)
            else:
                bar.pack_forget()
        if jm:
            app.search_button.pack(side="left", padx=(6, 0))
            app.advanced_search.pack(side="left", padx=(6, 0))
        else:
            app.search_button.pack_forget()
            app.advanced_search.pack_forget()
        if not online:
            app.selection.forget_covers()
        # The other list starts at its top.
        app.cards.canvas.yview_moveto(0)
        app.catalog.refresh()
        self.show_connection()
        if online and not app.session.connected:
            return
        if favorites and not (app.jm_results["browse"] or app.jm_results["busy"]):
            self.show_favorites()
        app.search_box.focus_set()

    def show_checkboxes(self):
        """The list's column of boxes is there while Multi-select is on, in the library."""
        app = self.app
        wanted = app.multi_select.get() and app.search_mode.get() == "library"
        columns = (("check",) if wanted else ()) + tuple(COLUMN_LABELS)
        if tuple(app.tree["displaycolumns"]) == columns:
            return
        # ttk leaves the other columns as they are, so the boxes take their width from them, and give it back.
        change = app.tree.column("check", "width") if wanted else -app.tree.column("check", "width")
        for name in ("Title", "Author", "JM", "Status"):
            width = app.tree.column(name, "width")
            taken = min(change, width - app.tree.column(name, "minwidth"))
            app.tree.column(name, width=width - taken)
            change -= taken
            if not change:
                break
        app.tree.configure(displaycolumns=columns)
        app.list_boxes.fill()
        app.cards.changed()

    def search_jm_for(self, text):
        """From the library's empty list: search JMComic for the same words."""
        if not self.app.session.connected:
            self.app.session.request(
                tr("Connect and search"), tr("Send this search to JMComic?\n{text}", text=text),
                lambda: self.search_jm_for(text),
            )
            return
        self.app.search_mode.set("jm")
        self.app.query.set(text)
        self.set_search_mode()
        self.run_jm_search()

    def update_search_button(self, *_):
        """Search JMComic can be clicked when there is something to search for and no search is running. While
        one runs its order cannot change."""
        self.app.search_button.configure(
            state="normal" if self.app.query.get().strip() and not self.app.jm_results["busy"] else "disabled"
        )

    def browse_jm(self, kind=None, more=False, again=False, *, options=None, caption=""):
        """Show one of JMComic's own lists where search results go: kind, or the one looked at last. more adds
        its next page; again asks the site for it anew."""
        app = self.app

        if not app.session.connected or app.search_mode.get() != "jm" or app.jm_results["busy"]:
            return
        kind = app.jm_browse = kind or app.jm_results["browse"] or app.jm_browse
        results = app.jm_results
        if options is None and kind == results["browse"]:
            options, caption = results.get("options", {}), results.get("caption", "")
        options = dict(options or {})
        results.update(options=options, caption=caption)
        cacheable = kind in ("day", "week", "month", "latest")
        kept = app.browse_kept.get(kind) if cacheable else None
        if kept and not more and not again:
            app.jm_results.update(
                text="",
                browse=kind,
                items=list(kept["items"]),
                total=kept["total"],
                page=kept["page"],
                error="",
                login=False,
                exclude=[],
            )
            self.show_jm_results()
            return
        if not more:
            app.jm_results.update(
                text="", browse=kind, items=[], total=0, page=0, error="", login=False, exclude=[]
            )
        page = app.jm_results["page"] + 1
        before = len(results["items"])
        session = app.JM

        def work():
            items, total = session.browse(kind, page, **options)
            return items, total, {}

        def keep():
            if kind == "updates":
                results.update(end=len(results["items"]) == before, total=len(results["items"]))
            if not cacheable:
                return
            app.browse_kept[kind] = {
                "items": list(results["items"]),
                "total": results["total"],
                "page": results["page"],
            }

        self.load_results(work, page, keep)

    def show_favorites(self, reload_page=None):
        """Show the current folder and order. Keep its loaded rows visible while a requested page is fetched."""
        app = self.app
        if not app.session.connected or not app.JM.user:
            return
        results = app.favorite_results
        if reload_page is not None and results["busy"]:
            return
        app.favorite_view["run"] += 1
        app.favorite_view["all"] = False
        place = (app.favorite_view["folder"], app.favorite_view["order"])
        kept = app.favorite_kept.get(place, {})
        results.update(
            text="",
            browse="favorites",
            items=list(kept.get("items", ())),
            total=kept.get("total", 0),
            page=kept.get("page", 0),
            error="",
            login=False,
            busy=False,
        )
        results.pop("retry_page", None)
        if kept and reload_page is None:
            if results is app.jm_results and self.online_tab():
                self.show_jm_results()
            self.near_the_end()
        else:
            self.load_favorites(results, place, reload_page if kept else 1)

    def load_favorites(self, results, place, page=None):
        """Fetch one page for this folder and order. Only a successful first page replaces the current list."""
        app = self.app
        folder, order = place
        page = page or results["page"] + 1
        run, session = app.favorite_view["run"], app.JM
        before = 0 if page == 1 else len(results["items"])
        got = {}
        results.update(error="", login=False)

        def work():
            items, total, got["folders"] = session.favorites(page, order, folder)
            return items, total, {}

        def wanted():
            return run == app.favorite_view["run"]

        def done():
            results.pop("retry_page", None)
            app.favorite_view["folders"] = got["folders"]
            if len(results["items"]) == before:
                # The site counts more than it gives: what has come is all there is.
                results["total"] = before
            app.favorite_kept[place] = {
                "items": list(results["items"]),
                "total": results["total"],
                "page": results["page"],
            }
            if len(results["items"]) >= results["total"]:
                app.favorite_view["all"] = False
            elif app.favorite_view["all"]:
                # Load all: the next page follows by itself, a moment later.
                app.root.after(
                    FAVORITES_PAUSE,
                    lambda: (
                        self.load_favorites(results, place)
                        if wanted() and self.in_use(results) and app.favorite_view["all"] and not results["busy"]
                        else None
                    ),
                )
            else:
                # The page may not have filled the window: then the next one is wanted at once.
                self.near_the_end()

        def failed(error):
            app.favorite_view["all"] = False
            results["retry_page"] = page
            if isinstance(error, app.jm_source.LoggedOut):
                results["login"] = True
                results["error"] = tr("The favorites request failed. Try logging in again.")
            elif isinstance(error, app.jm_source.Unreachable):
                results["error"] = tr("Could not load this favorites page. Your login was kept. Try again later.")

        self.load_results(work, page, done, results, failed, wanted, replace=page == 1)

    def near_the_end(self):
        """Look in a moment whether My favorites needs its next page: when the list was scrolled or changed its
        length, and when a page has arrived."""
        app = self.app
        if app.favorite_view["check"] is None and app.search_mode.get() == "favorites":
            app.favorite_view["check"] = app.root.after(150, self.more_favorites)

    def more_favorites(self):
        """Fetch the next page of My favorites when the list ends less than a screenful below what is seen. Not
        while the search box filters: the few comics it leaves would call for every page, which is what Load all
        is for. Not after a page failed either: Load the rest tries it again."""
        app = self.app
        app.favorite_view["check"] = None
        results = app.favorite_results
        if (
            app.search_mode.get() != "favorites"
            or results is not app.jm_results
            or results["busy"]
            or results["error"]
            or app.favorite_view["all"]
            or results["browse"] != "favorites"
            or len(results["items"]) >= results["total"]
            or app.query.get().strip()
        ):
            return
        first, last = app.catalog.list_area().yview()
        if 1 - last < last - first:
            self.load_favorites(results, (app.favorite_view["folder"], app.favorite_view["order"]))

    def list_scrolled(self, first, last):
        """The list on screen was scrolled or changed its length: the scroll bar follows, and My favorites may
        need its next page."""
        self.app.scroll.set(first, last)
        self.near_the_end()

    def favorite_action(self):
        """What the button at the right of the favorites' row does, by what it says: Load the rest tries the page
        that failed again, Load all fetches every page that has not come, Stop loading ends that."""
        app = self.app
        results = app.favorite_results
        if len(results["items"]) >= results["total"]:
            # Nothing is left to load: the button is not shown then.
            return
        if results["error"]:
            if not results["busy"]:
                self.load_favorites(
                    results,
                    (app.favorite_view["folder"], app.favorite_view["order"]),
                    results["retry_page"],
                )
            return
        app.favorite_view["all"] = not app.favorite_view["all"]
        if app.favorite_view["all"] and not results["busy"]:
            self.load_favorites(results, (app.favorite_view["folder"], app.favorite_view["order"]))
        else:
            self.show_jm_results()

    def choose_folder(self, _=None):
        """Show the folder chosen in the box above My favorites: the first entry is every favorite."""
        app = self.app
        index = app.folder_box.current()
        app.folder_box.selection_clear()
        folder = "0" if index <= 0 else app.favorite_view["folders"][index - 1][0]
        if folder != app.favorite_view["folder"]:
            app.favorite_view["folder"] = folder
            self.show_favorites()

    def more_results(self):
        """The next page of what the list shows: of a search, or of one of JMComic's lists."""
        if self.app.jm_results["browse"]:
            self.browse_jm(more=True)
        else:
            self.run_jm_search(more=True)

    def run_jm_search(self, event=None, more=False, again=False):
        """Search JMComic for what is in the search box: a whole JM number looks the comic up, anything else is a keyword.
        more adds the next page of the results shown; again searches their words anew, as for another order.
        An empty query never opens a list."""
        app = self.app
        if not app.session.connected or app.search_mode.get() != "jm" or app.jm_results["busy"]:
            return "break"
        text = app.jm_results["text"] if more or again else app.query.get().strip()
        if not text:
            return "break"
        if not more:
            # A search by words leaves out the comics with a hidden tag: JMComic does that itself, for "-tag" after
            # the words. A whole JM number is looked up as it is.
            app.jm_results.update(
                text=text,
                browse="",
                items=[],
                total=0,
                page=0,
                error="",
                login=False,
                order=app.jm_sort,
                filters={} if canon(text) else app.discovery.parameters(),
                filtered_more=False,
                exclude=[] if canon(text) else app.filters.search_exclusions(),
            )
        page = app.jm_results["page"] + 1
        number = canon(text)
        order = app.jm_results["order"]
        filters = app.jm_results.get("filters", {})
        words = " ".join([text] + ["-" + tag for tag in app.jm_results["exclude"]])
        session = app.JM

        def work():
            if number and not more:
                found = session.lookup(number[2:])
                return (
                    [
                        {
                            "number": found["number"],
                            "title": found["title"],
                            "author": "、".join(found["authors"]),
                            "category": "",
                        }
                    ],
                    1,
                    {found["number"]: found},
                )
            items, total = session.search(words, page, order, **filters)
            return items, total, {}

        self.load_results(work, page)
        return "break"

    def load_results(self, work, page, done=None, results=None, failed=None, wanted=None, *, replace=False):
        """Run work, which gives (results, total, details), in the background and add what it gives to results,
        the state of the tab on screen unless another is given. done() runs after results arrived, failed(error)
        when they did not. What arrives when wanted() says no is dropped: the list was started anew meanwhile."""
        app = self.app
        results = app.jm_results if results is None else results
        session = app.JM
        results["busy"] = True
        if results is app.jm_results and self.online_tab():
            self.show_jm_results()
        future = app.session.jm_call(work)

        def finish():
            if not future.done():
                app.root.after(100, finish)
                return
            app.jm_futures.discard(future)
            if results is app.favorite_results and session is app.JM:
                app.account.keep_session(session)
            if not self.in_use(results) or (wanted is not None and not wanted()):
                return
            results["busy"] = False
            try:
                items, total, found = future.result()
            except Exception as error:
                results["error"] = app.session.jm_message(error)
                # A comic only accounts may see: the empty list offers to log in and search again.
                results["login"] = isinstance(error, app.jm_source.NotFound) and not app.JM.user
                if failed is not None:
                    failed(error)
            else:
                if replace:
                    results["items"] = []
                known = {item["number"] for item in results["items"]}
                for item in items:
                    if item["number"] not in known:
                        results["items"].append(item)
                        known.add(item["number"])
                results["filtered_more"] = total is None
                if results.get("filters", {}).get("category") and not results["browse"]:
                    total = len(results["items"])
                results.update(total=total, page=page)
                results["details"].update(found)
                if done is not None:
                    done()
            # Another tab on screen meanwhile: what arrived waits for its own tab.
            if results is app.jm_results and self.online_tab():
                self.show_jm_results()

        app.root.after(100, finish)

    def show_jm_results(self):
        """Bring the list of an online tab, and the row above it, up to what its state holds."""
        app = self.app
        self.update_search_button()
        items = app.jm_results["items"]
        words = app.query.get().strip().casefold() if app.jm_results is app.favorite_results else ""
        if words:
            # In My favorites the box filters what is loaded, as it filters the library: nothing is searched online.
            items = [
                item
                for item in items
                if words in f"JM{item['number']} {item['title']} {item['author']} {item['category']}".casefold()
            ]
        # More results are added below the ones shown, which keep their place and selection.
        rows = ["jm:" + item["number"] for item in items]
        shown_rows = list(app.tree.get_children())
        if shown_rows != rows[: len(shown_rows)]:
            chosen = app.tree.selection()
            app.tree.delete(*shown_rows)
            shown_rows = []
        else:
            chosen = ()
        for index, item in enumerate(items):
            key = "JM" + item["number"]
            values = (
                key,
                item["title"],
                item["author"],
                self.result_status(key),
                app.remote.cloud_location(key),
            )
            if index < len(shown_rows):
                app.tree.item(rows[index], values=values)
            else:
                app.tree.insert("", "end", iid=rows[index], values=values)
        if chosen and all(app.tree.exists(row) for row in chosen):
            # The list was filled again with the same comic in it.
            app.tree.selection_set(chosen)
        app.jm_results["index"] = {item["number"]: item for item in app.jm_results["items"]}
        if app.jm_results is app.favorite_results:
            self.show_favorite_bar(len(items))
            app.catalog.show_empty_state()
            app.catalog.detail()
            return
        shown = len(app.jm_results["items"])
        # Which of JMComic's lists this is, if it is one; the buttons above the list say so too.
        listed = tr(BROWSE_LABELS[app.jm_results["browse"]]) if app.jm_results["browse"] else ""
        if listed and app.jm_results.get("caption"):
            listed += " · " + app.jm_results["caption"]
        app.browse_choice.set(app.jm_results["browse"])
        app.refresh_button.configure(text=tr("New random picks") if app.jm_results["browse"] == "random" else tr("Refresh"))
        app.advanced_search.configure(state="disabled" if app.jm_results["busy"] else "normal")
        app.refresh_button.configure(state="normal" if listed and not app.jm_results["busy"] else "disabled")
        if app.jm_results["busy"]:
            app.result_text.set(
                tr("Loading {list}…", list=listed)
                if listed
                else tr("Searching JMComic for “{text}”…", text=app.jm_results["text"])
            )
        elif listed:
            app.result_text.set(
                tr("{list}: {shown} of {total}", list=listed, shown=shown, total=app.jm_results["total"])
            )
        elif app.jm_results["text"] and app.jm_results["exclude"]:
            app.result_text.set(
                tr(
                    "JMComic results for “{text}”, hidden tags left out: {shown} of {total}",
                    text=app.jm_results["text"],
                    shown=shown,
                    total=app.jm_results["total"],
                )
            )
        elif app.jm_results["text"]:
            app.result_text.set(
                tr(
                    "JMComic results for “{text}”: {shown} of {total}",
                    text=app.jm_results["text"],
                    shown=shown,
                    total=app.jm_results["total"],
                )
            )
        else:
            app.result_text.set("")
        filtered = not listed and app.jm_results.get("filters", {}).get("category")
        more_filtered = filtered and app.jm_results.get("filtered_more")
        if filtered and not app.jm_results["busy"]:
            app.result_text.set(tr("{shown} matches in {pages} pages searched", shown=shown, pages=app.jm_results["page"]))
        if app.jm_results["error"]:
            app.result_text.set(app.jm_results["error"])
        if not app.jm_results["busy"] and (more_filtered or (0 < shown and (
                shown < app.jm_results["total"] or (app.jm_results["browse"] == "updates" and not app.jm_results.get("end"))))):
            if not app.more_button.winfo_manager():
                app.more_button.pack(side="right", padx=6, before=app.result_label)
        else:
            app.more_button.pack_forget()
        app.catalog.show_empty_state()
        app.catalog.detail()

    def show_favorite_bar(self, shown):
        """The row above My favorites: the account's folders when it has any, and how many favorites there are,
        how many of them are loaded, or how many the search box leaves, which is shown."""
        app = self.app
        results = app.favorite_results
        loaded, total = len(results["items"]), results["total"]
        more, filtering = loaded < total, bool(app.query.get().strip())
        if results["busy"] and not loaded:
            words = tr("Loading your favorites…")
        elif results["error"]:
            words = (
                tr(
                    "My favorites: {shown} of {total} loaded · {error}",
                    shown=loaded,
                    total=total,
                    error=results["error"],
                )
                if loaded
                else tr("My favorites")
            )
        elif filtering and more:
            # The box filters what is here: the favorites that have not come are not looked through.
            words = tr(
                "My favorites: {shown} shown · only the {loaded} of {total} that are loaded are filtered",
                shown=shown,
                loaded=loaded,
                total=total,
            )
        elif filtering:
            words = tr("My favorites: {shown} of {total} shown", shown=shown, total=loaded)
        elif results["busy"] or (more and app.favorite_view["all"]):
            words = tr("My favorites: {shown} of {total} loaded…", shown=loaded, total=total)
        elif more:
            words = tr("My favorites: {shown} of {total} loaded · scroll down for more", shown=loaded, total=total)
        else:
            words = tr("My favorites: {total} comics", total=loaded)
        app.favorite_text.set(words)
        app.favorite_refresh.configure(state="disabled" if results["busy"] else "normal")
        if results["login"]:
            if not app.favorite_relogin.winfo_manager():
                app.favorite_relogin.pack(side="left", before=app.favorite_refresh, padx=(0, 6))
        else:
            app.favorite_relogin.pack_forget()
        folders = app.favorite_view["folders"]
        if folders:
            names = [tr("All favorites")] + [name or number for number, name in folders]
            if names != getattr(app.folder_box, "names", None):
                app.folder_box.configure(values=names)
                app.folder_box.names = names
            numbers = [number for number, _ in folders]
            app.folder_box.current(
                1 + numbers.index(app.favorite_view["folder"]) if app.favorite_view["folder"] in numbers else 0
            )
            if not app.folder_box.winfo_manager():
                app.folder_label.pack(side="left", padx=(0, 4), before=app.favorite_refresh)
                app.folder_box.pack(side="left", padx=(0, 10), before=app.favorite_refresh)
        else:
            app.folder_label.pack_forget()
            app.folder_box.pack_forget()
        # One button for what is not loaded yet: again after a page that failed, all of it, or no more of it.
        label = (
            tr("Load the rest")
            if results["error"] and more and results.get("retry_page", 1) > 1
            else tr("Stop loading")
            if more and app.favorite_view["all"]
            else tr("Load all")
            if more and loaded and not results["error"]
            else ""
        )
        if label:
            app.favorite_more.configure(text=label)
            if not app.favorite_more.winfo_manager():
                app.favorite_more.pack(side="right", padx=6)
        else:
            app.favorite_more.pack_forget()
