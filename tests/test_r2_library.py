import hashlib
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from jmfolio.cloud import r2_library as r2
from jmfolio.cloud.r2_verify import verify_cloud
from jmfolio.desktop.app import Application
from jmfolio.desktop.progress import task_item, task_operation
from jmfolio.desktop.queue import Tasks
from jmfolio.library.library_sync import Edition

VALUES = dict(
    name="我的书库",
    endpoint="https://" + "0" * 32 + ".r2.cloudflarestorage.com",
    bucket="books",
    prefix="我的/书库",
    access="example-id",
    secret="example-secret",
)


class S3Error(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}
        super().__init__(code)


class Objects:
    """The S3 operations used by Store, with real conditional writes and opaque ETags."""

    def __init__(self):
        self.data = {}
        self.tags = {}
        self.readonly = False
        self.before_put = None
        self.version = 0

    def head_object(self, Bucket, Key):
        if Key not in self.data:
            raise S3Error("NoSuchKey")
        return dict(ETag=self.tags[Key], ContentLength=len(self.data[Key]))

    def get_object(self, Bucket, Key):
        head = self.head_object(Bucket, Key)
        return dict(**head, Body=BytesIO(self.data[Key]))

    def put_object(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None, **_):
        if self.readonly:
            raise S3Error("AccessDenied")
        if self.before_put and Key.endswith(".json"):
            callback, self.before_put = self.before_put, None
            callback()
        if IfMatch and IfMatch != self.tags.get(Key) or IfNoneMatch == "*" and Key in self.data:
            raise S3Error("PreconditionFailed")
        self.version += 1
        self.tags[Key] = f'"{self.version}"'
        self.data[Key] = Body
        return {"ETag": self.tags[Key]}

    def delete_object(self, Bucket, Key):
        if self.readonly:
            raise S3Error("AccessDenied")
        self.data.pop(Key, None)
        self.tags.pop(Key, None)

    def list_objects_v2(self, Bucket, Prefix, MaxKeys=None):
        return dict(Contents=[dict(Key=k, ETag=self.tags[k]) for k in self.data if k.startswith(Prefix)][:MaxKeys])

    def get_paginator(self, method):
        return self

    def paginate(self, Bucket, Prefix):
        contents = self.list_objects_v2(Bucket, Prefix)["Contents"]
        for entry in contents:
            yield dict(Contents=[entry])

    def upload(self, path, bucket, key, callback, **_):
        data = path.read_bytes()
        callback(len(data))
        self.put_object(bucket, key, data)


class CloudTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.client = Objects()
        self.store = r2.Store(VALUES, self.client)
        self.check = lambda: None
        mock = patch("jmfolio.cloud.r2_library.transfer", self.client.upload)
        mock.start()
        self.addCleanup(mock.stop)

    def zip(self, label, body):
        path = self.folder / (label + ".zip")
        with zipfile.ZipFile(path, "w") as out:
            out.writestr("1.jpg", body)
        return path, hashlib.sha256(path.read_bytes()).hexdigest()

    def publish(self, label, body, **kw):
        path, digest = self.zip(label, body)
        doc = self.store.publish("JM7", path, digest, label, {"Clean title": "云书"}, None, self.check, **kw)
        return path, digest, doc

    def test_sdk_service_model_and_empty_catalog_without_network(self):
        try:
            import boto3
            from botocore.stub import Stubber
        except ImportError:
            self.skipTest("boto3 is unavailable in this runtime")
        store = r2.Store(VALUES)
        self.addCleanup(store.client.close)
        with Stubber(store.client) as stub:
            stub.add_response(
                "list_objects_v2",
                {"IsTruncated": False},
                {"Bucket": VALUES["bucket"], "Prefix": VALUES["prefix"] + "/books/"},
            )
            self.assertEqual(store.catalog({}), {})
            stub.assert_no_pending_responses()
        members = store.client.meta.service_model.operation_model("PutObject").input_shape.members
        self.assertIn("IfMatch", members)
        self.assertIn("IfNoneMatch", members)

    def test_portable_copy_survives_original_and_deletion_is_local(self):
        source = self.folder / "received.jmfolio-r2"
        raw = r2.pack(VALUES, "口令")
        source.write_bytes(raw)
        self.assertNotIn(VALUES["secret"].encode(), raw)
        profiles = r2.Connections(self.folder / "中文书库")
        with self.assertRaises(ValueError):
            profiles.keep(raw, "wrong")
        ident, values = profiles.keep(source.read_bytes(), "口令")
        self.assertEqual(profiles.keep(raw, "口令")[0], ident)
        source.unlink()
        self.assertEqual(r2.unpack(profiles.path(ident).read_bytes(), "口令"), VALUES)
        self.assertEqual(profiles.saved(), {ident: VALUES["name"]})
        other = profiles.keep(r2.pack(dict(VALUES, access="reader")))[0]
        _, _, doc = self.publish("书", b"data")
        profiles.cache(ident, {"JM7": doc}, complete=True)
        self.assertEqual(profiles.cached(ident)["JM7"], doc)
        profiles.forget(ident)
        self.assertEqual(list(profiles.saved()), [other])
        self.assertFalse(profiles.cache_path(ident).exists())
        self.assertEqual(self.store.record("JM7")[0], doc)

    def test_probe_read_only_and_invalid_destinations(self):
        self.assertTrue(self.store.probe())
        self.assertFalse(self.client.data)
        self.client.readonly = True
        self.assertFalse(self.store.probe())
        for endpoint in ("http://example.org", VALUES["endpoint"] + ".elsewhere", VALUES["endpoint"] + "/folder"):
            with self.assertRaises(ValueError):
                r2.pack(dict(VALUES, endpoint=endpoint))
        with self.assertRaises(ValueError):
            r2.Connections(self.folder).path("../secret")

    def test_publish_fetch_dedupe_and_stale_delete(self):
        _, digest, first = self.publish("一", b"pages")
        other_device = r2.Store(VALUES, self.client)
        new = other_device.catalog({})
        self.assertEqual(new["JM7"], first)
        out = self.folder / "read.zip"
        other_device.fetch("JM7", digest, first["editions"][digest], out, self.check)
        self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(), digest)
        self.store.publish("JM7", out, digest, "same", {}, "", self.check)
        self.assertEqual(len(list(self.store.objects("files/"))), 1)
        _, _, second = self.publish("二", b"other")
        with self.assertRaises(r2.Conflict):
            self.store.remove("JM7", first)
        self.store.remove("JM7", second)
        self.assertEqual(other_device.catalog(new), {})
        self.assertFalse(list(self.store.objects("files/")))

    def test_retire_takes_out_some_editions_and_keeps_the_others(self):
        _, first, _ = self.publish("一", b"pages")
        _, second, doc = self.publish("二", b"other")
        self.assertEqual(len(list(self.store.objects("files/"))), 2)
        kept = self.store.retire("JM7", {first})
        self.assertEqual(set(kept["editions"]), {second})
        self.assertEqual(self.store.record("JM7")[0]["editions"], kept["editions"])
        self.assertEqual(
            [item["Key"] for item in self.store.objects("files/")],
            [self.store.object_key("JM7", doc["editions"][second])],
        )
        # An edition that is gone already, or the last one, is not taken.
        with self.assertRaises(r2.Conflict):
            self.store.retire("JM7", {first})
        with self.assertRaises(r2.Conflict):
            self.store.retire("JM7", {second})
        self.assertEqual(set(self.store.record("JM7")[0]["editions"]), {second})

    def test_simultaneous_publications_merge_without_losing_an_edition(self):
        self.client.before_put = lambda: self.publish("另一本", b"other")
        _, _, doc = self.publish("本地", b"main")
        self.assertEqual(len(doc["editions"]), 2)

    def test_unverified_bytes_do_not_publish_a_book(self):
        path, digest = self.zip("original", b"good")
        with self.assertRaises(ValueError):
            self.store.publish("JM7", path, "a" * 64, "wrong", {}, "", self.check)
        self.assertIsNone(self.store.record("JM7")[0])
        self.assertTrue(path.is_file())

    def test_location_distinguishes_editions_and_unknown(self):
        self.assertEqual(r2.location({"a"}, {"b"}, True, True, True), "Different editions")
        self.assertEqual(r2.location({"a"}, {"a"}, True, True, True), "Local and cloud")
        self.assertEqual(r2.location(set(), {"b"}, True, True, True), "Cloud only")
        self.assertEqual(r2.location(set(), set(), False, False, False), "Not in library")
        self.assertEqual(r2.location({"a"}, set(), True, True, False), "Local · cloud unverified")

    def verify(self, local, manifest, archive, writable=True):
        reading = Mock(details={"title": "云书"})
        reading.manifest.return_value = manifest
        session = Mock()
        session.open_comic.return_value = reading
        download = Mock(return_value=archive)
        result = verify_cloud(
            self.store,
            "JM7",
            local,
            session,
            self.folder,
            download,
            lambda path: ["1.jpg"],
            lambda d, n: {"Clean title": d["title"]},
            writable,
            self.check,
            Mock(),
        )
        return result, download

    def test_first_check_tracks_a_repacked_matching_zip_without_replacing_it(self):
        path, _ = self.zip("personal", b"page")
        with zipfile.ZipFile(path, "a") as z:
            z.writestr("notes.txt", "original archive attachment")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.store.publish("JM7", path, digest, "原压缩包", {}, None, self.check)
        stock, h = self.zip("JM", b"page")
        manifest = [["1", ["1.jpg"]]]
        archive = dict(zip=stock, prepared=(["1.jpg"], h), pages=1, details={"manifest": manifest})
        result, _ = self.verify([Edition(digest, path, ["1.jpg"], None, None)], manifest, archive, writable=False)
        self.assertNotIn("notice", result)
        result, _ = self.verify([], manifest, archive)
        self.assertEqual(list(result["doc"]["editions"]), [digest])
        self.assertEqual(result["doc"]["editions"][digest]["manifest"], manifest)
        saved = self.folder / "copy.zip"
        self.store.fetch("JM7", digest, result["doc"]["editions"][digest], saved, self.check)
        self.assertEqual(saved.read_bytes(), path.read_bytes())

    def test_cloud_updates_only_an_existing_jm_copy(self):
        old = [["1", ["old.jpg"]]]
        new = [["1", ["new.jpg"]]]
        path, old_hash, _ = self.publish("old", b"old", manifest=old)
        updated, new_hash = self.zip("new", b"new")
        archive = dict(zip=updated, prepared=(["1.jpg"], new_hash), pages=1, details={"manifest": new})
        result, download = self.verify([], new, archive)
        self.assertEqual(list(result["doc"]["editions"]), [new_hash])
        self.assertNotIn("download", result)  # A cloud-only book stays cloud-only.
        download.assert_called_once()
        result, download = self.verify([Edition(old_hash, path, ["1.jpg"], old, None)], new, archive)
        download.assert_not_called()
        self.assertEqual(result["download"]["prepared"], (["1.jpg"], new_hash))
        self.assertEqual(path.read_bytes()[:2], b"PK")

    def test_readonly_and_personal_copy_survive_a_jm_update(self):
        old = [["1", ["old.jpg"]]]
        new = [["1", ["new.jpg"]]]
        _, digest, doc = self.publish("JM", b"old", manifest=old)
        personal, h, doc = self.publish("我的汉化版", b"translation")
        updated, new_hash = self.zip("new", b"new")
        archive = dict(zip=updated, prepared=(["1.jpg"], new_hash), pages=1, details={"manifest": new})
        result, _ = self.verify([], new, archive, writable=False)
        self.assertIn("notice", result)
        self.assertEqual(set(result["doc"]["editions"]), {digest, h})
        result, _ = self.verify([Edition(h, personal, ["1.jpg"], None, None)], new, archive)
        self.assertIn(h, result["doc"]["editions"])
        self.assertTrue(result["baseline_only"])
        self.assertEqual(hashlib.sha256(personal.read_bytes()).hexdigest(), h)

    def test_stale_cloud_never_rolls_back_a_current_readonly_local_zip(self):
        old, new = [["1", ["a"]]], [["1", ["a", "b"]]]
        self.publish("old", b"old", manifest=old)
        path, digest = self.zip("current", b"current")
        archive = dict(zip=path, prepared=(["1.jpg"], digest), pages=1, details={"manifest": new})
        result, _ = self.verify([Edition(digest, path, ["1.jpg"], new, None)], new, archive, writable=False)
        self.assertIn("notice", result)
        self.assertNotIn("download", result)

    def test_cancellation_after_upload_keeps_the_source_and_retires_the_unpublished_zip(self):
        path, digest = self.zip("original", b"saved")

        def cancel():
            if self.client.data:
                raise RuntimeError("cancelled")

        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            self.store.publish("JM7", path, digest, "book", {}, "", cancel)
        self.assertTrue(path.is_file())
        self.assertIsNone(self.store.record("JM7")[0])
        self.assertFalse(list(self.store.objects("files/")))

    def test_update_conflict_does_not_publish_a_partial_book(self):
        _, old, _ = self.publish("original", b"old", manifest=[["1", ["a"]]])
        first, one = self.zip("first", b"first")
        second, two = self.zip("second", b"second")
        self.client.before_put = lambda: self.store.publish(
            "JM7", second, two, "second", {}, "", self.check, previous=old, manifest=[["1", ["a", "b"]]]
        )
        with self.assertRaises(r2.Conflict):
            self.store.publish(
                "JM7", first, one, "first", {}, "", self.check, previous=old, manifest=[["1", ["a", "c"]]]
            )
        self.assertEqual(set(self.store.record("JM7")[0]["editions"]), {two})
        self.assertEqual(len(list(self.store.objects("files/"))), 1)

    def test_cache_updates_one_record_and_a_complete_refresh_removes_absent_books(self):
        profiles = r2.Connections(self.folder)
        ident, _ = profiles.keep(r2.pack(VALUES))

        def book(key, tag):
            return dict(r2.empty_book(key), etag=tag)

        profiles.cache(ident, {"JM1": book("JM1", "a"), "JM2": book("JM2", "b")}, complete=True)
        profiles.cache(ident, {"JM1": book("JM1", "c")}, complete=False)
        self.assertEqual(set(profiles.cached(ident)), {"JM1", "JM2"})
        profiles.cache(ident, {"JM2": book("JM2", "b")}, complete=True)
        self.assertEqual(set(profiles.cached(ident)), {"JM2"})


class ConnectionFlowTests(unittest.TestCase):
    def setUp(self):
        from jmfolio.ui.r2_ui import Cloud

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.root = Mock()
        self.cloud = Cloud(self.root, self.folder, Mock(), lambda: "", Mock(), Mock(), Mock())
        self.cloud.report = Mock()
        self.cloud.fill = Mock()
        self.cloud.old_passphrase = Mock(return_value=None)

        def synchronous(work, done):
            try:
                value = work()
            except Exception as error:
                done(None, error)
            else:
                done(value, None)

        self.cloud.background = synchronous
        self.identifier = self.cloud.profiles.keep(r2.pack(VALUES))[0]

    def test_remembered_passphrase_stays_with_this_connection_and_is_not_exported(self):
        from jmfolio.ui.r2_ui import Cloud

        raw = r2.pack(VALUES, "demo passphrase")
        identifier, _ = self.cloud.profiles.keep(raw, "demo passphrase")
        saved = self.cloud.profiles.passphrase(identifier)
        with patch("jmfolio.ui.r2_ui.messagebox.askyesno", return_value=False):
            self.cloud.remember(identifier, "demo passphrase")
        self.assertIsNone(saved.read())
        with patch("jmfolio.ui.r2_ui.messagebox.askyesno", return_value=True):
            self.cloud.remember(identifier, "demo passphrase")
        self.assertTrue(saved.file.parent.samefile(self.folder / "Connections"))
        self.assertTrue(saved.key_file.parent.samefile(self.folder / "Connections"))
        self.assertNotIn(b"demo passphrase", saved.file.read_bytes())
        self.cloud.old_passphrase.assert_not_called()
        reopened = Cloud(self.root, self.folder, Mock(), lambda: "", Mock(), Mock(), Mock())
        with patch(
            "jmfolio.ui.r2_ui.legacy_keyring", side_effect=AssertionError("unexpected system credential access")
        ):
            self.assertEqual(reopened.password(raw, identifier, prompt=False), "demo passphrase")
        exported = self.folder / "shared.jmfolio-r2"
        with (
            patch("jmfolio.ui.r2_ui.filedialog.asksaveasfilename", return_value=str(exported)),
            patch("jmfolio.ui.r2_ui.dialogs.ask_text", return_value="export password"),
        ):
            self.cloud.export(identifier)
        self.assertEqual(r2.unpack(exported.read_bytes(), "export password"), r2.credentials(VALUES))
        with self.assertRaises(ValueError):
            r2.unpack(exported.read_bytes(), "demo passphrase")
        with patch("jmfolio.ui.r2_ui.messagebox.askyesno", return_value=True):
            self.cloud.remove(identifier)
        self.assertFalse(saved.file.exists() or saved.key_file.exists())
        self.cloud.old_passphrase.assert_not_called()

    def test_old_passphrase_moves_only_with_consent_and_after_verification(self):
        raw = r2.pack(VALUES, "old passphrase")
        identifier, _ = self.cloud.profiles.keep(raw, "old passphrase")
        with patch("jmfolio.ui.r2_ui.messagebox.askyesno", return_value=False):
            self.cloud.move_old_passphrase(identifier)
        self.cloud.old_passphrase.assert_not_called()
        self.cloud.old_passphrase.return_value = "wrong password"
        with patch("jmfolio.ui.r2_ui.messagebox.askyesno", return_value=True):
            self.cloud.move_old_passphrase(identifier)
            self.cloud.old_passphrase.assert_called_once_with(identifier)
            self.cloud.old_passphrase.return_value = "old passphrase"
            self.cloud.move_old_passphrase(identifier)
        self.assertEqual(self.cloud.profiles.passphrase(identifier).read(), b"old passphrase")
        self.cloud.old_passphrase.assert_called_with(identifier, remove=True)

    def test_reopen_displays_cached_books_offline_and_delete_releases_binding(self):
        from jmfolio.ui.r2_ui import Cloud

        store = Mock()
        doc = r2.empty_book("JM7")
        store.probe.return_value = True
        store.catalog.return_value = {"JM7": doc}
        with patch("jmfolio.ui.r2_ui.Store", return_value=store):
            self.cloud.connect(self.identifier)
        reopened = Cloud(self.root, self.folder, Mock(), lambda: "", Mock(), Mock(), Mock())
        self.assertEqual(reopened.identifier, self.identifier)
        self.assertEqual(reopened.books, {"JM7": doc})
        self.assertFalse(reopened.verified)
        with patch("jmfolio.ui.r2_ui.messagebox.askyesno", return_value=True):
            self.cloud.remove(self.identifier)
        self.assertFalse(self.cloud.identifier)
        self.assertFalse(self.cloud.books)
        self.assertFalse(self.cloud.profiles.path(self.identifier).exists())
        self.assertTrue((self.folder / "settings.json").is_file())

    def test_online_reading_without_an_r2_connection_goes_straight_to_jm(self):
        found, jm, failed = Mock(), Mock(), Mock()
        self.assertFalse(self.cloud.identifier)
        self.cloud.resolve_online("JM7", found, jm, failed, lambda: True)
        jm.assert_called_once_with()
        found.assert_not_called()
        failed.assert_not_called()

    def test_online_reading_uses_r2_then_confirmed_absence_uses_jm(self):
        found, jm, failed = Mock(), Mock(), Mock()
        store = Mock()
        doc = r2.empty_book("JM7")
        doc["editions"]["0" * 64] = {"name": "test", "object": "1" * 32, "size": 123}
        self.cloud.active(self.identifier, store, False, {})
        store.record.return_value = (doc, '"1"')
        self.cloud.resolve_online("JM7", found, jm, failed, lambda: True)
        found.assert_called_once_with(doc)
        jm.assert_not_called()
        store.record.side_effect = OSError("offline")
        self.cloud.resolve_online("JM7", found, jm, failed, lambda: True)
        self.assertEqual(failed.call_count, 1)
        self.assertIn("JM7", self.cloud.books)
        jm.assert_not_called()
        store.record.side_effect = None
        store.record.return_value = (None, None)
        self.cloud.resolve_online("JM7", found, jm, failed, lambda: True)
        jm.assert_called_once()
        self.assertNotIn("JM7", self.cloud.books)

    def test_testing_or_failing_another_profile_keeps_the_active_connection(self):
        first = Mock()
        first.probe.return_value = False
        first.catalog.return_value = {}
        other_id = self.cloud.profiles.keep(r2.pack(dict(VALUES, name="朋友")))[0]
        with patch("jmfolio.ui.r2_ui.Store", return_value=first):
            self.cloud.connect(self.identifier)
            self.cloud.connect(other_id, test=True)
        self.assertFalse(self.cloud.writable)
        self.assertEqual(self.cloud.identifier, self.identifier)
        with patch("jmfolio.ui.r2_ui.Store", side_effect=OSError("offline")):
            self.cloud.connect(other_id)
        self.assertEqual(self.cloud.identifier, self.identifier)
        self.assertIn(other_id, self.cloud.profiles.saved())


class ConnectionTaskTests(unittest.TestCase):
    def setUp(self):
        from jmfolio.library.library_store import write_settings
        from jmfolio.ui.r2_ui import Cloud

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        profiles = r2.Connections(self.folder)
        self.identifier, _ = profiles.keep(r2.pack(VALUES))
        profiles.cache(self.identifier, {"JM7": r2.empty_book("JM7")}, complete=True)
        write_settings(self.folder, {"r2_connection": self.identifier})
        self.ui = Application()
        self.ui.root = Mock()
        self.ui.task_summary = Mock()
        self.ui.task_list = Mock()
        self.ui.help_text.library_check_reason = lambda: ""
        self.ui.import_running = False
        self.ui.switch_pending = False
        self.ui.selection.update_download_panel = Mock()
        self.tasks = self.ui.tasks = Tasks(self.ui)
        self.cloud = self.ui.cloud = Cloud(
            self.ui.root,
            self.folder,
            Mock(),
            self.ui.progress.cloud_busy_reason,
            Mock(),
            self.tasks.track_connection,
            Mock(),
        )
        self.cloud.report = Mock()
        self.jobs = []
        self.cloud.background = lambda work, done: self.jobs.append((work, done))
        store = r2.Store(VALUES, Objects())
        for key in ("JM1", "JM2"):
            store.client.put_object(
                Bucket=store.bucket,
                Key=store.prefix + "books/" + key + ".json",
                Body=r2.encoded(r2.empty_book(key)),
            )
        factory = patch("jmfolio.ui.r2_ui.Store", return_value=store)
        self.store = factory.start().return_value
        self.addCleanup(factory.stop)

    def test_startup_shows_one_task_with_progress_and_commits_the_completed_catalog(self):
        self.cloud.restore()
        (task,) = self.tasks.rows.values()
        self.assertEqual((task_operation(task), task_item(task)), ("Refresh R2 catalog", VALUES["name"]))
        self.assertEqual(self.ui.progress.task_status(task), "Testing the R2 connection…")
        self.assertIn(task["operation"], self.ui.task_summary.set.call_args.args[0])
        self.assertFalse(self.tasks.busy())  # Applying this task's result must not wait on itself.
        self.cloud.connect(self.identifier)
        self.cloud.disconnect()
        self.cloud.remove(self.identifier)
        self.assertEqual(self.cloud.view_task.call_count, 3)
        self.cloud.view_task.assert_called_with(task)
        work, done = self.jobs.pop()
        value = work()
        self.assertFalse(self.jobs)
        self.assertIn("2 records checked", self.ui.progress.task_status(task))
        self.cloud.window, self.cloud.listing, self.cloud.note, self.cloud.fill = Mock(), Mock(), Mock(), Mock()
        self.ui.progress.show_tasks()
        self.cloud.listing.set.assert_called_with(self.identifier, "state", task["report"])
        self.cloud.note.set.assert_called_with(task["report"])
        self.assertEqual(set(self.cloud.books), {"JM7"})
        done(value, None)
        self.assertEqual(task["state"], "done")
        self.assertIn("2 cloud books", self.ui.progress.task_status(task))
        self.assertTrue(self.cloud.verified)
        self.assertEqual(set(self.cloud.profiles.cached(self.identifier)), {"JM1", "JM2"})
        self.assertFalse(self.cloud.pending)

    def test_cancel_ignores_a_late_result_and_failed_retry_stays_actionable(self):
        self.cloud.restore()
        task = self.cloud.task
        work, done = self.jobs.pop()
        value = work()
        dict(self.ui.progress.task_choices(task))["Cancel"]()
        self.assertEqual(self.ui.progress.task_status(task), "Canceling…")
        done(value, None)
        self.assertEqual(task["state"], "cancelled")
        self.assertEqual(set(self.cloud.books), {"JM7"})
        self.assertEqual(set(self.cloud.profiles.cached(self.identifier)), {"JM7"})
        dict(self.ui.progress.task_choices(task))["Try again"]()
        _, done = self.jobs.pop()
        done(None, OSError("offline"))
        self.assertEqual(self.ui.progress.task_status(task), "Failed · offline")
        self.tasks.retry(task)
        work, done = self.jobs.pop()
        done(work(), None)
        self.assertEqual(list(self.tasks.rows.values()), [task])
        self.assertEqual(task["state"], "done")

    def test_an_in_flight_refresh_cannot_replace_a_newer_catalog(self):
        self.cloud.restore()
        work, done = self.jobs.pop()
        result = work()
        self.cloud.updated("JM8", r2.empty_book("JM8"))
        done(result, None)
        self.assertEqual(self.cloud.task["state"], "failed")
        self.assertIn("library changed", self.cloud.task["report"])
        self.assertEqual(set(self.cloud.books), {"JM7", "JM8"})
        self.assertEqual(self.cloud.profiles.cached(self.identifier), self.cloud.books)

    def test_waiting_refresh_can_be_cancelled_and_resumed_without_a_duplicate_worker(self):
        self.ui.import_running = True
        self.cloud.restore()
        task = self.cloud.task
        self.assertEqual((task["state"], task["report"]), ("waiting", "Waiting · Importing…"))
        old_poll = self.ui.root.after.call_args.args[1]
        self.tasks.cancel(task)
        self.tasks.retry(task)
        new_poll = self.ui.root.after.call_args.args[1]
        self.ui.import_running = False
        old_poll()
        self.assertFalse(self.jobs)
        new_poll()
        self.assertEqual(len(self.jobs), 1)

    def test_locked_startup_offers_an_interactive_retry_and_test_does_not_refresh(self):
        self.cloud.identifier, _ = self.cloud.profiles.keep(r2.pack(VALUES, "passphrase"), "passphrase")
        with patch("jmfolio.ui.r2_ui.dialogs.ask_text", return_value="passphrase") as prompt:
            self.cloud.restore()
            task = self.cloud.task
            self.assertEqual(task["state"], "failed")
            self.assertIn("unlock", task["report"])
            prompt.assert_not_called()
            self.tasks.retry(task)
            prompt.assert_called_once()
            work, done = self.jobs.pop()
            done(work(), None)
        self.cloud.connect(self.identifier, test=True)
        work, done = self.jobs.pop()
        with patch.object(self.store, "catalog", side_effect=AssertionError("unexpected catalog refresh")):
            done(work(), None)
        self.assertNotEqual(self.cloud.identifier, self.identifier)
        self.assertEqual(self.cloud.task["operation"], "Test R2 connection")
        self.assertEqual(self.cloud.task["report"], "Read and write access")
