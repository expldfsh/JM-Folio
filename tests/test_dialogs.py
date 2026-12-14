import sys
from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from jmfolio import app_paths
from jmfolio.ui import dialogs

SENTENCE = "JMFolio 会把漫画、封面、阅读进度和设置都放在这一个文件夹里，这个文件夹叫「书库」。"


class LauncherLocationTests(unittest.TestCase):
    def test_launcher_uses_program_folder_or_explicit_destination(self):
        with TemporaryDirectory() as work:
            base = Path(work)
            program = base / "program"
            chosen = base / "chosen menu"
            with patch.object(app_paths, "program_dir", return_value=program):
                self.assertTrue(app_paths.install_linux_launcher().samefile(program / "JMFolio.desktop"))
                self.assertTrue(app_paths.install_linux_launcher(chosen).samefile(chosen / "JMFolio.desktop"))
            self.assertEqual({p.parent for p in base.rglob("JMFolio.desktop")}, {program, chosen})


class Font:
    """Stands in for a Tk font: a Chinese character is two units wide, any other character one."""

    def measure(self, text):
        return sum(2 if dialogs.wide(character) else 1 for character in text)


def lines(text, width):
    return dialogs.wrap(text, Font(), width).split("\n")


class Screen:
    """Stands in for a window on a desktop of two screens: the first is 1000 by 800, and another of the same
    size is to its left, where coordinates are negative. A window at x, y of width by height, shown or not."""

    def __init__(self, x=0, y=0, width=0, height=0, shown=True, inner=(0, 0)):
        self.place, self.shown, self.inner = (x, y, width, height), shown, inner

    def winfo_viewable(self):
        return self.shown

    def winfo_toplevel(self):
        return self

    def winfo_x(self):
        return self.place[0]

    def winfo_y(self):
        return self.place[1]

    def winfo_rootx(self):
        # Where the contents start, inside the system's frame.
        return self.place[0] + self.inner[0]

    def winfo_rooty(self):
        return self.place[1] + self.inner[1]

    def winfo_width(self):
        return self.place[2]

    def winfo_height(self):
        return self.place[3]

    def winfo_screenwidth(self):
        return 1000

    def winfo_screenheight(self):
        return 800

    @staticmethod
    def room(widget, x, y):
        return (-1000, 0, 0, 800) if x < 0 else (0, 0, 1000, 800)


class PlaceTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(dialogs, "screen_at", Screen.room)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_window_opens_in_the_middle_of_the_screen_its_main_window_is_on(self):
        # Wherever the main window is on the screen.
        for near in (Screen(100, 50, 800, 600), Screen(0, 0, 300, 200), Screen(650, 500, 300, 250)):
            with self.subTest(near=near.place):
                self.assertEqual(dialogs.screen_middle(Screen(), 400, 200, near), (300, 300))

    def test_also_on_a_screen_to_the_left_of_the_first(self):
        self.assertEqual(dialogs.screen_middle(Screen(), 400, 200, Screen(-900, 100, 800, 600)), (-700, 300))

    def test_the_frame_around_the_contents_is_counted_as_it_is_around_the_main_window(self):
        framed = Screen(100, 50, 800, 600, inner=(8, 31))
        self.assertEqual(dialogs.screen_middle(Screen(), 400, 200, framed), (292, 280))

    def test_a_window_larger_than_the_screen_starts_at_its_corner(self):
        self.assertEqual(dialogs.screen_middle(Screen(), 1200, 900, Screen(100, 50, 800, 600)), (0, 0))
        self.assertEqual(dialogs.screen_middle(Screen(), 1200, 900, Screen(-900, 100, 800, 600)), (-1000, 0))

    def test_saved_task_window_can_stay_on_a_monitor_left_of_the_library(self):
        window = Mock()
        dialogs.fit_saved_window(window, Screen(), dict(x=-830, y=90, width=750, height=415), (700, 420), (600, 320))
        window.geometry.assert_called_once_with("750x415+-830+90")

    def test_task_window_recovers_from_removed_monitor_or_invalid_settings(self):
        near = Screen(30, 40, 900, 650, inner=(8, 31))
        for saved in [None, {}, "bad", dict(x=4000, y=3000, width=700, height=420)]:
            window = Mock(winfo_screenwidth=lambda: 1000, winfo_screenheight=lambda: 800)
            dialogs.fit_saved_window(window, near, saved, (700, 420), (600, 320))
            window.geometry.assert_called_once_with("700x420+142+170")
        window = Mock()
        dialogs.fit_saved_window(window, near, dict(x=40, y=30, width=1200, height=870), (700, 420), (1100, 800))
        window.geometry.assert_called_once_with("984x761+0+0")
        window.minsize.assert_called_once_with(984, 761)

    def test_without_a_window_on_screen_it_is_the_middle_of_the_first_screen(self):
        for near in (None, Screen(-900, 100, 800, 600, shown=False)):
            with self.subTest(near=near):
                self.assertEqual(dialogs.screen_middle(Screen(), 400, 200, near), (300, 300))



class WrapTests(unittest.TestCase):
    def test_chinese_wraps_between_characters_not_after_a_latin_word(self):
        wrapped = lines(SENTENCE, 40)
        widths = [Font().measure(line) for line in wrapped]
        self.assertTrue(all(width <= 40 for width in widths), wrapped)
        # Tk would end the first line after "JMFolio", at the only space.
        self.assertGreaterEqual(widths[0], 20, wrapped)
        self.assertEqual("".join(wrapped), SENTENCE)

    def test_a_short_paragraph_gets_even_lines(self):
        for width in (30, 40, 50, 60, 70):
            wrapped = lines(SENTENCE, width)
            widths = [Font().measure(line) for line in wrapped]
            with self.subTest(width=width):
                # No last line of a few characters on their own.
                self.assertGreaterEqual(min(widths), max(widths) - 8, wrapped)
        self.assertEqual(lines(SENTENCE, 200), [SENTENCE])

    def test_a_long_paragraph_fills_its_lines(self):
        wrapped = lines("这是一段很长的说明文字，" * 12, 40)
        self.assertGreater(len(wrapped), dialogs.BALANCED)
        self.assertTrue(all(Font().measure(line) >= 34 for line in wrapped[:-1]), wrapped)

    def test_punctuation_stays_off_the_start_and_the_end_of_lines(self):
        text = SENTENCE + "（已有的文件不会被改动），《标题》、「作者」和【标签】都在。"
        for width in range(10, 70):
            wrapped = lines(text, width)
            with self.subTest(width=width):
                self.assertTrue(all(line[0] not in dialogs.NO_LINE_START for line in wrapped[1:]), wrapped)
                self.assertTrue(all(line[-1] not in dialogs.NO_LINE_END for line in wrapped[:-1]), wrapped)
                self.assertEqual("".join(wrapped), text)

    def test_latin_words_stay_whole(self):
        text = "打开 Recently Deleted 文件夹里的 catalog.sqlite 文件，或用 Library → Switch library… 更换"
        for width in range(16, 50):
            wrapped = lines(text, width)
            with self.subTest(width=width):
                for word in ("Recently", "Deleted", "catalog.sqlite", "Library", "Switch", "library…"):
                    self.assertTrue(any(word in line for line in wrapped), (word, wrapped))

    def test_text_without_chinese_is_left_to_tk(self):
        text = "A plain English sentence that is much longer than the width."
        self.assertEqual(dialogs.wrap(text, Font(), 10), text)

    def test_paragraphs_are_kept(self):
        self.assertEqual(lines("第一段文字\n\n第二段文字比较长一些", 12), ["第一段文字", "", "第二段文字", "比较长一些"])


class PathTests(unittest.TestCase):
    def test_a_path_breaks_after_folder_names(self):
        path = r"C:\Users\someone\AppData\Local\Programs\JMFolio\Data"
        wrapped = dialogs.wrap_path(path, Font(), 30).split("\n")
        self.assertEqual("".join(wrapped), path)
        self.assertTrue(all(Font().measure(line) <= 30 for line in wrapped), wrapped)
        self.assertTrue(all(line.endswith("\\") for line in wrapped[:-1]), wrapped)
        self.assertEqual(dialogs.wrap_path("/home/someone/Apps/JMFolio/Data", Font(), 100), "/home/someone/Apps/JMFolio/Data")

    def test_a_name_longer_than_a_line_is_cut(self):
        path = "D:\\" + "x" * 50 + "\\Data"
        wrapped = dialogs.wrap_path(path, Font(), 20).split("\n")
        self.assertEqual("".join(wrapped), path)
        self.assertTrue(all(Font().measure(line) <= 20 for line in wrapped), wrapped)


class SizeTests(unittest.TestCase):
    def test_sizes_use_the_unit_that_fits(self):
        cases = ((512, "0 KB"), (3 * 1024, "3 KB"), (5 * 1024 ** 2, "5.0 MB"), (int(1.5 * 1024 ** 3), "1.5 GB"),
                 (250 * 1024 ** 3, "250 GB"), (3 * 1024 ** 4, "3.0 TB"), (5000 * 1024 ** 4, "5000 TB"))
        for count, text in cases:
            with self.subTest(count=count):
                self.assertEqual(dialogs.size_text(count), text)


class DefaultLibraryTests(unittest.TestCase):
    def test_the_default_library_is_with_the_program_except_on_macos(self):
        for platform in ("win32", "linux"):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                self.assertEqual(app_paths.default_library(), app_paths.program_dir() / "Data")
        with patch.object(sys, "platform", "darwin"):
            self.assertEqual(app_paths.default_library(), Path.home() / "Documents" / "JMFolio")


if __name__ == "__main__":
    unittest.main()
