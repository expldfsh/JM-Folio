"""Exercise real filter commands without starting the application or opening a user's library."""
import ast
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock

import i18n
from library_store import read_settings, write_settings
from tag_panel import TagPanel
from tags import NONE, TagOptions
import theme


def tag_handlers(library, options):
    path = Path(__file__).resolve().parents[1] / "folio.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {"toggle_tag", "toggle_hidden", "set_hidden_tags", "clear_tags", "search_exclusions"}
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    ui = dict(library=library, tag_filter=options.included, hidden_tags=options.hidden, tag_counts=options.counts,
              NO_TAGS=NONE, HIDDEN_SETTING="hidden_tags", read_settings=read_settings, write_settings=write_settings,
              tr=i18n.tr, show_tag_row=Mock(), refresh=Mock(), say=Mock())
    exec(compile(tree, str(path), "exec"), ui)
    return ui


class TagCommandTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.library = Path(directory.name)
        self.options = TagOptions({}, {}, {"aa": ["Aa", 10]}, {})
        self.ui = tag_handlers(self.library, self.options)

    def test_hiding_is_explicit_persistent_and_mutually_exclusive(self):
        ui = self.ui
        write_settings(self.library, {"theme": "dark"})
        ui["toggle_tag"]("aa")
        ui["refresh"].assert_called_once_with(notice=False)
        ui["toggle_hidden"]("aa")
        self.assertEqual(self.options.included, {})
        self.assertEqual(self.options.hidden, {"aa": "Aa"})
        ui["toggle_tag"]("aa")
        ui["toggle_tag"]("bb", "Bb")
        self.assertEqual(self.options.included, {"bb": "Bb"})
        ui["clear_tags"]()
        self.assertEqual(self.options.included, {})
        self.assertEqual(ui["search_exclusions"](), ["Aa"])
        self.assertEqual(read_settings(self.library), {"theme": "dark", "hidden_tags": ["Aa"]})
        ui["toggle_hidden"]("aa")
        self.assertEqual(read_settings(self.library)["hidden_tags"], [])
        self.assertEqual(self.options.hidden, {})
        self.assertTrue(all(call.kwargs == {"notice": False} for call in ui["refresh"].call_args_list))

    def test_save_failure_does_not_remove_an_included_tag(self):
        self.options.included["aa"] = "Aa"
        self.ui["write_settings"] = Mock(side_effect=OSError("read-only"))
        self.ui["toggle_hidden"](NONE)
        self.ui["write_settings"].assert_not_called()
        self.ui["toggle_hidden"]("aa")
        self.ui["say"].assert_called_once()
        self.ui["refresh"].assert_not_called()
        self.assertEqual(self.options.included, {"aa": "Aa"})
        self.assertEqual(self.options.hidden, {})


class TagWidgetTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.addCleanup(self.root.destroy)
        self.addCleanup(setattr, theme, "name", theme.name)
        theme.name = "light"
        theme.start(self.root).configure("Chip.TButton", padding=(6, 1), width=0)
        self.root.update()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.library = Path(directory.name)
        counts = {f"tag {n:03}": [f"Tag {n:03}", 200 - n] for n in range(200)}
        self.options = TagOptions({}, {}, counts, {})
        ui = tag_handlers(self.library, self.options)
        self.panel = TagPanel(self.root, self.library, self.options, lambda: 7, ui["toggle_tag"],
                              ui["toggle_hidden"], ui["clear_tags"], str, Mock())
        self.addCleanup(theme.listeners.remove, self.panel.recolor)
        self.addCleanup(self.panel.close)
        ui["refresh"].side_effect = lambda **kw: self.panel.fill()
        self.panel.show()
        self.root.update()
        self.table = self.panel.table
        self.canvas = self.table.canvas

    def click(self, x, y):
        for event in ("<Motion>", "<ButtonPress-1>", "<ButtonRelease-1>"):
            self.canvas.event_generate(event, x=x, y=y)
        self.root.update()

    def test_repeated_clicks_and_hidden_view_preserve_coordinates_and_search(self):
        panel, t, c = self.panel, self.table, self.canvas
        panel.find.set("tag 0")
        self.root.update()
        c.yview_moveto(.54)
        self.root.update()
        keys, top, origin = list(t.keys), c.canvasy(0), c.winfo_rooty()
        y = c.winfo_height() // 2
        key = keys[int((top + y) // t.height)]
        name, count, hide = (heading.winfo_x() + 10 for heading in t.headings[1:])
        self.options.counts.clear()
        self.click(name, y)
        self.assertEqual(self.options.included, {key: key.title()})
        self.assertEqual(panel.summary.cget("text"), i18n.tr("Selected tags {count} · Matching books {matches}",
                                                            count=1, matches=7))
        self.assertEqual((t.keys, c.canvasy(0), c.winfo_rooty()), (keys, top, origin))
        self.click(count, y)
        self.assertIn(key, self.options.included)
        self.click(10, y)
        self.assertFalse(self.options.included)
        self.click(hide, y)
        self.click(name, y)
        self.assertIn(key, self.options.hidden)
        self.assertEqual((t.keys, c.canvasy(0), c.winfo_rooty()), (keys, top, origin))
        panel.hidden_button.invoke()
        panel.find.set("missing")
        self.assertEqual(t.keys, [])
        panel.clear_search.invoke()
        self.assertEqual(t.keys, [key])
        self.root.update()
        self.click(t.headings[3].winfo_x() + 10, t.height // 2)
        self.assertEqual(t.keys, [])
        panel.hidden_button.invoke()
        self.root.update()
        self.assertEqual(panel.find.get(), "tag 0")
        self.assertEqual((t.keys, c.canvasy(0), c.winfo_rooty()), (keys, top, origin))
        self.assertEqual(t.current, key)

    def test_sorting_hidden_tags_does_not_reorder_the_full_list(self):
        panel, table = self.panel, self.table
        self.options.hidden.update({"tag 002": "Tag 002", "tag 006": "Tag 006"})
        self.options.hidden_counts["tag 006"] = 99
        panel.fill()
        original = list(table.keys)
        panel.switch()
        self.root.update()
        self.assertFalse(table.headings[0].winfo_ismapped())
        table.headings[2].event_generate("<Button-1>")
        self.assertEqual(table.keys, ["tag 006", "tag 002"])
        panel.switch()
        self.root.update()
        self.assertTrue(table.headings[0].winfo_ismapped())
        self.assertEqual(table.keys, original)
        panel.switch()
        self.assertEqual(table.keys, ["tag 006", "tag 002"])

    def test_chip_overflow_and_long_label_leave_room_to_remove_tags(self):
        panel, chips = self.panel, self.panel.chips
        self.options.included["long"] = "A very long name " * 20
        panel.fill()
        self.root.update()
        self.assertFalse(chips.more.winfo_ismapped())
        self.assertTrue(chips.buttons["long"].cget("text").endswith("… ×"))
        self.options.included.update({key: key for key in self.table.keys[:28]})
        panel.fill()
        self.root.update()
        self.assertTrue(chips.more.winfo_ismapped())
        self.assertEqual(chips.more.cget("text"), i18n.tr("{count} more", count=28))
        chips.more.invoke()
        width, height = panel.window.minsize()
        panel.window.geometry(f"{width}x{height}")
        self.root.update()
        self.assertTrue(chips.expanded)
        self.assertGreaterEqual(self.canvas.winfo_height(), self.table.height)
        chips.buttons["long"].invoke()
        self.assertNotIn("long", self.options.included)
        panel.clear_button.invoke()
        self.assertFalse(chips.expanded)
        self.assertFalse(self.options.included)

    def test_keyboard_theme_and_saved_bounds(self):
        panel, c = self.panel, self.canvas
        c.focus_force()
        self.root.update()
        c.event_generate("<Down>")
        c.event_generate("<space>")
        self.root.update()
        self.assertIn("tag 001", self.options.included)
        theme.apply(self.root, "dark")
        c.event_generate("<Return>")
        self.root.update()
        self.assertFalse(self.options.included)
        c.event_generate("<Shift-space>")
        self.root.update()
        self.assertIn("tag 001", self.options.hidden)
        size = (panel.window.winfo_width(), panel.window.winfo_height())
        c.event_generate("<Escape>")
        self.root.update()
        self.assertFalse(panel.open())
        settings = read_settings(self.library)
        self.assertEqual(settings["hidden_tags"], ["Tag 001"])
        self.assertEqual(settings["tag_window"]["height"], size[1])
        panel.show(hidden_only=True)
        self.root.update()
        self.assertEqual(panel.table.keys, ["tag 001"])
        self.assertEqual((panel.window.winfo_width(), panel.window.winfo_height()), size)


if __name__ == "__main__":
    unittest.main()
