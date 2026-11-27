# -*- coding: utf-8 -*-
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from reminders import ReminderStore, parse_reminder_request


class ReminderInputTests(unittest.TestCase):
    def test_short_and_natural_inputs(self):
        now = datetime(2026, 11, 27, 1, 0)
        cases = [
            ("6:30 약속", 6, 30, "약속"),
            ("18:30 약속", 18, 30, "약속"),
            ("오후 6:30 약속", 18, 30, "약속"),
            ("오늘 오후 6시 30분에 약속 알림 줘", 18, 30, "약속"),
            ("오늘 18:30에 회의 알려줘", 18, 30, "회의"),
            ("오늘 오후 6시 30분 | 저녁 약속", 18, 30, "저녁 약속"),
            ("오후 12시 점심", 12, 0, "점심"),
            ("오전 12시 30분 취침", 0, 30, "취침"),
            ("18:30", 18, 30, "예약한 알림입니다."),
        ]
        for request, hour, minute, message in cases:
            with self.subTest(request=request):
                # 자정 표현도 당일의 미래 시각으로 확인한다.
                reference = now.replace(hour=0, minute=0) if hour == 0 else now
                target, actual_message = parse_reminder_request(request, reference)
                self.assertEqual(target, reference.replace(hour=hour, minute=minute))
                self.assertEqual(actual_message, message)

    def test_invalid_or_past_times_do_not_roll_over(self):
        now = datetime(2026, 11, 27, 12, 0)
        for request in ("", "약속", "25:00 약속", "18:60 약속", "오후 0시 약속",
                        "오전 13시 약속", "내일 18:30 약속", "6:30 약속", "12:00 약속"):
            with self.subTest(request=request), self.assertRaises(ValueError):
                parse_reminder_request(request, now)


class ReminderStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name, "reminders.db"))
        self.store = ReminderStore(self.path)
        self.now = datetime(2026, 11, 27, 12, 0)

    def test_external_registration_persistence_and_acknowledgement(self):
        external = ReminderStore(self.path)
        reminder = external.add("18:30 약속", self.now)
        self.assertEqual(self.store.pending(), [reminder])
        self.assertEqual(self.store.due(self.now.replace(hour=18, minute=29, second=59)), [])
        due = self.now.replace(hour=18, minute=30)
        self.assertEqual(self.store.due(due), [reminder])
        self.store.set_status(reminder["id"], "ringing")
        # 확인하지 않고 종료했으면 다음 실행에서도 알림을 다시 띄운다.
        self.assertEqual(ReminderStore(self.path).due(due)[0]["status"], "ringing")
        self.store.set_status(reminder["id"], "done")
        self.assertEqual(external.pending(), [])
        self.assertEqual(external.due(due), [])

    def test_simultaneous_due_reminders_and_cancellation(self):
        later = self.store.add("18:30 약속", self.now)
        earlier = self.store.add("17:00 회의", self.now)
        cancelled = self.store.add("16:00 취소할 일정", self.now)
        self.store.set_status(cancelled["id"], "cancelled")
        self.assertEqual(self.store.due(self.now.replace(hour=19)), [earlier, later])

    def test_snooze_crosses_midnight(self):
        reminder = self.store.add("23:59 약속", self.now)
        self.store.set_status(reminder["id"], "ringing")
        self.store.snooze(reminder["id"], now=self.now.replace(hour=23, minute=59))
        self.assertEqual(self.store.pending()[0]["due"], "2026-11-28T00:04:00")
        self.assertEqual(self.store.due(datetime(2026, 11, 28, 0, 3, 59)), [])
        self.assertEqual(len(self.store.due(datetime(2026, 11, 28, 0, 4))), 1)

    def test_cli_registers_without_launching_widget(self):
        if datetime.now().time() >= datetime.now().replace(hour=23, minute=59, second=0).time():
            self.skipTest("오늘의 미래 시각이 없는 마지막 1분에는 CLI 등록 검사를 생략")
        for filename in ("dday_widget.pyw", "reminders.py"):
            shutil.copyfile(Path(__file__).with_name(filename), Path(self.temp.name, filename))
        result = subprocess.run(
            [sys.executable, str(Path(self.temp.name, "dday_widget.pyw")),
             "--remind", "23:59 CLI 약속"],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("알림 등록:", result.stdout)
        self.assertEqual(self.store.pending()[0]["message"], "CLI 약속")


if __name__ == "__main__":
    unittest.main()
