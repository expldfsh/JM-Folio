"""Paths for this copy of JMFolio, its library and its optional desktop launcher. No UI code."""
from pathlib import Path
import sys
import tempfile

VERSION = "1.0.3"
RELEASES_URL = "https://github.com/expldfsh/JM-Folio/releases"
FROZEN = bool(getattr(sys, "frozen", False))
POINTER_NAME = ".folio-library"
# The library's folder inside the program folder, where a first start offers to keep it.
DATA_NAME = "Data"
# Tk capitalizes the first letter of its window class and lowercases the rest.
LINUX_WINDOW_CLASS = "Jmfolio"


def resource_dir():
    """Read-only files shipped with the program, such as tessdata."""
    if FROZEN:
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[1]


def program_dir():
    """The folder the user handles as "the program".

    Source runs use the folder with folio.py. A packaged build uses the folder
    holding the executable, and on macOS the folder holding JMFolio.app, because
    nothing may be written inside the signed bundle.
    """
    if not FROZEN:
        return Path(__file__).resolve().parents[1]
    executable = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        for parent in executable.parents:
            if parent.suffix == ".app":
                return parent.parent
    return executable.parent


def default_library():
    """The folder a first start offers for the library.

    On Windows and Linux it is Data inside the program folder, so program and library stay together
    when the folder is renamed, moved or copied. On macOS it is JMFolio in Documents: replacing the
    JMFolio folder in Applications with a new download deletes everything in it.
    """
    if sys.platform == "darwin":
        return Path.home() / "Documents" / "JMFolio"
    return program_dir() / DATA_NAME


def pointer_file():
    """Where the last library is remembered, or None when nothing should be saved there.

    A macOS app placed directly in a shared Applications folder saves no pointer,
    so deleting the app leaves nothing behind in that folder.
    """
    folder = program_dir()
    if FROZEN and sys.platform == "darwin" and folder in (Path("/Applications"), Path.home() / "Applications"):
        return None
    return folder / POINTER_NAME


def program_data_dir(folder=None):
    """Place updates and components beside an installation that has its own directory."""
    if folder is not None:
        return Path(folder)
    pointer = pointer_file()
    if pointer is None:
        raise PermissionError("JMFolio needs its own program folder to save updates.")
    return pointer.parent


def install_linux_launcher(destination=None):
    """Write a launcher beside the program or into the directory explicitly named on the command line."""
    menu = Path(destination).expanduser().resolve() if destination else program_dir()
    menu.mkdir(parents=True, exist_ok=True)
    launcher = menu / "JMFolio.desktop"

    # Path and Icon are desktop-entry strings. Exec stays independent of the chosen folder name.
    escapes = str.maketrans({"\\": r"\\", " ": r"\s", "\t": r"\t", "\n": r"\n", "\r": r"\r"})
    resources = resource_dir()
    template = (resources / "installer" / "JMFolio.desktop.in").read_text(encoding="utf-8")
    text = template.format(wm_class=LINUX_WINDOW_CLASS, program=str(program_dir()).translate(escapes),
                           icon=str(resources / "assets" / "JMFolio-128.png").translate(escapes))
    with tempfile.TemporaryDirectory(prefix=".jmfolio-", dir=menu) as staging:
        entry = Path(staging) / "launcher.tmp"
        entry.write_text(text, encoding="utf-8")
        entry.replace(launcher)
    return launcher
