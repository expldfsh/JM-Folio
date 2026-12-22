"""JM service route selection. No disk access, credentials, Tk or network clients here."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import re
import threading
import time


# Cap the number of guest requests even if a directory returns a very long list.
MAX_ROUTES = 8
PROBE_SECONDS = 3


def service_hosts(*groups):
    """Only the component and its directory supply hosts. Preferences never add a host."""
    hosts = []
    for group in groups:
        if not isinstance(group, (list, tuple)):
            continue
        for host in group:
            if not isinstance(host, str) or len(host) > 253:
                continue
            host = host.lower()
            if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
                continue
            if host.endswith((".localhost", ".local", ".internal")) or host in hosts:
                continue
            hosts.append(host)
            if len(hosts) == MAX_ROUTES:
                return tuple(hosts)
    return tuple(hosts)


@dataclass(frozen=True)
class Result:
    host: str
    ms: int | None = None
    error: str = ""


class Routes:
    """Shared by clients of one connection. Only measurements and hostnames outlive a probe."""
    def __init__(self):
        self.results = ()
        self.order = ()
        self.stopped = None
        self.service = ""
        self.image = ""
        self.image_ms = None
        self.image_failed = False
        self._lock = threading.Lock()

    def check(self, hosts, probe, *, preferred="", last="", full=False, stopped=None, discover=None):
        """Try the requested route first. Race the alternatives only on a miss or explicit retest."""
        priority = next((h for h in (preferred, last) if h in hosts), None)
        checked = {}

        def measure(host):
            if stopped is not None and stopped.is_set():
                return None
            start = time.monotonic()
            try:
                reply = probe(host)
            except TimeoutError:
                return Result(host, error="timeout"), None
            except Exception:
                return Result(host, error="failed"), None
            return Result(host, max(1, round((time.monotonic() - start) * 1000))), reply

        if priority and not full:
            first = measure(priority)
            if first is not None:
                checked[priority] = first
        if stopped is not None and stopped.is_set():
            return None
        if priority not in checked or checked[priority][0].error:
            if discover is not None:
                hosts = discover()
            others = [host for host in hosts if host not in checked]
            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="jm-route") as pool:
                for pair in pool.map(measure, others):
                    if pair is not None:
                        checked[pair[0].host] = pair
        if stopped is not None and stopped.is_set():
            return None

        good = sorted((item for item, _ in checked.values() if not item.error),
                      key=lambda item: (item.host != preferred, item.ms))
        with self._lock:
            self.results = tuple(checked[h][0] if h in checked else Result(h) for h in hosts)
        return checked[good[0].host] if good else None

    def activate(self, host):
        """Keep untested and failed hosts as fallbacks after the successful ones."""
        with self._lock:
            others = sorted((r for r in self.results if r.host != host),
                            key=lambda r: (bool(r.error), r.ms is None, r.ms or 0))
            self.order = (host, *(r.host for r in others))
            self.service = host

    def succeeded(self, host, image, started):
        with self._lock:
            if image:
                self.image = host
                self.image_ms = max(1, round((time.monotonic() - started) * 1000))
                self.image_failed = False
            elif host in self.order:
                self.service = host

    def failed_image(self):
        with self._lock:
            self.image_failed = True
