# PyInstaller build description. Build with:  pyinstaller --noconfirm JMFolio.spec
# One-folder build: dist/JMFolio/ on Windows and Linux, dist/JMFolio.app on macOS.
# A one-file build is avoided on purpose: it unpacks itself into the system temp
# folder on every start and leaves that copy behind when it crashes.
import shutil
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from jmfolio.app_paths import VERSION  # noqa: E402
from collect_licenses import collect  # noqa: E402

# License texts of everything the package ships, taken from this build environment.
LICENSES = collect(Path(workpath) / "licenses", VERSION)
# The small icon is shown next to the program's name in the window, on every system.
datas = [(str(ROOT / "tessdata"), "tessdata"), (str(ROOT / "assets" / "JMFolio-128.png"), "assets")]
binaries = []
windows_icon = None
if sys.platform == "win32":
    windows_icon = str(ROOT / "assets" / "JMFolio.ico")
    datas.append((windows_icon, "assets"))
    # curl_cffi needs python3t.dll. The Windows installer keeps its shim in abi3t-compat.
    python_dir = Path(sys.base_prefix)
    for dll in (python_dir / "python3t.dll", python_dir / "abi3t-compat" / "python3t.dll"):
        if dll.is_file():
            binaries.append((str(dll), "."))
            break
if sys.platform == "darwin":
    # Inside the .app, which is signed afterwards; Windows and Linux get a visible folder instead.
    datas.append((str(LICENSES), "licenses"))
elif sys.platform.startswith("linux"):
    datas.append((str(ROOT / "installer" / "JMFolio.desktop.in"), "installer"))

keyring_backend = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "SecretService")

a = Analysis(
    [str(ROOT / "folio.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    # pycryptodome loads the module of each curve by name, which the analysis cannot see; the
    # update check needs the Ed25519 one. components.py imports jm_source by name.
    hiddenimports=["tesserocr", "Crypto.PublicKey._edwards", "jmfolio.jm.jm_source", "PIL._tkinter_finder", "keyring.backends." + keyring_backend],
    noarchive=False,
)
if sys.platform.startswith("linux"):
    # Tk reads the host's /etc/fonts configuration. Keep Fontconfig and its two
    # dependencies together: newer hosts need XML_GetCurrentLineNumber64 from
    # their own Expat. Leave Python's pyexpat and Pillow's renamed FreeType alone.
    system_font_libs = ("libfontconfig.so", "libfreetype.so", "libexpat.so")
    a.binaries = [entry for entry in a.binaries if not entry[0].startswith(system_font_libs)]
    a.datas = [entry for entry in a.datas if not entry[0].startswith(system_font_libs)]  # symlinks
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="JMFolio",
    icon=windows_icon,
    manifest=str(ROOT / "installer" / "JMFolio.manifest") if sys.platform == "win32" else None,
    console=False,
    upx=False,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="JMFolio", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="JMFolio.app",
        icon=str(ROOT / "assets" / "JMFolio.png"),
        bundle_identifier="io.github.benjaminl27.jmfolio",
        version=VERSION,
        info_plist={
            "NSHighResolutionCapable": True,
            # JMFolio translates itself; this lets system panels follow the system language.
            "CFBundleLocalizations": ["en", "zh-Hans"],
            "CFBundleAllowMixedLocalizations": True,
        },
    )
else:
    shutil.copytree(LICENSES, Path(DISTPATH) / "JMFolio" / "licenses")
