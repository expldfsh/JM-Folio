"""Offline routing, guest isolation and independent media failover."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from jmfolio.desktop.route_panel import check_services
from jmfolio.jm import jm_source as jm
from jmfolio.jm.routes import MAX_ROUTES, Routes, service_hosts

HOSTS = ("one.invalid", "two.invalid", "three.invalid")


class RouteTests(unittest.TestCase):
    def test_candidates_are_bounded_deduplicated_hosts_only(self):
        bad = [None, "", "bad", ".abc", "127.0.0.1", "localhost", "host.local", "one.invalid/path",
               "one.invalid:80", "a@b.invalid", "b.invalid?", "http://x.invalid", "bad.invalid\n"]
        self.assertEqual(service_hosts(bad, [HOSTS[1].upper()], HOSTS), (HOSTS[1], HOSTS[0], HOSTS[2]))
        self.assertEqual(len(service_hosts([f"{n}.invalid" for n in range(99)])), MAX_ROUTES)

    def test_preferences_cannot_add_a_host_and_previous_success_skips_extra_tests(self):
        routes = Routes()
        probe = Mock(return_value="reply")
        routes.check(HOSTS, probe, preferred="outside.invalid", last=HOSTS[2])
        probe.assert_called_once_with(HOSTS[2])
        self.assertEqual([r.ms is None for r in routes.results], [True, True, False])
        probe.reset_mock()
        routes.check(HOSTS, probe, preferred=HOSTS[1], last=HOSTS[2])
        probe.assert_called_once_with(HOSTS[1])

    def test_slow_preference_times_out_and_fastest_available_route_wins(self):
        # A deterministic per-worker clock avoids timing assumptions on busy CI runners.
        clock = threading.local()
        def probe(host):
            if host == HOSTS[0]:
                raise TimeoutError()
            clock.now = getattr(clock, "now", 0) + (0.15 if host == HOSTS[1] else 0.02)
            return host

        routes = Routes()
        with patch("jmfolio.jm.routes.time.monotonic", side_effect=lambda: getattr(clock, "now", 0)):
            result, response = routes.check(HOSTS, probe, preferred=HOSTS[0])
        routes.activate(result.host)
        self.assertEqual(result.ms, 20)
        self.assertEqual(response, HOSTS[2])
        self.assertEqual(routes.order, HOSTS[::-1])
        self.assertEqual(routes.results[0].error, "timeout")

    def test_retest_never_replaces_an_active_route_and_stopping_skips_queued_tests(self):
        routes = Routes()
        routes.activate(HOSTS[1])
        probe = Mock(side_effect=OSError)
        self.assertIsNone(routes.check(HOSTS, probe, last=HOSTS[1], full=True))
        self.assertEqual(probe.call_count, len(HOSTS))
        self.assertEqual({r.error for r in routes.results}, {"failed"})
        self.assertEqual(routes.service, HOSTS[1])
        stopped = threading.Event()
        stopped.set()
        probe.reset_mock()
        routes.check(HOSTS, probe, full=True, stopped=stopped)
        probe.assert_not_called()

    def test_new_directory_routes_only_needed_after_known_server_fails(self):
        routes = Routes()
        discover = Mock(return_value=HOSTS)
        probe = Mock(side_effect=[True, TimeoutError(), True, True])
        routes.check(HOSTS[:1], probe, last=HOSTS[0], discover=discover)
        discover.assert_not_called()
        answer, _ = routes.check(HOSTS[:1], probe, last=HOSTS[0], discover=discover)
        discover.assert_called_once()
        self.assertIn(answer.host, HOSTS[1:])
        self.assertEqual(probe.call_count, 4)


class DiagnosticTests(unittest.TestCase):
    def test_image_test_stays_inside_library_even_on_failure(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "library" / "temporary"
            folder.mkdir(parents=True)
            source = Mock()

            def fail(number, target):
                self.assertEqual(number, "123")
                self.assertEqual(target.parent, folder)
                (target / "partial.png").write_bytes(b"partial")
                raise OSError("interrupted")

            source.test_images.side_effect = fail
            result = check_services(source, "JM123", folder, threading.Event(), retest=True)
            self.assertIsInstance(result["pages error"], OSError)
            self.assertFalse(list(folder.iterdir()))
            source.test_routes.assert_called_once()
            source.test_catalog.assert_called_once()
            self.assertNotIn("catalog error", result)

    def test_no_selection_skips_files_and_disconnect_stops_later_requests(self):
        stopped = threading.Event()
        source = Mock()
        check_services(source, None, None, stopped, retest=False)
        source.test_images.assert_not_called()
        source.test_routes.assert_not_called()
        source.test_catalog.assert_called_once()
        source.test_routes.side_effect = lambda event: event.set()
        self.assertEqual(check_services(source, "JM123", None, stopped, retest=True), {})
        source.test_images.assert_not_called()
        source.test_catalog.assert_called_once()


class ClientTests(unittest.TestCase):
    def test_disconnecting_during_directory_request_stops_remaining_requests(self):
        stopped = threading.Event()
        directory = Mock()
        directory.req_api_domain_server.side_effect = lambda url: stopped.set()
        with patch.multiple(jm.jmcomic.JmModuleConfig, DOMAIN_API_UPDATED_LIST=None,
                            FLAG_API_CLIENT_AUTO_UPDATE_DOMAIN=True, API_URL_DOMAIN_SERVER_LIST=HOSTS), \
                patch.object(jm, "_guest_client", return_value=directory), \
                patch.object(jm, "_probe", side_effect=AssertionError) as probe:
            with self.assertRaises(jm.Cancelled):
                jm.Source().connect(stopped=stopped)
        directory.req_api_domain_server.assert_called_once_with(HOSTS[0])
        probe.assert_not_called()

    def test_disconnect_during_a_request_prevents_the_next_retry(self):
        source = jm.Source()
        source.routes.activate(HOSTS[0])
        source.routes.stopped = stopped = threading.Event()
        client = source.fresh().client()

        def stop(*args, **kwargs):
            stopped.set()
            raise OSError("offline")

        with patch.object(client.postman, "get", side_effect=stop) as get:
            with self.assertRaises(jm.Cancelled):
                client.get("/setting")
        get.assert_called_once()

    def test_service_failover_tracks_actual_host_and_keeps_original_image_choice(self):
        source = jm.Source()
        source.routes.order = HOSTS
        source.routes.service = HOSTS[0]
        source.routes.image = "cdn.invalid"
        client = source.client()
        seen = []

        def get(url, **kwargs):
            seen.append(urlsplit(url).hostname)
            if seen[-1] == HOSTS[0]:
                raise OSError("offline")
            return SimpleNamespace(url=url, request=SimpleNamespace(url=url), status_code=200, text='{"code":200}')

        with patch.object(client.postman, "get", side_effect=get):
            client.get("/setting")
            client.get("/setting")
        self.assertEqual(seen, [HOSTS[0], HOSTS[1], HOSTS[1]])
        self.assertEqual(source.routes.service, HOSTS[1])
        self.assertEqual(source.routes.image, "cdn.invalid")
        self.assertEqual(source.fresh().client().get_domain_list()[0], HOSTS[1])

    def test_offline_host_listing_does_not_build_a_client_or_contact_a_directory(self):
        with patch.object(jm, "_guest_client", side_effect=AssertionError), \
                patch.object(jm.jmcomic.JmModuleConfig, "DOMAIN_API_UPDATED_LIST", [HOSTS[1]]):
            self.assertIn(HOSTS[1], jm.route_hosts())

    def test_probe_has_no_login_no_redirect_no_retry_and_rejects_invalid_responses(self):
        client = jm._guest_client(HOSTS[0])
        self.assertFalse(client.get_meta_data("cookies"))
        self.assertFalse(client.get_meta_data("allow_redirects"))
        self.assertEqual(client.retry_times, 0)
        with patch.object(jm, "_guest_client", return_value=client), patch.object(client, "req_api") as req:
            req.return_value.model_data.jm3_version = "not settings"
            with self.assertRaises(jm.Unreachable):
                jm._probe(HOSTS[0])
            req.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                jm._probe(HOSTS[0])

    def test_all_failed_results_remain_available_for_diagnosis(self):
        source = jm.Source()
        with patch.object(jm, "route_hosts", return_value=HOSTS), patch.object(jm, "_probe", side_effect=OSError):
            with self.assertRaises(jm.Unreachable):
                source.connect()
        self.assertEqual(len(source.routes.results), 3)
        self.assertFalse(source.routes.service)
        self.assertFalse(source.user)

    def test_login_and_logout_inherit_service_but_not_account_credentials(self):
        guest = jm.Source()
        guest.routes.activate(HOSTS[1])
        guest._guest_cookies = {"guest": "1"}
        signed = guest.fresh()
        signed.restore_session({"username": "user", "cookies": {"AVS": "signed"}})
        client = signed.client()
        self.assertEqual(client.get_meta_data("cookies"), {"AVS": "signed"})
        self.assertEqual(client.get_domain_list(), [HOSTS[1]])
        self.assertEqual(guest.client().get_meta_data("cookies"), {"guest": "1"})
        signed.logout()
        self.assertEqual(signed.client().get_meta_data("cookies"), {"guest": "1"})

    def test_real_component_rotates_media_separately_and_does_not_send_login(self):
        source = jm.Source()
        source.routes.activate(HOSTS[0])
        source.restore_session({"username": "user", "cookies": {"AVS": "signed"}})
        client = source.client()
        calls = []

        def get(url, **options):
            calls.append(urlsplit(url).hostname)
            self.assertEqual(options["cookies"], {})
            if calls[-1] == HOSTS[1]:
                raise OSError("offline")
            return SimpleNamespace(content=b"page", status_code=200, url=url, request=SimpleNamespace(url=url))

        with patch.object(jm.jmcomic.JmModuleConfig, "DOMAIN_IMAGE_LIST", list(HOSTS[1:])), \
                patch.object(client.postman, "get", side_effect=get):
            client.get_jm_image("https://two.invalid/media/photos/1/1.jpg")
            client.get_jm_image("https://two.invalid/media/photos/1/2.jpg")
        self.assertEqual(calls, [HOSTS[1], HOSTS[2], HOSTS[2]])
        self.assertEqual(source.routes.image, HOSTS[2])
        self.assertEqual(source.routes.service, HOSTS[0])
        self.assertIsNotNone(source.routes.image_ms)
        self.assertEqual(client.get_meta_data("cookies"), {"AVS": "signed"})
