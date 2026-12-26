"""Windows native pixels and the independent library zoom."""

import ctypes
import sys
from unittest import TestCase
from unittest.mock import Mock, call, patch

from jmfolio.desktop import bootstrap
from jmfolio.desktop.startup import fit_window
from jmfolio.ui import dialogs, theme


class DpiTests(TestCase):
    def setUp(self):
        self.addCleanup(setattr, theme, "display_scale", theme.display_scale)
        self.addCleanup(setattr, theme, "zoom", theme.zoom)

    def test_source_launch_sets_awareness_before_creating_tk(self):
        steps = Mock()
        with (patch.object(sys, "platform", "win32"), patch.object(bootstrap, "FROZEN", False),
              patch.object(bootstrap, "enable_windows_dpi", steps.enable),
              patch("tkinter.Tk", steps.tk)):
            bootstrap.create_root()
        self.assertEqual(steps.mock_calls, [call.enable(), call.tk(className="Tk")])

    def test_host_policy_is_preserved_and_older_windows_can_fall_back(self):
        user = Mock()
        with patch.object(ctypes, "WinDLL", return_value=user, create=True):
            user.IsProcessDPIAware.return_value = True
            bootstrap.enable_windows_dpi()
            user.SetProcessDpiAwarenessContext.assert_not_called()
            user.SetProcessDPIAware.assert_not_called()
            user.IsProcessDPIAware.return_value = False
            user.SetProcessDpiAwarenessContext.return_value = False
            bootstrap.enable_windows_dpi()
            user.SetProcessDPIAware.assert_called_once_with()

    def test_windows_scaling_is_applied_once_to_explicit_pixels_and_not_to_points(self):
        for dpi in (96, 120, 144, 192):
            with self.subTest(dpi=dpi), patch.object(sys, "platform", "win32"):
                root = Mock()
                root.winfo_pixels.return_value = dpi
                theme.configure_scaling(root, 1.0)
                self.assertEqual(theme.px(360), round(360 * dpi / 96))
                self.assertEqual(theme.px(200), round(200 * dpi / 96))
                self.assertEqual(theme.zoom, 1.0)
                root.tk.call.assert_not_called()

    def test_user_zoom_scales_widgets_but_not_saved_window_bounds(self):
        root = Mock()
        root.winfo_pixels.return_value = 144
        root.tk.call.return_value = 2.0
        with patch.object(sys, "platform", "win32"):
            theme.configure_scaling(root, 1.25)
        root.tk.call.assert_called_with("tk", "scaling", 2.5)
        self.assertEqual(theme.px(320), 600)
        self.assertEqual(theme.display_px(1000), 1500)
        self.assertEqual(theme.zoom, 1.25)
        old = Mock(winfo_x=lambda: -1200, winfo_y=lambda: 90, winfo_width=lambda: 1080, winfo_height=lambda: 600)
        saved = dialogs.window_bounds(old)
        self.assertEqual(saved, dict(x=-800, y=60, width=720, height=400))
        near = Mock(winfo_rootx=lambda: 0, winfo_x=lambda: 0, winfo_rooty=lambda: 0, winfo_y=lambda: 0)
        with patch.object(dialogs, "screen_at", return_value=(-1920, 0, 0, 1080)):
            dialogs.fit_saved_window(root, near, saved, (800, 480), (650, 320))
        root.geometry.assert_called_once_with("1080x600+-1200+90")

    def test_window_minimum_does_not_exceed_small_scaled_display(self):
        theme.display_scale = 1.5
        root = Mock(winfo_screenwidth=lambda: 1366, winfo_screenheight=lambda: 768)
        fit_window(root, 1680, 1050, minimum=(820, 520))
        root.minsize.assert_called_once_with(1230, 603)
        root.geometry.assert_called_once_with("1306x603")

    def test_other_systems_keep_tk_scaling_and_do_not_reinterpret_pixels(self):
        root = Mock()
        root.tk.call.return_value = 1.5
        with patch.object(sys, "platform", "darwin"):
            theme.configure_scaling(root, 1.25)
        root.winfo_pixels.assert_not_called()
        root.tk.call.assert_called_with("tk", "scaling", 1.875)
        self.assertEqual(theme.px(160), 200)
        self.assertEqual(theme.display_px(160), 160)
