"""Single-comic actions for My Library. No catalog writes or network calls here."""
from dataclasses import dataclass

from i18n import tr


@dataclass(frozen=True)
class Selection:
    """A local catalog row can exist without a ZIP. An R2 row can exist without either."""
    key: str
    listed: bool
    local: frozenset[str]
    remote: frozenset[str]
    connection: str = ""
    verified: bool = False
    writable: bool = False
    missing: bool = False
    position: int = 0
    transfer: str = ""
    reviews: int = 0

    @property
    def read_label(self):
        if not self.local:
            return tr("Read online")
        if len(self.local) == 1 and self.position:
            return tr("Continue · page {page}", page=self.position + 1)
        return tr("Read")

    def online_prompt(self):
        if self.transfer == "running":
            return tr("Downloading…"), tr("This comic is downloading. Read online in the meantime?")
        if self.transfer == "waiting":
            return tr("Waiting to download"), tr("This comic is queued for download. Read online in the meantime?")
        if self.missing:
            return tr("Local file missing"), tr("The local file could not be found. Read online?")
        if self.remote and self.verified:
            return tr("Cloud only"), tr("This comic is only in the cloud. Read online?")
        if self.connection and not self.verified:
            return tr("Cloud unverified"), tr("No local file is available. Try reading online?")
        return tr("Not downloaded"), tr("This comic has not been downloaded to this device. Read online?")
