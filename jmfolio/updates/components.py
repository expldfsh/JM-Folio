"""JM components: jm_source and the jmcomic code it was checked with, updatable without a new JMFolio.

A component lives in components/jm/<version>/ in the program folder (on macOS next to JMFolio.app):
jm_source.py, the jmcomic package and component.json, {"version", "interface"}. JMFolio uses the newest
component whose interface it knows; without one it uses the copy it was built with. Native libraries
such as curl_cffi always come from the program, so a component is plain Python. A component that fails
to load is renamed *.broken and not tried again. This module has no user interface.
"""
import importlib
import importlib.abc
import importlib.machinery
import json
import os
from pathlib import Path
import re
import shutil
import sys
import zipfile

from jmfolio.app_paths import program_data_dir

# The jm_source interface this JMFolio was built for.
INTERFACE = 10
NAMES = ("jm_source", "jmcomic")
BUILTIN_SOURCE = "jmfolio.jm.jm_source"


class ComponentError(Exception):
    """A component could not be installed or loaded."""


def base(folder=None):
    return program_data_dir(folder) / "components" / "jm"


def numbers(version):
    parts = []
    for part in str(version).replace("-", ".").split("."):
        if not part.isdigit():
            break
        parts.append(int(part))
    return tuple(parts)


def installed(folder=None):
    """The usable components, newest first, as (info, folder)."""
    found = []
    try:
        entries = list(base(folder).iterdir())
    except OSError:
        return []
    for entry in entries:
        if entry.suffix == ".broken" or not entry.is_dir():
            continue
        try:
            info = json.loads((entry / "component.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(info, dict) and info.get("interface") == INTERFACE and (entry / "jm_source.py").is_file():
            found.append((info, entry))
    found.sort(key=lambda item: numbers(item[0].get("version")), reverse=True)
    return found


class Finder(importlib.abc.MetaPathFinder):
    """Loads jm_source and jmcomic from one component folder, ahead of the copies built into JMFolio."""

    def __init__(self, folder):
        self.folder = str(folder)

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in NAMES:
            return None
        return importlib.machinery.PathFinder.find_spec(name, path if "." in name else [self.folder])


def forget_modules():
    for name in list(sys.modules):
        if name == BUILTIN_SOURCE or name.split(".")[0] in NAMES:
            del sys.modules[name]


def use(component_folder):
    """Load jm_source from component_folder, or the built-in copy when it is None. Returns the module."""
    sys.meta_path[:] = [finder for finder in sys.meta_path if not isinstance(finder, Finder)]
    forget_modules()
    importlib.invalidate_caches()
    if component_folder is not None:
        sys.meta_path.insert(0, Finder(component_folder))
    module = importlib.import_module("jm_source" if component_folder is not None else BUILTIN_SOURCE)
    if module.INTERFACE != INTERFACE:
        raise ComponentError(f"interface {module.INTERFACE}, expected {INTERFACE}")
    # A component must bring a jmcomic that loads; the built-in copy may lack it in a source run.
    if component_folder is not None and not module.version():
        raise ComponentError(f"jmcomic did not load: {module.MISSING}")
    module.new_control()
    return module


def set_aside(component):
    """Rename a component that does not load to *.broken: it is not tried, or downloaded, again."""
    component = Path(component)
    target = component.with_name(component.name + ".broken")
    shutil.rmtree(target, ignore_errors=True)
    try:
        component.rename(target)
    except OSError:
        pass


# The version of the jmcomic built into JMFolio, as numbers; load() sets it.
built_in = ()


def load(folder=None):
    """jm_source from the newest component that loads and is newer than the copy built into JMFolio,
    or the built-in one. Returns (module, component info with its "folder", or None)."""
    global built_in
    module = use(None)
    built_in = numbers(module.version())
    chosen, tried = None, False
    for info, component in installed(folder):
        if numbers(info.get("version")) <= built_in:
            break
        tried = True
        try:
            module, chosen = use(component), {**info, "folder": str(component)}
            break
        except Exception:
            set_aside(component)
    if chosen is None and tried:
        module = use(None)
    prune(chosen, folder)
    return module, chosen


def switch(component, info, current, folder=None):
    """Change to a newly installed component while JMFolio runs. If it does not load, it is set aside
    and the current one (info or None for the built-in copy) is loaded again. Returns (module, info)."""
    try:
        chosen = {**info, "folder": str(component)}
        module = use(component)
    except Exception:
        set_aside(component)
        try:
            return use(current["folder"] if current else None), current
        except Exception:
            return use(None), None
    prune(chosen, folder)
    return module, chosen


def prune(chosen, folder=None):
    """Remove what will not be used again: components no newer than the built-in copy, all but one of
    those older than the one in use (kept to go back to), set-aside ones that are no newer than it,
    and leftovers of an interrupted install."""
    in_use = numbers(chosen["version"]) if chosen else built_in
    usable = {component for _, component in installed(folder)}
    try:
        entries = list(base(folder).iterdir())
    except OSError:
        return
    kept_older = False
    for entry in sorted(entries, key=lambda entry: numbers(entry.name), reverse=True):
        version = numbers(entry.name)
        if entry.name.endswith(".new"):
            remove = True
        elif entry.name.endswith(".broken"):
            remove = version <= in_use
        elif entry not in usable:
            # Another JMFolio's interface: not this one's to judge.
            remove = False
        elif version <= built_in:
            remove = True
        elif version < in_use:
            remove, kept_older = kept_older, True
        else:
            remove = False
        if remove:
            shutil.rmtree(entry, ignore_errors=True)


def install(package, info, folder=None):
    """Unpack a downloaded component ZIP into components/jm/<version>/ and return that folder."""
    version = str(info.get("version", ""))
    if not numbers(version) or os.path.basename(version) != version:
        raise ComponentError(f"bad version {version!r}")
    target = base(folder) / version
    staging = base(folder) / (version + ".new")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(package) as archive:
            for member in archive.namelist():
                if member.startswith(("/", "\\")) or ".." in Path(member).parts or ":" in member:
                    raise ComponentError(f"unsafe path {member!r}")
            archive.extractall(staging)
        if not (staging / "jm_source.py").is_file() or not (staging / "jmcomic").is_dir():
            raise ComponentError("not a JM component")
        (staging / "component.json").write_text(json.dumps({"version": version, "interface": info.get("interface")}),
                                                encoding="utf-8")
        shutil.rmtree(target, ignore_errors=True)
        os.replace(staging, target)
    except (OSError, zipfile.BadZipFile) as error:
        raise ComponentError(str(error)) from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def make(jmcomic_folder, jm_source_file, target, version):
    """Pack a component ZIP from a jmcomic package folder and jm_source.py. Used by maintainers
    (tools/make_jm_component.py); component.json inside names its version and interface."""
    source = Path(jm_source_file).read_text(encoding="utf-8")
    found = re.search(r"^INTERFACE = (\d+)$", source, re.M)
    if not found or not numbers(version) or os.path.basename(version) != version:
        raise ComponentError("jm_source.py has no INTERFACE, or the version is not usable")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("jm_source.py", source)
        for path in sorted(Path(jmcomic_folder).rglob("*.py")):
            archive.write(path, "jmcomic/" + path.relative_to(jmcomic_folder).as_posix())
        archive.writestr("component.json", json.dumps({"version": version, "interface": int(found[1])}))
    return Path(target)


def package_info(package):
    """The version and interface a component ZIP names in its component.json."""
    try:
        with zipfile.ZipFile(package) as archive:
            info = json.loads(archive.read("component.json"))
        return {"version": str(info["version"]), "interface": int(info["interface"])}
    except (OSError, KeyError, ValueError, TypeError, zipfile.BadZipFile) as error:
        raise ComponentError(f"{package} is not a JM component: {error}") from error
