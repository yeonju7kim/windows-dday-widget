# -*- coding: utf-8 -*-
"""
바탕화면 디데이(D-Day) 위젯
- config.txt 의 날짜를 읽어 남은 일수와 시·분·초를 표시합니다.
- 현재 날짜와 시간을 표시하며, 오른쪽 클릭 메뉴에서 켜고 끌 수 있습니다.
- 마우스로 드래그하여 위치 이동(자동 저장), 오른쪽 클릭으로 메뉴를 엽니다.
- 오른쪽 클릭 → 모양 설정 에서 투명도/크기를 슬라이더로 조절합니다.
"""

import os
import sys
import json
import sqlite3
import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox
from datetime import datetime
from reminders import ReminderStore

# ── 경로 설정 (스크립트가 있는 폴더 기준) ─────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_PATH = os.path.join(BASE_DIR, "config.txt")
STATE_PATH = os.path.join(BASE_DIR, "widget_state.json")
REMINDERS_PATH = os.path.join(BASE_DIR, "reminders.db")

# ── 색상 / 모양 설정 ────────────────────────────────────────
BG_COLOR = "#1e1f29"      # 위젯 배경색
NAME_COLOR = "#9aa0b5"    # 이름 글자색
DDAY_COLOR = "#ffffff"    # D-숫자 글자색
SUB_COLOR = "#7b8194"     # 보조 글자색 (마감일/카운트다운)
ACCENT_COLOR = "#ff6b6b"  # 마감 임박/지남 강조색
KOR_FONT = "Malgun Gothic"  # 한글 지원 폰트 (윈도우 기본)
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]

# 글자 기본 크기 (크기 슬라이더가 이 값에 배율을 곱합니다)
BASE_NAME_SIZE = 11
BASE_DDAY_SIZE = 30
BASE_SUB_SIZE = 9


def load_entries():
    """config.txt 를 읽어 (목표시각, 이름) 목록을 돌려준다."""
    entries = []
    if not os.path.exists(CONFIG_PATH):
        return entries
    with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "|" not in line:
                continue
            left, name = line.split("|", 1)
            left, name = left.strip(), name.strip()
            target = None
            for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
                try:
                    target = datetime.strptime(left, fmt)
                    break
                except ValueError:
                    continue
            if target is not None:
                entries.append((target, name))
    # 가까운 날짜 순으로 정렬
    entries.sort(key=lambda e: e[0])
    return entries


def load_state():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    try:
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception:
        pass


class DDayWidget:
    def __init__(self):
        self.state = load_state()
        self.entries = load_entries()
        self.reminders = ReminderStore(REMINDERS_PATH)

        # 저장된 모양 값 (없으면 기본값)
        self.alpha = float(self.state.get("alpha", 0.92))   # 투명도 0.3~1.0
        self.scale = float(self.state.get("scale", 1.0))    # 크기 배율 0.6~2.0
        self.show_clock = self.state.get("show_clock", True)
        self.settings_win = None
        self.reminder_win = None
        self.alert_windows = {}
        self._reminder_list_snapshot = None
        self.content = None
        self._clock_after_id = None

        self.root = tk.Tk()
        self.root.title("D-Day")
        self.root.overrideredirect(True)          # 테두리 없는 창
        self.root.attributes("-alpha", self.alpha)
        self.root.attributes("-topmost", self.state.get("topmost", True))
        self.root.configure(bg=BG_COLOR)

        # 작업표시줄에 안 뜨게(가능한 경우)
        try:
            self.root.wm_attributes("-toolwindow", True)
        except Exception:
            pass

        # 크기 조절이 가능한 폰트 객체 (슬라이더가 size 만 바꿔주면 됨)
        self.f_name = tkfont.Font(family=KOR_FONT, size=BASE_NAME_SIZE)
        self.f_dday = tkfont.Font(family=KOR_FONT, size=BASE_DDAY_SIZE, weight="bold")
        self.f_sub = tkfont.Font(family=KOR_FONT, size=BASE_SUB_SIZE)

        # 위치 복원
        x = self.state.get("x")
        y = self.state.get("y")
        if x is not None and y is not None:
            self.root.geometry(f"+{int(x)}+{int(y)}")
        else:
            self.root.update_idletasks()
            sw = self.root.winfo_screenwidth()
            self.root.geometry(f"+{sw - 280}+{40}")

        self.rows = []
        self._build_ui()
        self._make_menu()
        self._bind_drag(self.root)
        self.locked = self.state.get("locked", False)

        self.apply_scale()   # 저장된 크기 배율 반영
        self.update_clock()
        self.root.mainloop()

    # ── UI 구성 ────────────────────────────────────────────
    def _build_ui(self):
        if self.content is not None:
            self.content.destroy()
        self.rows = []
        self.clock_date_lbl = None
        self.clock_time_lbl = None

        pad = tk.Frame(self.root, bg=BG_COLOR)
        self.content = pad
        pad.pack(padx=16, pady=12)
        self._bind_drag(pad)
        self.reminder_banner = tk.Label(
            pad, font=self.f_name, fg="#ffffff", bg="#c92a35",
            text="", padx=8, pady=6, wraplength=240,
        )
        self._bind_drag(self.reminder_banner)
        self._update_reminder_banner()

        if self.show_clock:
            self.clock_date_lbl = tk.Label(
                pad, text="", font=self.f_name,
                fg=NAME_COLOR, bg=BG_COLOR, anchor="w",
            )
            self.clock_date_lbl.pack(fill="x")
            self.clock_time_lbl = tk.Label(
                pad, text="", font=self.f_dday,
                fg=DDAY_COLOR, bg=BG_COLOR, anchor="w",
            )
            self.clock_time_lbl.pack(fill="x")
            self._bind_drag(self.clock_date_lbl)
            self._bind_drag(self.clock_time_lbl)

            sep = tk.Frame(pad, bg="#2e3040", height=1)
            sep.pack(fill="x", pady=8)
            self._bind_drag(sep)

        if not self.entries:
            lbl = tk.Label(
                pad,
                text="config.txt 에 날짜를 입력하세요\n(오른쪽 클릭 → 날짜 설정)",
                font=self.f_name, fg=NAME_COLOR, bg=BG_COLOR, justify="center",
            )
            lbl.pack()
            self._bind_drag(lbl)
            return

        for i, (target, name) in enumerate(self.entries):
            if i > 0:
                sep = tk.Frame(pad, bg="#2e3040", height=1)
                sep.pack(fill="x", pady=8)
                self._bind_drag(sep)

            block = tk.Frame(pad, bg=BG_COLOR)
            block.pack(fill="x")

            name_lbl = tk.Label(block, text=name, font=self.f_name,
                                 fg=NAME_COLOR, bg=BG_COLOR, anchor="w")
            name_lbl.pack(fill="x")

            dday_lbl = tk.Label(block, text="", font=self.f_dday,
                                fg=DDAY_COLOR, bg=BG_COLOR, anchor="w")
            dday_lbl.pack(fill="x")

            sub_lbl = tk.Label(block, text="", font=self.f_sub,
                               fg=SUB_COLOR, bg=BG_COLOR, anchor="w", justify="left")
            sub_lbl.pack(fill="x")

            for w in (block, name_lbl, dday_lbl, sub_lbl):
                self._bind_drag(w)

            self.rows.append((target, dday_lbl, sub_lbl))

    # ── 오른쪽 클릭 메뉴 ───────────────────────────────────
    def _make_menu(self):
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="모양 설정 (투명도·크기)...", command=self.open_appearance)
        self.menu.add_command(label="날짜 설정 (config.txt)", command=self.open_config)
        self.menu.add_command(label="알림 설정...", command=self.open_reminders)
        self.menu.add_command(label="새로고침", command=self.reload)
        self.menu.add_separator()
        self.clock_var = tk.BooleanVar(value=self.show_clock)
        self.menu.add_checkbutton(label="현재 시간 표시", variable=self.clock_var,
                                  command=self.toggle_clock)
        self.topmost_var = tk.BooleanVar(value=self.state.get("topmost", True))
        self.menu.add_checkbutton(label="항상 위에 표시", variable=self.topmost_var,
                                  command=self.toggle_topmost)
        self.lock_var = tk.BooleanVar(value=self.state.get("locked", False))
        self.menu.add_checkbutton(label="위치 잠금", variable=self.lock_var,
                                  command=self.toggle_lock)
        self.menu.add_separator()
        self.menu.add_command(label="닫기", command=self.close)
        self.root.bind("<Button-3>", self.show_menu)

    def show_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    # ── 모양 설정 창 (투명도/크기 슬라이더) ────────────────
    def open_appearance(self):
        # 이미 열려 있으면 앞으로 가져오기
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.deiconify()
            self.settings_win.lift()
            return

        win = tk.Toplevel(self.root)
        self.settings_win = win
        win.title("위젯 모양 설정")
        win.configure(bg=BG_COLOR)
        win.attributes("-topmost", True)
        win.resizable(False, False)

        wrap = tk.Frame(win, bg=BG_COLOR)
        wrap.pack(padx=18, pady=14)

        common = dict(bg=BG_COLOR, fg="#e6e8f0", highlightthickness=0,
                      troughcolor="#2e3040", activebackground=ACCENT_COLOR,
                      orient="horizontal", length=220, font=(KOR_FONT, 9),
                      sliderrelief="flat", bd=0)

        # 투명도 (30% ~ 100%)
        tk.Label(wrap, text="투명도", font=(KOR_FONT, 10, "bold"),
                 fg=NAME_COLOR, bg=BG_COLOR, anchor="w").pack(fill="x")
        self.alpha_scale = tk.Scale(wrap, from_=30, to=100, resolution=5,
                                    command=self.on_alpha, label="진하게  ↔  투명하게(낮을수록 투명)",
                                    **common)
        self.alpha_scale.set(int(round(self.alpha * 100)))
        self.alpha_scale.pack(fill="x", pady=(0, 10))

        # 크기 (60% ~ 200%)
        tk.Label(wrap, text="크기", font=(KOR_FONT, 10, "bold"),
                 fg=NAME_COLOR, bg=BG_COLOR, anchor="w").pack(fill="x")
        self.size_scale = tk.Scale(wrap, from_=60, to=200, resolution=10,
                                   command=self.on_scale, label="작게  ↔  크게 (%)",
                                   **common)
        self.size_scale.set(int(round(self.scale * 100)))
        self.size_scale.pack(fill="x", pady=(0, 6))

        tk.Checkbutton(
            wrap, text="현재 시간 표시", variable=self.clock_var,
            command=self.toggle_clock, font=(KOR_FONT, 10),
            bg=BG_COLOR, fg="#e6e8f0", selectcolor="#2e3040",
            activebackground=BG_COLOR, activeforeground="#ffffff",
        ).pack(anchor="w", pady=(6, 0))

        tk.Button(wrap, text="닫기", command=win.destroy,
                  bg="#2e3040", fg="#e6e8f0", activebackground="#3a3d52",
                  activeforeground="#ffffff", relief="flat", font=(KOR_FONT, 9),
                  padx=10, pady=2).pack(pady=(8, 0))

        # 설정 창은 위젯 근처에 띄우기
        win.update_idletasks()
        win.geometry(f"+{self.root.winfo_x()}+{self.root.winfo_y() + self.root.winfo_height() + 8}")

    def on_alpha(self, val):
        self.alpha = int(val) / 100.0
        self.root.attributes("-alpha", self.alpha)
        self.state["alpha"] = self.alpha
        save_state(self.state)

    def on_scale(self, val):
        self.scale = int(val) / 100.0
        self.apply_scale()
        self.state["scale"] = self.scale
        save_state(self.state)

    def apply_scale(self):
        """현재 배율을 각 폰트 크기에 반영한다."""
        self.f_name.configure(size=max(1, int(round(BASE_NAME_SIZE * self.scale))))
        self.f_dday.configure(size=max(1, int(round(BASE_DDAY_SIZE * self.scale))))
        self.f_sub.configure(size=max(1, int(round(BASE_SUB_SIZE * self.scale))))

    # ── 드래그 이동 ────────────────────────────────────────
    def _bind_drag(self, widget):
        widget.bind("<Button-1>", self.start_move)
        widget.bind("<B1-Motion>", self.do_move)
        widget.bind("<ButtonRelease-1>", self.end_move)

    def start_move(self, event):
        self._off_x = event.x_root - self.root.winfo_x()
        self._off_y = event.y_root - self.root.winfo_y()

    def do_move(self, event):
        if getattr(self, "locked", False):
            return
        x = event.x_root - self._off_x
        y = event.y_root - self._off_y
        self.root.geometry(f"+{x}+{y}")

    def end_move(self, event):
        if getattr(self, "locked", False):
            return
        self.state["x"] = self.root.winfo_x()
        self.state["y"] = self.root.winfo_y()
        save_state(self.state)

    # ── 메뉴 동작 ──────────────────────────────────────────
    def open_config(self):
        if not os.path.exists(CONFIG_PATH):
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                f.write("2026-12-25 00:00 | 크리스마스\n")
        os.startfile(CONFIG_PATH)

    def reload(self):
        """창과 갱신 타이머를 유지하면서 날짜 설정만 다시 읽는다."""
        try:
            entries = load_entries()
        except (OSError, UnicodeError) as exc:
            messagebox.showerror(
                "새로고침 실패",
                f"config.txt 를 읽을 수 없습니다. 파일을 확인한 뒤 다시 시도하세요.\n\n{exc}",
                parent=self.root,
            )
            return
        self.entries = entries
        self._build_ui()
        self._refresh_display()

    def toggle_clock(self):
        self.show_clock = self.clock_var.get()
        self.state["show_clock"] = self.show_clock
        save_state(self.state)
        self._build_ui()
        self._refresh_display()

    def toggle_topmost(self):
        val = self.topmost_var.get()
        self.root.attributes("-topmost", val)
        self.state["topmost"] = val
        save_state(self.state)

    def toggle_lock(self):
        self.locked = self.lock_var.get()
        self.state["locked"] = self.locked
        save_state(self.state)

    # ── 약속 알림 설정 ──────────────────────────────────────
    def open_reminders(self):
        if self.reminder_win is not None and self.reminder_win.winfo_exists():
            self.reminder_win.deiconify()
            self.reminder_win.lift()
            return
        win = tk.Toplevel(self.root)
        self.reminder_win = win
        win.title("약속 알림 설정")
        win.configure(bg=BG_COLOR)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        wrap = tk.Frame(win, bg=BG_COLOR)
        wrap.pack(padx=20, pady=18)
        tk.Label(wrap, text="몇 시에 알려드릴까요?", font=(KOR_FONT, 13, "bold"),
                 bg=BG_COLOR, fg=DDAY_COLOR).pack(anchor="w")
        tk.Label(wrap, text="18:30 약속  또는  오후 6:30 약속\n시간만 입력해도 됩니다. 오늘, 24시간 기준입니다.",
                 font=(KOR_FONT, 10), bg=BG_COLOR, fg=NAME_COLOR,
                 justify="left").pack(anchor="w", pady=(6, 10))
        self.reminder_text_var = tk.StringVar(master=win)
        entry = tk.Entry(wrap, textvariable=self.reminder_text_var,
                         font=(KOR_FONT, 11), width=46)
        entry.pack(fill="x")
        entry.bind("<Return>", lambda event: self.add_reminder())
        tk.Button(wrap, text="알림 등록", command=self.add_reminder,
                  font=(KOR_FONT, 10), bg="#c92a35", fg="#ffffff",
                  activebackground=ACCENT_COLOR, activeforeground="#ffffff",
                  relief="flat", padx=14, pady=5).pack(anchor="e", pady=(8, 0))
        self.reminder_feedback_var = tk.StringVar(master=win)
        self.reminder_feedback = tk.Label(
            wrap, textvariable=self.reminder_feedback_var, font=(KOR_FONT, 9),
            bg=BG_COLOR, fg=NAME_COLOR, wraplength=400, justify="left",
        )
        self.reminder_feedback.pack(fill="x", pady=(6, 10))
        tk.Label(wrap, text="대기 중인 알림", font=(KOR_FONT, 10, "bold"),
                 bg=BG_COLOR, fg=NAME_COLOR).pack(anchor="w")
        self.reminder_listbox = tk.Listbox(
            wrap, height=5, font=(KOR_FONT, 10), width=50,
            bg="#2e3040", fg="#ffffff", selectbackground="#a92b36",
            highlightthickness=0, exportselection=False,
        )
        self.reminder_listbox.pack(fill="x", pady=6)
        tk.Button(wrap, text="선택한 알림 취소", command=self.cancel_reminder,
                  font=(KOR_FONT, 9), bg="#2e3040", fg="#ffffff",
                  relief="flat", padx=10, pady=4).pack(anchor="e")
        tk.Label(
            wrap, text="시간이 되면 빨간 팝업과 소리로 알려줍니다.\n"
            "확인할 때까지 팝업이 남고, 30초마다 소리가 납니다.\n"
            "위젯을 꺼 두거나 PC가 잠들어 있으면 다시 실행/복귀할 때 알려줍니다.",
            font=(KOR_FONT, 9), bg=BG_COLOR, fg=NAME_COLOR,
            wraplength=410, justify="left",
        ).pack(anchor="w", pady=(14, 0))
        self._reminder_list_snapshot = None
        self._refresh_reminder_list()
        entry.focus_set()

    def add_reminder(self):
        try:
            reminder = self.reminders.add(self.reminder_text_var.get())
        except (ValueError, sqlite3.Error) as exc:
            self.reminder_feedback.configure(fg=ACCENT_COLOR)
            self.reminder_feedback_var.set(str(exc))
            return
        self.reminder_text_var.set("")
        self.reminder_feedback.configure(fg="#90d5a1")
        due = datetime.fromisoformat(reminder["due"])
        self.reminder_feedback_var.set(f"오늘 {due:%H:%M} 알림을 등록했습니다.")
        self._refresh_reminder_list()

    def cancel_reminder(self):
        selection = self.reminder_listbox.curselection()
        if not selection:
            return
        reminder_id = self._reminder_list_snapshot[selection[0]][0]
        try:
            self.reminders.set_status(reminder_id, "cancelled")
        except sqlite3.Error as exc:
            self.reminder_feedback.configure(fg=ACCENT_COLOR)
            self.reminder_feedback_var.set(f"취소하지 못했습니다: {exc}")
            return
        self._destroy_alert(reminder_id)
        self._refresh_reminder_list()

    def _refresh_reminder_list(self):
        if self.reminder_win is None or not self.reminder_win.winfo_exists():
            return
        pending = self.reminders.pending()
        snapshot = [(r["id"], r["due"], r["message"], r["status"]) for r in pending]
        if snapshot == self._reminder_list_snapshot:
            return
        self._reminder_list_snapshot = snapshot
        self.reminder_listbox.delete(0, "end")
        for _, due, message, status in snapshot:
            stamp = datetime.fromisoformat(due).strftime("%m.%d %H:%M")
            prefix = "[확인 필요] " if status == "ringing" else ""
            self.reminder_listbox.insert("end", f"{prefix}{stamp}  {message}")

    # ── 눈에 띄는 팝업 (확인할 때까지 유지) ─────────────────
    def _check_reminders(self):
        for reminder in self.reminders.due():
            if reminder["id"] not in self.alert_windows:
                self.reminders.set_status(reminder["id"], "ringing")
                self._show_reminder(reminder)
        self._refresh_reminder_list()

    def _show_reminder(self, reminder):
        reminder_id = reminder["id"]
        win = tk.Toplevel(self.root)
        win.title("약속 알림 — 확인해 주세요")
        win.configure(bg="#c92a35")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        self.alert_windows[reminder_id] = {"window": win, "sound_after": None}
        wrap = tk.Frame(win, bg="#c92a35")
        wrap.pack(padx=28, pady=24)
        tk.Label(wrap, text="약속 시간입니다!", bg="#c92a35", fg="#ffffff",
                 font=(KOR_FONT, 21, "bold")).pack(anchor="w")
        due = datetime.fromisoformat(reminder["due"])
        tk.Label(wrap, text=f"{due:%Y.%m.%d  %H:%M}", bg="#c92a35", fg="#ffe0e0",
                 font=(KOR_FONT, 12)).pack(anchor="w", pady=(6, 12))
        tk.Label(wrap, text=reminder["message"], bg="#c92a35", fg="#ffffff",
                 font=(KOR_FONT, 16, "bold"), wraplength=420,
                 justify="left").pack(fill="x", pady=(0, 20))
        buttons = tk.Frame(wrap, bg="#c92a35")
        buttons.pack(fill="x")
        tk.Button(buttons, text="5분 뒤 다시 알림",
                  command=lambda: self._finish_reminder(reminder_id, snooze=True),
                  font=(KOR_FONT, 10), bg="#95212a", fg="#ffffff",
                  relief="flat", padx=12, pady=9).pack(side="left")
        tk.Button(buttons, text="확인", command=lambda: self._finish_reminder(reminder_id),
                  font=(KOR_FONT, 11, "bold"), bg="#ffffff", fg="#a51d29",
                  relief="flat", padx=28, pady=8).pack(side="right", padx=(18, 0))
        win.protocol("WM_DELETE_WINDOW", lambda: self._finish_reminder(reminder_id))
        win.update_idletasks()
        offset = min(len(self.alert_windows) - 1, 5) * 24
        x = max(0, (win.winfo_screenwidth() - win.winfo_width()) // 2 + offset)
        y = max(0, (win.winfo_screenheight() - win.winfo_height()) // 3 + offset)
        win.geometry(f"+{x}+{y}")
        win.lift()
        self._ring_reminder(reminder_id)
        self._update_reminder_banner()

    def _ring_reminder(self, reminder_id):
        alert = self.alert_windows.get(reminder_id)
        if alert is None:
            return
        alert["window"].bell()
        alert["sound_after"] = self.root.after(
            30000, lambda: self._ring_reminder(reminder_id)
        )

    def _finish_reminder(self, reminder_id, snooze=False):
        try:
            if snooze:
                self.reminders.snooze(reminder_id)
            else:
                self.reminders.set_status(reminder_id, "done")
        except sqlite3.Error as exc:
            messagebox.showerror("알림 저장 실패", str(exc),
                                 parent=self.alert_windows[reminder_id]["window"])
            return
        self._destroy_alert(reminder_id)
        self._refresh_reminder_list()

    def _destroy_alert(self, reminder_id):
        alert = self.alert_windows.pop(reminder_id, None)
        if alert is not None:
            if alert["sound_after"] is not None:
                self.root.after_cancel(alert["sound_after"])
            alert["window"].destroy()
        self._update_reminder_banner()

    def _update_reminder_banner(self):
        if not self.alert_windows:
            self.reminder_banner.pack_forget()
            return
        self.reminder_banner.configure(
            text=f"알림 {len(self.alert_windows)}개 · 팝업을 확인해 주세요"
        )
        if not self.reminder_banner.winfo_manager():
            packed = self.content.pack_slaves()
            options = {"before": packed[0]} if packed else {}
            self.reminder_banner.pack(fill="x", pady=(0, 10), **options)

    def close(self):
        self.state["x"] = self.root.winfo_x()
        self.state["y"] = self.root.winfo_y()
        save_state(self.state)
        if self._clock_after_id is not None:
            self.root.after_cancel(self._clock_after_id)
            self._clock_after_id = None
        for reminder_id in list(self.alert_windows):
            self._destroy_alert(reminder_id)
        self.root.destroy()

    # ── 화면 갱신 (새로고침/표시 전환 시에도 즉시 반영) ─────
    def _refresh_display(self):
        now = datetime.now()
        if self.clock_time_lbl is not None:
            wd = WEEKDAYS[now.weekday()]
            self.clock_date_lbl.config(text=now.strftime(f"%Y.%m.%d ({wd})"))
            self.clock_time_lbl.config(text=now.strftime("%H:%M:%S"))

        for target, dday_lbl, sub_lbl in self.rows:
            days = (target.date() - now.date()).days
            if days > 0:
                dday_text = f"D-{days}"
            elif days == 0:
                dday_text = "D-DAY"
            else:
                dday_text = f"D+{abs(days)}"

            wd = WEEKDAYS[target.weekday()]
            deadline_str = target.strftime(f"%Y.%m.%d ({wd}) %H:%M 마감")

            delta = target - now
            if delta.total_seconds() > 0:
                total = int(delta.total_seconds())
                d, rem = divmod(total, 86400)
                h, rem = divmod(rem, 3600)
                m, s = divmod(rem, 60)
                remain_str = f"{d}일 {h:02d}:{m:02d}:{s:02d} 남음"
                color = ACCENT_COLOR if days <= 3 else DDAY_COLOR
            else:
                remain_str = "마감되었습니다"
                color = ACCENT_COLOR

            dday_lbl.config(text=dday_text, fg=color)
            sub_lbl.config(text=f"{deadline_str}\n{remain_str}")

    # ── 매초 갱신 (타이머는 항상 하나만 유지) ───────────────
    def update_clock(self):
        if self._clock_after_id is not None:
            self.root.after_cancel(self._clock_after_id)
        self._clock_after_id = None
        self._refresh_display()
        try:
            self._check_reminders()
        except sqlite3.Error:
            # 일시적으로 저장소가 사용 중이어도 시계와 다음 알림 확인은 계속한다.
            pass
        finally:
            self._clock_after_id = self.root.after(1000, self.update_clock)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        import argparse

        parser = argparse.ArgumentParser(description="D-Day 위젯과 약속 알림")
        parser.add_argument("--remind", required=True, help="예: 오늘 18:30에 약속 알림 줘")
        args = parser.parse_args()
        try:
            reminder = ReminderStore(REMINDERS_PATH).add(args.remind)
        except (ValueError, sqlite3.Error) as exc:
            parser.exit(1, f"알림 등록 실패: {exc}\n")
        print(f"알림 등록: {reminder['due']} | {reminder['message']}")
        print("실행 중인 위젯에서 팝업으로 알려드립니다.")
    else:
        DDayWidget()
