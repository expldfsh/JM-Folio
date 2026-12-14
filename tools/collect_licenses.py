"""Gather the license texts of everything a JMFolio package ships.

JMFolio.spec runs collect() at build time, so each package carries the licenses of the
exact Python, Tcl/Tk and library versions it was built with. Run this file directly to
see the result in build/licenses.
"""
import importlib.metadata as metadata
import platform
import shutil
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Distributions whose code or bundled libraries end up in the package.
PACKAGES = {
    "boto3": "Apache-2.0",
    "botocore": "Apache-2.0",
    "s3transfer": "Apache-2.0",
    "jmespath": "MIT",
    "keyring": "MIT",
    "pillow": "MIT-CMU (bundled image libraries are listed in the same file)",
    "openpyxl": "MIT",
    "et_xmlfile": "MIT",
    "tesserocr": "MIT; bundles Tesseract OCR (Apache-2.0), Leptonica and other libraries, see bundled/",
    "pyinstaller": "GPL-2.0-or-later with the bootloader exception (the packaged program may use any license)",
    "tkinterdnd2": "MIT; bundles TkDnD, listed next",
    "jmcomic": "MIT",
    "curl_cffi": "MIT; bundles curl-impersonate with curl, BoringSSL and other libraries, see its files",
    "cffi": "MIT-0",
    "pycparser": "BSD-3-Clause",
    "pycryptodome": "BSD-2-Clause, with parts in the public domain (Unlicense)",
    "pyyaml": "MIT",
    "certifi": "MPL-2.0 (the certificate list)",
}
WORDS = ("LICEN", "COPYING", "NOTICE", "AUTHORS", "COPYRIGHT")



def cloud_dependencies():
    """Installed runtime dependencies of the S3 SDK and the platform's keyring backend."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    pending = ["boto3", "keyring"]
    known = {canonicalize_name(p) for p in PACKAGES}
    visited, extra = set(), {}
    while pending:
        name = canonicalize_name(pending.pop())
        if name in visited:
            continue
        visited.add(name)
        dist = metadata.distribution(name)
        if name not in known:
            extra[name] = dist.metadata.get("License-Expression") or "See the bundled distribution license"
        for raw in dist.requires or ():
            requirement = Requirement(raw)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return extra


def license_files(distribution):
    for file in distribution.files or ():
        if "licenses" in file.parts or any(word in file.name.upper() for word in WORDS):
            yield file


def copy_distribution(name, destination):
    distribution = metadata.distribution(name)
    copied = []
    for file in license_files(distribution):
        source = Path(distribution.locate_file(file))
        if not source.is_file():
            continue
        # Keep the path below the .dist-info folder; make wheel-bundled licenses visible.
        parts = [("bundled" if part == ".wheel-licenses" else part) for part in file.parts[1:]]
        target = destination.joinpath(name, *parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.append(target.relative_to(destination).as_posix())
    if not copied:
        raise RuntimeError(f"No license file found for {name}")
    return distribution.version, copied


def python_license(destination):
    for candidate in (Path(sys.base_prefix) / "LICENSE.txt", Path(sysconfig.get_paths()["stdlib"]) / "LICENSE.txt"):
        if candidate.is_file():
            target = destination / "Python" / "LICENSE.txt"
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(candidate, target)
            return [target.relative_to(destination).as_posix()]
    raise RuntimeError("Python's LICENSE.txt was not found")


def tcl_tk_license(destination):
    """Tcl and Tk share one license; Tcl 9 keeps its text inside the Tcl library itself."""
    import tkinter
    tcl = tkinter.Tcl()
    library = str(tcl.eval("info library"))
    found = []
    for folder in (library, str(tcl.eval(f"file dirname {{{library}}}"))):
        path = f"{folder}/license.terms"
        if tcl.eval(f"file exists {{{path}}}") == "1":
            text = tcl.eval(f"apply {{{{p}} {{set f [open $p]; set d [read $f]; close $f; return $d}}}} {{{path}}}")
            found.append(("license.terms", text))
            break
    if not found:
        # Debian and Ubuntu keep the terms with the package documentation.
        for copyright_file in sorted(Path("/usr/share/doc").glob("t[ck]*/copyright")) if sys.platform == "linux" else ():
            if copyright_file.parent.name.startswith(("tcl8", "tcl9", "tk8", "tk9")):
                found.append((f"{copyright_file.parent.name}-copyright", copyright_file.read_text(encoding="utf-8")))
    files = []
    for name, text in found:
        target = destination / "Tcl-Tk" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        files.append(target.relative_to(destination).as_posix())
    return str(tcl.eval("info patchlevel")), files


def tkdnd_license(destination):
    """TkDnD, the drag and drop library inside tkinterdnd2, states its license at the top of tkdnd.tcl."""
    import tkinterdnd2
    script = min(Path(tkinterdnd2.__file__).parent.glob("tkdnd/*/tkdnd.tcl"))
    header = []
    for line in script.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            break
        header.append(line[2:] if line.startswith("# ") else line[1:])
    text = "\n".join(header)
    start = text.find("This software is copyrighted by")
    if start < 0:
        raise RuntimeError(f"No license text found at the top of {script}")
    target = destination / "TkDnD" / "license.terms"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text[start:].strip() + "\n", encoding="utf-8")
    return [target.relative_to(destination).as_posix()]


def collect(destination, version):
    destination = Path(destination)
    shutil.rmtree(destination, ignore_errors=True)
    destination.mkdir(parents=True)
    shutil.copyfile(ROOT / "LICENSE", destination / "JMFolio-LICENSE.txt")
    rows = [("JMFolio", version, "MIT", ["JMFolio-LICENSE.txt"]),
            ("Python", platform.python_version(), "Python Software Foundation License", python_license(destination))]
    tcl_version, tcl_files = tcl_tk_license(destination)
    rows.append(("Tcl/Tk", tcl_version, "Tcl/Tk license (BSD-style)", tcl_files or
                 ["license text not found in the build environment; see https://www.tcl-lang.org/software/tcltk/license.html"]))
    for name, license_name in {**PACKAGES, **cloud_dependencies()}.items():
        package_version, files = copy_distribution(name, destination)
        rows.append((name, package_version, license_name, files))
    rows.append(("TkDnD (in tkinterdnd2)", "", "Tcl-style BSD license", tkdnd_license(destination)))
    # The curl_cffi wheel ships its native library without the texts of what it is built from.
    rows.append(("libcurl-impersonate (in curl_cffi)", "",
                 "curl license (MIT-style), with BoringSSL and the other libraries it is built from",
                 ["license texts are not included in the curl_cffi package; see https://github.com/lexiforest/curl-impersonate"]))
    tessdata = destination / "tessdata"
    tessdata.mkdir()
    for name in ("LICENSE.txt", "NOTICE.txt"):
        shutil.copyfile(ROOT / "tessdata" / name, tessdata / name)
    rows.append(("Tesseract language data (tessdata)", "", "Apache-2.0",
                 ["tessdata/LICENSE.txt", "tessdata/NOTICE.txt"]))
    lines = [f"JMFolio {version} includes the software below. Each license text is in this folder.", ""]
    for name, package_version, license_name, files in rows:
        lines.append(f"{name} {package_version}".rstrip())
        lines.append(f"    License: {license_name}")
        lines.extend(f"    {file}" for file in files)
        lines.append("")
    (destination / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    return destination


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from jmfolio.app_paths import VERSION
    print(collect(ROOT / "build" / "licenses", VERSION))
