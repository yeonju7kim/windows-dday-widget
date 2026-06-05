# -*- coding: utf-8 -*-
"""
바탕화면 디데이(D-Day) 위젯
- config.txt 의 날짜를 읽어 남은 일수와 시·분·초를 표시합니다.
- 마우스로 드래그하여 위치 이동(자동 저장), 오른쪽 클릭으로 메뉴를 엽니다.
- 오른쪽 클릭 → 모양 설정 에서 투명도/크기를 슬라이더로 조절합니다.
"""

import os
import sys
import json
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime

# ── 경로 설정 (스크립트가 있는 폴더 기준) ─────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(sys.argv[0]))
CONFIG_PATH = os.path.join(BASE_DIR, "config.txt")
STATE_PATH = os.path.join(BASE_DIR, "widget_state.json")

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
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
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

        # 저장된 모양 값 (없으면 기본값)
        self.alpha = float(self.state.get("alpha", 0.92))   # 투명도 0.3~1.0
        self.scale = float(self.state.get("scale", 1.0))    # 크기 배율 0.6~2.0
        self.settings_win = None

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
        pad = tk.Frame(self.root, bg=BG_COLOR)
        pad.pack(padx=16, pady=12)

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
        self.menu.add_command(label="새로고침", command=self.reload)
        self.menu.add_separator()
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
        self.state["x"] = self.root.winfo_x()
        self.state["y"] = self.root.winfo_y()
        save_state(self.state)
        self.root.destroy()
        python = sys.executable
        os.execl(python, python, os.path.abspath(sys.argv[0]))

    def toggle_topmost(self):
        val = self.topmost_var.get()
        self.root.attributes("-topmost", val)
        self.state["topmost"] = val
        save_state(self.state)

    def toggle_lock(self):
        self.locked = self.lock_var.get()
        self.state["locked"] = self.locked
        save_state(self.state)

    def close(self):
        self.state["x"] = self.root.winfo_x()
        self.state["y"] = self.root.winfo_y()
        save_state(self.state)
        self.root.destroy()

    # ── 매초 갱신 ──────────────────────────────────────────
    def update_clock(self):
        now = datetime.now()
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

        self.root.after(1000, self.update_clock)


if __name__ == "__main__":
    DDayWidget()
