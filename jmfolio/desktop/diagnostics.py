"""End-to-end checks for source and installed packages."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
import traceback
import zipfile
from io import BytesIO
from pathlib import Path
from tkinter import ttk

from openpyxl import load_workbook
from PIL import Image

from jmfolio import i18n
from jmfolio.app_paths import (
    FROZEN,
    LINUX_WINDOW_CLASS,
    VERSION,
    program_dir,
)
from jmfolio.cloud import r2_library
from jmfolio.desktop.controller import Controller
from jmfolio.desktop.images import cover_jpeg, page_image
from jmfolio.desktop.imports import CatalogImport
from jmfolio.desktop.metadata import catalog_fields
from jmfolio.desktop.workbook import read_catalog
from jmfolio.i18n import (
    field_name,
    set_language,
    tr,
)
from jmfolio.library.library_files import (
    current_cover,
    delete_item,
    pack_pages,
    rename_edition,
    restore,
    trash_file,
    trash_items,
)
from jmfolio.library.library_store import (
    library_file,
    stored_path,
    write_settings,
)
from jmfolio.library.listing_ocr import verify_listing_metadata
from jmfolio.ui import menus, theme
from jmfolio.ui.card_view import VIEWS
from jmfolio.updates import components, updater


class SelfTest(Controller):
    def run_self_test(self):
        """--self-test <folder>: exercise a built package without dialogs.

        The folder becomes a test library; the result goes to <folder>/self-test.json and
        the exit status. Nothing is written outside the folder, and no pointer is saved.
        """
        app = self.app

        from PIL import ImageDraw, ImageFont

        from jmfolio.library.listing_ocr import tessdata_dir

        def display():
            """Check the running executable as well as source launches on Windows."""
            tk_dpi = app.root.winfo_fpixels("1i")
            if app.WINDOWING != "win32":
                return f"Tk {tk_dpi:.1f} DPI"
            import ctypes

            user = ctypes.WinDLL("user32")
            if not user.IsProcessDPIAware():
                raise RuntimeError("Windows is bitmap-scaling the application")
            native = user.GetDpiForWindow(ctypes.c_void_p(app.root.winfo_id()))
            if native <= 0 or abs(native * theme.zoom - tk_dpi) > 1.5:
                raise RuntimeError(f"Window DPI {native}, Tk DPI {tk_dpi:.1f}, zoom {theme.zoom}")
            if abs(theme.px(360) - 360 * native * theme.zoom / 96) > 2:
                raise RuntimeError("Pixel sizes do not match the native display scale")
            return f"Windows {native} DPI, Tk {tk_dpi:.1f} DPI, UI zoom {theme.zoom:.0%}"

        def import_archive():
            source = app.temp_dir / "123456.zip"
            with zipfile.ZipFile(source, "w") as archive:
                for index in (1, 2):
                    page = BytesIO()
                    Image.new("RGB", (60, 90), (90 * index, 40, 140)).save(page, "PNG")
                    archive.writestr(f"{index:03d}.png", page.getvalue())
            try:
                previewed = app.imports.prepare_import(source)
                with zipfile.ZipFile(source, "a") as archive:
                    archive.comment = b"changed after preview"
                try:
                    app.imports.apply_import(source, previewed)
                except ValueError:
                    pass
                else:
                    raise RuntimeError("The import accepted a ZIP that changed after preview")
                app.imports.apply_import(source, app.imports.prepare_import(source))
            finally:
                source.unlink(missing_ok=True)
            path, pages = app.db.execute("SELECT path, pages FROM editions WHERE id='JM123456'").fetchone()
            names = json.loads(pages)
            return f"{len(names)} pages; first page decodes to {page_image(library_file(app.library, path), names[0], (60, 90)).size}"

        def recognize():
            picture = Image.new("RGB", (900, 260), "white")
            draw = ImageDraw.Draw(picture)
            font = ImageFont.load_default(size=48)
            draw.text((30, 40), "JM123456", fill="black", font=font)
            draw.text((30, 150), "Pages: 38", fill="black", font=font)
            listing = verify_listing_metadata(picture, None)
            if listing.numbers != {"JM123456"}:
                raise RuntimeError(listing.warning or f"Expected JM123456, read {sorted(listing.numbers)}")
            return sorted(listing.numbers)

        def export_workbook():
            target = app.library / "self-test.xlsx"
            app.imports.write_workbook(target)
            workbook = load_workbook(target, read_only=True)
            try:
                return f"{workbook.active.max_row} rows"
            finally:
                workbook.close()

        def excel_round_trip():
            # A workbook exported with Chinese headers reads back in English with the same entry.
            with app.db:
                app.catalog.save(
                    "JM123456",
                    {
                        **app.catalog.book("JM123456"),
                        "Clean title": "自检 Self-test",
                        "Author": "作者",
                        "Tag coverage": "All shown",
                    },
                )
            target = app.library / "self-test-zh.xlsx"
            interface = i18n.language
            try:
                set_language("zh")
                app.imports.write_workbook(target)
                set_language("en")
                rows = read_catalog(target)
            finally:
                set_language(interface)
            key, data, cover = next(row for row in rows if row[0] == "JM123456")
            if data != app.catalog.book(key) or not cover:
                raise RuntimeError(f"Read back {data} and cover={bool(cover)}; stored {app.catalog.book(key)}")
            previous = current_cover(app.db, app.library, key)
            original = previous.read_bytes()
            saved_items = {item["path"] for item in trash_items(app.library)}
            blue = cover_jpeg(Image.new("RGB", (48, 64), "navy"))
            changed = [(key, data, blue)]
            keep = CatalogImport(self.app, changed)
            keep.advance()
            if keep.covers != {"kept": 1} or previous.read_bytes() != original:
                raise RuntimeError("An Excel import replaced an existing cover by default")
            replace = CatalogImport(
                self.app, changed + [(key, data, b"broken cover")] + changed, replace_existing=True
            )
            replace.advance()
            if replace.covers != {"replaced": 1, "failed": 1, "kept": 1} or key not in replace.warnings[0]:
                raise RuntimeError(f"Unexpected Excel cover results: {replace.covers}, {replace.warnings}")
            [backup] = [item for item in trash_items(app.library) if item["path"] not in saved_items]
            if (backup["path"] / backup["name"]).read_bytes() != original:
                raise RuntimeError("The original Excel cover was not retained")
            test_cover = trash_file(app.db, app.library, key, cover=True)
            restore(app.db, app.library, backup["path"])
            delete_item(app.library, test_cover)
            return "Chinese headers, tag coverage, kept and replaced covers, and a row with a broken image"

        def chinese_text():
            interface = i18n.language
            try:
                set_language("zh")
                sample = (tr("Import files…"), field_name("JM number"))
            finally:
                set_language(interface)
            if sample != ("导入文件…", "车牌号"):
                raise RuntimeError(f"Chinese text is missing: {sample}")
            return f"interface {interface}; Chinese text available"

        def switch_handshake():
            target = app.library / "switch-target"
            target.mkdir(exist_ok=True)
            # The new window should open in the language saved in its library.
            write_settings(target, {"language": "zh"})
            command = (
                [sys.executable]
                + ([] if FROZEN else [str(program_dir() / "folio.py")])
                + ["--switch", str(target), "--create", "--self-test-child"]
            )
            child = subprocess.Popen(command, stdout=subprocess.PIPE)
            try:
                output, _ = child.communicate(timeout=180)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate()
                raise
            lines = output.splitlines()
            reply = json.loads(lines[0]) if lines else "The new window sent no reply."
            if reply is not None:
                raise RuntimeError(reply)
            language = json.loads(lines[1]) if len(lines) > 1 else ""
            if language != "zh":
                raise RuntimeError(f"The new window did not open in Chinese: {language!r}")
            if child.returncode != 0:
                raise RuntimeError(f"The new window exited with {child.returncode} after the handshake")
            return f"ready in Chinese; the new window exited with {child.returncode}"

        def manage_edition():
            # Rename the edition, move it to Recently Deleted and restore it; it keeps its name and page.
            fingerprint = app.db.execute("SELECT hash FROM editions WHERE id='JM123456'").fetchone()[0]
            with app.db:
                app.db.execute("UPDATE editions SET position=1 WHERE id='JM123456'")
            renamed = rename_edition(app.db, app.library, "JM123456", fingerprint, "自检 Self-test")
            restore(
                app.db,
                app.library,
                trash_file(app.db, app.library, "JM123456", fingerprint=fingerprint),
            )
            row = app.db.execute("SELECT path, position FROM editions WHERE id='JM123456'").fetchone()
            if row != (stored_path(app.library, renamed), 1) or not renamed.is_file() or trash_items(app.library):
                raise RuntimeError(f"After restoring: {row}; file present={renamed.is_file()}")
            return f"renamed to {renamed.name}, deleted and restored"

        def drop_file():
            # A real drag needs a desktop session, so the drop goes through TkDnD's handlers that every platform shares.
            if not app.DROPS:
                import platform

                if sys.platform == "darwin" and platform.machine() == "x86_64" and tk.TclVersion >= 9:
                    return (
                        "unavailable: tkinterdnd2 has no TkDnD for Tcl 9 on Intel Macs; Import files… still works"
                    )
                raise RuntimeError("TkDnD did not load")
            note = app.library / "self-test-drop.txt"
            note.write_text("drag and drop", encoding="utf-8")
            if Path(str(app.root.tk.call("tkdnd::GetDropFileTempDirectory"))) != app.temp_dir:
                raise RuntimeError("Dropped files would be staged outside the library")
            types = app.root.tk.call("tkdnd::platform_specific_types", (app.dnd_files,))
            app.root.tk.call("tkdnd::generic::SetDroppedData", app.root.tk.call("list", str(note)))
            app.root.tk.call("tkdnd::generic::HandleEnter", app.root._w, 0, types, types, ("copy",), ())
            app.root.tk.call("tkdnd::generic::HandlePosition", app.root._w, "", (), 0, 0)
            action = str(app.root.tk.call("tkdnd::generic::HandleDrop", app.root._w, "", (), 0, 0, 0))
            app.root.tk.call("tkdnd::generic::HandleLeave")
            app.root.update()
            rows = (
                [(app.preview.rows[iid]["path"], app.preview.rows[iid]["state"]) for iid in app.preview.order]
                if app.preview.window
                else []
            )
            if app.preview.window is not None:
                app.preview.close()
            if action != "copy" or rows != [(note, "unsupported")]:
                raise RuntimeError(f"Drop returned {action}; the Import preview listed {rows}")
            return f"TkDnD {app.dnd_version}; a dropped file reached the Import preview"

        def update_flow():
            # A release made in the self-test folder and signed with a key made for this check: the real
            # list, signature check, download and unpacking run; nothing is installed.
            import base64

            from Crypto.PublicKey import ECC

            system = updater.platform_key()
            if system is None:
                return "no update packages for this system"
            key = ECC.generate(curve="Ed25519")
            release = app.library / "update-test"
            release.mkdir(exist_ok=True)
            if system.startswith("macos"):
                package = release / f"JMFolio-99.0.0-{system}.zip"
                with zipfile.ZipFile(package, "w") as archive:
                    archive.writestr("JMFolio.app/Contents/Info.plist", b"test")
            elif system.startswith("linux"):
                import tarfile

                package = release / f"JMFolio-99.0.0-{system}.tar.gz"
                with tarfile.open(package, "w:gz") as archive:
                    for entry in updater.ENTRIES[system]:
                        source = release / "entry"
                        source.write_bytes(b"test")
                        archive.add(
                            source,
                            f"JMFolio/{entry}/marker"
                            if entry in ("_internal", "licenses")
                            else f"JMFolio/{entry}",
                        )
                        source.unlink()
            else:
                package = release / f"JMFolio-99.0.0-{system}.zip"
                with zipfile.ZipFile(package, "w") as archive:
                    for entry in updater.ENTRIES[system]:
                        archive.writestr(
                            f"JMFolio/{entry}/marker"
                            if entry in ("_internal", "licenses")
                            else f"JMFolio/{entry}",
                            b"test",
                        )
            # A JM component in the same list, downloaded and unpacked into the test folder, not used.
            part = release / "jm-component-99.0.0.zip"
            with zipfile.ZipFile(part, "w") as archive:
                archive.writestr("jm_source.py", f"INTERFACE = {components.INTERFACE}\n")
                archive.writestr("jmcomic/__init__.py", "__version__ = '99.0.0'\n")
            data = json.dumps(
                {
                    "format": 1,
                    "version": "99.0.0",
                    "packages": {
                        system: {
                            "file": package.name,
                            "url": package.as_uri(),
                            "size": package.stat().st_size,
                            "sha256": hashlib.sha256(package.read_bytes()).hexdigest(),
                        }
                    },
                    "components": {
                        "jm": {
                            "version": "99.0.0",
                            "interface": components.INTERFACE,
                            "file": part.name,
                            "url": part.as_uri(),
                            "size": part.stat().st_size,
                            "sha256": hashlib.sha256(part.read_bytes()).hexdigest(),
                        }
                    },
                }
            ).encode()
            (release / "update.json").write_bytes(data)
            (release / "update.json.sig").write_bytes(updater.sign(data, base64.b64encode(key.seed).decode()))
            test_key = base64.b64encode(key.public_key().export_key(format="raw")).decode()
            try:
                manifest = updater.check_list(url=(release / "update.json").as_uri(), key=test_key)
                found = updater.check(manifest=manifest)
                note = updater.download(found, folder=release)
                if not system.startswith("macos"):
                    new = updater.stage(note, release)
                    missing = [entry for entry in updater.ENTRIES[system] if not (new / entry).exists()]
                    if missing:
                        raise RuntimeError(f"Unpacked update lacks {missing}")
                unpacked = updater.download_component(updater.component_update(manifest, "0", release), release)
                if not (unpacked / "jm_source.py").is_file():
                    raise RuntimeError(f"The JM component was not unpacked into {unpacked}")
            finally:
                shutil.rmtree(release, ignore_errors=True)
            return f"checked, downloaded and unpacked a signed test update and JM component for {system}"

        def jm_pipeline():
            # jmcomic and the native library under it load in this package, and a comic goes the way a
            # download does, without going online: pages in the temporary folder, packed, imported with details.
            if not app.jm_source.version():
                raise RuntimeError(f"jmcomic did not load: {app.jm_source.MISSING}")
            import curl_cffi
            from curl_cffi import requests as curl_requests

            curl_requests.Session().close()
            work = Path(tempfile.mkdtemp(prefix="jm-self-test-", dir=app.temp_dir))
            try:
                pages = []
                for chapter, count in ((1, 2), (2, 1)):
                    for page in range(1, count + 1):
                        target = work / "pages" / str(chapter) / f"{page:05d}.png"
                        target.parent.mkdir(parents=True, exist_ok=True)
                        Image.new("RGB", (40, 60), (chapter * 60, page * 50, 120)).save(target)
                        pages.append(target)
                archive = pack_pages(pages, work / "JM999001.zip")
                app.imports.apply_import(
                    archive,
                    app.imports.prepare_import(archive),
                    confirmed="JM999001",
                    details=catalog_fields(
                        {"title": "自检 Self-test", "authors": ["JMFolio"], "tags": ["test"]}, len(pages)
                    ),
                )
            finally:
                shutil.rmtree(work, ignore_errors=True)
            names = json.loads(app.db.execute("SELECT pages FROM editions WHERE id='JM999001'").fetchone()[0])
            if (
                names != ["00001/000001.png", "00001/000002.png", "00002/000001.png"]
                or app.catalog.book("JM999001").get("Tags") != "test"
            ):
                raise RuntimeError(f"Imported {names} with {app.catalog.book('JM999001')}")
            where = f"component {app.jm_component['version']}" if app.jm_component else "built in"
            return (
                f"jm_source {app.jm_source.INTERFACE} ({where}), jmcomic {app.jm_source.version()}, curl_cffi {curl_cffi.__version__}; "
                "a packed comic was imported"
            )

        def manual_connection():
            """Open Explore without a network client, then return to the library."""
            app.browser.open_explore()
            app.root.update_idletasks()
            if app.session.connected or app.session.connecting or app.jm_futures or app.JM.user:
                raise RuntimeError("Opening Explore initiated a JM request or restored a login")
            if not app.connect_page.winfo_manager() or app.body.winfo_manager():
                raise RuntimeError("Explore did not show the connection prompt")
            if app.random_button.winfo_manager():
                raise RuntimeError("Explore showed the library's random pick button")
            app.route_panel.settings.invoke()
            try:
                if (app.session.connecting or app.jm_futures or app.session.results
                        or not app.route_panel.table.get_children()):
                    raise RuntimeError("Route settings should show component routes without testing them")
            finally:
                app.route_panel.close()
            app.search_mode.set("library")
            app.browser.set_search_mode()
            if app.connect_page.winfo_manager() or not app.body.winfo_manager() or not app.random_button.winfo_manager():
                raise RuntimeError("Returning from Explore did not show the library")
            return "Explore and route settings wait for a manual connection"

        def appearances_and_views():
            """Both appearances and the three views draw, and the tags of the imported comic are counted. The
            appearance and the view the window had are put back."""
            if sys.platform.startswith("linux") and app.root.winfo_class() != LINUX_WINDOW_CLASS:
                raise RuntimeError(
                    f"The Linux launcher expects {LINUX_WINDOW_CLASS}, got {app.root.winfo_class()}"
                )
            appearance, view = theme.name, app.view_mode
            # The steps before this one imported without listing.
            app.catalog.refresh()
            try:
                for palette in ("dark", "light"):
                    theme.apply(app.root, palette)
                    if ttk.Style().lookup(".", "background") != theme.color("frame"):
                        raise RuntimeError(f"The {palette} appearance did not reach the styles")
                    for mode in VIEWS:
                        app.catalog.set_view(mode)
                        previous = app.catalog.current()
                        app.random_button.invoke()
                        app.root.update()
                        picked = app.catalog.current()
                        if not picked or picked == previous or app.tree.focus() != picked or app.readers:
                            raise RuntimeError(f"Random pick did not select another comic in {mode}")
                        if app.catalog.list_area().winfo_manager() == "" or (
                            mode != "list" and not app.cards.rows
                        ):
                            raise RuntimeError(f"The {mode} view shows nothing")
                if menus.OWN:
                    shown = app.menu_row.open(0)
                    app.root.update()
                    entries = len(shown.rows)
                    shown.close()
                    if not entries:
                        raise RuntimeError("The Library menu opened empty")
            finally:
                theme.apply(app.root, appearance)
                app.catalog.set_view(view)
                app.root.update()
            if "test" not in app.tag_counts:
                raise RuntimeError(f"The tags of the library were not counted: {sorted(app.tag_counts)}")
            return f"{len(theme.PALETTES)} appearances, random picks in {len(VIEWS)} views, {len(app.tag_counts)} tags"

        def r2_support():
            # Exercise the SDK's packaged service model and the credential cipher without contacting R2.
            sample = {
                "name": "Self-test",
                "endpoint": "https://" + "0" * 32 + ".r2.cloudflarestorage.com",
                "bucket": "books",
                "prefix": "JMFolio",
                "access": "test",
                "secret": "test",
            }
            record = r2_library.pack(sample, "test")
            client = r2_library.Store(r2_library.unpack(record, "test")).client
            try:
                members = client.meta.service_model.operation_model("PutObject").input_shape.members
                if not {"IfMatch", "IfNoneMatch"} <= set(members):
                    raise RuntimeError("R2 conditional writes are unavailable")
            finally:
                client.close()
            # Draw a cloud-only book through the actual catalog and its two canvas views.
            key = "JM99876543210"
            previous = app.cloud.books
            doc = r2_library.empty_book(key)
            doc["meta"] = {"Clean title": "R2 self-test"}
            doc["editions"]["a" * 64] = {"name": "edition", "object": "0" * 32, "size": 1}
            old_view = app.view_mode
            try:
                app.cloud.books = {**previous, key: doc}
                app.catalog.refresh(announce=False)
                app.tree.selection_set(key)
                app.catalog.detail()
                if app.tree.set(key, "Location") != tr("Cloud only") or app.catalog.card_about(key)[
                    "location"
                ] != tr("Cloud only"):
                    raise RuntimeError("Cloud-only storage location not shown")
                for mode in VIEWS:
                    app.catalog.set_view(mode)
                    app.root.update_idletasks()
                    if not app.tree.exists(key):
                        raise RuntimeError("Cloud book disappeared when switching views")
            finally:
                app.cloud.books = previous
                app.catalog.set_view(old_view)
                app.catalog.refresh(announce=False)
            return "R2 client, credentials and storage location in three views"

        def exchange_files():
            """Round-trip a real two-chapter edition without changing it or going online."""
            from jmfolio.library.exchange import METADATA, export_comic
            key = "JM999001"
            digest, stored, pages, _ = app.catalog.readable_editions(key)[0]
            source = library_file(app.library, stored)
            folder = export_comic(app.library, key, app.catalog.book(key), (source, json.loads(pages)),
                                  None, "cbz", METADATA, app.jm_source.serialize_metadata)
            try:
                prepared, metadata = app.imports.prepare_preview(folder / (key + ".cbz"))
                if len(prepared[0]) != 3 or metadata["number"] != "999001":
                    raise RuntimeError("Exported CBZ did not identify its book and three pages")
                for fmt, name in METADATA.items():
                    parsed = app.jm_source.parse_metadata(fmt, (folder / name).read_text(encoding="utf-8"))
                    if parsed["album_id"] != "999001":
                        raise RuntimeError(f"Incorrect identifier in {name}")
                if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
                    raise RuntimeError("Export modified the original")
            finally:
                shutil.rmtree(folder)
            return "CBZ preview, four metadata formats, original unchanged"

        def desktop_panels():
            """Render the new forms with synthetic data while the network remains disconnected."""
            from jmfolio.desktop.comments import CommentsWindow
            window = CommentsWindow(app, "999001", "Sample")
            try:
                app.discovery.serial()
                app.discovery.weekly({"categories": [], "type": []})
                app.discovery.filters_panel([("a", "Main", [("b", "Sub")])], False)
                app.discovery.tag_panel(["Sample"], False)
                app.jm_tools.folder_panel([("5", "Example")], None, False)
                app.jm_tools.folder_panel([("5", "Example")], "999001", False)
                window.build()
                window.comments = [dict(id="8", name="Example", day="", likes=1, own=True,
                                        spoiler=False, text="Test", replies=[])]
                window.fill()
                app.root.update_idletasks()
                if len(window.actions) != 2 or len(app.jm_tools.windows) != 6 or app.jm_futures:
                    raise RuntimeError("Incomplete panel or unexpected service request")
            finally:
                window.close()
                app.jm_tools.reset()
            return "series, weekly, filters, tags, folders and comment controls offline"

        def temp_is_empty():
            leftovers = sorted(path.name for path in app.temp_dir.iterdir())
            if leftovers:
                raise RuntimeError(f"Left in {app.temp_dir}: {leftovers}")
            return "empty"

        checks = {}
        for name, step in (
            ("display", display),
            ("manual_connection", manual_connection),
            ("import", import_archive),
            ("ocr", recognize),
            ("export", export_workbook),
            ("excel", excel_round_trip),
            ("files", manage_edition),
            ("drop", drop_file),
            ("update", update_flow),
            ("r2", r2_support),
            ("jm", jm_pipeline),
            ("interchange", exchange_files),
            ("jm_panels", desktop_panels),
            ("chinese", chinese_text),
            ("interface", appearances_and_views),
            ("switch", switch_handshake),
            ("temp", temp_is_empty),
        ):
            try:
                checks[name] = {"ok": True, "detail": step()}
            except Exception as error:
                checks[name] = {
                    "ok": False,
                    "detail": f"{type(error).__name__}: {error}",
                    "traceback": traceback.format_exc(),
                }
        # A Tk callback can still fail as the window closes. Include it in the report.
        app.destroy()
        if app.self_test_status:
            checks["callbacks"] = {"ok": False, "detail": f"Tk callback failed. See {app.ERROR_LOG}"}
        report = {
            "version": VERSION,
            "frozen": FROZEN,
            "platform": sys.platform,
            "program_dir": str(program_dir()),
            "pointer": str(app.POINTER),
            "tessdata": str(tessdata_dir()),
            "language": i18n.language,
            "tk": str(tk.TkVersion),
            "checks": checks,
            "ok": all(check["ok"] for check in checks.values()),
        }
        (app.library / "self-test.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        app.self_test_status = 0 if report["ok"] else 1
