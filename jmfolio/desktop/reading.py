"""Choosing an edition and opening local, cloud or JM reading sessions."""

import json
from tkinter import messagebox

from jmfolio.desktop.controller import Controller
from jmfolio.desktop.volumes import LibraryVolume, OnlineVolume
from jmfolio.i18n import tr
from jmfolio.library.library_files import edition_label
from jmfolio.library.library_store import library_file
from jmfolio.ui import dialogs
from jmfolio.ui.dialogs import ask_number


class Reading(Controller):
    def offer_online(self, key, confirm):
        # When JM is the only possible source, the connection dialog is the confirmation.
        if confirm and (self.app.session.connected or self.app.cloud.identifier):
            title, prompt = self.app.catalog.selection_for(key, []).online_prompt()
            if not dialogs.confirm_action(self.app.root, title, prompt, tr("Read online"), primary=True):
                return
        self.read_online(key[2:])

    def read(self, key=None, *, confirm_online=False):
        """Only keyboard/double-click activation in My Library asks before going online."""
        app = self.app
        key = key or app.catalog.current()
        if not key or app.import_running or app.switch_pending:
            return
        editions = app.catalog.readable_editions(key)
        if not editions:
            if app.catalog.readable().get(key):
                app.catalog.forget_readable()
                app.catalog.refresh(announce=False)
            return self.offer_online(key, confirm_online)
        idx = 1
        if len(editions) > 1:
            choices = []
            for i, (digest, path, pages, position) in enumerate(editions, 1):
                label = tr(
                    "{number}. {edition} · {pages} pages",
                    number=i,
                    edition=edition_label(path, digest),
                    pages=len(json.loads(pages)),
                )
                if position:
                    label += " · " + tr("Continue · page {page}", page=position + 1)
                choices.append(label)
            idx = ask_number(app.root, tr("Choose edition"), "\n".join(choices), 1, len(editions), 1)
            if not idx:
                return
        path = library_file(app.library, editions[idx - 1][1])
        if not path.is_file():
            app.catalog.forget_readable()
            app.catalog.refresh(announce=False)
            return self.offer_online(key, confirm_online)
        fingerprint, _, names, pos = editions[idx - 1]
        edition = (key, fingerprint)
        if edition in app.readers:
            app.readers[edition].lift()
            app.readers[edition].focus_force()
            return
        names = json.loads(names)
        if not names:
            messagebox.showerror(
                tr("No pages"), tr("Reimport this archive to rebuild its page list."), parent=app.root
            )
            return
        if not pos and key[2:] in app.online_positions:
            # Read online before it was in the library: go on from the page that reading reached.
            pos = app.online_positions.pop(key[2:])
        app.viewer.open_reader(LibraryVolume(self.app, key, fingerprint, path, names, pos))

    def page_problem(self, error):
        """Why a page or a page list read online did not come, in a few words."""
        if isinstance(error, self.app.jm_source.Unreachable) and error.no_response:
            return tr("The site did not respond")
        if isinstance(error, self.app.jm_source.JmError):
            return self.app.session.jm_message(error)
        return str(error)

    def read_online(self, number):
        app = self.app
        key = "JM" + str(number)

        def missing():
            if app.cloud.identifier and app.session.connected and not dialogs.confirm_action(
                app.root, tr("Read from JMComic"),
                tr("No copy of {key} was found in R2. Read it from JMComic?", key=key),
                tr("Read from JMComic"), primary=True,
            ):
                return
            self.read_jm_online(number)

        app.cloud.resolve_online(
            key,
            lambda doc: app.remote.receive_cloud(key, doc, reading=True),
            missing,
            lambda error: app.remote.cloud_read_error(key, error),
            lambda: not app.switch_pending and not app.tasks.stopping,
        )

    def read_jm_online(self, number):
        """Open the reader on JM comic number without downloading it. The comic's details and its first page
        list are read first; what goes wrong then is said in a dialog, and no reader opens."""
        app = self.app
        number = str(number)
        if ("online", number) in app.readers:
            app.readers[("online", number)].lift()
            app.readers[("online", number)].focus_force()
            return
        if number in app.online_opening or app.switch_pending:
            return
        if not app.session.connected:
            app.session.request(
                tr("Connect and read"), tr("To read {key} online, connect to JMComic.", key="JM" + number),
                lambda: self.read_jm_online(number),
            )
            return
        key = "JM" + number
        app.online_opening.add(number)
        app.footer.say(tr("Opening {key} to read online…", key=key))
        session, reached = app.JM, app.online_positions.get(number, 0)

        def work():
            reading = session.open_comic(number)
            # As many chapters as it takes to go on where reading stopped; the others are counted while reading.
            lengths = [reading.pages(0)]
            while sum(lengths) <= reached and len(lengths) < reading.chapters:
                lengths.append(reading.pages(len(lengths)))
            return reading, lengths

        future = app.session.jm_call(work)

        def finish():
            if not future.done():
                app.root.after(100, finish)
                return
            app.jm_futures.discard(future)
            app.online_opening.discard(number)
            try:
                reading, lengths = future.result()
            except app.jm_source.NoPages:
                # The page list of the first chapter was asked for again, and of every server, and stayed empty.
                app.footer.say(tr("Could not open {key} to read online", key=key), "failed")
                if messagebox.askretrycancel(
                    tr("Could not read online"),
                    tr("JMComic returned an empty page list for {key}. Try again?", key=key),
                    parent=app.root,
                ):
                    self.read_jm_online(number)
                return
            except Exception as error:
                app.footer.say(tr("Could not open {key} to read online", key=key), "failed")
                if isinstance(error, app.jm_source.NotFound) and not app.JM.user:
                    # It may be a comic that only accounts may see.
                    if messagebox.askyesno(
                        tr("Could not read online"),
                        f"{key}\n\n{app.session.jm_message(error)}\n\n" + tr("Log in to JMComic and try again?"),
                        parent=app.root,
                    ):
                        app.account.log_in(then=lambda: self.read_jm_online(number))
                else:
                    messagebox.showerror(
                        tr("Could not read online"), f"{key}\n\n{self.page_problem(error)}", parent=app.root
                    )
                return
            app.footer.say(tr("Reading {key} online. It is not in your library.", key=key))
            app.viewer.open_reader(OnlineVolume(self.app, number, reading, lengths))

        app.root.after(100, finish)

    def open_selected(self, _=None):
        """Enter or a double click: read the comic. A JM result is read from the library when its ZIP is there,
        else online, without downloading it."""
        selection = self.app.tree.selection()
        if len(selection) == 1 and selection[0].startswith("jm:"):
            key = "JM" + selection[0][3:]
            if self.app.catalog.readable().get(key):
                self.read(key)
            else:
                self.read_online(selection[0][3:])
        elif len(selection) == 1:
            self.read(confirm_online=True)
        return "break"
