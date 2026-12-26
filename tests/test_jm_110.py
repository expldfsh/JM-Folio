"""JM 2.7.17 contract tests. No real account or remote service is used."""
from concurrent.futures import Future
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import tempfile

from PIL import Image

from jmfolio import i18n
from jmfolio.desktop.account_window import AccountWindow
from jmfolio.desktop.app import Application
from jmfolio.desktop.queue import Tasks
from jmfolio.desktop.volumes import OnlineVolume
from jmfolio.jm import jm_source as jm
from jmfolio.updates import components, updater
from test_jm_source import Client, pin_jmcomic, source_with


class CheckInFeedbackTests(TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, i18n.language)
        i18n.set_language("zh")

    def complete(self, day, reply):
        app = Mock(jm_source=jm, jm_futures=set())
        panel = AccountWindow(app)
        panel.reset(app.JM)
        panel.read = Mock()
        future = Future()
        app.session.jm_call.return_value = future
        panel.check_in(day)
        pending = panel.result[0]
        if isinstance(reply, Exception):
            future.set_exception(reply)
        else:
            future.set_result(reply)
        app.root.after.call_args.args[1]()
        app.footer.say.assert_called_once_with(*panel.result)
        return pending, panel.result

    def test_confirmation_keeps_only_the_selected_date_and_question(self):
        panel = AccountWindow(Mock())
        panel.check_in = Mock()
        with patch("jmfolio.desktop.account_window.messagebox.askokcancel", return_value=False) as confirm:
            panel.make_up(date(2026, 12, 21))
        self.assertEqual(confirm.call_args.args[1], "确认补签 2026 年 12 月 21 日吗？")
        panel.check_in.assert_not_called()

    def test_makeup_reports_selected_day_and_preserves_rewards(self):
        for coins, exp, suffix in ((0, 0, ""), (5, 3, "，金币 +5、经验 +3")):
            pending, result = self.complete(date(2026, 3, 4), dict(state="done", coins=coins, exp=exp))
            self.assertEqual(pending, "正在补签 2026 年 3 月 4 日…")
            self.assertEqual(result, ("2026 年 3 月 4 日补签成功" + suffix, "ok"))

    def test_makeup_identifies_the_date_on_refusal_duplicate_or_missing_reply(self):
        for reply, message, status in (
            (jm.CheckInFailed("已超过补签期限"), "补签失败。已超过补签期限", "failed"),
            (jm.LoggedOut(), "补签失败。JM 登录已过期，请重新登录后再继续。", "failed"),
            (dict(state="already"), "已签到，无需补签。", "stopped"),
            (TimeoutError(), "补签结果未确认，请刷新日历核对。", "failed"),
        ):
            with self.subTest(reply=reply):
                _, result = self.complete(date(2026, 12, 21), reply)
                self.assertEqual(result, ("2026 年 12 月 21 日" + message, status))

    def test_today_keeps_its_own_feedback(self):
        for reply, text in ((dict(state="done", coins=0, exp=0), "签到成功"),
                            (dict(state="already"), "今天已经签到过了"),
                            (jm.CheckInFailed("请稍后再试"), "签到未成功：请稍后再试")):
            pending, result = self.complete(None, reply)
            self.assertEqual(pending, "正在签到…")
            self.assertEqual(result[0], text)


class NewAdapterTests(TestCase):
    def setUp(self):
        pin_jmcomic(self)
        self.client = Mock()
        self.source = source_with(self.client)
        self.source.restore_session(dict(username="reader", user_id="7", cookies={"AVS": "demo"}))
        self.item = ("12", {"name": "Example", "category": {"id": 1, "title": "Book"},
                            "category_sub": {"title": "Extra"}})

    def test_upgrade_and_component_boundary(self):
        self.assertTrue(updater.newer("1.1.0", "1.0.5"))
        self.assertFalse(updater.newer("1.0.5", "1.1.0"))
        self.assertEqual(jm.INTERFACE, components.INTERFACE)
        self.assertEqual(jm.version(), "2.7.17")

    def test_adapter_passes_search_month_and_filters_mobile_category_locally(self):
        result = SimpleNamespace(total=95, content=[self.item], page_count=3)
        self.client.search_site.return_value = result
        loc = dict(category="main", sub_category="extra", category_label="Book", sub_category_label="Extra")
        items, total = self.source.search("Name", 2, "old", year="2025", month="4", **loc)
        self.assertEqual(items[0]["number"], "12")
        self.assertIsNone(total)
        self.client.search_site.assert_called_once_with(search_query="Name", page=2, order_by="old",
                                                        category="main", sub_category="extra", year="2025", month="4")
        self.assertEqual(self.source.search("Name", 3, category="other"), ([], 0))

    def test_search_next_page_even_if_no_matching_items_here(self):
        self.client.search_site.return_value = SimpleNamespace(content=[self.item], total=99, page_count=2)
        self.assertEqual(self.source.search("Name", 1, category="other"), ([], None))

    def test_discovery_preserves_result_shape_and_filters(self):
        for kind, method, args in (
            ("weekly", "week_filter", {"category_id": "23", "week_type": "another"}),
            ("serial", "serialization", {"date": "5", "ser_type": "hanman"}),
            ("history", "watch_list", {}), ("tracking", "album_tracking", {}), ("updates", "latest", {}),
        ):
            endpoint = getattr(self.client, method)
            endpoint.return_value = SimpleNamespace(content=[self.item], total=10)
            items, total = self.source.browse(kind, 2, **args)
            endpoint.assert_called_once_with(page=2, **args)
            self.assertEqual((items[0]["title"], total), ("Example", 10))
        self.client.random_recommend.return_value = SimpleNamespace(content=[self.item], total=1)
        self.source.browse("random")
        self.client.random_recommend.assert_called_once_with()

    def test_official_menu_and_subcategory(self):
        self.client.get_categories.return_value = {
            "categories": [{"slug": "main", "title": "Book", "sub_categories": [
                {"slug": "main_extra", "name": "Extra"}]}]}
        self.assertEqual(self.source.choices("categories"), [("main", "Book", [("extra", "Extra")])])
        self.client.categories_filter.return_value = SimpleNamespace(content=[self.item], total=1)
        self.source.browse("category", 3, category="main", sub_category="extra")
        self.assertEqual(self.client.categories_filter.call_args.kwargs["sub_category"], "extra")

    def test_jwt_stays_in_memory_and_never_goes_to_guest(self):
        self.source._jwt = "account-token"
        self.client._user_id = "7"
        client = self.source._new_client(["one.invalid"], {"AVS": "test"})
        self.assertEqual(client.jwt_token, "account-token")
        self.assertNotIn("account-token", str(self.source.session_data()))
        self.assertIsNone(self.source.fresh()._new_client(["one.invalid"], {}).jwt_token)
        self.source._routed_client = client
        self.source.logout()
        self.assertIsNone(client.jwt_token)

    def test_write_requires_authenticated_account(self):
        self.source.logout()
        with self.assertRaises(jm.LoggedOut):
            self.source.change("favorite", "12", "4")
        self.client.add_favorite_album.assert_not_called()

    def test_favorite_move_fails_after_success_no_duplicate_toggle(self):
        self.client.move_favorite_album.side_effect = TimeoutError()
        with self.assertRaises(jm.FavoriteMoveFailed):
            self.source.change("favorite", "12", "4")
        self.client.add_favorite_album.assert_called_once_with("12")
        self.client.move_favorite_album.assert_called_once_with("12", "4")
        self.source.change("unfavorite", "12")
        self.client.delete_favorite_album.assert_called_once_with("12")

    def test_tracking_does_not_flip_an_already_matching_setting(self):
        self.client.is_album_tracked.return_value = True
        self.source.change("track", "12", True)
        self.client.toggle_album_tracking.assert_not_called()
        self.source.change("track", "12", False)
        self.client.toggle_album_tracking.assert_called_once_with("12")

    def test_deleting_a_nonempty_folder_never_posts(self):
        for content, total in (([self.item], 1), ([], "12")):
            self.client.favorite_folder.return_value = SimpleNamespace(content=content, total=total)
            with self.assertRaises(jm.FolderNotEmpty):
                self.source.change("folder-delete", "4")
        self.client.delete_favorite_folder.assert_not_called()

    def test_unconfirmed_move_keeps_the_favorite_and_offers_only_move(self):
        app = Application()
        app.root, app.footer = Mock(), Mock()
        app.JM, app.jm_source = self.source, jm
        app.session.connected = True
        app.explore_results = {"details": {"12": {"favorite": False}}}
        app.jm_futures = set()
        app.jm_tools.invalidate = Mock()
        app.jm_tools.folders = Mock()
        future = Future()
        future.set_exception(jm.FavoriteMoveFailed())
        app.session.jm_call = Mock(return_value=future)
        app.jm_tools.change("favorite", "12", "4")
        with patch("jmfolio.desktop.jm_actions.messagebox.askyesno", return_value=True):
            app.root.after.call_args.args[1]()
        self.assertTrue(app.explore_results["details"]["12"]["favorite"])
        app.jm_tools.folders.assert_called_once_with("12", moving=True)
        app.session.jm_call.assert_called_once()

    def test_all_account_writes_reach_the_expected_method(self):
        self.client.favorite_folder.return_value = SimpleNamespace(content=[], total=0)
        for name, fn, args in (("folder-new", "create_favorite_folder", ("ABC",)),
                               ("folder-rename", "rename_favorite_folder", ("4", "New")),
                               ("folder-delete", "delete_favorite_folder", ("4",)),
                               ("move", "move_favorite_album", ("12", "4")),
                               ("forget", "delete_watch_list", ("12",)),
                               ("like", "like_album", ("12",)),
                               ("delete-comment", "delete_comment", ("22", "12"))):
            self.source.change(name, *args)
            getattr(self.client, fn).assert_called_once_with(*args)
        self.source.change("tag-remove", "Demo")
        self.client.update_favorite_tags.assert_called_once_with(["Demo"], action="remove")
        self.source.change("comment", "12", "test", "22")
        self.client.album_comment.assert_called_once_with("12", "test", comment_id="22")

    def test_only_owner_can_see_comment_delete(self):
        comment = jm.jmcomic.JmPageTool.parse_api_to_album_comment_page(
            {"total": 1, "list": [{"CID": "31", "UID": "7", "content": "Text"}]}, 1)
        self.client.album_pagination.return_value = comment
        self.assertTrue(self.source.comments("12")[0][0]["own"])
        self.source.logout()
        self.assertNotIn("own", self.source.comments("12")[0][0])

    def test_makeup_includes_date_without_retry(self):
        reply = self.client.req_api.return_value
        reply.http_code, reply.res_data = 200, {"msg": "Jcoin:5 EXP:3"}
        self.source.check_in("14", day="2026-12-07")
        payload = self.client.req_api.call_args.kwargs
        self.assertEqual(payload["retry_times"], 0)
        self.assertEqual(payload["data"], {"daily_id": "14", "date": "2026-12-07", "user_id": "7"})

    def test_profile_does_not_follow_external_avatars_or_show_secrets(self):
        self.client.get_user_profile.return_value = {"nickname": "Reader", "avatar": "https://other.invalid/avatar",
                                                     "token": "sensitive"}
        result = self.source.profile_details()
        self.assertEqual(result["nickname"], "Reader")
        self.assertNotIn("sensitive", str(result))
        self.client.get_jm_image.assert_not_called()

    def test_stale_completion_and_duplicate_submit(self):
        app = Application()
        app.root = Mock()
        app.footer = Mock()
        app.JM = self.source
        app.session.connected = True
        app.jm_futures = set()
        pending = Future()
        app.session.jm_call = Mock(return_value=pending)
        done = Mock()
        for _ in range(2):
            app.jm_tools.call("write", Mock(), done, writing=True)
        app.session.jm_call.assert_called_once()
        app.JM = self.source.fresh()
        pending.set_result("ok")
        app.root.after.call_args.args[1]()
        done.assert_not_called()
        self.assertEqual(app.jm_tools.pending, set())


class ReadingAndDownloadTests(TestCase):
    def setUp(self):
        pin_jmcomic(self)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)

    def test_online_cache_coalesces_and_releases_decoded_pages(self):
        app = SimpleNamespace(online_positions={}, online_volumes=set(), jm_source=jm)
        reading = Mock(chapters=1, titles=["One"], details={})
        reading.decoded_page.side_effect = lambda c, i: Image.new("RGB", (32, 32))
        volume = OnlineVolume(app, "12", reading, [8])
        self.addCleanup(volume.discard)
        volume.CACHE_BYTES = 2 * 32 * 32 * 4
        volume.decoded(0)
        volume.decoded(0)
        reading.decoded_page.assert_called_once_with(0, 0)
        for i in range(1, 8):
            volume.decoded(i)
        self.assertEqual(list(volume.pages), [6, 7])
        volume.discard()
        self.assertFalse(volume.pages)

    def test_bad_image_not_reused_and_retry_skips_verified_pages(self):
        calls = []
        class Download(Client):
            def download_by_image_detail(self, image, path, decode_image=True):
                calls.append(image.index)
                if calls == [1, 2]:
                    Path(path).write_bytes(b"bad page")
                else:
                    Image.new("RGB", (20, 20)).save(path, "WEBP")
        source = source_with(Download([4]))
        verified = {}
        with self.assertRaises(jm.Incomplete) as failure:
            source.download("123", self.path, verified=verified)
        self.assertEqual(failure.exception.place, (1, 2))
        self.assertTrue(failure.exception.damaged)
        self.assertEqual(len(verified), 1)
        _, pages = source.download("123", self.path, verified=verified)
        self.assertEqual(calls, [1, 2, 2, 3, 4])
        self.assertEqual(len(pages), 4)

    def test_switching_accounts_discards_only_partial_downloads(self):
        keep = self.path / "library.zip"
        keep.write_bytes(b"old")
        folder = self.path / "part"
        folder.mkdir()
        page = folder / "p.jpg"
        page.write_bytes(b"page")
        tasks = Tasks(Application())
        tasks.rows[1] = {"resume": (folder, {page: ("1", 1, "/p.jpg")}), "state": "failed"}
        tasks.discard_partial_downloads()
        self.assertNotIn("resume", tasks.rows[1])
        self.assertFalse(folder.exists())
        self.assertEqual(keep.read_bytes(), b"old")

    def test_suffix_filter_cannot_create_partial_archive(self):
        with self.assertRaises(jm.FormatExcluded):
            source_with(Client([2])).download("123", self.path, suffixes=("png",), verified={})
        self.assertFalse(list(self.path.rglob("*.webp")))
