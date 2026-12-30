"""Environment for system programs launched from a packaged copy of JMFolio."""

import os
import sys

from jmfolio.app_paths import FROZEN


def system_environment():
    """Return a child environment, or None to inherit the current one unchanged."""
    if not FROZEN or not sys.platform.startswith("linux"):
        return None
    # PyInstaller prepends _internal to the loader path. System programs such as
    # /bin/sh need their own libraries, while JMFolio still needs the bundled set.
    env = os.environ.copy()
    original = env.pop("LD_LIBRARY_PATH_ORIG", None)
    if original:
        env["LD_LIBRARY_PATH"] = original
    else:
        env.pop("LD_LIBRARY_PATH", None)
    return env
