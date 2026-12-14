"""Write update.json and its signature for a release. The release workflow runs the first form.

    python tools/make_update_manifest.py <packages folder> <version> <download base URL>
    python tools/make_update_manifest.py --component <folder> <download base URL>

update.json lists the package for each system with its size and SHA-256; update.json.sig is its
Ed25519 signature with the key in the UPDATE_SIGNING_KEY environment variable (base64). Without
that key nothing is written, and copies of JMFolio keep pointing their users to the releases page.

A JM component ZIP (jm-component-<version>.zip, from tools/make_jm_component.py) in the folder is
listed too. The second form adds one to the update.json already in the folder, the one of the
latest release, and signs it again: upload the ZIP, update.json and update.json.sig to that release.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jmfolio.updates import components  # noqa: E402

# The package each system updates from, by the end of its file name.
SUFFIXES = {"windows-x64": "-windows-x64.zip", "macos-arm64": "-macos-arm64.zip",
            "macos-x86_64": "-macos-x86_64.zip", "linux-x64": "-linux-x64.tar.gz"}


def digest(path):
    hasher = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def listed(path, base_url):
    return {"file": path.name, "url": base_url.rstrip("/") + "/" + path.name, "size": path.stat().st_size,
            "sha256": digest(path)}


def component(folder, base_url):
    """The components entry for the JM component ZIP in folder, or {} without one."""
    found = sorted(Path(folder).glob("jm-component-*.zip"))
    if not found:
        return {}
    if len(found) > 1:
        raise SystemExit(f"Expected at most one JM component in {folder}, found {[p.name for p in found]}")
    return {"jm": {**components.package_info(found[0]), **listed(found[0], base_url)}}


def manifest(folder, version, base_url):
    packages = {}
    for system, suffix in SUFFIXES.items():
        found = sorted(path for path in Path(folder).iterdir() if path.name.endswith(suffix))
        if len(found) != 1:
            raise SystemExit(f"Expected one *{suffix} in {folder}, found {[p.name for p in found]}")
        packages[system] = listed(found[0], base_url)
    return {"format": 1, "version": version, "packages": packages, "components": component(folder, base_url)}


def write(folder, data, seed):
    from jmfolio.updates.updater import sign
    data = json.dumps(data, indent=2, sort_keys=True).encode("utf-8")
    (Path(folder) / "update.json").write_bytes(data)
    (Path(folder) / "update.json.sig").write_bytes(sign(data, seed))


def main(folder, version, base_url):
    seed = os.environ.get("UPDATE_SIGNING_KEY", "").strip()
    if not seed:
        print("UPDATE_SIGNING_KEY is not set; no update list is written.")
        return
    write(folder, manifest(folder, version, base_url), seed)
    print(f"Wrote update.json for {version} and its signature.")


def add_component(folder, base_url):
    seed = os.environ.get("UPDATE_SIGNING_KEY", "").strip()
    if not seed:
        raise SystemExit("UPDATE_SIGNING_KEY is not set; nothing is written.")
    data = json.loads((Path(folder) / "update.json").read_text(encoding="utf-8"))
    entry = component(folder, base_url)
    if not entry:
        raise SystemExit(f"No jm-component-*.zip in {folder}")
    data["components"] = {**(data.get("components") or {}), **entry}
    write(folder, data, seed)
    print(f"Added JM component {entry['jm']['version']} to update.json and signed it again.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--component"]:
        add_component(*sys.argv[2:4])
    else:
        main(*sys.argv[1:4])
