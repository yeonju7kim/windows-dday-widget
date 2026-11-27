# -*- coding: utf-8 -*-
"""한국어 알림 입력과 로컬 알림 저장소 (Python 표준 라이브러리만 사용)."""

from contextlib import closing
from datetime import datetime, timedelta
import re
import sqlite3


def parse_reminder_request(request, now=None):
    """'오늘 오후 6시 30분에 약속 알림 줘'를 시각과 내용으로 변환한다."""
    now = datetime.now() if now is None else now
    match = re.fullmatch(
        r"\s*(?:오늘\s*)?(?P<period>오전|오후)?\s*"
        r"(?P<hour>\d{1,2})\s*(?:"
        r":\s*(?P<colon_minute>\d{2})|"
        r"시(?:\s*(?P<minute>\d{1,2})\s*분)?"
        r")\s*(?:에\s*)?(?:[|,]\s*)?(?P<message>.*?)\s*",
        request,
    )
    if match is None:
        raise ValueError("예: 18:30 약속 / 오후 6:30 약속 / 오늘 오후 6시 30분에 알림 줘")
    hour = int(match["hour"])
    minute = int(match["colon_minute"] or match["minute"] or 0)
    period = match["period"]
    if period:
        if not 1 <= hour <= 12:
            raise ValueError("오전/오후 시간은 1시부터 12시까지 입력하세요.")
        hour = hour % 12 + (12 if period == "오후" else 0)
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("시간은 00:00부터 23:59까지 입력하세요.")
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        raise ValueError("오늘 이미 지난 시간입니다. 앞으로 알림 받을 시간을 입력하세요.")
    message = re.sub(
        r"\s*(?:알림\s*(?:을\s*)?(?:설정\s*)?(?:해\s*)?(?:줘|주세요)?|"
        r"알려\s*(?:줘|주세요))\s*[.!?]*$",
        "", match["message"],
    ).strip() or "예약한 알림입니다."
    if len(message) > 200:
        raise ValueError("알림 내용은 200자 이내로 입력하세요.")
    return target, message


class ReminderStore:
    """위젯과 명령행에서 동시에 등록해도 유실되지 않도록 SQLite에 저장한다."""

    def __init__(self, path):
        self.path = path
        with closing(self._connect()) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    due TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'ringing', 'done', 'cancelled'))
                )
            """)

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=3)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, request, now=None):
        target, message = parse_reminder_request(request, now)
        due = target.isoformat(timespec="seconds")
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT INTO reminders (due, message) VALUES (?, ?)", (due, message)
            )
            return {"id": cursor.lastrowid, "due": due,
                    "message": message, "status": "pending"}

    def pending(self):
        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM reminders WHERE status IN ('pending', 'ringing') "
                "ORDER BY due, id"
            )]

    def due(self, now=None):
        now = datetime.now() if now is None else now
        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM reminders WHERE status IN ('pending', 'ringing') "
                "AND due <= ? ORDER BY due, id", (now.isoformat(timespec="seconds"),)
            )]

    def set_status(self, reminder_id, status):
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE reminders SET status = ? WHERE id = ?",
                         (status, reminder_id))

    def snooze(self, reminder_id, minutes=5, now=None):
        now = datetime.now() if now is None else now
        due = (now + timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "UPDATE reminders SET due = ?, status = 'pending' WHERE id = ?",
                (due, reminder_id),
            )
