"""Open a web page from the desktop without blocking Tk on a Linux browser."""

import subprocess
import webbrowser
from tkinter import messagebox

from jmfolio.external import system_environment
from jmfolio.i18n import tr


def open_web_page(root, url):
    """Return whether a browser or desktop opener was started."""
    def failed():
        messagebox.showerror(
            tr("Could not open the browser"),
            tr("Open this address in your browser:\n{url}", url=url),
            parent=root,
        )

    env = system_environment()
    if env is None:
        try:
            if webbrowser.open(url):
                return True
        except (OSError, webbrowser.Error):
            pass
    else:
        # webbrowser cannot pass a separate environment to the system launcher.
        for command in (["xdg-open", url], ["gio", "open", url]):
            try:
                child = subprocess.Popen(
                    command, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except OSError:
                continue

            def check():
                status = child.poll()
                if status is None:
                    root.after(500, check)
                elif status:
                    failed()

            root.after(250, check)
            return True
    failed()
    return False
