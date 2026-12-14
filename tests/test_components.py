import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from jmfolio.updates import components

SOURCE = ("INTERFACE = {interface}\nMISSING = ''\n{extra}\ndef version():\n    import jmcomic\n    return jmcomic.__version__\n"
          "def new_control():\n    return object()\n")


def component_zip(path, version="9.9.9", interface=components.INTERFACE, extra=""):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("jm_source.py", SOURCE.format(interface=interface, extra=extra))
        archive.writestr("jmcomic/__init__.py", f"__version__ = {version!r}\n")
    return path


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        # Whatever a test loads, the built-in interface is back afterwards.
        self.addCleanup(components.use, None)

    def test_the_newest_component_is_used_with_its_own_jmcomic(self):
        for version in ("9.9.9", "10.0.1", "9.10.0"):
            components.install(component_zip(self.folder / f"{version}.zip", version), {"version": version, "interface": components.INTERFACE},
                               self.folder)
        module, info = components.load(self.folder)
        self.assertEqual((module.version(), info["version"]), ("10.0.1", "10.0.1"))
        self.assertTrue(Path(module.__file__).is_relative_to(self.folder))

    def test_without_a_component_the_built_in_interface_is_used(self):
        module, info = components.load(self.folder)
        self.assertIsNone(info)
        self.assertFalse(Path(module.__file__).is_relative_to(self.folder))
        self.assertEqual(module.INTERFACE, components.INTERFACE)

    def test_a_component_for_another_interface_is_ignored(self):
        for number, interface in enumerate((components.INTERFACE - 1, components.INTERFACE + 1)):
            components.install(component_zip(self.folder / f"{number}.zip", f"9.9.{number}", interface),
                               {"version": f"9.9.{number}", "interface": interface}, self.folder)
        self.assertEqual(components.installed(self.folder), [])

    def test_a_component_that_does_not_load_is_set_aside(self):
        components.install(component_zip(self.folder / "c.zip", extra="raise ImportError('broken')"),
                           {"version": "9.9.9", "interface": components.INTERFACE}, self.folder)
        module, info = components.load(self.folder)
        self.assertIsNone(info)
        self.assertTrue((components.base(self.folder) / "9.9.9.broken").is_dir())
        self.assertFalse(Path(module.__file__).is_relative_to(self.folder))

    def test_a_component_whose_jmcomic_does_not_load_is_set_aside(self):
        path = self.folder / "c.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("jm_source.py", SOURCE.format(interface=components.INTERFACE, extra="").replace(
                "    import jmcomic\n    return jmcomic.__version__", "    return ''"))
            archive.writestr("jmcomic/__init__.py", "")
        components.install(path, {"version": "9.9.9", "interface": components.INTERFACE}, self.folder)
        module, info = components.load(self.folder)
        self.assertIsNone(info)
        self.assertTrue((components.base(self.folder) / "9.9.9.broken").is_dir())

    def test_a_package_reaching_outside_its_folder_is_refused(self):
        path = component_zip(self.folder / "c.zip")
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("../escape.py", "")
        with self.assertRaises(components.ComponentError):
            components.install(path, {"version": "9.9.9", "interface": components.INTERFACE}, self.folder)
        self.assertFalse((self.folder / "escape.py").exists())
        self.assertEqual(components.installed(self.folder), [])

    def install(self, version, extra=""):
        return components.install(component_zip(self.folder / f"{version}.zip", version, extra=extra),
                                  {"version": version, "interface": components.INTERFACE}, self.folder)

    def test_the_built_in_copy_wins_when_it_is_as_new(self):
        self.install("1.0.0")
        module, info = components.load(self.folder)
        self.assertIsNone(info)
        self.assertFalse(Path(module.__file__).is_relative_to(self.folder))
        # It can never be chosen again, so it is removed.
        self.assertEqual(list(components.base(self.folder).iterdir()), [])

    def test_one_older_component_is_kept_to_go_back_to(self):
        for version in ("9.0.0", "9.1.0", "9.2.0"):
            self.install(version)
        components.load(self.folder)
        self.assertEqual(sorted(p.name for p in components.base(self.folder).iterdir()), ["9.1.0", "9.2.0"])

    def test_a_new_component_is_used_while_jmfolio_runs(self):
        self.install("9.0.0")
        _, current = components.load(self.folder)
        module, info = components.switch(self.install("9.1.0"), {"version": "9.1.0", "interface": components.INTERFACE}, current, self.folder)
        self.assertEqual((module.version(), info["version"]), ("9.1.0", "9.1.0"))
        self.assertTrue(Path(module.__file__).is_relative_to(components.base(self.folder) / "9.1.0"))

    def test_a_new_component_that_does_not_load_leaves_the_current_one(self):
        self.install("9.0.0")
        _, current = components.load(self.folder)
        broken = self.install("9.1.0", extra="raise ImportError('broken')")
        module, info = components.switch(broken, {"version": "9.1.0", "interface": components.INTERFACE}, current, self.folder)
        self.assertEqual((module.version(), info), ("9.0.0", current))
        self.assertTrue((components.base(self.folder) / "9.1.0.broken").is_dir())

    def test_a_component_package_records_its_version_and_interface(self):
        source = self.folder / "src"
        (source / "jmcomic").mkdir(parents=True)
        (source / "jmcomic" / "__init__.py").write_text("__version__ = '9.3.0'\n")
        (source / "jm_source.py").write_text(SOURCE.format(interface=components.INTERFACE, extra=""))
        package = components.make(source / "jmcomic", source / "jm_source.py", self.folder / "jm-component-9.3.0.zip", "9.3.0")
        self.assertEqual(components.package_info(package), {"version": "9.3.0", "interface": components.INTERFACE})
        target = components.install(package, components.package_info(package), self.folder)
        self.assertEqual(components.use(target).version(), "9.3.0")

    def test_the_component_note_records_version_and_interface(self):
        target = components.install(component_zip(self.folder / "c.zip"), {"version": "9.9.9", "interface": components.INTERFACE}, self.folder)
        self.assertEqual(json.loads((target / "component.json").read_text()), {"version": "9.9.9", "interface": components.INTERFACE})


if __name__ == "__main__":
    unittest.main()
