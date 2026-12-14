import time
import tkinter as tk
import unittest

from PIL import Image

from jmfolio.ui import card_view
from jmfolio.ui.card_view import Thumbnails, clip, two_lines


class Font:
    """Stands in for a Tk font: a Chinese character is two units wide, any other character one."""

    def measure(self, text):
        return sum(2 if ord(character) > 0x2E7F else 1 for character in text)


class TextTests(unittest.TestCase):
    def test_text_that_fits_is_left_alone(self):
        self.assertEqual(clip("短标题", Font(), 6), "短标题")
        self.assertEqual(two_lines("  A   short  title ", Font(), 40), ["A short title"])

    def test_text_that_is_too_wide_ends_with_an_ellipsis_and_fits(self):
        for width in (1, 4, 9, 15):
            with self.subTest(width=width):
                cut = clip("一个很长很长的标题", Font(), width)
                self.assertTrue(cut.endswith("…"), cut)
                self.assertLessEqual(Font().measure(cut), max(width, 2))
        self.assertEqual(clip("abcdefgh", Font(), 5), "abcd…")

    def test_a_long_title_takes_two_lines_and_the_first_is_filled(self):
        title = "PORK! 請你不要再打擾為師工作了 一个很长很长的标题用来看两行之后怎么截断的效果"
        first, second = two_lines(title, Font(), 30)
        self.assertGreaterEqual(Font().measure(first), 28, first)
        self.assertLessEqual(Font().measure(first), 30)
        self.assertLessEqual(Font().measure(second), 30)
        self.assertTrue(second.endswith("…"), second)
        self.assertTrue(title.startswith(first))

    def test_a_latin_word_is_not_cut_in_two_when_it_began_not_far_back(self):
        self.assertEqual(two_lines("The quick brown fox jumps over the lazy dog", Font(), 22), ["The quick brown fox", "jumps over the lazy d…"])
        # A word longer than the line is cut where the line ends.
        self.assertEqual(two_lines("abcdefghijklmnopqrstuvwxyz0123456789", Font(), 10), ["abcdefghij", "klmnopqrs…"])


class ThumbnailTests(unittest.TestCase):
    """With a real Tk; skipped where there is no display."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        self.root.withdraw()
        self.arrived = []
        self.thumbnails = Thumbnails(self.root, lambda: self.arrived.append(True))
        self.addCleanup(self.finish)

    def finish(self):
        self.thumbnails.close()
        self.root.destroy()

    def wait(self, condition):
        for _ in range(200):
            self.root.update()
            if condition():
                return True
            time.sleep(0.01)
        return False

    def test_a_picture_is_made_in_the_background_and_then_kept(self):
        opened = []

        def load():
            opened.append(True)
            return Image.new("RGB", (300, 400), "navy")

        self.assertIsNone(self.thumbnails.get("a", load, (72, 96)))
        self.assertTrue(self.wait(lambda: self.arrived))
        photo = self.thumbnails.get("a", load, (72, 96))
        self.assertEqual((photo.width(), photo.height()), (72, 96))
        self.assertIs(self.thumbnails.get("a", load, (72, 96)), photo)
        self.assertEqual(len(opened), 1)
        # Another size of the same picture is another picture.
        self.assertIsNone(self.thumbnails.get("a", load, (150, 200)))
        self.assertTrue(self.wait(lambda: self.thumbnails.get("a", load, (150, 200)) is not None))
        self.assertEqual(len(opened), 2)

    def test_a_picture_that_cannot_be_read_is_not_tried_again(self):
        tries = []

        def load():
            tries.append(True)
            raise OSError("broken file")

        self.assertIsNone(self.thumbnails.get("bad", load, (72, 96)))
        self.assertTrue(self.wait(lambda: self.arrived))
        self.assertIsNone(self.thumbnails.get("bad", load, (72, 96)))
        self.root.update()
        self.assertEqual(len(tries), 1)
        self.assertIn(("bad", (72, 96)), self.thumbnails.failed)

    def test_only_the_last_used_are_kept_and_some_can_be_dropped(self):
        self.thumbnails.KEPT = 3
        load = lambda: Image.new("RGB", (30, 40), "gray")
        for name in ("a", "b", "c", "d"):
            self.thumbnails.get(name, load, (30, 40))
        self.assertTrue(self.wait(lambda: not self.thumbnails.pending))
        self.assertEqual(len(self.thumbnails.kept), 3)
        self.thumbnails.get(("jm", "1"), load, (30, 40))
        self.assertTrue(self.wait(lambda: not self.thumbnails.pending))
        self.thumbnails.forget(keep=lambda key: key[0] != "jm")
        self.assertEqual(len(self.thumbnails.kept), 2)
        self.assertNotIn((("jm", "1"), (30, 40)), self.thumbnails.kept)


class NameTests(unittest.TestCase):
    def test_the_views_have_names(self):
        self.assertEqual(card_view.VIEWS, ("list", "cards", "tiles"))


if __name__ == "__main__":
    unittest.main()
