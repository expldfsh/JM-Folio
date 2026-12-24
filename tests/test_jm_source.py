from contextlib import contextmanager
import hashlib
import http.server
import os
import sys
import tempfile
import threading
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from jmfolio.jm import jm_source
# The exceptions of the jmcomic this jm_source was loaded with; other tests load components of their own.
jm_exception = jm_source.jm_exception
jmcomic = jm_source.jmcomic
from jmfolio.library.library_files import pack_pages


def timed_out(message="no answer"):
    """What jmcomic raises when every try of a request ran into the time limit."""
    from curl_cffi.requests.exceptions import Timeout
    return jm_exception.RequestRetryAllFailException(message, {"retry_errors": [{"error": Timeout("too slow", 28)}]})


def refused(message="refused"):
    from curl_cffi.requests.exceptions import ConnectionError as Refused
    return jm_exception.RequestRetryAllFailException(message, {"retry_errors": [{"error": Refused("refused", 7)}]})


# The servers of a session in the tests of page lists that come empty.
SERVERS = ("first.invalid", "second.invalid", "third.invalid")


class Client:
    """Stands in for jmcomic's client, so the real downloader runs without the site: a comic of chapters,
    given as page counts, and what fails by "album", ("chapter", number) or (chapter, page)."""

    def __init__(self, chapters, fail=None, listed=None, number=None):
        self.chapters, self.fail, self.listed, self.number = chapters, fail or {}, listed, number
        self.calls = []

    def get_album_detail(self, album_id):
        self.calls.append("album")
        if "album" in self.fail:
            raise self.fail["album"]
        episodes = [(str(9000 + index), str(index + 1), f"Chapter {index + 1}") for index in range(len(self.chapters))]
        return jmcomic.JmAlbumDetail(
            album_id=self.number or album_id, scramble_id="220980", name=" Title ", episode_list=episodes if len(episodes) > 1 else [],
            page_count=sum(self.chapters) if self.listed is None else self.listed, pub_date="2026-01-02", update_date="0",
            likes="1", views="1", comment_count=0, works=["W"], actors=[], authors=["A"], tags=["t1", "t2"])

    def check_photo(self, photo):
        chapter = int(photo.sort)
        self.calls.append(("chapter", chapter))
        if ("chapter", chapter) in self.fail:
            raise self.fail[("chapter", chapter)]
        photo.page_arr = [f"{page:05d}.webp" for page in range(1, self.chapters[chapter - 1] + 1)]
        photo.data_original_domain = "images.invalid"

    def download_by_image_detail(self, image, img_save_path, decode_image=True):
        place = (int(image.from_photo.sort), image.index)
        self.calls.append(place)
        if place in self.fail:
            raise self.fail[place]
        Path(img_save_path).write_bytes(b"page %d-%d" % place)

    def search_site(self, search_query, page=1, order_by="mr"):
        self.calls.append(("search", search_query, page, order_by))

        class Page:
            content = [("123", {"name": " Title ", "author": "A", "category": {"title": "doujin"}, "update_at": 1717243200})]
            total = 41
        return Page()

    def categories_filter(self, page, time, category, order_by, sub_category=None):
        self.calls.append(("list", page, time, category, order_by))

        class Page:
            content = [("456", {"name": "Listed", "author": "B", "category": {"title": "single"}})]
            total = 2000
        return Page()

    def get_jm_image(self, address):
        self.calls.append(address)
        if "cover" in self.fail:
            raise self.fail["cover"]

        class Picture:
            content = b"picture"
        return Picture()


def pin_jmcomic(test):
    """Make the jmcomic that jm_source was loaded with the one Python imports during test.

    The component tests load other copies, and jmcomic imports parts of itself while it works: with
    two copies about, a page of one would not be a page to the downloader of the other.
    """
    ours = jm_source.jmcomic
    names = lambda: [name for name in sys.modules if name == "jmcomic" or name.startswith("jmcomic.")]
    saved = {name: sys.modules.pop(name) for name in names()}
    sys.modules["jmcomic"] = ours
    for value in vars(ours).values():
        if isinstance(value, types.ModuleType) and value.__name__.startswith("jmcomic."):
            sys.modules[value.__name__] = value

    def restore():
        for name in names():
            del sys.modules[name]
        sys.modules.update(saved)

    test.addCleanup(restore)


def source_with(client, threads=1):
    """A session whose client is the stand-in. One image thread keeps the order of pages fixed."""
    jmcomic.JmModuleConfig.disable_jm_log()
    source = jm_source.Source(image_threads=threads)
    source.client = lambda: client
    # The stand-in is one server.
    source._elsewhere = lambda client: ()
    return source


class Album:
    """The parts of a jmcomic album that describe() reads."""
    album_id, name, authors, tags, works, actors = "123", " Title ", ["A"], ["t1", "t2"], ["W"], []
    page_count, pub_date, update_date, description = 38, "2026-01-02", "0", ""
    likes, views, comment_count = "1K", 41314, 7

    def __len__(self):
        return 2


class JmSourceTests(unittest.TestCase):
    def test_connect_only_checks_settings(self):
        source = jm_source.Source()
        client = MagicMock()
        client.req_api.return_value.model_data.jm3_version = "1.0.0"
        client.req_api.return_value.model_data.get.return_value = None
        with patch.object(jm_source, "route_hosts", return_value=SERVERS), \
                patch.object(jm_source, "_guest_client", return_value=client) as guest:
            source.connect(last=SERVERS[1])
        guest.assert_called_once_with(SERVERS[1])
        client.req_api.assert_called_once_with("/setting")
        self.assertEqual(source.routes.service, SERVERS[1])
        self.assertEqual(source.client().get_domain_list()[0], SERVERS[1])

    def test_restored_session_authenticates_new_clients_until_log_out(self):
        config = jmcomic.JmModuleConfig
        record = dict(username="reader", cookies={"AVS": "test-session"}, user_id="1")
        with patch.object(config, "FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN", False):
            source = jm_source.Source()
            source.restore_session(record)
            client = source.client()
            self.assertEqual(client.get_meta_data("cookies"), record["cookies"])
            self.assertEqual(source.session_data(), record)
            source.logout()
            self.assertIsNone(source.user)
            self.assertEqual(source.session_data(), {})

    def test_favorites_are_the_accounts_comics_its_folders_and_their_number(self):
        with patch.object(jmcomic.JmModuleConfig, "FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN", False):
            source = jm_source.Source()
            with self.assertRaises(jm_source.LoggedOut):
                source.favorites()
            source.restore_session(dict(username="reader", cookies={"AVS": "test-session"}, user_id="1"))
            client = source.client()
            source.client = lambda: client
            with patch.object(client, "req_api") as request:
                reply = request.return_value
                reply.http_code, reply.is_success = 200, True
                reply.json.return_value = {"code": 200}
                reply.res_data = {"list": [{"id": "363859", "author": "A", "name": " Title ", "category": {"id": "1", "title": "doujin"},
                                            "latest_ep": None}, {"name": "no number"}],
                                  "folder_list": [{"0": "123", "FID": "123", "1": "456", "UID": "456", "2": "Later", "name": "Later"}],
                                  "total": "87", "count": 20}
                self.assertEqual(source.favorites(), (
                    [{"number": "363859", "title": "Title", "author": "A", "category": "doujin", "updated": ""}], 87, [("123", "Later")]))
                source.favorites(3, "updated", 123)
                self.assertEqual([(call.args, call.kwargs) for call in request.call_args_list], [
                    ((client.API_FAVORITE,), {"require_success": False, "params": {"page": 1, "folder_id": "0", "o": "mr"}}),
                    ((client.API_FAVORITE,), {"require_success": False, "params": {"page": 3, "folder_id": "123", "o": "mp"}})])
                # An account without favorites: the site may leave the total out.
                reply.res_data = {"list": [], "total": None}
                self.assertEqual(source.favorites(), ([], 0, []))
                reply.res_data = {"message": "something else"}
                with self.assertRaises(jm_source.Unreachable):
                    source.favorites()
                # A login that has expired is told apart from a site that cannot be reached.
                reply.http_code, reply.is_success = 401, False
                reply.json.return_value = {"code": 401}
                with self.assertRaises(jm_source.LoggedOut):
                    source.favorites()
                request.side_effect = ConnectionError("offline")
                with self.assertRaises(jm_source.Unreachable):
                    source.favorites()

    @contextmanager
    def account_requests(self, user_id="7"):
        """A session restored with a login, and the stand-in for the requests of its shared client."""
        with patch.object(jmcomic.JmModuleConfig, "FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN", False):
            source = jm_source.Source()
            source.restore_session(dict(username="reader", cookies={"AVS": "test-session"}, user_id=user_id))
            client = source.client()
            source.client = lambda: client
            with patch.object(client, "req_api") as request:
                yield source, client, request

    @staticmethod
    def reply(data, code=200):
        """An answer of the site: decoded data under JSON code, with the HTTP status that goes with it."""
        answer = MagicMock()
        answer.http_code = 401 if code == 401 else 200
        answer.is_success = code == 200
        answer.json.return_value = {"code": code}
        answer.res_data = data
        return answer

    def test_can_download_loaded_numbers_after_repeated_favorites_refusals_without_logging_in_again(self):
        pin_jmcomic(self)
        with self.account_requests(user_id="") as (source, client, request), patch.object(jm_source.time, "sleep"):
            numbers = ["40", "41", "42"]
            first = self.reply({"list": [{"id": number} for number in numbers], "total": 21})
            request.side_effect = [first] + [self.reply(None, 401)] * (2 * len(numbers))
            books, _, _ = source.favorites()
            pages = Client([1])
            with tempfile.TemporaryDirectory() as folder, patch.multiple(client, get_album_detail=pages.get_album_detail,
                    check_photo=pages.check_photo, download_by_image_detail=pages.download_by_image_detail):
                for book in books:
                    with self.assertRaises(jm_source.LoggedOut):
                        source.favorites(2)
                    number = book["number"]
                    _, files = source.download(number, Path(folder) / number, image_threads=1)
                    self.assertEqual(files[0].read_bytes(), b"page 1-1")
            self.assertEqual([c.args[0] for c in request.call_args_list], [client.API_FAVORITE] * 7)
            self.assertEqual(client.get_meta_data("cookies"), {"AVS": "test-session"})

    def test_transient_refusal_retries_only_the_requested_favorites_page(self):
        with self.account_requests() as (source, client, request), patch.object(jm_source.time, "sleep"):
            request.side_effect = [self.reply(None, 401), self.reply({"list": [{"id": "42"}], "total": 21})]
            self.assertEqual(source.favorites(2, "updated", "9")[0][0]["number"], "42")
            first, retry = request.call_args_list
            self.assertEqual(first, retry)
            self.assertEqual(first.args, (client.API_FAVORITE,))
            self.assertEqual(first.kwargs["params"], {"page": 2, "folder_id": "9", "o": "mp"})

    def test_favorites_use_renewed_cookies_for_the_next_page_and_ignore_cookies_on_errors(self):
        first = self.reply({"list": [], "total": 0})
        first.resp.cookies = {"AVS": "renewed", "unrelated": "ignore"}
        jm_denied = self.reply(None, 401)
        jm_denied.http_code = 200
        jm_denied.resp.cookies = {"AVS": "guest"}
        gateway = self.reply(None, 401)
        gateway.json.return_value = {"error": "unauthorized"}
        with self.account_requests() as (source, client, request), patch.object(jm_source.time, "sleep"):
            def favorites(path, *, params, require_success):
                self.assertEqual(path, client.API_FAVORITE)
                if params["page"] == 1:
                    return first
                self.assertEqual(client.get_meta_data("cookies"), {"AVS": "renewed"})
                return self.reply({"list": [{"id": "42"}], "total": 21})
            request.side_effect = favorites
            source.favorites()
            self.assertEqual(source.favorites(2)[0][0]["number"], "42")
            request.side_effect = [jm_denied, jm_denied, gateway, ConnectionError("offline")]
            for expected in (jm_source.LoggedOut, jm_source.Unreachable, jm_source.Unreachable):
                with self.assertRaises(expected):
                    source.favorites()
            self.assertEqual(source.session_data()["cookies"], {"AVS": "renewed"})
            self.assertEqual(source.user, "reader")

    def test_the_account_is_read_with_the_login_alone_and_a_new_session_cookie_is_kept(self):
        with self.assertRaises(jm_source.LoggedOut):
            jm_source.Source().account()
        with self.account_requests() as (source, client, request):
            request.return_value = self.reply({"uid": "7", "username": "reader", "coin": "1,234", "level_name": "Beginner",
                                               "level": 2, "nextLevelExp": 500, "exp": "320", "expPercent": 64.5,
                                               "album_favorites": 87, "album_favorites_max": 400, "s": "renewed"})
            found = source.account()
            self.assertEqual(found, {"username": "reader", "level": 2, "level_name": "Beginner", "exp": 320, "next_exp": 500,
                                     "exp_percent": 64.5, "coins": 1234, "favorites": 87, "favorites_max": 400})
            self.assertIs(source.profile, found)
            # No account name and no password: the login of the session is all the site needs.
            self.assertEqual((request.call_args.args, request.call_args.kwargs), (("/login",), {"get": False, "require_success": False}))
            self.assertEqual(source.session_data()["cookies"], {"AVS": "renewed"})
            self.assertEqual(client.get_meta_data("cookies"), {"AVS": "renewed"})
            request.return_value = self.reply({"username": "reader"})
            self.assertEqual(source.account()["coins"], None)
            request.return_value = self.reply({"message": "something else"})
            with self.assertRaises(jm_source.Unreachable):
                source.account()
            request.return_value = self.reply(None, code=401)
            with self.assertRaises(jm_source.LoggedOut):
                source.account()
            request.side_effect = ConnectionError("offline")
            with self.assertRaises(jm_source.Unreachable):
                source.account()
            source.logout()
            self.assertIsNone(source.profile)

    def test_account_check_recovers_the_number_needed_for_check_in(self):
        with self.account_requests(user_id="") as (source, client, request):
            request.side_effect = [self.reply({"uid": 7, "username": "reader"}), self.reply({"daily_id": 72})]
            source.account()
            self.assertEqual(source.session_data()["user_id"], "7")
            source.calendar()
            self.assertEqual(request.call_args.kwargs["params"], {"user_id": "7"})

    def test_another_accounts_response_cannot_replace_the_saved_cookie(self):
        with self.account_requests() as (source, client, request):
            request.return_value = self.reply({"uid": 8, "username": "another", "s": "wrong"})
            with self.assertRaises(jm_source.LoggedOut):
                source.account()
            self.assertEqual(source.session_data()["cookies"], {"AVS": "test-session"})
            self.assertIsNone(source.profile)

    def test_the_answer_to_a_login_describes_the_account(self):
        # A client without a session asks the site for one when it is made; the test asks the site nothing.
        config = jmcomic.JmModuleConfig
        with patch.object(config, "FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN", False), patch.object(config, "FLAG_API_CLIENT_REQUIRE_COOKIES", False):
            source = jm_source.Source()
            client = source.client()
            source.client = lambda: client
            with patch.object(client, "login", return_value=self.reply({"username": "reader", "coin": 5, "level": 1})):
                source.login("reader", "secret")
            self.assertEqual((source.profile["username"], source.profile["coins"], source.profile["level"]), ("reader", 5, 1))

    def test_the_check_in_calendar_and_the_check_in(self):
        calendar = {"daily_id": 72, "event_name": " September check-in ", "currentProgress": "14.3%", "three_days_coin": "150",
                    "three_days_exp": "150", "seven_days_coin": "350", "seven_days_exp": "350",
                    "record": [[{"date": "01", "signed": False, "bonus": False}, {"date": "02", "signed": True, "bonus": False}],
                               [{"date": "03", "signed": None, "bonus": True}, {"date": "", "signed": None}], []]}
        with self.account_requests() as (source, client, request):
            request.return_value = self.reply(calendar)
            self.assertEqual(source.calendar(), {
                "id": "72", "event": "September check-in", "progress": "14.3%", "rewards": {3: (150, 150), 7: (350, 350)},
                "weeks": [[{"day": 1, "signed": False, "bonus": False}, {"day": 2, "signed": True, "bonus": False}],
                          [{"day": 3, "signed": None, "bonus": True}]]})
            self.assertEqual((request.call_args.args, request.call_args.kwargs),
                             ((client.API_DAILY,), {"require_success": False, "params": {"user_id": "7"}}))
            # The check-in names the calendar; without its id, the calendar is read first.
            request.return_value = self.reply({"msg": "Jcoin:10 EXP:10"})
            self.assertEqual(source.check_in("72"), {"state": "done", "coins": 10, "exp": 10, "message": "Jcoin:10 EXP:10"})
            self.assertEqual((request.call_args.args, request.call_args.kwargs),
                             ((client.API_DAILY_CHK,), {"get": False, "require_success": False, "retry_times": 0, "data": {"user_id": "7", "daily_id": "72"}}))
            request.return_value = None
            request.side_effect = [self.reply(calendar), self.reply({"msg": "今天已经签到过了"})]
            self.assertEqual(source.check_in()["state"], "already")
            self.assertEqual([call.args[0] for call in request.call_args_list[-2:]], [client.API_DAILY, client.API_DAILY_CHK])
            request.side_effect = None
            request.return_value = self.reply({"msg": "The event is over"})
            with self.assertRaises(jm_source.CheckInFailed) as raised:
                source.check_in("72")
            self.assertEqual(str(raised.exception), "The event is over")
            request.return_value = self.reply(None, code=401)
            for call in (source.calendar, lambda: source.check_in("72")):
                with self.assertRaises(jm_source.LoggedOut):
                    call()
        # A login saved without the account's number has to be made again.
        with self.account_requests(user_id="") as (source, client, request):
            with self.assertRaises(jm_source.LoggedOut):
                source.calendar()
            request.assert_not_called()

    def test_the_site_day_is_the_day_in_china(self):
        from datetime import datetime, timezone
        self.assertEqual(str(jm_source.site_day(datetime(2026, 12, 2, 15, 59, tzinfo=timezone.utc))), "2026-12-02")
        self.assertEqual(str(jm_source.site_day(datetime(2026, 12, 2, 16, 0, tzinfo=timezone.utc))), "2026-12-03")

    def test_the_accounts_page_is_found_through_the_permanent_address_once(self):
        self.addCleanup(jm_source._website.update, address="")
        jm_source._website["address"] = ""
        source = jm_source.Source()
        with self.assertRaises(jm_source.LoggedOut):
            source.website()
        source.user = "读者 one"
        with patch.object(jmcomic.JmModuleConfig, "get_html_url", return_value="https://18comic.invalid/some/where") as found:
            self.assertEqual(source.website(), "https://18comic.invalid/user/%E8%AF%BB%E8%80%85%20one")
            self.assertEqual(source.website(), "https://18comic.invalid/user/%E8%AF%BB%E8%80%85%20one")
        found.assert_called_once()
        # The request has the time limit of every other one.
        postman = found.call_args.args[0]
        self.assertIsNone(postman.get_meta_data("timeout"))
        self.assertIn("curl_options", postman.get_meta_data())
        jm_source._website["address"] = ""
        for answer in (ConnectionError("offline"), "nowhere"):
            with self.subTest(answer=answer), patch.object(jmcomic.JmModuleConfig, "get_html_url", side_effect=[answer]
                                                           if isinstance(answer, Exception) else None, return_value=answer):
                with self.assertRaises(jm_source.Unreachable):
                    source.website()
        self.assertTrue(jm_source.permanent_website().startswith("https://"))

    def test_errors_become_kinds_jmfolio_can_explain(self):
        context = {}
        cases = ((jm_exception.MissingAlbumPhotoException("gone", context), jm_source.NotFound),
                 (jm_exception.DownloadCancelledException(), jm_source.Cancelled),
                 (jm_exception.PartialDownloadFailedException("half", context), jm_source.Incomplete),
                 (jm_exception.RequestRetryAllFailException("down", context), jm_source.Unreachable),
                 (ConnectionError("reset"), jm_source.Unreachable))
        for error, kind in cases:
            with self.subTest(error=type(error).__name__):
                self.assertIsInstance(jm_source.translate(error), kind)

    def test_details_are_plain_values(self):
        self.assertEqual(jm_source.describe(Album()), {
            "number": "123", "title": "Title", "authors": ["A"], "tags": ["t1", "t2"], "works": ["W"], "actors": [],
            "chapters": 2, "pages": 38, "published": "2026-01-02", "updated": "", "description": "",
            "likes": "1K", "views": "41314", "comments": 7})

    def test_comments_are_plain_values_with_their_replies(self):
        # A page as the site's app interface gives it, with its markup. Spoiler "2" marks a comment that gives the
        # story away.
        page = {"total": "12", "list": [
            {"CID": "5", "AID": "123", "UID": "9", "parent_CID": "0", "content": "<p>Good &amp; long<br>second line</p>",
             "addtime": "Mar 24, 2025", "likes": "3", "spoiler": "2", "nickname": " Reader ", "username": "reader9",
             "replys": [{"CID": "6", "parent_CID": "5", "content": "<p>Agreed</p>", "addtime": "Mar 25, 2025", "likes": "0",
                         "spoiler": "1", "username": "other"}]},
            {"CID": "7", "content": "Plain", "addtime": "1717243200", "spoiler": "1", "username": "third"}]}

        class Comments:
            def __init__(self, page):
                self.page, self.calls = page, []

            def album_pagination(self, jm_id, page=1):
                self.calls.append((jm_id, page))
                if isinstance(self.page, Exception):
                    raise self.page
                return jmcomic.JmPageTool.parse_api_to_album_comment_page(self.page, page)

        client = Comments(page)
        comments, total = source_with(client).comments("123", 2)
        self.assertEqual(client.calls, [("123", 2)])
        self.assertEqual(total, 12)
        # 1717243200 is noon on 2024-06-01, universal time.
        self.assertEqual(comments, [
            {"id": "5", "name": "Reader", "day": "2025-03-24", "likes": 3, "text": "Good & long\nsecond line", "spoiler": True,
             "replies": [{"id": "6", "name": "other", "day": "2025-03-25", "likes": 0, "text": "Agreed", "spoiler": False,
                          "replies": []}]},
            {"id": "7", "name": "third", "day": "2024-06-01", "likes": None, "text": "Plain", "spoiler": False, "replies": []}])
        self.assertEqual(source_with(Comments({"list": []})).comments("123"), ([], None))
        with self.assertRaises(jm_source.Unreachable):
            source_with(Comments(refused())).comments("123")

    def test_the_day_of_a_comment(self):
        for text, day in (("Mar 24, 2025", "2025-03-24"), ("Sept 3, 2024", "2024-09-03"), (" dec 31 2023 ", "2023-12-31"),
                          ("Feb 30, 2023", "Feb 30, 2023"), ("1717243200", "2024-06-01"), ("2025", "2025"),
                          ("3 小時前", "3 小時前"), ("", ""), (None, "")):
            with self.subTest(text=text):
                self.assertEqual(jm_source.comment_day(text), day)

    def test_the_sites_own_lists_are_its_most_viewed_and_its_newest(self):
        client = Client([1])
        source = source_with(client)
        self.assertEqual(source.browse("day"), ([{"number": "456", "title": "Listed", "author": "B", "category": "single",
                                                  "updated": ""}], 2000))
        for kind in ("week", "month", "latest", "unknown"):
            source.browse(kind, 3)
        self.assertEqual([call[1:] for call in client.calls],
                         [(1, "t", "0", "mv"), (3, "w", "0", "mv"), (3, "m", "0", "mv"), (3, "a", "0", "mr"), (3, "a", "0", "mr")])

    def test_a_search_asks_the_site_for_the_order(self):
        client = Client([1])
        source = source_with(client)
        # 1717243200 is noon on 2024-06-01, universal time: the same day in every time zone but the farthest.
        self.assertEqual(source.search("words"), ([{"number": "123", "title": "Title", "author": "A", "category": "doujin",
                                                    "updated": "2024-06-01"}], 41))
        for order in jm_source.ORDERS + ("unknown",):
            source.search("words", 2, order)
        self.assertEqual([call[1:] for call in client.calls],
                         [("words", 1, "mr"), ("words", 2, "mr"), ("words", 2, "tf"), ("words", 2, "mv"), ("words", 2, "mp"),
                          ("words", 2, "old"), ("words", 2, "mr")])

    def test_catalog_check_uses_the_latest_list_and_rejects_empty_results(self):
        client = Client([1])
        source = source_with(client)
        self.assertEqual(source.test_catalog(), 2000)
        self.assertEqual(client.calls, [("list", 1, "a", "0", "mr")])
        with patch.object(source, "browse", return_value=([], 0)):
            with self.assertRaises(jm_source.Unreachable):
                source.test_catalog()

    def test_the_time_a_list_gives_becomes_a_day(self):
        for stamp, day in ((1717243200, "2024-06-01"), ("1717243200", "2024-06-01"), (1717243200000, "2024-06-01"),
                           (0, ""), (None, ""), ("", ""), ("soon", ""), (-5, ""), (10 ** 30, "")):
            with self.subTest(stamp=stamp):
                self.assertEqual(jm_source.day_of(stamp), day)

    def test_the_interface_has_a_version(self):
        self.assertIsInstance(jm_source.INTERFACE, int)
        self.assertTrue(jm_source.version())

    def test_check_and_download_describe_the_same_ordered_pages(self):
        pin_jmcomic(self)
        source = source_with(Client([2, 1]))
        expected = [["9000", ["00001.webp", "00002.webp"]], ["9001", ["00001.webp"]]]
        self.assertEqual(source.open_comic("123").manifest(jm_source.new_control()), expected)
        with tempfile.TemporaryDirectory() as folder:
            details, unused = source.download("123", folder)
        self.assertEqual(details["manifest"], expected)

    def test_an_error_says_whether_the_site_did_not_answer(self):
        self.assertTrue(jm_source.translate(timed_out()).no_response)
        self.assertFalse(jm_source.translate(refused()).no_response)
        self.assertFalse(jm_source.translate(ConnectionError("reset")).no_response)
        self.assertFalse(jm_source.NotFound("gone").no_response)

    def test_every_request_gets_the_time_limit_and_three_tries(self):
        with tempfile.TemporaryDirectory() as folder:
            option = jmcomic.JmOption.construct(jm_source.Source()._settings(folder))
            settings = option.client.postman.src_dict["meta_data"]
            self.assertIsNone(settings["timeout"])
            self.assertEqual(settings["curl_options"], {jm_source.CurlOpt.CONNECTTIMEOUT: 10, jm_source.CurlOpt.LOW_SPEED_LIMIT: 1,
                                                        jm_source.CurlOpt.LOW_SPEED_TIME: 10})
            self.assertEqual(settings["impersonate"], "chrome")
            self.assertEqual(option.client.retry_times + 1, jm_source.TRIES)
            self.assertEqual(os.listdir(folder), [])

    def test_the_cover_is_read_into_memory(self):
        client = Client([1])
        source = source_with(client)
        self.assertEqual(source.cover("123"), b"picture")
        self.assertEqual(source.cover("123", small=False), b"picture")
        self.assertTrue(client.calls[0].endswith("/media/albums/123_3x4.jpg"), client.calls)
        self.assertTrue(client.calls[1].endswith("/media/albums/123.jpg"), client.calls)
        client.fail["cover"] = timed_out()
        with self.assertRaises(jm_source.Unreachable) as raised:
            source.cover("123")
        self.assertTrue(raised.exception.no_response)


class ReadingTests(unittest.TestCase):
    """Reading a comic a page at a time, with the stand-in client."""

    def setUp(self):
        pin_jmcomic(self)

    def test_a_comic_opens_with_its_details_and_reads_page_lists_as_they_are_asked_for(self):
        client = Client([3, 2])
        reading = source_with(client).open_comic("123")
        self.assertEqual((reading.details["number"], reading.details["title"], reading.chapters), ("123", "Title", 2))
        self.assertEqual(reading.titles, ["Chapter 1", "Chapter 2"])
        self.assertEqual(client.calls, ["album"])
        self.assertEqual((reading.pages(0), reading.pages(0)), (3, 3))
        self.assertEqual(client.calls, ["album", ("chapter", 1)])
        self.assertEqual(reading.pages(1), 2)
        self.assertEqual(client.calls, ["album", ("chapter", 1), ("chapter", 2)])

    def test_a_page_is_fetched_into_the_folder_once(self):
        client = Client([3, 2])
        reading = source_with(client).open_comic("123")
        with tempfile.TemporaryDirectory() as folder:
            first = reading.fetch(1, 1, folder)
            self.assertEqual((first.name, first.read_bytes()), ("002-00002.webp", b"page 2-2"))
            self.assertEqual(reading.fetch(1, 1, folder), first)
            self.assertEqual(reading.fetch(0, 2, folder).name, "001-00003.webp")
            self.assertEqual(sorted(os.listdir(folder)), ["001-00003.webp", "002-00002.webp"])
        # The chapter list is read before its first page; each page is asked for once.
        self.assertEqual(client.calls, ["album", ("chapter", 2), (2, 2), ("chapter", 1), (1, 3)])

    def test_a_comic_with_one_chapter_has_its_pages_in_that_chapter(self):
        reading = source_with(Client([4])).open_comic("123")
        self.assertEqual((reading.chapters, reading.pages(0)), (1, 4))

    @contextmanager
    def session(self, pages):
        """A real session with three servers and a login, and a comic of three chapters. pages(photo_id,
        server, asked) is the page list a server answers with; asked counts, from 1, the times that server
        was asked for that chapter. Gives the session, its shared client, the (photo_id, server) of every
        request in order, and the stand-in for the pauses."""
        config = jmcomic.JmModuleConfig
        with patch.object(config, "FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN", False), \
                patch.object(config, "FLAG_API_CLIENT_REQUIRE_COOKIES", False), \
                patch.object(jm_source.time, "sleep") as nap:
            source = jm_source.Source()
            shared = source.client()
            shared.set_domain_list(list(SERVERS))
            shared["cookies"] = {"AVS": "test-session"}
            album = Client([2, 2, 2]).get_album_detail("123")
            calls = []

            def chapter(client, photo_id, fetch_album):
                self.assertFalse(fetch_album)
                server = client.get_domain_list()[0]
                calls.append((photo_id, server))
                self.assertEqual(client.get_meta_data("cookies"), {"AVS": "test-session"})
                photo = album.create_photo_detail(int(photo_id) - 9000)
                photo.from_album = None
                photo.page_arr = pages(photo_id, server, calls.count((photo_id, server)))
                photo.data_original_domain = "images.invalid"
                return photo

            with patch.object(shared, "get_album_detail", return_value=album), \
                    patch.object(type(shared), "get_photo_detail", autospec=True, side_effect=chapter):
                yield source, shared, calls, nap

    def test_an_empty_page_list_is_asked_for_again_from_the_same_server(self):
        # As JMComic was seen to answer: nothing the first time a server is asked for a chapter, the list the next time.
        with self.session(lambda photo_id, server, asked: [] if asked == 1 else ["1.webp", "2.webp"]) as (source, shared, calls, nap):
            reading = source.open_comic("123")
            self.assertEqual((reading.pages(0), reading.pages(0)), (2, 2))
            self.assertEqual(calls, [("9000", SERVERS[0]), ("9000", SERVERS[0])])
            self.assertEqual([call.args for call in nap.call_args_list], [(0.5,)])
            self.assertIs(source.client(), shared)

    def test_the_other_servers_are_asked_when_the_first_keeps_giving_nothing(self):
        answers = lambda photo_id, server, asked: ["1.webp", "2.webp"] if photo_id != "9001" or server == SERVERS[2] else []
        with self.session(answers) as (source, shared, calls, nap):
            reading = source.open_comic("123")
            self.assertEqual((reading.pages(0), reading.pages(1), reading.pages(1)), (2, 2, 2))
            # The first server three times, with a pause before each time again; then each of the others once.
            self.assertEqual(calls, [("9000", SERVERS[0])] + [("9001", SERVERS[0])] * 3 + [("9001", SERVERS[1]), ("9001", SERVERS[2])])
            self.assertEqual([call.args for call in nap.call_args_list], [(0.5,), (1.0,)])
            # The server that had the list is asked for what follows, the pages too.
            self.assertEqual(reading.pages(2), 2)
            self.assertEqual(calls[-1], ("9002", SERVERS[2]))
            with tempfile.TemporaryDirectory() as folder, \
                    patch.object(type(shared), "download_by_image_detail", Client([2, 2, 2]).download_by_image_detail):
                self.assertEqual(reading.fetch(1, 1, folder).read_bytes(), b"page 2-2")
            # Opened again in this run, that server is the first of the others to be asked. The album of the
            # test still holds the chapter with its empty list, so jmcomic's own check asks nothing this time.
            del calls[:]
            self.assertEqual(source.open_comic("123").pages(1), 2)
            self.assertEqual(calls, [("9001", SERVERS[0])] * 2 + [("9001", SERVERS[2])])
            # The shared client is as it was, for searches and downloads.
            self.assertIs(source.client(), shared)
            self.assertEqual(shared.get_domain_list(), list(SERVERS))

    def test_a_page_list_that_stays_empty_is_an_error_and_is_asked_for_anew_later(self):
        there = []
        with self.session(lambda photo_id, server, asked: list(there) if photo_id == "9001" else ["1.webp"]) as (source, shared, calls, nap):
            reading = source.open_comic("123")
            with self.assertRaises(jm_source.NoPages) as raised:
                reading.pages(1)
            self.assertEqual(raised.exception.step, "chapter")
            self.assertEqual(calls, [("9001", SERVERS[0])] * 3 + [("9001", SERVERS[1]), ("9001", SERVERS[2])])
            # The chapters around it are read, and it is not taken to have no pages.
            self.assertEqual((reading.pages(0), reading.pages(2)), (1, 1))
            there[:] = ["1.webp", "2.webp", "3.webp"]
            self.assertEqual(reading.pages(1), 3)

    def test_what_fails_says_why(self):
        with self.assertRaises(jm_source.NotFound):
            source_with(Client([1], fail={"album": jm_exception.MissingAlbumPhotoException("gone", {})})).open_comic("123")
        with self.assertRaises(jm_source.NotFound):
            source_with(Client([1], number="999")).open_comic("123")
        with self.assertRaises(jm_source.Unreachable) as raised:
            source_with(Client([1], fail={"album": timed_out()})).open_comic("123")
        self.assertTrue(raised.exception.no_response)
        reading = source_with(Client([2, 2], fail={("chapter", 2): refused(), (1, 2): timed_out()})).open_comic("123")
        with self.assertRaises(jm_source.Unreachable) as raised:
            reading.pages(1)
        self.assertFalse(raised.exception.no_response)
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(jm_source.Unreachable) as raised:
                reading.fetch(0, 1, folder)
            self.assertTrue(raised.exception.no_response)
            # Nothing is left of a page that did not arrive, and the page before it still does.
            self.assertEqual(reading.fetch(0, 0, folder).name, "001-00001.webp")
            self.assertEqual(os.listdir(folder), ["001-00001.webp"])

    def test_a_full_disk_is_the_disks_error(self):
        client = Client([1], fail={(1, 1): OSError(28, "No space left on device")})
        reading = source_with(client).open_comic("123")
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(OSError) as raised:
            reading.fetch(0, 0, folder)
        self.assertEqual(raised.exception.errno, 28)
        self.assertNotIsInstance(raised.exception, jm_source.JmError)


class SilentServer:
    """A local server: /silent accepts the request and never answers, /trickle sends a little every quarter
    second for three seconds."""

    def __enter__(self):
        stop = self.stop = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/silent":
                    stop.wait(30)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(12 * 1024))
                self.end_headers()
                for _ in range(12):
                    self.wfile.write(b"x" * 1024)
                    self.wfile.flush()
                    time.sleep(0.25)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __exit__(self, *_):
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()


class TimeLimitTests(unittest.TestCase):
    def test_a_silent_site_ends_the_request_and_a_slow_one_does_not(self):
        from curl_cffi import requests
        # Two seconds: curl measures the speed second by second, and a one-second limit trips on a busy machine.
        limits = jm_source.request_limits(2)
        with SilentServer() as address, patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
            started = time.monotonic()
            with self.assertRaises(Exception) as raised:
                requests.get(address + "/silent", **limits)
            waited = time.monotonic() - started
            self.assertTrue(jm_source.no_response(raised.exception), raised.exception)
            self.assertLess(waited, 8)
            # Three seconds in all, longer than the limit, but something arrives all the time.
            started = time.monotonic()
            response = requests.get(address + "/trickle", **limits)
            self.assertEqual(len(response.content), 12 * 1024)
            self.assertGreater(time.monotonic() - started, 2)

    def test_a_port_nobody_listens_on_is_not_a_time_out(self):
        from curl_cffi import requests
        import socket
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
            with self.assertRaises(Exception) as raised:
                requests.get(f"http://127.0.0.1:{port}/", **jm_source.request_limits(2))
        self.assertFalse(jm_source.no_response(raised.exception), raised.exception)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.reports = []
        pin_jmcomic(self)
        # A page that fails raises in its download thread, which Python would print.
        quiet = patch.object(threading, "excepthook", lambda *_: None)
        quiet.start()
        self.addCleanup(quiet.stop)

    def download(self, client, number="123", control=None, threads=1):
        return source_with(client, threads).download(number, self.folder, progress=self.reports.append, control=control)

    def test_reports_say_what_the_download_is_doing(self):
        details, pages = self.download(Client([3]))
        self.assertEqual((details["title"], details["pages"], details["chapters"]), ("Title", 3, 1))
        self.assertEqual([page.name for page in pages], ["00001.webp", "00002.webp", "00003.webp"])
        self.assertEqual(pages[1].read_bytes(), b"page 1-2")
        self.assertEqual(self.reports[0], {"step": "details", "pages": 0, "total": 0, "chapter": 0, "chapters": 0})
        self.assertEqual(self.reports[1], {"step": "chapter", "pages": 0, "total": 3, "chapter": 0, "chapters": 1})
        self.assertEqual(self.reports[2], {"step": "pages", "pages": 0, "total": 3, "chapter": 1, "chapters": 1})
        self.assertEqual([(report["step"], report["pages"]) for report in self.reports[3:]], [("pages", 1), ("pages", 2), ("pages", 3)])

    def test_the_total_follows_the_chapters_not_a_stale_count(self):
        self.download(Client([3], listed=10))
        self.assertEqual([report["total"] for report in self.reports], [0, 10, 3, 3, 3, 3])

    def test_chapters_come_in_order(self):
        details, pages = self.download(Client([2, 1]), threads=3)
        self.assertEqual([(page.parent.name, page.name) for page in pages], [("1", "00001.webp"), ("1", "00002.webp"), ("2", "00001.webp")])
        self.assertEqual(self.reports[-1], {"step": "pages", "pages": 3, "total": 3, "chapter": 2, "chapters": 2})
        self.assertEqual(details["chapters"], 2)

    def test_a_reordered_chapter_packs_in_site_order_at_every_concurrency(self):
        class Reordered(Client):
            def check_photo(self, photo):
                super().check_photo(photo)
                photo.page_arr = ["last.webp", "first.webp", "middle.webp"]
        details, pages = self.download(Reordered([3]), threads=12)
        self.assertEqual([page.name for page in pages], details["manifest"][0][1])

    def test_an_empty_page_list_is_asked_for_again_before_a_download_gives_up(self):
        class Late(Client):
            """Has no page list for a chapter the first time it is asked, as JMComic was seen to."""

            def check_photo(self, photo):
                super().check_photo(photo)
                photo.page_arr = []

            def get_photo_detail(self, photo_id, fetch_album=True):
                photo = self.get_album_detail("123").create_photo_detail(int(photo_id) - 9000)
                Client.check_photo(self, photo)
                return photo

        with patch.object(jm_source.time, "sleep") as nap:
            details, pages = self.download(Late([2, 1]))
        self.assertEqual([(page.parent.name, page.name) for page in pages], [("1", "00001.webp"), ("1", "00002.webp"), ("2", "00001.webp")])
        self.assertEqual([len(names) for _, names in details["manifest"]], [2, 1])
        # Each of the two chapters was asked for once more, after the first pause.
        self.assertEqual([call.args for call in nap.call_args_list], [(0.5,), (0.5,)])

        class Never(Late):
            def get_photo_detail(self, photo_id, fetch_album=True):
                photo = super().get_photo_detail(photo_id, fetch_album)
                photo.page_arr = []
                return photo

        with patch.object(jm_source.time, "sleep"), self.assertRaises(jm_source.NoPages) as raised:
            self.download(Never([2, 1]))
        self.assertEqual(raised.exception.step, "chapter")

    def test_a_page_the_site_does_not_send_ends_the_download(self):
        client = Client([5], fail={(1, 3): timed_out()})
        with self.assertRaises(jm_source.Incomplete) as raised:
            self.download(client)
        error = raised.exception
        self.assertEqual((error.received, error.total, error.step, error.no_response), (2, 5, "pages", True))
        # The comic cannot be complete any more, so the pages after it are not asked for.
        self.assertEqual([call for call in client.calls if isinstance(call, tuple) and call[0] == 1], [(1, 1), (1, 2), (1, 3)])

    def test_a_page_that_fails_for_another_reason_is_not_a_time_out(self):
        with self.assertRaises(jm_source.Incomplete) as raised:
            self.download(Client([4], fail={(1, 2): refused()}))
        self.assertEqual((raised.exception.received, raised.exception.total, raised.exception.no_response), (1, 4, False))

    def test_a_page_that_cannot_be_written_is_the_disks_error(self):
        with self.assertRaises(OSError) as raised:
            self.download(Client([4], fail={(1, 2): OSError(28, "No space left on device")}))
        self.assertNotIsInstance(raised.exception, jm_source.JmError)
        self.assertEqual(raised.exception.errno, 28)

    def test_a_page_that_arrives_damaged_counts_as_missing(self):
        # Pillow reports a picture it cannot read as an OSError without an error number.
        with self.assertRaises(jm_source.Incomplete) as raised:
            self.download(Client([4], fail={(1, 3): OSError("image file is truncated")}))
        self.assertEqual((raised.exception.received, raised.exception.total, raised.exception.no_response), (2, 4, False))

    def test_no_first_page_means_the_site_cannot_be_reached(self):
        with self.assertRaises(jm_source.Unreachable) as raised:
            self.download(Client([4], fail={(1, 1): timed_out()}))
        self.assertEqual((raised.exception.step, raised.exception.no_response), ("pages", True))

    def test_a_chapter_that_cannot_be_read_ends_the_download(self):
        client = Client([2, 2], fail={("chapter", 1): timed_out()})
        with self.assertRaises(jm_source.Unreachable) as raised:
            self.download(client)
        self.assertEqual((raised.exception.step, raised.exception.no_response), ("chapter", True))
        self.assertNotIn(("chapter", 2), client.calls)

    def test_details_that_cannot_be_read(self):
        with self.assertRaises(jm_source.Unreachable) as raised:
            self.download(Client([2], fail={"album": timed_out()}))
        self.assertEqual((raised.exception.step, raised.exception.no_response), ("details", True))
        with self.assertRaises(jm_source.NotFound) as raised:
            self.download(Client([2], fail={"album": jm_exception.MissingAlbumPhotoException("gone", {})}))
        self.assertEqual(raised.exception.step, "details")

    def test_a_chapter_number_is_not_downloaded_as_a_comic(self):
        with self.assertRaises(jm_source.NotFound):
            self.download(Client([2], number="999"))

    def test_cancel_stops_between_pages(self):
        control = jm_source.new_control()
        client = Client([6])
        source = source_with(client)

        def progress(report):
            if report["pages"] == 2:
                control.cancel()

        with self.assertRaises(jm_source.Cancelled):
            source.download("123", self.folder, progress=progress, control=control)
        self.assertNotIn((1, 4), client.calls)

    def test_cancel_wins_over_a_page_that_fails_afterwards(self):
        control = jm_source.new_control()
        control.cancel()
        with self.assertRaises(jm_source.Cancelled):
            self.download(Client([3], fail={(1, 1): timed_out()}), control=control)


class PackTests(unittest.TestCase):
    def test_the_same_pages_always_pack_to_the_same_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pages = []
            for chapter, count in (("1", 2), ("2", 1), ("10", 1)):
                (root / chapter).mkdir()
                for page in range(1, count + 1):
                    path = root / chapter / f"{page:05d}.WEBP"
                    path.write_bytes(f"{chapter}-{page}".encode())
                    pages.append(path)
            first = pack_pages(pages, root / "a.zip")
            second = pack_pages(pages, root / "b.zip")
            self.assertEqual(hashlib.sha256(first.read_bytes()).digest(), hashlib.sha256(second.read_bytes()).digest())
            with zipfile.ZipFile(first) as archive:
                self.assertEqual(archive.namelist(), ["00001/000001.webp", "00001/000002.webp", "00002/000001.webp",
                                                      "00010/000001.webp"])
                self.assertEqual(archive.read("00002/000001.webp"), b"2-1")


if __name__ == "__main__":
    unittest.main()
