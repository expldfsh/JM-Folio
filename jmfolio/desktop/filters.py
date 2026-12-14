"""Tag exclusions, filter counts and the active conditions row."""

from collections import Counter
from tkinter import ttk

from jmfolio.desktop.constants import COLUMN_LABELS, HIDDEN_SETTING
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.help_text import hint
from jmfolio.i18n import tr
from jmfolio.library.library_store import read_settings, write_settings
from jmfolio.library.tags import NONE as NO_TAGS
from jmfolio.ui import theme, toolbar
from jmfolio.ui.tag_panel import tag_label


class Filters(Controller):
    def toggle_tag(self, name, spelling=""):
        """Include a tag for this session. Only an explicit unhide may lift a saved exclusion."""
        app = self.app
        if name in app.hidden_tags:
            return
        if name in app.tag_filter:
            del app.tag_filter[name]
        else:
            app.tag_filter[name] = spelling or app.tag_counts.get(name, [name])[0]
        self.show_tag_row()
        app.catalog.refresh(notice=False)

    def toggle_hidden(self, name, spelling=""):
        app = self.app
        if name == NO_TAGS:
            return
        changed = app.hidden_tags.copy()
        if name in app.hidden_tags:
            del changed[name]
        else:
            changed[name] = spelling or app.tag_filter.get(name) or app.tag_counts.get(name, [name])[0]
        self.set_hidden_tags(changed)

    def set_hidden_tags(self, changed):
        """Save the whole change once, before updating either group on screen."""
        app = self.app
        try:
            write_settings(app.library, {**read_settings(app.library), HIDDEN_SETTING: list(changed.values())})
        except OSError as error:
            app.footer.say(tr("Could not save the hidden tags: {error}", error=error), "failed")
            return
        app.hidden_tags.clear()
        app.hidden_tags.update(changed)
        for name in app.tag_filter.keys() & app.hidden_tags.keys():
            del app.tag_filter[name]
        self.show_tag_row()
        app.catalog.refresh(notice=False)

    def search_exclusions(self):
        """The hidden tags as a search of JMComic can leave them out, "-tag" after the words. A tag with a space in it,
        or one that starts with a sign, cannot be put so and is not sent."""
        return [
            spelling
            for spelling in self.app.hidden_tags.values()
            if spelling and not any(character.isspace() for character in spelling) and spelling[0] not in "+-"
        ]

    def clear_tags(self):
        self.app.tag_filter.clear()
        self.show_tag_row()
        self.app.catalog.refresh(notice=False)

    def apply_column_filters(self):
        app = self.app
        self.show_tag_row()
        app.catalog.refresh(notice=False)
        if app.tree.selection():
            app.tree.see(app.tree.selection()[0])
        else:
            app.catalog.list_area().yview_moveto(0)

    def clear_column_filters(self, *variables):
        for variable in variables or (self.app.location_filter, self.app.status_filter):
            variable.set("")
        self.apply_column_filters()

    def column_counts(self, variable):
        """How many books each choice would show, including the other filter and the search and tag rules."""
        app = self.app
        if variable is app.location_filter:
            chosen = app.status_filter.get()
            counts = Counter(where for where, group in app.filter_rows.values() if not chosen or group == chosen)
        else:
            chosen = app.location_filter.get()
            counts = Counter(group for where, group in app.filter_rows.values() if not chosen or where == chosen)
        # Keep a way to identify the checked choice when the last matching book has just moved.
        if variable.get():
            counts.setdefault(variable.get(), 0)
        return counts

    def clear_filters(self):
        """Clear temporary filters together, leaving search text and persistent exclusions alone."""
        self.app.tag_filter.clear()
        self.clear_column_filters()

    def filter_count(self):
        return len(self.app.tag_filter) + bool(self.app.location_filter.get()) + bool(self.app.status_filter.get())

    def show_filters(self, button):
        app = self.app
        title = tr("Tags")
        if app.hidden_tags:
            title = (
                tr(
                    "Tags · {included} included · {hidden} hidden",
                    included=len(app.tag_filter),
                    hidden=len(app.hidden_tags),
                )
                if app.tag_filter
                else tr("Tags · {count} hidden", count=len(app.hidden_tags))
            )
        elif app.tag_filter:
            title = tr("Tags ({count})", count=len(app.tag_filter))
        columns = [
            (
                app.location_filter,
                self.column_counts(app.location_filter),
                tr("Storage location"),
                tr("All locations"),
            ),
            (app.status_filter, self.column_counts(app.status_filter), tr("Status"), tr("All statuses")),
        ]
        return toolbar.filters(
            button,
            columns,
            title,
            app.tag_panel.show,
            self.apply_column_filters,
            self.clear_column_filters,
            self.clear_filters if self.filter_count() else None,
        )

    def show_tag_row(self):
        """Show removable filters and hidden tags under the library search box."""
        app = self.app
        for chip in app.tag_row.winfo_children():
            chip.destroy()
        in_library_tab = app.search_mode.get() == "library"
        app.filter_button.configure(text=toolbar.filter_label(self.filter_count()))
        if (
            not (app.location_filter.get() or app.status_filter.get() or app.tag_filter or app.hidden_tags)
            or not in_library_tab
        ):
            app.tag_row.pack_forget()
            return
        for column, variable in (("Location", app.location_filter), ("Status", app.status_filter)):
            if variable.get():
                ttk.Label(app.tag_row, text=tr(COLUMN_LABELS[column]))
                ttk.Button(
                    app.tag_row,
                    text=variable.get() + " ×",
                    style="Chip.TButton",
                    command=lambda variable=variable: self.clear_column_filters(variable),
                )
        if app.tag_filter:
            ttk.Label(app.tag_row, text=tr("Include"), foreground=theme.color("accent"))
            for name, spelling in app.tag_filter.items():
                chip = ttk.Button(
                    app.tag_row,
                    text=tag_label(name, spelling) + " ×",
                    style="Included.Chip.TButton",
                    command=lambda name=name: self.toggle_tag(name),
                )
                hint(chip, tr("Remove this tag from the filter"))
            ttk.Button(app.tag_row, text=tr("Clear included"), style="Chip.TButton", command=self.clear_tags)
        # The hidden tags always show here, so that no comic is left out without a word.
        if app.hidden_tags:
            ttk.Label(app.tag_row, text=tr("Hidden:"), foreground=theme.color("error"))
            for name, spelling in app.hidden_tags.items():
                chip = ttk.Button(
                    app.tag_row,
                    text=tag_label(name, spelling) + " ×",
                    style="Hidden.Chip.TButton",
                    command=lambda name=name: self.toggle_hidden(name),
                )
                hint(chip, tr("Show the comics with this tag again"))
        if not app.tag_row.winfo_manager():
            app.tag_row.pack(fill="x", pady=(6, 0))
        self.flow_tags()

    def flow_tags(self, _=None):
        """Lay the chosen tags out from the left, on as many lines as the width needs."""
        app = self.app
        width = app.tag_row.winfo_width() if app.tag_row.winfo_width() > 1 else app.search.winfo_width()
        x = y = line = 0
        for chip in app.tag_row.winfo_children():
            wide, high = chip.winfo_reqwidth(), chip.winfo_reqheight()
            if x and x + wide > width:
                x, y, line = 0, y + line + 4, 0
            chip.place(x=x, y=y + (0 if isinstance(chip, ttk.Button) else 2))
            x += wide + 6
            line = max(line, high)
        if int(app.tag_row.cget("height")) != y + line:
            app.tag_row.configure(height=y + line)
