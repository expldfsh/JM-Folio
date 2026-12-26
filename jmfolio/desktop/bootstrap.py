"""Resolve Tk assets before importing desktop modules or reading library arguments."""

import os
import sys
from pathlib import Path

from jmfolio.app_paths import FROZEN, LINUX_WINDOW_CLASS, program_dir, resource_dir


def enable_windows_dpi():
    """Match the packaged manifest when launched with python.exe, before Tk creates any HWND."""
    import ctypes

    try:
        user = ctypes.WinDLL("user32")
        if user.IsProcessDPIAware():
            return  # Respect an existing policy set by the host.
        if hasattr(user, "SetProcessDpiAwarenessContext"):
            # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 is a pointer-sized handle.
            if user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return
        user.SetProcessDPIAware()
    except (AttributeError, OSError):
        pass


def create_root():
    """Find the bundled Tcl scripts even when Windows denies traversal of a parent directory."""
    if sys.platform == "win32" and not FROZEN:
        enable_windows_dpi()

    if not FROZEN or sys.platform != "win32":
        import tkinter as tk

        return tk.Tk(className=LINUX_WINDOW_CLASS if sys.platform.startswith("linux") else "Tk")

    scripts = resource_dir() / "_tcl_data"
    if not (scripts / "init.tcl").is_file():
        # Some Tcl builds embed their scripts in the interpreter.
        import tkinter as tk

        return tk.Tk()

    # Resolve only inside this installation. Restore the caller's working directory
    # before resolving any relative library argument or processing a user file.
    directory = program_dir()
    previous_dir, previous_library = Path.cwd(), os.environ.get("TCL_LIBRARY")
    try:
        os.chdir(directory)
        os.environ["TCL_LIBRARY"] = scripts.relative_to(directory).as_posix()
        # Tcl caches its script location when _tkinter is first imported.
        import tkinter as tk

        root = tk.Tk()
        root.tk.setvar("tcl_library", scripts.as_posix())
        return root
    finally:
        os.chdir(previous_dir)
        if previous_library is None:
            os.environ.pop("TCL_LIBRARY", None)
        else:
            os.environ["TCL_LIBRARY"] = previous_library
