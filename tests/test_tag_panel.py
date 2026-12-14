"""Exercise real filter commands without starting the application or opening a user's library."""

import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from desktop_support import patch_for_test

from jmfolio import i18n
from jmfolio.desktop.app import Application
from jmfolio.library.library_store import read_settings, write_settings
from jmfolio.library.tags import NONE, TagOptions
from jmfolio.ui import theme
from jmfolio.ui.tag_panel import TagPanel


def tag_handlers(library, options):
    ui = Application()
    ui.library = library
    ui.tag_filter = options.included
    ui.hidden_tags = options.hidden
    ui.tag_counts = options.counts
    ui.filters.show_tag_row = Mock()
    ui.catalog.refresh = Mock()
    ui.footer.say = Mock()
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
        ui.filters.toggle_tag("aa")
        ui.catalog.refresh.assert_called_once_with(notice=False)
        ui.filters.toggle_hidden("aa")
        self.assertEqual(self.options.included, {})
        self.assertEqual(self.options.hidden, {"aa": "Aa"})
        ui.filters.toggle_tag("aa")
        ui.filters.toggle_tag("bb", "Bb")
        self.assertEqual(self.options.included, {"bb": "Bb"})
        ui.filters.clear_tags()
        self.assertEqual(self.options.included, {})
        self.assertEqual(ui.filters.search_exclusions(), ["Aa"])
        self.assertEqual(read_settings(self.library), {"theme": "dark", "hidden_tags": ["Aa"]})
        ui.filters.toggle_hidden("aa")
        self.assertEqual(read_settings(self.library)["hidden_tags"], [])
        self.assertEqual(self.options.hidden, {})
        self.assertTrue(all(call.kwargs == {"notice": False} for call in ui.catalog.refresh.call_args_list))

    def test_save_failure_does_not_remove_an_included_tag(self):
        self.options.included["aa"] = "Aa"
        self.mock_write_settings = patch_for_test(
            self, "jmfolio.desktop.filters.write_settings", Mock(side_effect=OSError("read-only"))
        )
        self.ui.filters.toggle_hidden(NONE)
        self.mock_write_settings.assert_not_called()
        self.ui.filters.toggle_hidden("aa")
        self.ui.footer.say.assert_called_once()
        self.ui.catalog.refresh.assert_not_called()
        self.assertEqual(self.options.included, {"aa": "Aa"})
        self.assertEqual(self.options.hidden, {})

    def test_unhide_all_saves_once_and_keeps_the_original_state_if_saving_fails(self):
        self.options.included["aa"] = "Aa"
        self.options.hidden.update({"b": "B", "c": "C"})
        self.mock_write_settings = patch_for_test(
            self, "jmfolio.desktop.filters.write_settings", Mock(side_effect=OSError("read-only"))
        )
        self.ui.filters.set_hidden_tags({})
        self.ui.catalog.refresh.assert_not_called()
        self.assertEqual(self.options.hidden, {"b": "B", "c": "C"})
        self.mock_write_settings = patch_for_test(
            self, "jmfolio.desktop.filters.write_settings", Mock(wraps=write_settings)
        )
        self.ui.filters.set_hidden_tags({})
        self.mock_write_settings.assert_called_once()
        self.ui.catalog.refresh.assert_called_once_with(notice=False)
        self.assertEqual(self.options.included, {"aa": "Aa"})
        self.assertEqual(self.options.hidden, {})
        self.assertEqual(read_settings(self.library)["hidden_tags"], [])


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
        self.panel = TagPanel(
            self.root,
            self.library,
            self.options,
            lambda: 7,
            ui.filters.toggle_tag,
            ui.filters.toggle_hidden,
            ui.filters.clear_tags,
            lambda: ui.filters.set_hidden_tags({}),
            str,
            Mock(),
        )
        self.addCleanup(theme.listeners.remove, self.panel.recolor)
        self.addCleanup(self.panel.close)
        ui.catalog.refresh.side_effect = lambda **kw: self.panel.fill()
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
        c.yview_moveto(0.54)
        self.root.update()
        keys, top, origin = list(t.keys), c.canvasy(0), c.winfo_rooty()
        y = c.winfo_height() // 2
        key = keys[int((top + y) // t.height)]
        name, count, hide = (heading.winfo_x() + 10 for heading in t.headings[1:])
        self.options.counts.clear()
        self.click(name, y)
        self.assertEqual(self.options.included, {key: key.title()})
        self.assertEqual(panel.summary.cget("text"), i18n.tr("Matching books {matches}", matches=7))
        self.assertEqual(panel.included.title.cget("text"), i18n.tr("Included ({count})", count=1))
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

    def test_persisted_tags_are_visible_and_removable_during_an_unrelated_search(self):
        panel = self.panel
        panel.close()
        self.options.hidden["old"] = "Old"
        self.options.included["tag 003"] = "Tag 003"
        panel.fill(excluded=4)
        panel.show()
        panel.find.set("tag 1")
        self.root.update()
        self.assertFalse(panel.hidden_only)
        self.assertNotIn("old", panel.table.keys)
        self.assertTrue(panel.hidden.chips.buttons["old"].winfo_ismapped())
        self.assertTrue(panel.included.chips.buttons["tag 003"].winfo_ismapped())
        self.assertEqual(panel.hidden.title.cget("text"), i18n.tr("Hidden ({count})", count=1))
        self.assertEqual(
            panel.summary.cget("text"),
            i18n.tr("Showing {matches} · {excluded} hidden by tags", matches=7, excluded=4),
        )
        before = list(panel.table.keys)
        panel.hidden.chips.buttons["old"].invoke()
        self.root.update()
        self.assertEqual(self.options.hidden, {})
        self.assertEqual(read_settings(self.library)["hidden_tags"], [])
        self.assertEqual(self.options.included, {"tag 003": "Tag 003"})
        self.assertEqual(panel.find.get(), "tag 1")
        self.assertEqual(panel.table.keys, before)
        self.assertFalse(panel.hidden.clear.winfo_ismapped())

    def test_clear_actions_are_scoped_and_unhide_all_requires_confirmation(self):
        panel = self.panel
        self.table.activate("tag 002", hide=True)
        self.table.activate("tag 003", hide=True)
        self.table.activate("tag 001")
        self.root.update()
        panel.included.clear.invoke()
        self.root.update()
        self.assertFalse(panel.included.clear.winfo_ismapped())
        self.assertTrue(panel.hidden.clear.winfo_ismapped())
        self.assertEqual(self.options.included, {})
        self.assertEqual(read_settings(self.library)["hidden_tags"], ["Tag 002", "Tag 003"])
        self.table.activate("tag 001")
        panel.find.set("002")
        with patch("jmfolio.ui.tag_panel.dialogs.confirm_action", side_effect=[False, True]) as confirm:
            panel.hidden.clear.invoke()
            self.assertEqual(len(self.options.hidden), 2)
            panel.hidden.clear.invoke()
            self.assertEqual(confirm.call_count, 2)
        self.assertEqual(read_settings(self.library)["hidden_tags"], [])
        self.assertEqual(self.options.included, {"tag 001": "Tag 001"})
        self.assertEqual(panel.find.get(), "002")

    def test_older_exclusion_hiding_current_matches_is_visible_even_when_chips_overflow(self):
        panel = self.panel
        keys = list(self.table.keys)
        self.options.hidden.update({k: k for k in keys[:50]})
        panel.fill()
        self.root.update()
        self.assertFalse(panel.hidden.chips.buttons[keys[0]].winfo_ismapped())
        self.options.hidden_counts[keys[0]] = 1
        panel.fill(excluded=1)
        self.root.update()
        old = panel.hidden.chips.buttons[keys[0]]
        self.assertTrue(old.winfo_ismapped())
        self.assertIn(i18n.tr(" · {count} hidden", count=1), old.cget("text"))
        self.options.hidden_counts[keys[0]] = 5
        panel.fill(excluded=5)
        self.assertIn(i18n.tr(" · {count} hidden", count=5), old.cget("text"))
        self.assertFalse(panel.hidden.chips.expanded)
        self.assertEqual(self.table.keys, keys)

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
        panel, chips = self.panel, self.panel.included.chips
        self.options.included["long"] = "A very long name " * 20
        panel.fill()
        self.root.update()
        self.assertFalse(chips.more.winfo_ismapped())
        self.assertTrue(chips.buttons["long"].cget("text").endswith("… ×"))
        self.options.included.update({key: key for key in self.table.keys[:28]})
        self.options.hidden.update({key: key for key in self.table.keys[30:58]})
        panel.fill()
        self.root.update()
        self.assertTrue(chips.more.winfo_ismapped())
        self.assertTrue(chips.buttons["tag 027"].winfo_ismapped())
        self.assertTrue(panel.hidden.chips.buttons["tag 057"].winfo_ismapped())
        hidden_count = sum(not button.winfo_ismapped() for button in chips.buttons.values())
        self.assertEqual(chips.more.cget("text"), i18n.tr("{count} more", count=hidden_count))
        chips.more.invoke()
        panel.hidden.chips.more.invoke()
        width, height = panel.window.minsize()
        panel.window.geometry(f"{width}x{height}")
        self.root.update()
        self.assertTrue(chips.expanded)
        self.assertTrue(panel.hidden.chips.expanded)
        self.assertGreaterEqual(self.canvas.winfo_height(), self.table.height)
        chips.buttons["long"].invoke()
        self.assertNotIn("long", self.options.included)
        panel.included.clear.invoke()
        self.assertFalse(chips.expanded)
        self.assertTrue(panel.hidden.chips.expanded)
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
