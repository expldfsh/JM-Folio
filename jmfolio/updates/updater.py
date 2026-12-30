"""Updating JMFolio from its releases page. This module has no user interface.

Each release carries update.json, which lists the package for every system with its size and SHA-256,
and update.json.sig, an Ed25519 signature of it. JMFolio trusts the list only when the signature matches
the public key below, downloads the package for its own system into .update/ in the program folder,
checks size and hash, and installs it after it quits: a small helper script swaps the program files,
starts the new version, and puts the previous one back if the new one does not report a good start.

Everything stays in the program folder; the library pointer and anything else the user keeps there
is never touched.

The list may also name a JM component (see components.py): jmcomic's Python code with JMFolio's interface
to it, which updates on its own, without a new JMFolio.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import ssl
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
import zipfile

from jmfolio.app_paths import FROZEN, RELEASES_URL, VERSION, pointer_file, program_data_dir, program_dir
from jmfolio.external import system_environment
from jmfolio.updates import components
from jmfolio.i18n import tr

MANIFEST_URL = f"{RELEASES_URL}/latest/download/update.json"
# The maintainers' release key: an Ed25519 public key, base64. Until it is set, JMFolio cannot verify
# updates, and Check for updates only opens the releases page. tools/make_update_key.py makes a pair.
PUBLIC_KEY = "SmdeKn6//XcQy3bBUqnHmhj49rXZwNNiQEV7jaSgQms="
FORMAT = 1
UPDATE_DIR = ".update"
PENDING = "pending.json"
STARTED = "started"
# What a package replaces in the program folder.
ENTRIES = {"windows-x64": ("JMFolio.exe", "_internal", "licenses"),
           "linux-x64": ("JMFolio", "_internal", "licenses"),
           "macos-arm64": ("JMFolio.app",), "macos-x86_64": ("JMFolio.app",)}


class UpdateError(Exception):
    """An update could not be checked, downloaded or verified. The current version keeps working."""


def manifest_url():
    if FROZEN:
        return MANIFEST_URL
    return os.environ.get("JMFOLIO_UPDATE_URL") or MANIFEST_URL


def public_key():
    if FROZEN:
        return PUBLIC_KEY
    return os.environ.get("JMFOLIO_UPDATE_KEY") or PUBLIC_KEY


def platform_key():
    """The package this program updates from, or None where there is none."""
    machine = platform.machine().lower()
    if sys.platform == "win32":
        return "windows-x64" if machine in ("amd64", "x86_64") else None
    if sys.platform == "darwin":
        return "macos-arm64" if machine == "arm64" else "macos-x86_64"
    if sys.platform.startswith("linux"):
        return "linux-x64" if machine in ("x86_64", "amd64") else None
    return None


def update_dir(folder=None):
    return program_data_dir(folder) / UPDATE_DIR


def why_not_updatable():
    """Why this copy cannot update itself, or "" when it can."""
    if not public_key():
        return tr("This version cannot verify updates. Download new versions from the releases page.")
    if not FROZEN:
        return tr("JMFolio runs from source here. Update it with git.")
    if platform_key() is None:
        return tr("There are no update packages for this system.")
    if pointer_file() is None:
        return tr("JMFolio.app is directly in Applications. Put it in a JMFolio folder there to update it in the app.")
    # Windows reports folders such as Program Files as writable, so try it.
    probe = update_dir() / "write-test"
    try:
        probe.parent.mkdir(exist_ok=True)
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        return tr("JMFolio cannot write to its program folder ({path}). Download new versions from the releases page.",
                  path=program_dir())
    return ""


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_version(text):
    """1.2.3 as (1, 2, 3); a suffix such as -dev.abc1234 is ignored."""
    numbers = []
    for part in str(text).split("-")[0].split("."):
        if not part.isdigit():
            break
        numbers.append(int(part))
    return tuple(numbers)


def newer(version, than=VERSION):
    return parse_version(version) > parse_version(than)


def verify(data, signature, key=None):
    """The manifest in data if signature is its Ed25519 signature by key; otherwise UpdateError."""
    from Crypto.Signature import eddsa
    key = key or public_key()
    try:
        verifier = eddsa.new(eddsa.import_public_key(base64.b64decode(key)), "rfc8032")
        verifier.verify(data, signature)
    except (ValueError, TypeError) as error:
        raise UpdateError(tr("The update list is not signed by JMFolio's release key.")) from error
    try:
        manifest = json.loads(data.decode("utf-8"))
    except ValueError as error:
        raise UpdateError(tr("The update list could not be read.")) from error
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or not isinstance(manifest.get("packages"), dict):
        raise UpdateError(tr("The update list is in a format this version does not know. Download the new version from the releases page."))
    return manifest


def sign(data, seed):
    """The base64 Ed25519 signature of data with the private key seed (base64). Used by the release workflow."""
    from Crypto.Signature import eddsa
    signer = eddsa.new(eddsa.import_private_key(base64.b64decode(seed)), "rfc8032")
    return base64.b64encode(signer.sign(data))


def _open_update(url, timeout):
    """Use the same connection settings for the list, signature and both kinds of download."""
    request = urllib.request.Request(url, headers={"User-Agent": f"JMFolio/{VERSION}"})
    context = None
    if FROZEN and sys.platform.startswith("linux") and request.type == "https":
        # The bundled OpenSSL may look for roots in the build distro's paths. Keep
        # any system roots it finds and respect an explicitly configured trust store.
        if not (os.environ.get("SSL_CERT_FILE") or os.environ.get("SSL_CERT_DIR")):
            import certifi

            context = ssl.create_default_context()
            context.load_verify_locations(cafile=certifi.where())
    try:
        return urllib.request.urlopen(request, timeout=timeout, context=context)
    except (urllib.error.URLError, ssl.SSLCertVerificationError) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        if not isinstance(reason, ssl.SSLCertVerificationError):
            raise
        raise UpdateError(tr(
            "Could not verify the update server's certificate ({reason}). Check the system clock, CA certificates and proxy settings.",
            reason=getattr(reason, "verify_message", None) or str(reason),
        )) from error


def fetch(url, limit, timeout=20):
    try:
        with _open_update(url, timeout) as response:
            data = response.read(limit + 1)
    except OSError as error:
        raise UpdateError(tr("Could not reach the releases page: {error}", error=error)) from error
    if len(data) > limit:
        raise UpdateError(tr("The update list could not be read."))
    return data


def check_list(timeout=20, *, url=None, key=None):
    """The update list on the releases page, once its signature is checked."""
    url = url or manifest_url()
    data = fetch(url, 1_000_000, timeout)
    try:
        signature = base64.b64decode(fetch(url + ".sig", 10_000, timeout).strip(), validate=True)
    except ValueError as error:
        raise UpdateError(tr("The update list is not signed by JMFolio's release key.")) from error
    return verify(data, signature, key)


def check(timeout=20, manifest=None):
    """The newer version in the update list as {"version", "package"}, or None when this one is current."""
    if manifest is None:
        manifest = check_list(timeout)
    version = str(manifest.get("version", ""))
    if not newer(version):
        return None
    package = manifest["packages"].get(platform_key() or "")
    if not isinstance(package, dict) or not all(package.get(k) for k in ("file", "url", "size", "sha256")):
        raise UpdateError(tr("Version {version} has no package for this system yet.", version=version))
    if os.path.basename(package["file"]) != package["file"]:
        raise UpdateError(tr("The update list could not be read."))
    return {"version": version, "package": package}


def fetch_file(url, size, sha256, path, progress=None, cancelled=None, timeout=30):
    """Download url to path, checking its size and SHA-256; nothing is kept when they differ."""
    partial = path.with_name(path.name + ".part")
    digest = hashlib.sha256()
    done = 0
    try:
        with _open_update(url, timeout) as response, partial.open("wb") as output:
            for chunk in iter(lambda: response.read(1 << 20), b""):
                if cancelled and cancelled():
                    raise UpdateError(tr("Download canceled."))
                done += len(chunk)
                if done > size:
                    raise UpdateError(tr("The downloaded update does not match the update list."))
                digest.update(chunk)
                output.write(chunk)
                if progress:
                    progress(done, size)
        if done != size or digest.hexdigest() != str(sha256).lower():
            raise UpdateError(tr("The downloaded update does not match the update list."))
        os.replace(partial, path)
    except OSError as error:
        raise UpdateError(tr("The update could not be downloaded: {error}", error=error)) from error
    finally:
        partial.unlink(missing_ok=True)
    return path


def component_update(manifest, current, folder=None):
    """The JM component in the update list when it is newer than the version current and fits this
    JMFolio, as its entry; otherwise None. A version that did not load before is not offered again."""
    entry = (manifest.get("components") or {}).get("jm")
    if not isinstance(entry, dict) or entry.get("interface") != components.INTERFACE:
        return None
    version = str(entry.get("version", ""))
    if components.numbers(version) <= components.numbers(current):
        return None
    if (not all(entry.get(k) for k in ("file", "url", "size", "sha256"))
            or os.path.basename(str(entry["file"])) != entry["file"] or os.path.basename(version) != version):
        raise UpdateError(tr("The update list could not be read."))
    if (components.base(folder) / (version + ".broken")).exists():
        return None
    return {**entry, "version": version}


def download_component(entry, folder=None, timeout=30):
    """Download a JM component, check it against the update list and unpack it next to the others.
    Returns its folder. JMFolio starts using it when no JM task is running."""
    target = update_dir(folder)
    target.mkdir(exist_ok=True)
    path = fetch_file(entry["url"], entry["size"], entry["sha256"], target / entry["file"], timeout=timeout)
    try:
        return components.install(path, {"version": entry["version"], "interface": entry["interface"]}, folder)
    except components.ComponentError as error:
        raise UpdateError(tr("The JM component could not be installed: {error}", error=error)) from error
    finally:
        path.unlink(missing_ok=True)


def download(update, progress=None, cancelled=None, folder=None, timeout=30):
    """Download the package of update into .update/, check its size and SHA-256, and mark it pending."""
    package = update["package"]
    target = update_dir(folder)
    target.mkdir(exist_ok=True)
    fetch_file(package["url"], package["size"], package["sha256"], target / package["file"], progress, cancelled, timeout)
    note = {"version": update["version"], "file": package["file"], "size": package["size"],
            "sha256": package["sha256"].lower(), "platform": platform_key()}
    (target / PENDING).write_text(json.dumps(note, indent=2), encoding="utf-8")
    return note


def pending(folder=None):
    """The downloaded update waiting to be installed, if its file is still intact and newer than this version."""
    try:
        target = update_dir(folder)
        note = json.loads((target / PENDING).read_text(encoding="utf-8"))
        path = target / os.path.basename(note["file"])
        if not newer(note["version"]) or note.get("platform") != platform_key() or path.stat().st_size != note["size"]:
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return note


def discard(folder=None):
    """Remove a pending update and anything left over from an earlier one."""
    try:
        target = update_dir(folder)
    except PermissionError:
        return
    shutil.rmtree(target, ignore_errors=True)


def stage(note, folder=None):
    """Unpack the pending package into .update/new, where the helper takes the program files from.
    macOS packages are unpacked by the helper with ditto, which keeps the app bundle intact."""
    target = update_dir(folder)
    package = target / os.path.basename(note["file"])
    if file_digest(package) != note["sha256"]:
        raise UpdateError(tr("The downloaded update does not match the update list."))
    new = target / "new"
    shutil.rmtree(new, ignore_errors=True)
    if note["platform"].startswith("macos"):
        return new
    unpacked = target / "unpacked"
    shutil.rmtree(unpacked, ignore_errors=True)
    unpacked.mkdir()
    try:
        if package.name.endswith(".zip"):
            with zipfile.ZipFile(package) as archive:
                for member in archive.namelist():
                    if member.startswith(("/", "\\")) or ".." in Path(member).parts:
                        raise UpdateError(tr("The update could not be unpacked."))
                archive.extractall(unpacked)
        else:
            with tarfile.open(package) as archive:
                archive.extractall(unpacked, filter="data")
        # Packages hold the program in a JMFolio folder.
        os.replace(unpacked / "JMFolio", new)
    except (OSError, zipfile.BadZipFile, tarfile.TarError) as error:
        raise UpdateError(tr("The update could not be unpacked.")) from error
    finally:
        shutil.rmtree(unpacked, ignore_errors=True)
    if not all((new / entry).exists() for entry in ENTRIES[note["platform"]]):
        raise UpdateError(tr("The update could not be unpacked."))
    return new


# The helpers find the program folder from their own place in .update/, so they hold no paths:
# a batch file is read in the console code page, which may not spell the folder's name.
WINDOWS_HELPER = r"""@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0.." || exit /b 1
:wait
tasklist /FI "PID eq {pid}" /NH 2>nul | find "{pid}" >nul && (ping -n 2 127.0.0.1 >nul & goto wait)
if exist ".update\previous" rd /s /q ".update\previous"
mkdir ".update\previous" || exit /b 1
for %%F in ({entries}) do if exist "%%F" move "%%F" ".update\previous\" >nul || goto restore
for %%F in ({entries}) do move ".update\new\%%F" "%%F" >nul || goto restore
del ".update\started" 2>nul
start "" /wait "%CD%\JMFolio.exe" --after-update
if exist ".update\started" goto done
:restore
for %%F in ({entries}) do if exist ".update\previous\%%F" (
  rd /s /q "%%F" 2>nul
  del /f /q "%%F" 2>nul
  move ".update\previous\%%F" "%%F" >nul
)
start "" "%CD%\JMFolio.exe"
exit /b 1
:done
rd /s /q ".update\previous" 2>nul
rd /s /q ".update\new" 2>nul
del /q ".update\{file}" 2>nul
exit /b 0
"""

POSIX_HELPER = """#!/bin/sh
cd "$(dirname "$0")/.." || exit 1
while kill -0 {pid} 2>/dev/null; do sleep 1; done
rm -rf .update/previous
mkdir -p .update/previous || exit 1
{unpack}
for f in {entries}; do
  if [ -e "$f" ]; then mv "$f" .update/previous/ || exit 1; fi
done
for f in {entries}; do
  if ! mv ".update/new/$f" "$f"; then
    for g in {entries}; do rm -rf "$g"; if [ -e ".update/previous/$g" ]; then mv ".update/previous/$g" "$g"; fi; done
    {start_old}
    exit 1
  fi
done
rm -f .update/started
{start_new}
if [ -e .update/started ]; then rm -rf .update/previous .update/new ".update/{file}"; exit 0; fi
for f in {entries}; do rm -rf "$f"; if [ -e ".update/previous/$f" ]; then mv ".update/previous/$f" "$f"; fi; done
{start_old}
exit 1
"""


def helper_script(note, pid, folder=None):
    """Write the helper that installs the pending update after process pid quits, and return its path."""
    target = update_dir(folder)
    entries = ENTRIES[note["platform"]]
    if note["platform"] == "windows-x64":
        script = target / "apply.cmd"
        text = WINDOWS_HELPER.format(pid=int(pid), entries=" ".join(entries), file=note["file"])
        script.write_bytes(text.replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii"))
        return script
    script = target / "apply.sh"
    if note["platform"].startswith("macos"):
        unpack = f'rm -rf .update/new && mkdir -p .update/new && ditto -x -k ".update/{note["file"]}" .update/new || exit 1'
        start_new = "open -W -n JMFolio.app --args --after-update"
        start_old = "open JMFolio.app"
    else:
        unpack = ""
        start_new = "./JMFolio --after-update"
        start_old = "./JMFolio >/dev/null 2>&1 &"
    script.write_text(POSIX_HELPER.format(pid=int(pid), entries=" ".join(entries), file=note["file"],
                                          unpack=unpack, start_new=start_new, start_old=start_old), encoding="utf-8")
    script.chmod(0o755)
    return script


def install_after_exit(note, pid=None, folder=None):
    """Prepare the pending update and start the helper, which waits for this process to quit."""
    stage(note, folder)
    script = helper_script(note, pid or os.getpid(), folder)
    # The helper must not see a stale marker from an earlier update.
    (update_dir(folder) / STARTED).unlink(missing_ok=True)
    (update_dir(folder) / PENDING).unlink(missing_ok=True)
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(["cmd.exe", "/c", str(script)], creationflags=flags, cwd=str(script.parent), **options)
    else:
        env = system_environment()
        if env is not None:
            # After the swap, the executable at the same path needs to set up its own libraries.
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        subprocess.Popen(["/bin/sh", str(script)], env=env, start_new_session=True, cwd=str(script.parent), **options)


def mark_started(folder=None):
    """The new version tells the helper that it started; without this the helper restores the old one."""
    try:
        target = update_dir(folder)
    except PermissionError:
        return
    if target.is_dir():
        (target / STARTED).write_text(VERSION, encoding="utf-8")
