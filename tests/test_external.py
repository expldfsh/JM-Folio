import os
import sys
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from jmfolio import external, i18n
from jmfolio.app_paths import RELEASES_URL
from jmfolio.desktop import links
from jmfolio.desktop.files import Files
from jmfolio.desktop.footer import Footer


class SystemEnvironmentTests(unittest.TestCase):
    def test_linux_child_gets_the_original_loader_path_without_changing_jmfolio(self):
        environment = {
            "LD_LIBRARY_PATH": "/opt/JMFolio/_internal:/opt/lib:/usr/local/lib",
            "LD_LIBRARY_PATH_ORIG": "/opt/lib:/usr/local/lib",
            "DISPLAY": ":1",
        }
        with (
            patch.object(external, "FROZEN", True),
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, environment, clear=True),
        ):
            child = external.system_environment()
            self.assertEqual(child, {"LD_LIBRARY_PATH": "/opt/lib:/usr/local/lib", "DISPLAY": ":1"})
            self.assertEqual(dict(os.environ), environment)

    def test_without_an_original_path_the_linux_child_uses_system_defaults(self):
        with (
            patch.object(external, "FROZEN", True),
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, LD_LIBRARY_PATH="/opt/JMFolio/_internal", clear=True),
        ):
            self.assertNotIn("LD_LIBRARY_PATH", external.system_environment())
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], "/opt/JMFolio/_internal")

    def test_source_runs_and_other_platforms_inherit_the_environment(self):
        for platform, frozen in (("linux", False), ("win32", True), ("darwin", True)):
            with (
                self.subTest(platform=platform),
                patch.object(external, "FROZEN", frozen),
                patch.object(sys, "platform", platform),
            ):
                self.assertIsNone(external.system_environment())

    def test_revealing_a_file_also_starts_the_system_folder_opener_with_a_clean_path(self):
        with (
            patch.object(external, "FROZEN", True),
            patch.object(sys, "platform", "linux"),
            patch("jmfolio.desktop.files.os") as file_os,
            patch.dict(os.environ, LD_LIBRARY_PATH="/app/_internal", clear=True),
            patch("subprocess.Popen") as launch,
        ):
            file_os.name = "posix"
            Files(Mock()).reveal(Path("library folder") / "test.zip")
            launch.assert_called_once_with(["xdg-open", "library folder"], env={})


class BrowserTests(unittest.TestCase):
    def test_releases_button_still_works_after_an_update_check_fails(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        root.withdraw()
        self.addCleanup(root.destroy)
        app = Mock(root=root, updates=dict(window=None, busy=True, progress=None, ready=None))
        app.session.jm_component_text.return_value = "JM"
        footer = Footer(app)
        with (
            patch("jmfolio.desktop.footer.updater.why_not_updatable", return_value=""),
            patch("jmfolio.desktop.footer.read_settings", return_value={}),
            patch("jmfolio.desktop.footer.open_web_page") as open_page,
        ):
            footer.open_updates()
            app.updates.update(busy=False, error="untrusted issuer")
            footer.show_update_state()
            self.assertIn("untrusted issuer", app.updates["text"].get())
            row = app.updates["check"].master
            [button] = [w for w in row.winfo_children() if w.cget("text") == i18n.tr("Releases page")]
            button.invoke()
            open_page.assert_called_once_with(root, RELEASES_URL)

    def test_releases_use_the_desktop_opener_with_system_libraries(self):
        app = Mock()
        with (
            patch.object(external, "FROZEN", True),
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, LD_LIBRARY_PATH="/app/_internal:/usr/lib", LD_LIBRARY_PATH_ORIG="/usr/lib"),
            patch("jmfolio.desktop.footer.updater.why_not_updatable", return_value="Manual update"),
            patch("tkinter.messagebox.askyesno", return_value=True),
            patch("webbrowser.open") as browser,
            patch("subprocess.Popen") as launch,
        ):
            Footer(app).open_updates()
            browser.assert_not_called()
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0], ["xdg-open", RELEASES_URL])
            self.assertEqual(launch.call_args.kwargs["env"]["LD_LIBRARY_PATH"], "/usr/lib")
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], "/app/_internal:/usr/lib")

    def test_missing_xdg_open_tries_gio_and_a_failed_launcher_shows_the_address(self):
        root, child = Mock(), Mock()
        child.poll.side_effect = [None, 1]
        with (
            patch.object(links, "system_environment", return_value={}),
            patch("subprocess.Popen", side_effect=[FileNotFoundError(), child]) as launch,
            patch("tkinter.messagebox.showerror") as failed,
        ):
            self.assertTrue(links.open_web_page(root, RELEASES_URL))
            self.assertEqual(launch.call_args.args[0], ["gio", "open", RELEASES_URL])
            root.after.call_args.args[1]()
            failed.assert_not_called()
            root.after.call_args.args[1]()
            self.assertIn(RELEASES_URL, failed.call_args.args[1])

    def test_source_uses_the_platform_browser_and_reports_a_missing_handler(self):
        with (
            patch.object(external, "FROZEN", False),
            patch("webbrowser.open", return_value=False) as browser,
            patch("tkinter.messagebox.showerror") as failed,
        ):
            self.assertFalse(links.open_web_page(Mock(), RELEASES_URL))
            browser.assert_called_once_with(RELEASES_URL)
            self.assertIn(RELEASES_URL, failed.call_args.args[1])
