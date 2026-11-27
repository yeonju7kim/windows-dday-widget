# -*- coding: utf-8 -*-
"""실제 Tk 위젯으로 새로고침과 시계 설정의 회귀를 확인한다."""

import importlib.machinery
import importlib.util
import json
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from datetime import datetime
from unittest.mock import patch


loader = importlib.machinery.SourceFileLoader(
    "dday_widget", str(Path(__file__).with_name("dday_widget.pyw"))
)
spec = importlib.util.spec_from_loader(loader.name, loader)
widget_module = importlib.util.module_from_spec(spec)
loader.exec_module(widget_module)


class WidgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name, "config.txt")
        self.state = Path(self.temp.name, "widget_state.json")
        self.config.write_text("2099-12-25 12:00 | Test\n", encoding="utf-8")
        self.state.write_text(json.dumps({
            "x": 40, "y": 60, "alpha": 0.75, "scale": 0.8,
            "topmost": False, "locked": True,
        }), encoding="utf-8")
        self.paths = patch.multiple(
            widget_module, CONFIG_PATH=str(self.config), STATE_PATH=str(self.state),
            REMINDERS_PATH=str(Path(self.temp.name, "reminders.db")),
        )
        self.paths.start()
        self.addCleanup(self.paths.stop)
        self.widget = self.make_widget()
        self.addCleanup(self.close_widget)
        self.callback_errors = []
        self.widget.root.report_callback_exception = (
            lambda *error: self.callback_errors.append(error)
        )

    def make_widget(self):
        with patch.object(tk.Tk, "mainloop"):
            widget = widget_module.DDayWidget()
        widget.root.withdraw()
        widget.root.update_idletasks()
        return widget

    def close_widget(self):
        self.widget.close()
        self.assertEqual(self.callback_errors, [])

    def timer_ids(self):
        return self.widget.root.tk.call("after", "info")

    def test_reload_keeps_window_settings_and_single_timer(self):
        widget = self.widget
        widget.open_appearance()
        widget.root.update_idletasks()
        root_id = widget.root.winfo_id()
        old_label = widget.rows[0][1]
        timer = widget._clock_after_id
        position = (widget.root.winfo_x(), widget.root.winfo_y())
        original_state = widget.state.copy()
        self.config.write_text(
            "2099-12-26 | Later\n# comment\ninvalid\n2099-12-24 09:30 | Earlier\n",
            encoding="utf-8-sig",
        )

        for _ in range(10):
            widget.reload()
        widget.root.update_idletasks()

        self.assertEqual(widget.root.winfo_id(), root_id)
        self.assertFalse(old_label.winfo_exists())
        self.assertTrue(widget.settings_win.winfo_exists())
        self.assertEqual([name for _, name in widget.entries], ["Earlier", "Later"])
        self.assertEqual(len(widget.rows), 2)
        self.assertTrue(all(label.cget("text") for _, label, _ in widget.rows))
        self.assertEqual(widget._clock_after_id, timer)
        self.assertEqual(tuple(self.timer_ids()), (timer,))
        self.assertEqual(widget.state, original_state)
        self.assertEqual((widget.root.winfo_x(), widget.root.winfo_y()), position)
        self.assertTrue(widget.clock_var.get())
        self.assertTrue(widget.locked)
        self.assertFalse(widget.topmost_var.get())
        self.assertAlmostEqual(widget.root.attributes("-alpha"), 0.75)

    def test_clock_menu_toggle_persists_across_reload_and_restart(self):
        widget = self.widget
        clock_index = next(
            i for i in range(widget.menu.index("end") + 1)
            if widget.menu.type(i) == "checkbutton"
            and widget.menu.entrycget(i, "label") == "현재 시간 표시"
        )
        self.assertRegex(widget.clock_time_lbl.cget("text"), r"^\d{2}:\d{2}:\d{2}$")
        for _ in range(5):
            widget.menu.invoke(clock_index)
            self.assertIsNone(widget.clock_time_lbl)
            widget.reload()
            self.assertIsNone(widget.clock_time_lbl)
            self.assertFalse(json.loads(self.state.read_text())["show_clock"])
            widget.menu.invoke(clock_index)
            self.assertIsNotNone(widget.clock_time_lbl)
        widget.menu.invoke(clock_index)
        self.assertEqual(len(self.timer_ids()), 1)
        widget.close()
        self.widget = self.make_widget()
        self.assertFalse(self.widget.clock_var.get())
        self.assertIsNone(self.widget.clock_time_lbl)

    def test_timer_keeps_ticking_after_reload_and_toggle_across_midnight(self):
        class Clock(datetime):
            current = datetime(2026, 11, 27, 23, 59, 59)

            @classmethod
            def now(cls):
                return cls.current

        widget = self.widget
        self.config.write_text("2026-11-28 12:00 | Tomorrow\n", encoding="utf-8")
        with patch.object(widget_module, "datetime", Clock):
            widget.reload()
            widget.clock_var.set(False)
            widget.toggle_clock()
            widget.clock_var.set(True)
            widget.toggle_clock()
            self.assertEqual(widget.clock_time_lbl.cget("text"), "23:59:59")
            self.assertEqual(widget.rows[0][1].cget("text"), "D-1")
            Clock.current = datetime(2026, 11, 28, 0, 0, 0)
            widget.root.after(1150, widget.root.quit)
            widget.root.mainloop()
            self.assertEqual(widget.clock_time_lbl.cget("text"), "00:00:00")
            self.assertEqual(widget.clock_date_lbl.cget("text"), "2026.11.28 (토)")
            self.assertEqual(widget.rows[0][1].cget("text"), "D-DAY")
            self.assertIn("0일 12:00:00 남음", widget.rows[0][2].cget("text"))
            self.assertEqual(len(self.timer_ids()), 1)

    def test_reload_handles_empty_file_and_read_failure(self):
        widget = self.widget
        original_rows = widget.rows
        timer = widget._clock_after_id
        with patch.object(widget_module, "load_entries", side_effect=PermissionError("busy")):
            with patch.object(widget_module.messagebox, "showerror") as showerror:
                widget.reload()
                showerror.assert_called_once()
        self.assertIs(widget.rows, original_rows)
        self.assertEqual(widget._clock_after_id, timer)

        for content in ("", "2099-12-25 | Restored\n", "# empty\n"):
            self.config.write_text(content, encoding="utf-8")
            widget.reload()
            self.assertEqual(len(widget.rows), 1 if "Restored" in content else 0)
            self.assertTrue(widget.clock_time_lbl.cget("text"))
            self.assertEqual(tuple(self.timer_ids()), (timer,))

    def test_reminder_popup_snooze_and_acknowledgement(self):
        widget = self.widget
        widget.open_reminders()
        widget.reminder_text_var.set("18:30 약속")
        with patch("reminders.datetime") as clock, patch.object(tk.Misc, "bell") as bell:
            clock.now.return_value = datetime(2026, 11, 27, 18, 0)
            widget.add_reminder()
            self.assertEqual(widget.reminder_text_var.get(), "")
            self.assertEqual(widget.reminder_listbox.size(), 1)
            reminder_id = widget.reminders.pending()[0]["id"]
            widget.reload()
            self.assertTrue(widget.reminder_win.winfo_exists())
            self.assertFalse(widget.alert_windows)

            clock.now.return_value = datetime(2026, 11, 27, 18, 30)
            widget.update_clock()
            alert = widget.alert_windows[reminder_id]
            self.assertTrue(alert["window"].attributes("-topmost"))
            self.assertEqual(alert["window"].cget("bg"), "#c92a35")
            self.assertTrue(widget.reminder_banner.winfo_manager())
            self.assertEqual(len(self.timer_ids()), 2)  # 시계 + 반복 알림 소리
            bell.assert_called_once()
            widget._check_reminders()
            self.assertEqual(len(widget.alert_windows), 1)
            bell.assert_called_once()

            widget._finish_reminder(reminder_id, snooze=True)
            self.assertFalse(widget.alert_windows)
            self.assertEqual(widget.reminder_banner.winfo_manager(), "")
            self.assertEqual(len(self.timer_ids()), 1)
            self.assertEqual(widget.reminders.pending()[0]["due"], "2026-11-27T18:35:00")
            widget._check_reminders()
            self.assertFalse(widget.alert_windows)
            clock.now.return_value = datetime(2026, 11, 27, 18, 35)
            widget._check_reminders()
            self.assertEqual(len(widget.alert_windows), 1)
            widget._finish_reminder(reminder_id)
            widget._check_reminders()
            self.assertFalse(widget.alert_windows)
            self.assertEqual(widget.reminders.pending(), [])
            self.assertEqual(widget.reminder_listbox.size(), 0)
            self.assertEqual(len(self.timer_ids()), 1)

    def test_unacknowledged_alert_returns_after_restart_with_clock_hidden(self):
        widget = self.widget
        reminder = widget.reminders.add("18:30 약속", datetime(2026, 11, 27, 18, 0))
        with patch("reminders.datetime") as clock, patch.object(tk.Misc, "bell"):
            clock.now.return_value = datetime(2026, 11, 27, 19, 0)
            widget.clock_var.set(False)
            widget.toggle_clock()
            widget._check_reminders()
            widget.reload()
            self.assertTrue(widget.reminder_banner.winfo_manager())
            self.assertEqual(len(widget.alert_windows), 1)
            widget.close()
            self.widget = self.make_widget()
            self.assertIsNone(self.widget.clock_time_lbl)
            self.assertIn(reminder["id"], self.widget.alert_windows)
            self.widget._finish_reminder(reminder["id"])

    def test_reminder_validation_and_cancel(self):
        widget = self.widget
        widget.open_reminders()
        widget.reminder_text_var.set("잘못된 입력")
        widget.add_reminder()
        self.assertTrue(widget.reminder_feedback_var.get())
        self.assertEqual(widget.reminders.pending(), [])
        with patch("reminders.datetime") as clock, patch.object(tk.Misc, "bell"):
            clock.now.return_value = datetime(2026, 11, 27, 18, 0)
            widget.reminder_text_var.set("18:30 약속")
            widget.add_reminder()
            clock.now.return_value = datetime(2026, 11, 27, 18, 30)
            widget._check_reminders()
            widget.reminder_listbox.selection_set(0)
            widget.cancel_reminder()
            self.assertEqual(widget.reminders.pending(), [])
            self.assertFalse(widget.alert_windows)
            self.assertEqual(len(self.timer_ids()), 1)


if __name__ == "__main__":
    unittest.main()
