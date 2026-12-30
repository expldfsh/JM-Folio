import base64
import hashlib
import json
import os
import ssl
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from Crypto.PublicKey import ECC

from jmfolio.updates import updater

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_update_manifest  # noqa: E402

KEY = ECC.generate(curve="Ed25519")
SEED = base64.b64encode(KEY.seed).decode()
PUBLIC = base64.b64encode(KEY.public_key().export_key(format="raw")).decode()


def program_zip(path, marker=b"new"):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("JMFolio/JMFolio.exe", marker)
        archive.writestr("JMFolio/_internal/base_library.zip", b"lib")
        archive.writestr("JMFolio/licenses/THIRD-PARTY-NOTICES.txt", b"notices")
    return path


class VersionTests(unittest.TestCase):
    def test_a_shared_applications_directory_is_never_used_for_updates_or_components(self):
        from jmfolio import app_paths
        from jmfolio.updates import components
        with patch.object(app_paths, "pointer_file", return_value=None):
            self.assertIsNone(updater.pending())
            self.assertEqual(components.installed(), [])
            with self.assertRaises(PermissionError):
                updater.update_dir()
            with self.assertRaises(PermissionError):
                components.base()
            # A manually supplied test directory is still allowed.
            self.assertEqual(updater.update_dir(Path("chosen")), Path("chosen") / updater.UPDATE_DIR)
            updater.discard()
            updater.mark_started()

    def test_versions_compare_by_number(self):
        self.assertEqual(updater.parse_version("1.10.2"), (1, 10, 2))
        self.assertEqual(updater.parse_version("1.2.0-dev.abc1234"), (1, 2, 0))
        self.assertTrue(updater.newer("1.10.0", "1.9.9"))
        self.assertFalse(updater.newer("1.2.0", "1.2.0"))
        self.assertFalse(updater.newer("garbage", "1.0.0"))


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.release = self.root / "release"
        self.release.mkdir()
        self.program = self.root / "program"
        self.program.mkdir()
        environment = patch.dict(os.environ, {"JMFOLIO_UPDATE_URL": (self.release / "update.json").as_uri(),
                                              "JMFOLIO_UPDATE_KEY": PUBLIC})
        environment.start()
        self.addCleanup(environment.stop)
        system = patch.object(updater, "platform_key", return_value="windows-x64")
        system.start()
        self.addCleanup(system.stop)

    def publish(self, version="9.9.9", sign_with=SEED, data=None, **package):
        path = program_zip(self.release / f"JMFolio-{version}-windows-x64.zip")
        entry = {"file": path.name, "url": path.as_uri(), "size": path.stat().st_size,
                 "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), **package}
        data = data or json.dumps({"format": 1, "version": version, "packages": {"windows-x64": entry}}).encode()
        (self.release / "update.json").write_bytes(data)
        (self.release / "update.json.sig").write_bytes(updater.sign(data, sign_with))
        return entry

    def publish_component(self, version="9.1.0", interface=None, sha256=None):
        interface = updater.components.INTERFACE if interface is None else interface
        path = self.release / f"jm-component-{version}.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("jm_source.py", f"INTERFACE = {interface}\nMISSING = ''\ndef version():\n    import jmcomic\n"
                                             "    return jmcomic.__version__\ndef new_control():\n    return object()\n")
            archive.writestr("jmcomic/__init__.py", f"__version__ = {version!r}\n")
        entry = {"version": version, "interface": interface, "file": path.name, "url": path.as_uri(),
                 "size": path.stat().st_size, "sha256": sha256 or hashlib.sha256(path.read_bytes()).hexdigest()}
        data = json.dumps({"format": 1, "version": updater.VERSION, "packages": {}, "components": {"jm": entry}}).encode()
        (self.release / "update.json").write_bytes(data)
        (self.release / "update.json.sig").write_bytes(updater.sign(data, SEED))
        return entry

    def test_packaged_updates_use_the_shipped_url_and_key(self):
        with patch.object(updater, "FROZEN", True):
            self.assertEqual(updater.manifest_url(), updater.MANIFEST_URL)
            self.assertEqual(updater.public_key(), updater.PUBLIC_KEY)

    def test_linux_package_verifies_https_even_when_openssl_finds_no_system_roots(self):
        url = "https://example.invalid/update.zip"
        entry = self.publish(url=url)
        responses = [BytesIO((self.release / name).read_bytes())
                     for name in ("update.json", "update.json.sig", entry["file"])]

        def empty_store():
            return ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

        with (
            patch.object(updater, "FROZEN", True),
            patch.object(sys, "platform", "linux"),
            patch.dict(os.environ, SSL_CERT_FILE="", SSL_CERT_DIR=""),
            patch("ssl.create_default_context", side_effect=empty_store),
            patch("urllib.request.urlopen", side_effect=responses) as get,
        ):
            manifest = updater.check_list(key=PUBLIC)
            updater.download(updater.check(manifest=manifest), folder=self.program)
        self.assertEqual([call.args[0].full_url for call in get.call_args_list],
                         [updater.MANIFEST_URL, updater.MANIFEST_URL + ".sig", url])
        for call in get.call_args_list:
            context = call.kwargs.get("context")
            self.assertIsNotNone(context)
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertGreater(context.cert_store_stats()["x509_ca"], 0)

    def test_explicit_linux_trust_store_is_respected_and_rejected_certificates_stop_the_check(self):
        for variable in ("SSL_CERT_FILE", "SSL_CERT_DIR"):
            error = urllib.error.URLError(ssl.SSLCertVerificationError("untrusted issuer"))
            with (
                self.subTest(variable=variable),
                patch.object(updater, "FROZEN", True),
                patch.object(sys, "platform", "linux"),
                patch.dict(os.environ, {variable: "/custom/trust"}),
                patch("urllib.request.urlopen", side_effect=error) as get,
            ):
                with self.assertRaises(updater.UpdateError) as caught:
                    updater.check_list()
                get.assert_called_once()
                self.assertIsNone(get.call_args.kwargs.get("context"))
                self.assertIs(caught.exception.__cause__, error)
                self.assertIn("untrusted issuer", str(caught.exception))
                self.assertIn("CA", str(caught.exception))

    def test_certificate_error_during_download_leaves_no_partial_file_or_pending_update(self):
        entry = self.publish(url="https://example.invalid/update.zip")
        found = updater.check()
        error = ssl.SSLCertVerificationError("expired certificate")
        with patch("urllib.request.urlopen", side_effect=error) as get:
            with self.assertRaisesRegex(updater.UpdateError, "expired certificate"):
                updater.download(found, folder=self.program)
            get.assert_called_once()
            self.assertEqual(get.call_args.args[0].full_url, entry["url"])
        self.assertEqual(list(updater.update_dir(self.program).iterdir()), [])

    def test_a_newer_jm_component_is_offered_without_a_new_jmfolio(self):
        self.publish_component()
        manifest = updater.check_list()
        self.assertIsNone(updater.check(manifest=manifest))
        entry = updater.component_update(manifest, "2.7.12", self.program)
        self.assertEqual(entry["version"], "9.1.0")
        folder = updater.download_component(entry, self.program)
        self.assertEqual(folder, self.program / "components" / "jm" / "9.1.0")
        self.assertTrue((folder / "jm_source.py").is_file() and (folder / "jmcomic" / "__init__.py").is_file())
        self.assertEqual(list((self.program / ".update").iterdir()), [])

    def test_jm_components_that_do_not_fit_are_not_offered(self):
        for interface in (updater.components.INTERFACE - 1, updater.components.INTERFACE + 1):
            self.publish_component(interface=interface)
            self.assertIsNone(updater.component_update(updater.check_list(), "2.7.12", self.program))
        self.publish_component(version="2.7.12")
        self.assertIsNone(updater.component_update(updater.check_list(), "2.7.12", self.program))
        # A version that did not load here before.
        self.publish_component()
        (self.program / "components" / "jm" / "9.1.0.broken").mkdir(parents=True)
        self.assertIsNone(updater.component_update(updater.check_list(), "2.7.12", self.program))

    def test_a_jm_component_that_differs_from_the_list_is_not_installed(self):
        self.publish_component(sha256="0" * 64)
        entry = updater.component_update(updater.check_list(), "2.7.12", self.program)
        with self.assertRaises(updater.UpdateError):
            updater.download_component(entry, self.program)
        self.assertFalse((self.program / "components").exists())
        self.assertEqual(list((self.program / ".update").iterdir()), [])

    def test_a_signed_newer_version_is_offered(self):
        entry = self.publish()
        found = updater.check()
        self.assertEqual((found["version"], found["package"]), ("9.9.9", entry))

    def test_the_current_version_is_not_offered(self):
        self.publish(version=updater.VERSION)
        self.assertIsNone(updater.check())

    def test_a_list_signed_with_another_key_is_refused(self):
        other = base64.b64encode(ECC.generate(curve="Ed25519").seed).decode()
        self.publish(sign_with=other)
        with self.assertRaises(updater.UpdateError):
            updater.check()

    def test_a_changed_list_is_refused(self):
        self.publish()
        data = (self.release / "update.json").read_bytes().replace(b"9.9.9", b"9.9.8")
        (self.release / "update.json").write_bytes(data)
        with self.assertRaises(updater.UpdateError):
            updater.check()

    def test_a_list_in_an_unknown_format_is_refused(self):
        self.publish(data=json.dumps({"format": 2, "version": "9.9.9", "packages": {}}).encode())
        with self.assertRaises(updater.UpdateError):
            updater.check()

    def test_download_checks_size_and_hash_then_marks_the_update_pending(self):
        self.publish()
        note = updater.download(updater.check(), folder=self.program)
        self.assertEqual(updater.pending(self.program), note)
        new = updater.stage(note, self.program)
        self.assertEqual((new / "JMFolio.exe").read_bytes(), b"new")
        self.assertTrue((new / "_internal" / "base_library.zip").is_file())

    def test_a_package_that_differs_from_the_list_is_not_kept(self):
        self.publish(sha256="0" * 64)
        with self.assertRaises(updater.UpdateError):
            updater.download(updater.check(), folder=self.program)
        self.assertIsNone(updater.pending(self.program))
        self.assertEqual([p.name for p in (self.program / ".update").iterdir()], [])

    def test_a_package_reaching_outside_its_folder_is_not_unpacked(self):
        entry = self.publish()
        path = self.release / entry["file"]
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("JMFolio/../../escape.txt", b"x")
        entry.update(size=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        note = updater.download({"version": "9.9.9", "package": entry}, folder=self.program)
        with self.assertRaises(updater.UpdateError):
            updater.stage(note, self.program)
        self.assertFalse((self.root / "escape.txt").exists())

    def test_helpers_hold_no_paths_and_swap_only_program_files(self):
        self.publish()
        note = updater.download(updater.check(), folder=self.program)
        script = updater.helper_script(note, 1234, self.program)
        text = script.read_bytes()
        self.assertTrue(text.startswith(b"@echo off\r\n") and b"\n" not in text.replace(b"\r\n", b""))
        self.assertNotIn(str(self.program).encode(), text)
        self.assertIn(b"for %%F in (JMFolio.exe _internal licenses)", text)
        for system in ("linux-x64", "macos-arm64"):
            script = updater.helper_script({**note, "platform": system}, 1234, self.program)
            text = script.read_text(encoding="utf-8")
            self.assertIn("kill -0 1234", text)
            self.assertNotIn(str(self.program), text)
        self.assertIn("ditto -x -k", text)

    def test_linux_update_helper_uses_system_shell_libraries_then_starts_a_fresh_bundle(self):
        note = {"platform": "linux-x64", "file": "JMFolio.tar.gz"}
        updater.update_dir(self.program).mkdir()
        with (
            patch.object(sys, "platform", "linux"),
            patch("jmfolio.external.FROZEN", True),
            patch.dict(os.environ, LD_LIBRARY_PATH="/app/_internal:/custom", LD_LIBRARY_PATH_ORIG="/custom"),
            patch.object(updater, "stage"),
            patch("subprocess.Popen") as launch,
        ):
            updater.install_after_exit(note, pid=1234, folder=self.program)
            self.assertEqual(launch.call_args.args[0], ["/bin/sh", str(self.program / ".update" / "apply.sh")])
            env = launch.call_args.kwargs["env"]
            self.assertEqual(env["LD_LIBRARY_PATH"], "/custom")
            self.assertEqual(env["PYINSTALLER_RESET_ENVIRONMENT"], "1")
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], "/app/_internal:/custom")

    def test_the_release_list_covers_every_system(self):
        folder = self.root / "packages"
        folder.mkdir()
        for name in ("JMFolio-1.2.0-windows-x64.zip", "JMFolio-1.2.0-windows-x64-setup.exe",
                     "JMFolio-1.2.0-macos-arm64.zip", "JMFolio-1.2.0-macos-arm64.dmg",
                     "JMFolio-1.2.0-macos-x86_64.zip", "JMFolio-1.2.0-linux-x64.tar.gz"):
            (folder / name).write_bytes(name.encode())
        listed = make_update_manifest.manifest(folder, "1.2.0", "https://example.invalid/v1.2.0/")
        self.assertEqual(sorted(listed["packages"]), ["linux-x64", "macos-arm64", "macos-x86_64", "windows-x64"])
        self.assertEqual(listed["packages"]["windows-x64"]["url"], "https://example.invalid/v1.2.0/JMFolio-1.2.0-windows-x64.zip")
        with patch.dict(os.environ, {"UPDATE_SIGNING_KEY": SEED}):
            make_update_manifest.main(folder, "1.2.0", "https://example.invalid/v1.2.0/")
        data = (folder / "update.json").read_bytes()
        self.assertEqual(updater.verify(data, base64.b64decode((folder / "update.json.sig").read_bytes()), PUBLIC)["version"],
                         "1.2.0")
        self.assertEqual(listed["components"], {})

    def test_a_jm_component_can_be_added_to_the_latest_list(self):
        folder = self.root / "latest"
        folder.mkdir()
        (folder / "update.json").write_text(json.dumps({"format": 1, "version": "1.2.0", "packages": {"windows-x64": {}},
                                                        "components": {}}))
        source = self.root / "source"
        (source / "jmcomic").mkdir(parents=True)
        (source / "jmcomic" / "__init__.py").write_text("__version__ = '2.7.13'\n")
        (source / "jm_source.py").write_text("INTERFACE = 1\n")
        from jmfolio.updates import components
        components.make(source / "jmcomic", source / "jm_source.py", folder / "jm-component-2.7.13.zip", "2.7.13")
        with patch.dict(os.environ, {"UPDATE_SIGNING_KEY": SEED}):
            make_update_manifest.add_component(folder, "https://example.invalid/v1.2.0")
        data = (folder / "update.json").read_bytes()
        manifest = updater.verify(data, base64.b64decode((folder / "update.json.sig").read_bytes()), PUBLIC)
        entry = manifest["components"]["jm"]
        self.assertEqual((entry["version"], entry["interface"], entry["url"]),
                         ("2.7.13", 1, "https://example.invalid/v1.2.0/jm-component-2.7.13.zip"))
        self.assertEqual(entry["sha256"], hashlib.sha256((folder / "jm-component-2.7.13.zip").read_bytes()).hexdigest())
        self.assertEqual(manifest["packages"], {"windows-x64": {}})


if __name__ == "__main__":
    unittest.main()
