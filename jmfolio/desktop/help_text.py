"""Hints, action availability and accessible explanations."""

from tkinter import ttk

from jmfolio.desktop.controller import Controller
from jmfolio.i18n import tr
from jmfolio.ui import dialogs


def online_read_hint():
    return tr(
        "Read from R2 when available. Otherwise, use JMComic. If disconnected, confirm the connection first."
    )


# Hints: resting the pointer on a button says what it does; while it is gray it also says why, and a click on it
# says so in a dialog (see dialogs.Hint).
def button_help(text):
    """What a button does, by what it says: for the buttons whose text alone tells them apart."""
    return {
        tr("Test JMComic connection…"): tr(
            "Check whether JMComic's catalog and its pictures can be reached from this computer."
        ),
        tr("Search JMComic"): tr(
            "Search JMComic for what is in the box. A whole JM number looks up that one comic."
        ),
        tr("Edit details…"): tr("Change this comic's title, author, tags and other details yourself."),
        tr("Verify and update details"): tr(
            "Check this comic's details and local ZIPs against JMComic. Its saved screenshot can supply missing details."
        ),
        tr("Update details…"): tr("Edit manually or check for updated details and ZIPs on JM."),
        tr("Delete…"): tr("Choose what to remove from this device or the cloud."),
        tr("Resolve editions…"): tr("Compare editions and choose which side to keep."),
        tr("Manage files…"): tr("This comic's ZIPs, cover and screenshots: rename, move, replace or remove them."),
        tr("Move to Recently Deleted"): tr(
            "Take this out of the library. It can be put back from Library → Recently Deleted."
        ),
        tr("Download locally"): tr(
            "Download this comic from JMComic to your local library. If you have write access to R2, "
            "you can also choose cloud storage."
        ),
        tr("Download and add"): tr("Download this comic from JMComic and add it to the library."),
        tr("Add to library"): tr(
            "Keep this comic in your library without downloading it: its details and cover are saved. "
            "Read it online from the library, or download it later."
        ),
        tr("Import existing ZIP…"): tr(
            "Choose a ZIP on this computer. In the preview, click “Import selected” to add it as an edition of this comic."
        ),
        tr("Read online"): online_read_hint(),
        tr("Read"): tr("Open the reader on this comic."),
        tr("Comments"): tr(
            "Read what people say about this comic on JMComic. JMFolio only shows the comments; it does not post any."
        ),
        tr("Show in library"): tr("Go to this comic in your library."),
        tr("Replace local with cloud editions"): tr(
            "Download the cloud's editions that are not on this computer, then move "
            "the ones here that the cloud does not have to Recently Deleted."
        ),
        tr("Replace cloud with local editions"): tr(
            "Upload the editions on this computer that the cloud does not have, then "
            "delete the cloud's editions that are not here from R2, for everyone who "
            "uses the bucket."
        ),
        tr("Cancel this download"): tr("Stop this download. The pages it has fetched are removed."),
        tr("Cancel this check"): tr("Stop checking this comic's details."),
        tr("Try again"): tr("Start this again."),
        tr("Test connection…"): tr("Check whether JMComic can be reached from this computer."),
        tr("Log in and try again"): tr("Log in to JMComic, then start this again."),
        tr("Export selected to Excel…"): tr("Write the selected comics to an Excel workbook, with their covers."),
        tr("Move selected to Recently Deleted"): tr(
            "Take the selected comics out of the library. They can be put back from Library → Recently Deleted."
        ),
        tr("Back to library"): tr("Leave JMComic and show your own comics again."),
        tr("More results"): tr("Show the next page."),
        tr("Check for updates"): tr(
            "Look for a newer JMFolio. It downloads in the background and installs when JMFolio next starts."
        ),
        tr("Verify from screenshots only"): tr(
            "Stop asking JMComic, and check the waiting comics from their saved screenshots."
        ),
        tr("Only unfinished and failed"): tr("Hide the tasks that finished or were canceled."),
        tr("Cancel selected"): tr("Stop the ticked tasks that are running or waiting."),
        tr("Retry selected"): tr("Start the ticked tasks that failed or were canceled again."),
        tr("Remove selected"): tr(
            "Take the ticked tasks that are over off this list, also the ones that failed. Nothing in the library changes."
        ),
        tr("Clear finished"): tr(
            "Take finished and canceled tasks off this list. Nothing in the library changes."
        ),
        tr("Close"): tr("Close this window."),
        tr("Cancel"): tr("Close this window and change nothing."),
        tr("Restore"): tr("Put the ticked items back where they were, with their details and reading position."),
        tr("Delete permanently…"): tr(
            "Delete the ticked items from the disk to free space. This cannot be undone."
        ),
        tr("Show in folder"): tr("Open the folder in the file manager."),
        tr("Rename…"): tr("Give this edition a name, to choose it by when reading."),
        tr("Move…"): tr("Move this file to another JM number."),
        tr("Replace…"): tr(
            "Put another picture or ZIP in its place. An edition keeps its name and reading position."
        ),
        tr("Select all"): tr("Tick every file that can be imported."),
        tr("Select none"): tr("Untick every file."),
        tr("Add files…"): tr("Add more files to this list."),
        tr("Save changes"): tr("Save what you changed and close this window."),
        tr("First"): tr("Go to the first page."),
        tr("Previous"): tr("Previous page (↑ or ←)."),
        tr("Next"): tr("Next page (↓ or →)."),
        tr("Last"): tr("Go to the last page."),
        tr("Previous chapter"): tr("Go to the start of the chapter before this one."),
        tr("Next chapter"): tr("Go to the start of the next chapter."),
        tr("Single page"): tr("Show one page at a time."),
        tr("Scroll"): tr("Show the pages one under another and scroll through them."),
        "−": tr("Make the page smaller."),
        "+": tr("Make the page larger."),
        tr("Fit to window"): tr("Show the whole page in the window."),
        tr("Full screen"): tr("Fill the screen with the reader. Shortcut: F11."),
        tr("Exit full screen"): tr("Go back to a window. Shortcut: Esc or F11."),
        tr("Downloading…"): tr("This comic is being downloaded into your library."),
        tr("In library"): tr("This comic is in your library now."),
        tr("Log in"): tr("Send the account name and the password to JMComic."),
        tr("Test connection"): tr("Run the test now."),
        tr("Test this comic's connection"): tr("Run the test now, with this comic's pictures."),
        tr("Restart and update"): tr("Close JMFolio, install the version that was downloaded and open it again."),
        tr("Check again"): tr("Look for a newer version now."),
        tr("Releases page"): tr("Open JMFolio's download page in the browser."),
        tr("Check for updates when JMFolio starts"): tr(
            "Look for a newer version a few seconds after each start."
        ),
        tr("Keep saved values"): tr("Leave the saved details as they are and drop what was recognized."),
        tr("Later"): tr("Close this window and decide another time."),
        tr("Apply selected"): tr("Save the ticked values in place of the saved ones."),
        tr("Apply this value"): tr("Tick to save this value."),
        tr("Use as cover"): tr("Make the marked part of the screenshot this comic's cover."),
        tr("No cover"): tr("Leave the comic without a cover."),
    }.get(text, "")


def hint(widget, what=None, why=None):
    """Give widget its hint, or change the one it has. Without what, the hint is found by what the button says."""
    if what is None:
        what = lambda: button_help(str(widget.cget("text")))
    if getattr(widget, "hint", None) is None:
        widget.hint = dialogs.Hint(widget, what, why)
    else:
        widget.hint.what, widget.hint.why = what, why if why is not None else widget.hint.why
    return widget


class Hints(Controller):
    def explain(self, window):
        """Give every button of window that has no hint yet the one that goes with what it says."""
        for widget in window.winfo_children():
            if (
                isinstance(widget, (ttk.Button, ttk.Checkbutton, ttk.Radiobutton))
                and getattr(widget, "hint", None) is None
            ):
                hint(widget, why=self.waiting_reason)
            self.explain(widget)

    def waiting_reason(self):
        """Why most buttons are gray when nothing else explains it: JMFolio is in the middle of something."""
        return self.busy_reason() or (
            tr("JMFolio is finishing its downloads or opening another window. Try again in a moment.")
            if self.app.switch_pending or self.app.tasks.stopping
            else ""
        )

    # Why a button cannot be used right now, for its hint.
    def busy_reason(self):
        if self.app.import_running:
            return tr("Importing. Try again when it finishes.")
        if self.app.switch_pending:
            return tr("Opening the other window. Please wait.")
        return ""

    def selection_reason(self):
        return self.busy_reason() or ("" if self.app.catalog.current() else tr("Select a comic first"))

    def action_reason(self):
        key = self.app.catalog.current()
        if key and self.app.tasks.pending(key):
            return tr("A task for this comic is in progress. See the task list.")
        return self.selection_reason() or self.waiting_reason()

    def search_reason(self):
        if self.app.jm_results["busy"]:
            return tr("A search is running. Wait for it to finish.")
        return "" if self.app.query.get().strip() else tr("Type a JM number or keywords in the box first.")

    def missing_reason(self):
        """Why Download the missing ones is gray."""
        keys = self.app.catalog.selected_keys()
        if keys and not any(
            not self.app.catalog.readable().get(key) and self.app.tasks.state(key) not in ("waiting", "running")
            for key in keys
        ):
            return tr("Every selected comic can already be read, or is downloading or waiting.")
        return self.waiting_reason()

    def library_check_reason(self):
        app = self.app
        if app.import_running or app.switch_pending or app.tasks.stopping:
            return self.busy_reason() or self.waiting_reason()
        if app.tasks.library_checks is not None:
            return tr("A library check is already running. See the task list for its progress.")
        if not app.cloud.books and not app.db.execute("SELECT 1 FROM books LIMIT 1").fetchone():
            return tr("Add a comic to this library first.")
        return ""
