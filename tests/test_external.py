import os
import sys
import unittest
from unittest.mock import patch

from jmfolio import external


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
