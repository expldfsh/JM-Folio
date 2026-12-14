"""Common application reference for desktop event handlers."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jmfolio.desktop.app import Application


class Controller:
    def __init__(self, app: Application):
        self.app = app
