"""JMFolio's interface to JMComic, through the jmcomic package. JMFolio calls nothing else of jmcomic.

INTERFACE is the version of the calls below. A JM component update carries its own copy of this module
with the jmcomic version it was checked with, and JMFolio uses a component only if its INTERFACE is
the one it was built for. This module has no user interface and no translated text: JMFolio turns the
error kinds below into messages.

Writes go only to the folder each download is given. jmcomic's logging is turned off, and it follows
the system proxy settings.
"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import re
import tempfile
import threading
import time
from urllib.parse import quote, urlsplit

from jmfolio.jm.routes import PROBE_SECONDS, Routes, service_hosts

# Imported here, not when first used: each copy of this module, the built-in one or a component's,
# stays with the jmcomic it was loaded with.
try:
    import jmcomic
    from jmcomic import jm_exception
    from jmcomic.jm_task_context import DownloadControl
    from curl_cffi import CurlOpt
    if not hasattr(jmcomic, "parse_metadata_opf") or not hasattr(jmcomic.JmApiClient, "get_decoded_image_by_detail"):
        raise ImportError("The installed jmcomic is outdated. Install the project requirements.")
except ImportError as error:
    # Without jmcomic JMFolio still opens as a library; every JM call raises Unavailable.
    jmcomic = jm_exception = DownloadControl = CurlOpt = None
    MISSING = f"{type(error).__name__}: {error}"
else:
    MISSING = ""

INTERFACE = 10
# A request gives up when the site does not connect within this many seconds, or sends nothing for as long.
NO_RESPONSE_LIMIT = 10
# Tries of one request, the first one included.
TRIES = 3
# Why download() itself stops a download, told apart from the user's cancel.
GAVE_UP = "a page or chapter failed"
# The orders a search can ask the site for. The first is the site's own.
ORDERS = ("latest", "likes", "views", "pictures", "old")
# The lists JMComic keeps for looking around: its most viewed comics of the day, of the week and of the month,
# and its newest.
BROWSE = ("day", "week", "month", "latest", "updates", "weekly", "serial", "random", "category", "history", "tracking")
# The orders the site offers for an account's favorites: by when a comic was put among them, which is the
# site's own order, or by when the comic was last updated.
FAVORITE_ORDERS = ("added", "updated")
# JMComic sometimes answers a chapter with an empty page list though the chapter has pages: as it was seen, the
# first time a run asks a server for a chapter, and that server has the list the next time. So the same server
# is asked again after each of these pauses, in seconds, before the other servers are asked, each once.
EMPTY_LIST_PAUSES = (0.5, 1.0)
# The site's day, for its daily check-in: by the time of the site, taken to be UTC+8 (China and Taiwan), which
# is not the computer's own day everywhere.
SITE_TIME = timezone(timedelta(hours=8))
# What the site says when the account has been checked in today, in its two ways of writing Chinese.
ALREADY_CHECKED_IN = ("今天已經簽到過了", "今天已经签到过了", "已完成打卡", "已經簽到", "已经签到")
# The months as the site writes them in the day of a comment, such as "Mar 24, 2025".
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


class JmError(Exception):
    """Something JMComic or the connection to it did not allow.

    step is what a download was doing: "details", "chapter" or "pages"; "" outside a download.
    no_response is True when the site did not answer within the time limit.
    """
    step = ""
    no_response = False


class NotFound(JmError):
    """No comic has this number, or only a logged-in account may see it."""


class Unreachable(JmError):
    """The site could not be reached or answered with something unexpected."""


class LoginFailed(JmError):
    """The account name or password was not accepted."""


class LoggedOut(JmError):
    """This private request lacks an accepted login."""


class FavoriteMoveFailed(JmError):
    """JM acknowledged the favorite, but moving it needs verification."""


class FolderNotEmpty(JmError):
    """A folder must be empty before JM can delete it."""


class CheckInFailed(JmError):
    """The site would not check the account in. The message is the site's own words."""


class FormatExcluded(JmError):
    """The user's download allowlist would leave holes in this edition."""


class NoPages(JmError):
    """The site gave an empty page list for a chapter, also when asked again and on its other servers."""
    step = "chapter"


class Cancelled(JmError):
    """The download was canceled."""


class Incomplete(JmError):
    """Some pages could not be downloaded. received and total count pages; total is 0 when it is not known."""

    def __init__(self, message="", received=0, total=0):
        super().__init__(message)
        self.received, self.total = received, total


class Unavailable(JmError):
    """jmcomic could not be loaded, so JMFolio cannot use JMComic at all."""


def version():
    """The jmcomic version, or "" when it could not be loaded."""
    return getattr(jmcomic, "__version__", "") if jmcomic is not None else ""


class Control:
    """A cancel switch for when jmcomic is missing; nothing runs that could use it."""

    def __init__(self):
        self.is_cancelled = False

    def cancel(self, reason=""):
        self.is_cancelled = True


def new_control():
    """A cancel switch for one download: its cancel() stops the download between pages."""
    return DownloadControl() if DownloadControl is not None else Control()


def request_limits(seconds=None):
    """Settings for every request, so that a site that does not answer ends it: seconds to connect, then
    seconds without receiving anything. A request that keeps receiving may take as long as it needs, so
    curl_cffi's own timeout, which limits the whole request, is turned off."""
    seconds = NO_RESPONSE_LIMIT if seconds is None else seconds
    return {"timeout": None, "curl_options": {CurlOpt.CONNECTTIMEOUT: seconds, CurlOpt.LOW_SPEED_LIMIT: 1,
                                              CurlOpt.LOW_SPEED_TIME: seconds}}


def no_response(error):
    """Whether an exception from jmcomic comes from requests the site did not answer in time."""
    seen, waiting = set(), [error]
    while waiting:
        each = waiting.pop()
        if each is None or id(each) in seen:
            continue
        seen.add(id(each))
        # curl reports both the connection limit and the no-data limit as "operation timed out", 28.
        if getattr(each, "code", None) == 28 or type(each).__name__ in ("Timeout", "ConnectTimeout", "ReadTimeout"):
            return True
        waiting += [each.__cause__, each.__context__]
        context = getattr(each, "context", None)
        if isinstance(context, dict):
            # jmcomic keeps the error of every try.
            waiting += [entry.get("error") for entry in context.get("retry_errors") or [] if isinstance(entry, dict)]
    return False


def translate(error):
    """The JmError kind for an exception from jmcomic or the network below it."""
    if isinstance(error, JmError):
        return error
    if jm_exception is None:
        return Unavailable(MISSING)
    if isinstance(error, jm_exception.AuthExpiredException):
        return LoggedOut("the site refused this session")
    if isinstance(error, jm_exception.MissingAlbumPhotoException):
        return NotFound(str(error))
    if isinstance(error, jm_exception.DownloadCancelledException):
        return Cancelled(str(error))
    if isinstance(error, jm_exception.PartialDownloadFailedException):
        return Incomplete(str(error))
    unreachable = Unreachable(f"{type(error).__name__}: {error}")
    unreachable.no_response = no_response(error)
    return unreachable


def day_of(stamp):
    """The local date of a time the site gives as seconds since 1970, as YYYY-MM-DD; "" for anything else."""
    try:
        seconds = int(stamp)
        if seconds > 100_000_000_000:
            # Milliseconds.
            seconds //= 1000
        return datetime.fromtimestamp(seconds).strftime("%Y-%m-%d") if seconds > 0 else ""
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def number(value):
    """An integer from what the site gives, a number or digits in a string, or None for anything else."""
    try:
        return int(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None


def describe_account(data):
    """The details of the account that is logged in, as the site gives them at login, as plain values. A
    number the site leaves out is None."""
    try:
        percent = float(str(data.get("expPercent")).strip().rstrip("%"))
    except (TypeError, ValueError):
        percent = None
    return {"username": str(data.get("username") or "").strip(), "level": number(data.get("level")),
            "level_name": str(data.get("level_name") or "").strip(), "exp": number(data.get("exp")),
            "next_exp": number(data.get("nextLevelExp")), "exp_percent": percent, "coins": number(data.get("coin")),
            "favorites": number(data.get("album_favorites")), "favorites_max": number(data.get("album_favorites_max"))}


def site_day(now=None):
    """Today on the site, which its daily check-in counts by, as a date."""
    return (now or datetime.now(timezone.utc)).astimezone(SITE_TIME).date()


def describe_calendar(data):
    """This month's check-in as the site gives it, as plain values: its id, which the check-in names, the
    event's name, the progress toward the rewards as the site writes it, the rewards as {days: (coins, exp)}
    for 3 and 7 days in a row, and the days by week as [[{"day", "signed", "bonus"}]], where signed is True
    for a day checked in, False for one missed and None for one to come, as the site gives them."""
    weeks = []
    for week in data.get("record") or []:
        days = []
        for entry in week if isinstance(week, list) else []:
            day = number(entry.get("date")) if isinstance(entry, dict) else None
            if day is not None and 1 <= day <= 31:
                signed = entry.get("signed")
                days.append({"day": day, "signed": signed if signed is None else bool(signed), "bonus": bool(entry.get("bonus"))})
        if days:
            weeks.append(days)
    rewards = {}
    for days, name in ((3, "three"), (7, "seven")):
        coins, exp = number(data.get(f"{name}_days_coin")), number(data.get(f"{name}_days_exp"))
        if coins is not None or exp is not None:
            rewards[days] = (coins or 0, exp or 0)
    return {"id": str(data.get("daily_id") or ""), "event": str(data.get("event_name") or "").strip(),
            "progress": str(data.get("currentProgress") or "").strip(), "rewards": rewards, "weeks": weeks}


def check_in_result(message):
    """What the site's answer to a check-in says: ("done", coins, exp) when the account was checked in now,
    with the rewards it names, ("already", 0, 0) when it had been today, None for anything else."""
    if any(words in message for words in ALREADY_CHECKED_IN):
        return "already", 0, 0
    coins, exp = re.search(r"Jcoin\s*[:：]\s*(\d+)", message, re.I), re.search(r"EXP\s*[:：]\s*(\d+)", message, re.I)
    if coins or exp or "成功" in message:
        return "done", int(coins.group(1)) if coins else 0, int(exp.group(1)) if exp else 0
    return None


def comment_day(text):
    """The day a comment was written as YYYY-MM-DD, from the site's "Mar 24, 2025" or seconds since 1970; anything
    else as the site writes it."""
    text = str(text or "").strip()
    found = re.fullmatch(r"([A-Za-z]{3})[A-Za-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", text)
    if found and found[1].lower() in MONTHS:
        try:
            return date(int(found[3]), MONTHS.index(found[1].lower()) + 1, int(found[2])).isoformat()
        except ValueError:
            return text
    return (day_of(text) or text) if text.isdigit() and len(text) >= 9 else text


def describe_comment(comment, owner=""):
    """A jmcomic comment on a comic as plain values: its id, the name its writer shows, its day (see comment_day),
    its likes, None where the site leaves them out, its text without the site's markup, whether its writer marked it
    as giving the story away, and its replies the same way, in the site's order."""
    return {**({"own": True} if owner and str(getattr(comment, "user_id", "")) == owner else {}),
            "id": str(comment.comment_id or ""), "name": str(comment.nickname or comment.username or "").strip(),
            "day": comment_day(comment.created_at), "likes": comment.likes, "text": str(comment.content or "").strip(),
            "spoiler": bool(comment.is_spoiler), "replies": [describe_comment(reply, owner) for reply in comment.replies or []]}


# The website's address in use, found once in a run through the site's permanent address (see Source.website).
_website = {"address": ""}


def permanent_website():
    """The site's permanent address, which leads a browser to the website's current one; "" without jmcomic."""
    return getattr(getattr(jmcomic, "JmModuleConfig", None), "JM_REDIRECT_URL", "") if jmcomic is not None else ""


def parse_metadata(fmt, text):
    """Use only the component's safe, offline parsers. No file lookup from an archive member."""
    if not jmcomic:
        return {}
    if fmt in ("comicinfo", "opf") and re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("XML declarations are not supported")
    if fmt == "yaml":
        import yaml
        # A metadata file has no need for references, merge keys or custom constructors.
        for token in yaml.scan(text, Loader=yaml.SafeLoader):
            if isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken)):
                raise ValueError("Unsupported YAML metadata")
    return getattr(jmcomic, "parse_metadata_" + fmt)(text)


def serialize_metadata(fmt, data, *, cover=False):
    from types import SimpleNamespace
    if not jmcomic:
        raise Unavailable(MISSING)
    if fmt == "opf":
        album = SimpleNamespace(id=data["album_id"], author="", **data)
        return jmcomic.serialize_metadata_opf(album, include_cover=cover)
    return getattr(jmcomic, "serialize_metadata_" + fmt)(data)


def category_choices(data):
    """Normalize nested JM category lists into (slug, title, [(subslug, title)]) rows."""
    def entries(nodes):
        if isinstance(nodes, list):
            for item in nodes:
                if isinstance(item, dict):
                    yield item
        elif isinstance(nodes, dict):
            for key, value in nodes.items():
                if isinstance(value, dict):
                    yield {"slug": key, **value}
                elif isinstance(value, list):
                    yield from entries(value)

    def label(item):
        slug = str(item.get("slug") or item.get("category_slug") or item.get("id") or "").strip()
        return slug, str(item.get("title") or item.get("name") or slug).strip()

    rows = {}
    if isinstance(data, dict):
        data = data.get("categories") or data.get("category") or data.get("list") or data
    for item in entries(data):
        slug, title = label(item)
        if not slug or slug == "0":
            continue
        sub = (item.get("sub_categories") or item.get("sub_category") or item.get("category_sub") or item.get("subcategories")
               or item.get("children") or item.get("sub") or [])
        rows[slug] = title, [(k.removeprefix(slug + "_"), t) for k, t in map(label, entries(sub)) if k]
    return [(k, *v) for k, v in rows.items()]


def describe(album):
    """The details of a jmcomic album as plain values."""
    return {
        "number": str(album.album_id),
        "title": str(album.name or "").strip(),
        "authors": [str(a) for a in album.authors or []],
        "tags": [str(t) for t in album.tags or []],
        "works": [str(w) for w in album.works or []],
        "actors": [str(a) for a in album.actors or []],
        **({"series_id": str(album.series_id)} if getattr(album, "series_id", None) else {}),
        **({"favorite": bool(album.is_favorite)} if hasattr(album, "is_favorite") else {}),
        **({"liked": bool(album.liked)} if hasattr(album, "liked") else {}),
        "chapters": len(album),
        "pages": int(album.page_count or 0),
        "published": str(album.pub_date or ""),
        "updated": "" if str(album.update_date or "0") == "0" else str(album.update_date),
        "description": str(album.description or "").strip(),
        # As the site gives them: digits, or a rounded figure such as 1K.
        "likes": str(getattr(album, "likes", "") or "").strip(),
        "views": str(getattr(album, "views", "") or "").strip(),
        # The number of comments the site counts, None where it does not say.
        "comments": number(getattr(album, "comment_count", None)),
    }


def chapter_record(photo):
    """The stable chapter ID and ordered page paths, without the image server or temporary query."""
    names = [urlsplit(str(page)).path for page in photo.page_arr or ()]
    if not names or not all(names):
        problem = Incomplete("The chapter has no complete page list")
        problem.step = "chapter"
        raise problem
    return [str(photo.photo_id), names]


class Reading:
    """A comic that is read a page at a time, without downloading all of it.

    details are the comic's details, chapters the number of its chapters and titles their names as the
    site gives them, "" for one without. pages(chapter) reads that chapter's page list, once, and gives
    its number of pages; fetch(chapter, page, folder) downloads one page into folder and gives its file.
    Chapters and pages count from 0. Several threads may use it.
    """

    def __init__(self, client, album, complete=None):
        self._client, self._album = client, album
        # Asks again for a page list that came empty (see Source.page_list).
        self._complete = complete or (lambda client, photo, album: (photo, client))
        self.details = describe(album)
        self.chapters = len(album)
        self.titles = [str(entry[2] or "").strip() if len(entry) > 2 else ""
                       for entry in getattr(album, "episode_list", None) or []][:self.chapters]
        self.titles += [""] * (self.chapters - len(self.titles))
        self._photos = {}
        self._lock = threading.Lock()
        self._locks = {}

    def _photo(self, chapter):
        """The chapter with its page list, read from the site the first time it is asked for. A list that
        stays empty raises NoPages and is asked for anew the next time: a chapter is never taken to have no
        pages, which would leave it out of the comic."""
        with self._lock:
            lock = self._locks.setdefault(chapter, threading.Lock())
        with lock:
            if chapter in self._photos:
                return self._photos[chapter]
            photo = self._album[chapter]
            client = self._client
            # check_photo takes an empty list for an answer; _complete asks again.
            client.check_photo(photo)
            photo, client = self._complete(client, photo, self._album)
            if not photo.page_arr:
                raise NoPages(f"chapter {chapter + 1} of {self.details['number']} came with an empty page list")
            # The server that had the list is asked for the chapters and the pages that follow.
            self._client = client
            self._photos[chapter] = photo
            return photo

    def pages(self, chapter):
        try:
            return len(self._photo(chapter).page_arr)
        except Exception as error:
            raise translate(error) from error

    def manifest(self, control):
        records = []
        for chapter in range(self.chapters):
            if control.is_cancelled:
                raise Cancelled()
            try:
                records.append(chapter_record(self._photo(chapter)))
            except Exception as error:
                raise translate(error) from error
        if not records:
            raise Incomplete("The comic has no chapters")
        return records

    def decoded_page(self, chapter, page):
        """Decode for the online reader without creating an image file."""
        try:
            image = self._photo(chapter)[page]
            picture = self._client.get_decoded_image_by_detail(image)
            picture.load()
            return picture
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def fetch(self, chapter, page, folder):
        """Download page of chapter into folder, unless it is there already. The file is named by chapter and
        page, so the files of a comic sort in reading order. A page that cannot be written to the disk raises
        the OSError itself."""
        try:
            image = self._photo(chapter)[page]
            target = Path(folder) / f"{chapter + 1:03d}-{page + 1:05d}{Path(image.filename).suffix or '.jpg'}"
            if not target.is_file():
                # Under another name until it is whole: a reader never opens half a page.
                partial = target.with_name("part-" + target.name)
                self._client.download_by_image_detail(image, str(partial))
                partial.replace(target)
            return target
        except Exception as error:
            if isinstance(error, OSError) and error.errno is not None and not type(error).__module__.startswith("curl_cffi"):
                raise
            raise translate(error) from error


def route_hosts(refresh=False, stopped=None):
    """The component's candidates, never a URL from a library setting or a web page."""
    if jmcomic is None:
        return ()
    config = jmcomic.JmModuleConfig
    latest = config.DOMAIN_API_UPDATED_LIST
    if refresh and not latest and config.FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN:
        config.disable_jm_log()
        # Only query the component's own directories, without any login. A disconnect
        # must stop the next attempt even if one directory was already in flight.
        directory = _guest_client()
        for url in config.API_URL_DOMAIN_SERVER_LIST:
            if stopped is not None and stopped.is_set():
                break
            try:
                latest = service_hosts(directory.req_api_domain_server(url))
            except Exception:
                continue
            if latest:
                config.DOMAIN_API_UPDATED_LIST = list(latest)
                break
    return service_hosts(latest, config.DOMAIN_API_LIST)


class _ApiClient(jmcomic.JmApiClient if jmcomic else object):
    """A client initialized with one connection's routes, not a process-wide guest session."""
    routes = None

    def after_init(self):
        # The normal hook discovers servers and obtains guest cookies before the first
        # request. Here both are handled once by the connection, never by each probe.
        pass

    def _edit_favorite_folder(self, data, **kwargs):
        # Unlike ordinary reads, a folder edit may have succeeded even if we lost its reply.
        kwargs["retry_times"] = 0
        return super()._edit_favorite_folder(data, **kwargs)

    def _pick_domain(self, candidates, use_image_domains=False):
        # The component calls this again before each retry. Do not start another
        # request for a disconnected session, even if a previous attempt just ended.
        if self.routes and self.routes.stopped is not None and self.routes.stopped.is_set():
            raise Cancelled()
        current = self.routes.image if self.routes and use_image_domains else ""
        if current and current in candidates:
            # Keep a working CDN across login changes and chapter clients. The component
            # still demotes failures independently for API and image requests.
            candidates = [current, *(h for h in candidates if h != current)]
        return super()._pick_domain(candidates, use_image_domains)

    def request_with_retry(self, request, url, is_image=False, **kwargs):
        if is_image:
            kwargs["cookies"] = {}
        start = time.monotonic()
        try:
            result = super().request_with_retry(request, url, is_image, **kwargs)
        except Exception:
            if self.routes and is_image:
                self.routes.failed_image()
            raise
        if self.routes:
            raw = result.resp if is_image else result
            host = urlsplit(raw.request.url).hostname
            if host:
                self.routes.succeeded(host, is_image, start)
        return result


def _guest_client(host=None):
    postman = jmcomic.JmModuleConfig.new_postman(timeout=PROBE_SECONDS, allow_redirects=False)
    return _ApiClient(postman, [host] if host else [], retry_times=0)


def _probe(host):
    """Validate a single anonymous API reply. No login, search, cover or page request."""
    try:
        reply = _guest_client(host).req_api("/setting")
        if not re.fullmatch(r"\d+(?:\.\d+)+", str(reply.model_data.jm3_version)):
            raise Unreachable("Unexpected settings response")
        return reply
    except Exception as error:
        if no_response(error):
            raise TimeoutError() from error
        raise


class Source:
    """One session with JMComic: a client shared by lookups, searches, tests and downloads, and its login."""

    def __init__(self, image_threads=4, *, routes=None):
        self.image_threads = image_threads
        self.routes = routes or Routes()
        self._guest_cookies = {}
        self._routed_client = None
        self.user = None
        # The account's details as describe_account gives them, from the login or from account(); None until then.
        self.profile = None
        self._auth = {}
        # A bearer token belongs only to this live account, never the persisted cookie record.
        self._jwt = None
        self._lock = threading.Lock()
        self._account_lock = threading.Lock()
        self._option = None
        # The server that last had a chapter's page list where the first one asked had none.
        self._full_lists = None

    def _settings(self, folder, image_threads=None):
        return {
            "auth": self._auth.copy(),
            "dir_rule": {"base_dir": str(folder), "rule": "Bd / Pindex"},
            "download": {"cache": True, "image": {"decode": True, "suffix": None},
                         "threading": {"image": self.image_threads if image_threads is None else image_threads, "photo": 1}},
            # A library check needs the current page list, including on its second run in one session.
            "client": {"cache": False, "retry_times": TRIES - 1, "postman": {"meta_data": request_limits()}},
        }

    def fresh(self):
        """A new login or logout keeps routing but never shares account cookies."""
        other = Source(self.image_threads, routes=self.routes)
        other._guest_cookies = self._guest_cookies.copy()
        return other

    def _new_client(self, domains, cookies):
        postman = jmcomic.JmModuleConfig.new_postman(
            cookies=dict(cookies), allow_redirects=False, **request_limits()
        )
        client = _ApiClient(postman, list(domains), retry_times=TRIES - 1)
        client.routes = self.routes
        client._username = self._auth.get("username")
        client._user_id = self._auth.get("user_id")
        client.jwt_token = self._jwt
        return client

    def client(self):
        if jmcomic is None:
            raise Unavailable(MISSING)
        with self._lock:
            if self.routes.order:
                if self._routed_client is None:
                    current = self.routes.service
                    domains = [current, *(d for d in self.routes.order if d != current)]
                    self._routed_client = self._new_client(domains, self._auth.get("cookies") or self._guest_cookies)
                return self._routed_client
            if self._option is None:
                jmcomic.JmModuleConfig.disable_jm_log()
                # The desktop sets tempfile.tempdir to the selected library before creating a client.
                base = Path(tempfile.tempdir) if tempfile.tempdir else Path(__file__).resolve().parent
                self._option = jmcomic.JmOption.construct(self._settings(base / "jm-client"))
            return self._option.build_jm_client()

    def _elsewhere(self, client):
        """Clients with client's login that each ask another of its servers first. The server that last had a
        page list where the first one had none comes first. The shared client stays as it is, for searches
        and downloads."""
        domains = list(client.get_domain_list())
        with self._lock:
            option, proven = self._option, self._full_lists
        others = domains[1:]
        if proven in others:
            others.remove(proven)
            others.insert(0, proven)
        for domain in others:
            ordered = [domain] + [each for each in domains if each != domain]
            if self.routes.order:
                other = self._new_client(ordered, client.get_meta_data("cookies") or {})
            else:
                other = option.new_jm_client(cache=False, cookies=client.get_meta_data("cookies"))
                other.set_domain_list(ordered)
            yield other

    def page_list(self, client, photo, album):
        """photo, a chapter of album that client was asked for, with its page list: asked for again where the
        list came empty (see EMPTY_LIST_PAUSES), of the same server and then of the others. Returns the
        chapter, whose list is still empty when every answer was, and the client that got the list, which
        is the one to ask next."""
        # 2.7.13+ validates /chapter and changes domains inside request_with_retry.
        # Never multiply that budget by the fallback for unvalidated clients.
        if isinstance(client, _ApiClient):
            return photo, client

        def ask(using):
            fresh = using.get_photo_detail(photo.photo_id, fetch_album=False)
            fresh.from_album = album
            return fresh

        for pause in EMPTY_LIST_PAUSES:
            if photo.page_arr:
                return photo, client
            time.sleep(pause)
            photo = ask(client)
        if photo.page_arr:
            return photo, client
        for other in self._elsewhere(client):
            photo = ask(other)
            if photo.page_arr:
                with self._lock:
                    self._full_lists = other.get_domain_list()[0]
                return photo, other
        return photo, client

    def lookup(self, number):
        try:
            return describe(self.client().get_album_detail(str(number)))
        except Exception as error:
            raise translate(error) from error

    def search(self, text, page=1, order="latest", *, category=None, sub_category=None, year=None, month=None,
               category_label="", sub_category_label=""):
        """Results as [{"number", "title", "author", "category", "updated"}] and the total count.

        order is one of ORDERS. The site does the sorting, so another order is another search; the
        results themselves carry no likes or views. "updated" is the day the comic was last updated, as
        YYYY-MM-DD, or "" when the site does not say: a list is the only place where it does, the details
        of one comic (describe) have the day it was listed alone.
        """
        try:
            client = self.client()
            constants = jmcomic.JmMagicConstants
            by = {"likes": constants.ORDER_BY_LIKE, "views": constants.ORDER_BY_VIEW,
                  "pictures": constants.ORDER_BY_PICTURE, "old": constants.ORDER_BY_OLD}.get(order, constants.ORDER_BY_LATEST)
            filters = dict(category=category, sub_category=sub_category, year=year, month=month)
            found = client.search_site(search_query=str(text), page=page, order_by=by,
                                       **{k: v for k, v in filters.items() if v})
            if not category:
                return self._results(found)
            # The mobile search endpoint ignores category arguments. Match the returned
            # category objects here. Keep paging even when this particular page is empty.
            def matches(item, value, label):
                if not value:
                    return True
                values = item if isinstance(item, list) else [item]
                for each in values:
                    names = (each.get("id"), each.get("slug"), each.get("title")) if isinstance(each, dict) else (each,)
                    if any(str(n) in (value, label, category + "_" + value) for n in names if n):
                        return True
                return False

            items = [self._result(num, info) for num, info in found.content
                     if matches(info.get("category"), category, category_label)
                     and matches(info.get("category_sub") or info.get("sub_category"),
                                 sub_category, sub_category_label)]
            return items, None if page < found.page_count else len(items)
        except Exception as error:
            raise translate(error) from error

    def choices(self, section):
        """Fetch menus only when opened. Do not load albums or send an account to a third-party host."""
        try:
            if section == "tags":
                return self._account_client()[0].get_favorite_tags()
            client = self.client()
            if section == "hot":
                return client.hot_tags()
            if section == "weekly":
                return client.get_week()
            if section == "categories":
                return category_choices(client.get_categories())
            raise ValueError(section)
        except Exception as error:
            raise translate(error) from error

    def browse(self, kind, page=1, **filters):
        """Plain results for one JM list, independent of the library's local filters."""
        try:
            if kind in ("history", "tracking"):
                client, _ = self._account_client()
                method = client.watch_list if kind == "history" else client.album_tracking
                return self._results(method(page=page))
            client = self.client()
            constants = jmcomic.JmMagicConstants
            if kind == "weekly":
                return self._results(client.week_filter(page=page, **filters))
            if kind == "serial":
                return self._results(client.serialization(page=page, **filters))
            if kind == "updates":
                return self._results(client.latest(page=page))
            if kind == "random":
                return self._results(client.random_recommend())
            if kind == "category":
                return self._results(client.categories_filter(page=page, time=constants.TIME_ALL,
                                     order_by=constants.ORDER_BY_LATEST, **filters))
            time, order = {"day": (constants.TIME_TODAY, constants.ORDER_BY_VIEW), "week": (constants.TIME_WEEK, constants.ORDER_BY_VIEW),
                           "month": (constants.TIME_MONTH, constants.ORDER_BY_VIEW)}.get(kind, (constants.TIME_ALL, constants.ORDER_BY_LATEST))
            return self._results(client.categories_filter(page=page, time=time, category=constants.CATEGORY_ALL, order_by=order))
        except Exception as error:
            raise translate(error) from error

    @staticmethod
    def _result(number, info):
        """One comic of a list the site gives, as plain values."""
        category = info.get("category") or {}
        return {"number": str(number), "title": str(info.get("name") or "").strip(),
                "author": str(info.get("author") or "").strip(),
                "category": str(category.get("title", "")) if isinstance(category, dict) else "",
                "updated": day_of(info.get("update_at"))}

    @classmethod
    def _results(cls, found):
        """A page of jmcomic's search or list results as plain values, and the total."""
        return [cls._result(number, info) for number, info in found.content], int(found.total or 0)

    @staticmethod
    def _refused(reply):
        """JM refused this private request. A plain HTTP error can also come from a gateway."""
        try:
            return reply.http_code in (200, 401) and str(reply.json().get("code")) == "401"
        except Exception:
            return False

    def _keep_account_cookies(self, client, reply, token=None):
        """Under _lock, carry renewed login cookies from a successful private response into the next request."""
        if not self.user:
            raise LoggedOut("no account is logged in")
        previous = self._auth["cookies"]
        cookies = previous.copy()
        for name, value in reply.resp.cookies.items():
            if name in previous and isinstance(value, str) and value:
                cookies[name] = value
        if isinstance(token, str) and token:
            cookies["AVS"] = token
        if cookies != previous:
            client["cookies"] = cookies
            self._auth = {**self._auth, "cookies": cookies}

    def _account_client(self):
        """The session's client and the account's number, for a request about the account that is logged in."""
        if not self.user:
            raise LoggedOut("no account is logged in")
        client = self.client()
        user_id = str(self._auth.get("user_id") or getattr(client, "_user_id", "") or "")
        if not user_id:
            # A login saved without the account's number cannot be checked in: a new login gives it.
            raise LoggedOut("this login has no account number")
        return client, user_id

    def account(self):
        """The details of the account that is logged in, read anew, as describe_account gives them. The site
        gives them for the session's login alone, at the address of the login, without the password. A new
        session cookie that comes with them is taken into the session (see session_data). Raises LoggedOut
        when nobody is logged in or the site does not take the session's login."""
        try:
            with self._account_lock:
                if not self.user:
                    raise LoggedOut("no account is logged in")
                client = self.client()
                reply = client.req_api("/login", get=False, require_success=False)
                if self._refused(reply):
                    raise LoggedOut("the site does not accept this session's login")
                if not reply.is_success:
                    raise Unreachable("The account request could not be verified.")
                data = reply.res_data
                if not isinstance(data, dict) or not data.get("username"):
                    raise Unreachable("The site's answer holds no account.")
                with self._lock:
                    user_id = str(data.get("uid") or "")
                    if user_id and self._auth.get("user_id") and user_id != self._auth["user_id"]:
                        raise LoggedOut("the saved login belongs to another account")
                    self._keep_account_cookies(client, reply, data.get("s"))
                    if data.get("jwttoken"):
                        self._jwt = client.jwt_token = data["jwttoken"]
                    # Older saved logins can lack the account number needed by the check-in calendar.
                    if user_id and not self._auth.get("user_id"):
                        self._auth = {**self._auth, "user_id": user_id}
                    self.profile = describe_account(data)
                    return self.profile
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def calendar(self):
        """This month's check-in of the account that is logged in, as describe_calendar gives it. Raises
        LoggedOut as account() does."""
        try:
            client, user_id = self._account_client()
            reply = client.req_api(client.API_DAILY, require_success=False, params={"user_id": user_id})
            if self._refused(reply):
                raise LoggedOut("the site does not accept this session's login")
            data = reply.res_data
            if not isinstance(data, dict) or not data.get("daily_id"):
                raise Unreachable("The site's answer holds no check-in.")
            return describe_calendar(data)
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def check_in(self, calendar_id=None, *, day=None):
        """Check the account that is logged in in for today, on the check-in calendar_id names, or on this
        month's. Returns {"state", "coins", "exp", "message"}: state is "done" when it was checked in now,
        with the rewards the site names, and "already" when it had been today; message is the site's words.
        Raises CheckInFailed with the site's words when it says something else, and LoggedOut as account() does."""
        try:
            client, user_id = self._account_client()
            calendar_id = calendar_id or self.calendar()["id"]
            # Match daily_checkin but keep the raw refusal and the site's failure message.
            payload = {"user_id": user_id, "daily_id": calendar_id}
            if day is not None:
                payload["date"] = str(day)
            reply = client.req_api(client.API_DAILY_CHK, get=False, require_success=False,
                                   retry_times=0, data=payload)
            if self._refused(reply):
                raise LoggedOut("the site does not accept this session's login")
            data = reply.res_data
            message = str(data.get("msg") or "").strip() if isinstance(data, dict) else ""
            found = check_in_result(message)
            if found is None and isinstance(data, dict) and data.get("status") == "ok":
                found = ("done", 0, 0)
            if found is None:
                raise CheckInFailed(message or str(data))
            state, coins, exp = found
            return {"state": state, "coins": coins, "exp": exp, "message": message}
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def website(self):
        """The address of the logged-in account's own page on JMComic's website. The website moves between
        addresses, so its address in use is asked of the site's permanent address, once in a run. Raises
        Unreachable when it cannot be found; permanent_website() leads a browser there all the same."""
        if not self.user:
            raise LoggedOut("no account is logged in")
        try:
            if not _website["address"]:
                found = jmcomic.JmModuleConfig.get_html_url(jmcomic.JmModuleConfig.new_postman(**request_limits()))
                if not urlsplit(str(found)).hostname:
                    raise Unreachable(f"The site's permanent address led to {found!r}.")
                _website["address"] = f"{urlsplit(found).scheme or 'https'}://{urlsplit(found).netloc}"
            return f"{_website['address']}/user/{quote(self.user, safe='')}"
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def _favorites_page(self, page, order, folder):
        """Read with the current cookies. Only an explicit JM refusal can be retried."""
        with self._account_lock:
            if not self.user:
                raise LoggedOut("no account is logged in")
            client = self.client()
            constants = jmcomic.JmMagicConstants
            by = constants.ORDER_FF_UPDATE_TIME if order == "updated" else constants.ORDER_FF_FAVORITE_TIME
            params = {"page": page, "folder_id": str(folder), "o": by}
            reply = client.req_api(client.API_FAVORITE, require_success=False, params=params)
            if self._refused(reply):
                return None
            if not reply.is_success:
                raise Unreachable("The favorites request could not be verified.")
            data = reply.res_data
            if not isinstance(data, dict) or not isinstance(data.get("list"), list):
                raise Unreachable("The site's answer holds no list of favorites.")
            with self._lock:
                self._keep_account_cookies(client, reply)
            return data

    def favorites(self, page=1, order="added", folder="0"):
        """A page of the favorites of the account that is logged in: the comics as search() gives them, the
        number of comics in the folder, and the account's folders as [(id, name)].

        folder is a folder's id, "0" for every favorite. order is one of FAVORITE_ORDERS; the site does
        the sorting, so another order is another request. The site gives 20 comics to a page. Raises
        LoggedOut when nobody is logged in or JM refuses this private request.
        """
        try:
            data = self._favorites_page(page, order, folder)
            if data is None:
                # Give a transient refusal one more read of exactly this page, without posting to /login.
                stopped = self.routes.stopped
                if stopped is not None:
                    if stopped.wait(1):
                        raise Cancelled()
                else:
                    time.sleep(1)
                data = self._favorites_page(page, order, folder)
                if data is None:
                    raise LoggedOut("the site refused this favorites request")
            results = [self._result(info["id"], info) for info in data["list"] if isinstance(info, dict) and info.get("id")]
            try:
                total = int(data.get("total") or 0)
            except (TypeError, ValueError):
                total = len(results)
            folders = [(str(each["FID"]), str(each.get("name") or "").strip()) for each in data.get("folder_list") or []
                       if isinstance(each, dict) and each.get("FID")]
            return results, total, folders
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def profile_details(self):
        """Expose only display fields. Never pass the account settings response into Tk."""
        try:
            client, uid = self._account_client()
            data = client.get_user_profile(user_id=uid)
            details = {field: str(data.get(field) or "").strip()
                       for field in ("nickname", "username", "description", "intro")}
            photo = str(data.get("avatar") or data.get("photo") or "")
            if photo:
                # Only accept JM image routes, never a profile-supplied third-party host.
                try:
                    url = urlsplit(photo)
                    hosts = jmcomic.JmModuleConfig.DOMAIN_IMAGE_LIST
                    if url.scheme == "https" and url.netloc in hosts:
                        image = photo
                    elif re.fullmatch(r"[\w-]+\.(?:jpg|png|webp|gif)", photo, re.I) and hosts:
                        image = f"https://{hosts[0]}/media/users/{photo}"
                    else:
                        image = ""
                    if image:
                        details["image"] = bytes(client.get_jm_image(image).content)
                except Exception:
                    pass  # A missing avatar does not make the profile unavailable.
            return details
        except Exception as error:
            raise translate(error) from error

    def tracked(self, number):
        try:
            client, _ = self._account_client()
            return client.is_album_tracked(number)
        except Exception as error:
            raise translate(error) from error

    def change(self, action, *args):
        """One explicit account action. Never replay a write after a transport failure."""
        try:
            with self._account_lock:
                client, _ = self._account_client()
                if action == "favorite":
                    album, folder = args
                    client.add_favorite_album(album)
                    if folder and folder != "0":
                        try:
                            client.move_favorite_album(album, folder)
                        except Exception as error:
                            raise FavoriteMoveFailed() from error
                    return
                if action == "folder-delete":
                    folder, = args
                    if not folder or str(folder) == "0":
                        raise ValueError("Select a named folder.")
                    page = client.favorite_folder(folder_id=folder)
                    if page.content or int(page.total):
                        raise FolderNotEmpty()
                    client.delete_favorite_folder(folder)
                    return
                if action == "comment":
                    album, body, parent = args
                    return client.album_comment(album, body, comment_id=parent).cid
                if action == "track":
                    album, wanted = args
                    if client.is_album_tracked(album) != wanted:
                        client.toggle_album_tracking(album)
                    return
                if action in ("tag-add", "tag-remove"):
                    client.update_favorite_tags([args[0]], action=action[4:])
                    return
                method = {
                    "folder-new": "create_favorite_folder", "folder-rename": "rename_favorite_folder",
                    "move": "move_favorite_album",
                    "unfavorite": "delete_favorite_album", "like": "like_album",
                    "forget": "delete_watch_list", "delete-comment": "delete_comment",
                }[action]
                getattr(client, method)(*args)
        except JmError:
            raise
        except Exception as error:
            raise translate(error) from error

    def comments(self, number, page=1):
        """A page of the comments on comic number, newest first as the site gives them, and how many comments
        the site counts for the comic, replies left out, None where it does not say: ([comment], total), each
        comment as describe_comment gives it. The site gives 10 comments to a page, each with its replies.
        Reading them needs no login."""
        try:
            found = self.client().album_pagination(str(number), page=page)
            total = found.total if isinstance(found.total, int) else None
            return [describe_comment(each, self._auth.get("user_id")) for each in found.content], total
        except Exception as error:
            raise translate(error) from error

    def open_comic(self, number):
        """Start reading number without downloading it: its details now, its pages as they are asked for
        (see Reading). Reading keeps the client of this moment, and with it the login."""
        try:
            client = self.client()
            album = client.get_album_detail(str(number))
            # A chapter's own number leads to the whole comic, which is read under its own number.
            if str(album.album_id) != str(number):
                raise NotFound(f"JM{number} is part of JM{album.album_id}")
            return Reading(client, album, self.page_list)
        except Exception as error:
            raise translate(error) from error

    def login(self, username, password):
        client = self.client()
        try:
            reply = client.login(username, password)
        except jm_exception.RequestRetryAllFailException as error:
            raise Unreachable(str(error)) from error
        except jm_exception.JmcomicException as error:
            # The site answered, but not with a login.
            raise LoginFailed(str(error)) from error
        except Exception as error:
            raise Unreachable(f"{type(error).__name__}: {error}") from error
        self.user = username
        self._jwt = getattr(client, "jwt_token", None)
        self._auth = dict(username=username, cookies=dict(client.get_meta_data("cookies") or {}),
                          user_id=str(getattr(client, "_user_id", "") or ""))
        # The site describes the account in its answer to the login: no request is needed to show it.
        try:
            self.profile = describe_account(reply.res_data)
        except Exception:
            self.profile = None
        return username

    def session_data(self):
        return dict(self._auth)

    def restore_session(self, record):
        """Install saved credentials only after the user has requested a connection."""
        with self._lock:
            self._jwt = None
            self._auth = dict(record)
            self.user = record["username"]
            self._option = None
            self._routed_client = None
        self.profile = None

    def cover(self, number, small=True):
        """The cover picture of number as the site serves it, in bytes: the small one of search pages, or the
        full one. Nothing is written to disk."""
        try:
            address = jmcomic.JmcomicText.get_album_cover_url(str(number), size="_3x4" if small else "")
            return bytes(self.client().get_jm_image(address).content)
        except Exception as error:
            raise translate(error) from error

    def logout(self):
        """Forget the login by starting a new session."""
        with self._lock:
            if self._routed_client is not None:
                self._routed_client.jwt_token = None
            self._option = None
            self._routed_client = None
            self._auth = {}
            self._jwt = None
            self.user = None
            self.profile = None

    def connect(self, preferred="", last="", *, full=False, stopped=None):
        """Choose a service using guest settings only, then install the winning guest's cookies."""
        if jmcomic is None:
            raise Unavailable(MISSING)
        config = jmcomic.JmModuleConfig
        config.disable_jm_log()

        def discover():
            return route_hosts(refresh=True, stopped=stopped)

        # Defer the directory lookup when we already know a route we can try first.
        hosts = route_hosts()
        known = not full and (preferred or last) in hosts
        chosen = self.routes.check(hosts if known else discover(), _probe, preferred=preferred, last=last,
                                   full=full, stopped=stopped, discover=discover if known else None)
        if stopped is not None and stopped.is_set():
            raise Cancelled()
        if not chosen:
            raise Unreachable("No service route answered")
        self.routes.stopped = stopped
        result, reply = chosen
        data = reply.model_data
        self._guest_cookies = dict(reply.resp.cookies)
        # Only accept the selected service's image host and version. Probes must not race
        # to change the component's settings as replies arrive.
        if config.FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN:
            config.register_image_domain(data.get("img_host"))
        constants = jmcomic.JmMagicConstants
        version = str(data.jm3_version)
        if (config.FLAG_USE_VERSION_NEWER_IF_BEHIND
                and jmcomic.JmcomicText.compare_versions(version, constants.APP_VERSION) == 1):
            constants.APP_VERSION = version
        self.routes.activate(result.host)

    def test_routes(self, stopped):
        """A diagnostic does not switch an authenticated or busy session."""
        self.routes.check(route_hosts(refresh=True, stopped=stopped), _probe, full=True, stopped=stopped)

    def test_catalog(self):
        """An explicit catalog diagnostic, independent of connecting."""
        results, total = self.browse("latest")
        if not results:
            raise Unreachable("The catalog answered with no results.")
        return total

    def test_images(self, number, folder):
        """Read the details of number and download its first page into folder; returns that file."""
        try:
            client = self.client()
            album = client.get_album_detail(str(number))
            photo = client.get_photo_detail(album[0].photo_id)
            image = photo[0]
            target = Path(folder) / f"test{Path(image.filename).suffix or '.jpg'}"
            client.download_by_image_detail(image, str(target))
            return target
        except Exception as error:
            raise translate(error) from error

    def download(self, number, folder, progress=None, control=None, *, image_threads=None, verified=None, suffixes=()):
        """Download the whole comic into folder. Returns (details, page files in reading order).

        progress(report) is called from download threads with a dict: "step" is "details" while the comic's
        details are read, "chapter" while a chapter's page list is read and "pages" while pages arrive;
        "pages" counts the pages that arrived and "total" all the pages, 0 until that is known; "chapter"
        and "chapters" count chapters.
        control is a switch from new_control(); its cancel() stops the download between pages.
        A page or chapter that fails ends the download at once, because the comic cannot be complete any
        more. Errors say in step where the download was. A page that cannot be written to the disk raises
        the OSError itself.
        """
        client = self.client()
        complete = self.page_list
        jmcomic.JmModuleConfig.FLAG_ATOMIC_SAVE_IMAGE = True
        option = jmcomic.JmOption.construct(self._settings(folder, image_threads))
        control = control if control is not None else new_control()
        state = {"step": "details", "pages": 0, "total": 0, "chapter": 0, "chapters": 0}
        counted = {"pages": 0, "chapters": 0, "failure": None}
        chapters = {}
        downloaded = {}
        # The desktop owns a per-task index of validated pages for an explicit retry.
        # Never trust an arbitrary file just because the crawler's path already exists.
        validate = verified is not None or isinstance(client, _ApiClient)
        verified = {} if verified is None else verified
        lock = threading.Lock()

        def report():
            # Called with the lock held, so reports arrive in order.
            if progress:
                progress(dict(state))

        def give_up(error):
            with lock:
                if counted["failure"] is None:
                    counted["failure"] = error
            control.cancel(GAVE_UP)

        class Downloader(jmcomic.JmDownloader):
            def create_client(self):
                # Share the session's client, and with it the login.
                return client

            def before_album(self, album):
                # A chapter's own number leads to the whole comic, which belongs under its own number.
                if str(album.album_id) != str(number):
                    raise NotFound(f"JM{number} is part of JM{album.album_id}")
                with lock:
                    state.update(step="chapter", chapters=len(album), total=int(album.page_count or 0))
                    report()
                super().before_album(album)

            def download_by_photo_detail(self, photo):
                with lock:
                    if not state["pages"]:
                        state["step"] = "chapter"
                try:
                    return super().download_by_photo_detail(photo)
                except jm_exception.DownloadCancelledException:
                    raise
                except Exception as error:
                    give_up(error)
                    raise

            def before_photo(self, photo):
                if not photo.page_arr:
                    # As in the online reader: an empty list is asked for again before it counts.
                    found, _ = complete(client, photo, photo.from_album)
                    if found is not photo:
                        photo.__dict__.update(found.__dict__)
                    if not photo.page_arr:
                        raise NoPages(f"chapter {photo.photo_id} of {number} came with an empty page list")
                with lock:
                    chapters[str(photo.photo_id)] = chapter_record(photo)
                    state["chapter"] += 1
                    counted["pages"] += len(photo)
                    counted["chapters"] += 1
                    # The comic's own page count may be missing or stale; the chapters' lists are exact.
                    state["total"] = counted["pages"] if counted["chapters"] == state["chapters"] \
                        else max(state["total"], counted["pages"])
                    state["step"] = "pages"
                    report()
                super().before_photo(photo)

            def before_image(self, image, img_save_path):
                path = Path(img_save_path)
                suffix = Path(image.filename).suffix.lower().lstrip(".")
                if suffixes and suffix not in suffixes:
                    raise FormatExcluded(suffix)
                if validate:
                    # A chapter may have been reordered since a failed attempt.
                    identity = (str(image.from_photo.photo_id), image.index, urlsplit(image.download_url).path)
                    image.folio_identity = identity
                    if image.exists and verified.get(path) != identity:
                        path.unlink(missing_ok=True)
                        image.exists = False
                super().before_image(image, img_save_path)

            def on_image_failed(self, image, error):
                with lock:
                    counted.setdefault("place", (state["chapter"], image.index))
                super().on_image_failed(image, error)

            def download_by_image_detail(self, image):
                try:
                    return super().download_by_image_detail(image)
                except jm_exception.DownloadCancelledException:
                    raise
                except Exception as error:
                    give_up(error)
                    raise

            def after_image(self, image, img_save_path):
                if validate:
                    from PIL import Image
                    path = Path(img_save_path)
                    try:
                        with Image.open(path) as page:
                            page.load()
                    except Exception:
                        verified.pop(path, None)
                        path.unlink(missing_ok=True)
                        with lock:
                            counted["damaged"] = True
                        raise
                    verified[path] = image.folio_identity
                super().after_image(image, img_save_path)
                with lock:
                    downloaded[str(image.from_photo.photo_id), image.index] = Path(img_save_path)
                    state["pages"] += 1
                    report()

        if progress:
            progress(dict(state))
        try:
            result = jmcomic.download_album(str(number), option, downloader=Downloader, control=control,
                                    check_exception=True, login=False)
        except Exception as error:
            with lock:
                failure, step, received, total = counted["failure"], state["step"], state["pages"], state["total"]
            if failure is not None and control.reason == GAVE_UP:
                # Stopped here because of failure, not by the user.
                error = failure
                if isinstance(error, OSError) and error.errno is not None and not type(error).__module__.startswith("curl_cffi"):
                    # The disk, not the site: a page could not be written, as when the disk is full.
                    raise error
            problem = translate(error)
            if isinstance(problem, (Unreachable, Incomplete)) and received:
                # Some pages arrived before the rest failed.
                stalled = problem.no_response
                problem = Incomplete(str(error), received, total)
                problem.no_response = stalled
            problem.step = step
            problem.place = counted.get("place")
            problem.damaged = bool(counted.get("damaged"))
            if problem is not error:
                problem.__cause__ = error
            raise problem
        album = result[0] if isinstance(result, tuple) else result
        pages, expected, complete = [], 0, True
        for photo in album:
            files = [downloaded.get((str(photo.photo_id), page)) for page in range(1, len(photo) + 1)]
            files = [path for path in files if path is not None and path.is_file()]
            expected += len(photo)
            complete = complete and len(files) == len(photo)
            pages.extend(files)
        if not pages or not complete:
            problem = Incomplete(f"{len(pages)} of {expected} pages", len(pages), expected)
            problem.step = "pages"
            raise problem
        return {**describe(album), "manifest": [chapters[str(photo.photo_id)] for photo in album]}, pages
