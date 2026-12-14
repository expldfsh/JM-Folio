import os
import re
import tkinter as tk
import unittest
from tkinter import ttk
from unittest.mock import patch

from jmfolio.ui import theme

LIGHT, DARK = theme.PALETTES["light"], theme.PALETTES["dark"]


class PaletteTests(unittest.TestCase):
    def test_read_action_keeps_text_legible_in_every_interactive_state(self):
        def luminance(color):
            def linear(value):
                value /= 255
                return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            return sum(weight * linear(channel) for weight, channel in
                       zip((0.2126, 0.7152, 0.0722), bytes.fromhex(color[1:])))

        for palette in (LIGHT, DARK):
            for role in ("read_bg", "read_hover", "read_pressed"):
                low, high = sorted(map(luminance, (palette[role], palette["read_fg"])))
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)

    def test_both_palettes_have_every_role(self):
        self.assertEqual(sorted(LIGHT), sorted(DARK))
        for role in theme.BACK + theme.FORE:
            self.assertIn(role, LIGHT)

    def test_a_color_leads_back_to_one_role(self):
        for palette in (LIGHT, DARK):
            for group in (theme.BACK, theme.FORE):
                colors = [palette[role] for role in group]
                self.assertEqual(len(set(colors)), len(colors), colors)

    def test_colors_are_written_one_way(self):
        for palette in (LIGHT, DARK):
            for role, value in palette.items():
                self.assertTrue(re.fullmatch(r"#[0-9a-f]{6}", value), (role, value))

    def test_a_color_changes_by_the_role_its_option_implies(self):
        self.assertEqual(theme.swap("#DCDAD5", "background", LIGHT, DARK), DARK["frame"])
        self.assertEqual(theme.swap("white", "fieldbackground", LIGHT, DARK), DARK["window"])
        self.assertEqual(theme.swap("black", "foreground", LIGHT, DARK), DARK["text"])
        self.assertEqual(theme.swap("#000000", "insertcolor", LIGHT, DARK), DARK["text"])
        self.assertEqual(theme.swap(DARK["muted"], "foreground", DARK, LIGHT), LIGHT["muted"])
        # White text on a selection stays white; the reader's page area is in neither palette.
        self.assertIsNone(theme.swap("#ffffff", "selectforeground", LIGHT, DARK))
        self.assertIsNone(theme.swap("#151b1b", "background", LIGHT, DARK))
        self.assertIsNone(theme.swap("", "foreground", LIGHT, DARK))

    def test_the_saved_choice_or_the_system_decides(self):
        for system, expected in (("dark", "dark"), ("light", "light")):
            with patch.dict(os.environ, {"JMFOLIO_THEME": system}):
                self.assertEqual(theme.resolve("system"), expected)
                self.assertEqual(theme.resolve(None), expected)
                self.assertEqual(theme.resolve("something else"), expected)
                self.assertEqual(theme.resolve("light"), "light")
                self.assertEqual(theme.resolve("dark"), "dark")

    def test_a_system_that_does_not_say_is_light(self):
        with patch.dict(os.environ, {"JMFOLIO_THEME": ""}), patch.object(theme.sys, "platform", "linux"):
            self.assertEqual(theme.resolve("system"), "light")


class StyleTests(unittest.TestCase):
    """With a real Tk; skipped where there is no display."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        self.root.withdraw()
        self.addCleanup(self.finish)
        theme.name = "light"
        self.style = theme.start(self.root)

    def finish(self):
        theme.name = "light"
        theme.listeners.clear()
        self.root.destroy()

    def styles(self):
        """What every style sets, plainly and by state, with colors written one way."""
        call, split = self.root.tk.call, self.root.tk.splitlist
        plain = lambda value: theme.NAMED.get(str(value).lower(), str(value))
        state = lambda spec: "" if str(spec) in ("", "()") else str(spec)
        found = {}
        for name in theme.style_names(self.root):
            settings, maps = split(call("ttk::style", "configure", name)), split(call("ttk::style", "map", name))
            entry = ({str(option): plain(value) for option, value in zip(settings[::2], settings[1::2])},
                     {str(option): [(state(spec), plain(value)) for spec, value in zip(split(states)[::2], split(states)[1::2])]
                      for option, states in zip(maps[::2], maps[1::2])})
            if any(entry):
                found[name] = entry
        return found

    def test_dark_and_back_gives_the_first_colors_again(self):
        self.style.configure("Tab.TRadiobutton", foreground=theme.color("muted"))
        self.style.map("Tab.TRadiobutton", foreground=[("selected", theme.color("strong"))])
        before = self.styles()
        theme.apply(self.root, "dark")
        self.assertEqual(self.style.lookup(".", "background"), DARK["frame"])
        self.assertEqual(self.style.lookup(".", "foreground"), DARK["text"])
        self.assertEqual(self.style.lookup("TEntry", "fieldbackground"), DARK["window"])
        self.assertEqual(self.style.lookup("Treeview", "background", ["selected"]), DARK["selectbg"])
        self.assertEqual(self.style.lookup("TButton", "background", ["active"]), DARK["lighter"])
        self.assertEqual(self.style.lookup("Tab.TRadiobutton", "foreground"), DARK["muted"])
        self.assertEqual(self.style.lookup("Tab.TRadiobutton", "foreground", ["selected"]), DARK["strong"])
        self.assertEqual(self.style.lookup("TProgressbar", "background"), DARK["bar"])
        self.assertNotIn(LIGHT["frame"], str(self.styles()))
        theme.apply(self.root, "light")
        self.assertEqual(self.styles(), before)

    def test_primary_and_delete_actions_follow_live_theme_changes(self):
        for name in ("light", "dark", "light"):
            theme.apply(self.root, name)
            self.assertEqual(self.root.read_font.actual("weight"), "bold")
            for state, color in (((), "read_bg"), (("active",), "read_hover"),
                                 (("active", "pressed"), "read_pressed")):
                self.assertEqual(self.style.lookup("Read.TButton", "background", state), theme.color(color))
                self.assertEqual(self.style.lookup("Read.TButton", "foreground", state), theme.color("read_fg"))
            self.assertEqual(self.style.lookup("Delete.TButton", "foreground", ("active",)), theme.color("error"))

    def test_widgets_that_exist_change_and_other_colors_stay(self):
        window = tk.Toplevel(self.root)
        window.withdraw()
        text = tk.Text(window, background=theme.color("frame"))
        label = ttk.Label(window, foreground=theme.color("muted"))
        plain = ttk.Label(window)
        page = tk.Canvas(window, background="#151b1b")
        theme.apply(self.root, "dark")
        self.assertEqual(str(self.root.cget("background")), DARK["frame"])
        self.assertEqual(str(window.cget("background")), DARK["frame"])
        self.assertEqual((str(text.cget("background")), str(text.cget("foreground"))), (DARK["frame"], DARK["text"]))
        self.assertEqual(str(label.cget("foreground")), DARK["muted"])
        self.assertEqual(str(plain.cget("foreground")), "")
        self.assertEqual(str(page.cget("background")), "#151b1b")
        # What is made afterwards starts in the palette in use.
        later = tk.Toplevel(self.root)
        later.withdraw()
        self.assertEqual(str(later.cget("background")), DARK["frame"])
        self.assertEqual(str(tk.Text(later).cget("background")), DARK["window"])
        theme.apply(self.root, "light")
        self.assertEqual((str(text.cget("background")), str(label.cget("foreground")), str(later.cget("background"))),
                         (LIGHT["frame"], LIGHT["muted"], LIGHT["frame"]))

    def test_listeners_hear_of_a_change_and_not_of_the_same_palette_again(self):
        heard = []
        theme.listeners.append(lambda: heard.append(theme.name))
        theme.apply(self.root, "light")
        theme.apply(self.root, "dark")
        theme.apply(self.root, "dark")
        theme.apply(self.root, "unknown")
        self.assertEqual(heard, ["dark"])
        self.assertTrue(theme.dark())


if __name__ == "__main__":
    unittest.main()
