"""Save and read a JM login in the selected library."""
import json
from pathlib import Path

from jmfolio.library.library_secret import LibrarySecret


class JMLoginCredentials:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.secret = LibrarySecret(self.folder / ".jm-login")

    def read(self):
        raw = self.secret.read()
        if raw is None:
            return None
        pair = json.loads(raw)
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) and v for v in pair):
            raise ValueError("Invalid saved JM login")
        return tuple(pair)

    def save(self, account, password):
        raw = json.dumps([account, password], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.secret.save(raw)

    def forget(self):
        self.secret.forget()
