"""
番茄钟桌面应用 (Pomodoro Timer)
===============================
基于 Python tkinter 的桌面番茄工作法计时器。
无需安装任何第三方库，Python 3 自带 tkinter 即可运行。

核心机制：
  工作时间 25 分钟 → 短休息 5 分钟 → 工作时间 25 分钟 → ...
  每完成 4 个番茄钟，进入一次长休息 15 分钟。

架构设计：
  - 单窗口应用，PomodoroTimer 类继承 tk.Tk
  - 倒计时通过 tk.after() 调度，不使用子线程，避免线程安全问题
  - 使用 wall-clock 时间戳计算剩余秒数，消除 sleep 漂移
"""

import tkinter as tk
from tkinter import ttk
import time
import winsound  # Windows 系统提示音

# ============================================================
# 全局配置
# ============================================================

WORK_MIN = 25
SHORT_BREAK_MIN = 5
LONG_BREAK_MIN = 15
POMODOROS_BEFORE_LONG = 4
TICK_MS = 200  # UI 刷新间隔（毫秒），越小越流畅

PHASE_DURATIONS = {
    "work":        WORK_MIN * 60,
    "short_break": SHORT_BREAK_MIN * 60,
    "long_break":  LONG_BREAK_MIN * 60,
}

PHASE_LABELS = {
    "work":        "WORK",
    "short_break": "SHORT BREAK",
    "long_break":  "LONG BREAK",
}

COLORS = {
    "work":        "#E74C3C",
    "short_break": "#27AE60",
    "long_break":  "#2980B9",
    "bg":          "#1E1E2E",
    "panel":       "#2D2D44",
    "text":        "#CDD6F4",
    "muted":       "#6C7086",
    "button":      "#45475A",
    "button_hover":"#585B70",
    "accent":      "#89B4FA",
}


class PomodoroTimer(tk.Tk):
    """番茄钟主窗口。"""

    def __init__(self):
        super().__init__()
        self.title("Pomodoro Timer")
        self.geometry("360x420")
        self.resizable(False, False)
        self.configure(bg=COLORS["bg"])
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # 风格对象只创建一次，_update_display 中复用
        self._style = ttk.Style()
        self._style.theme_use("clam")

        # 先构建 UI（需要在 _reset 之前创建 StringVar/Label 等）
        self._build_ui()
        # 通过 _reset 设置初始状态，避免与 __init__ 重复
        self._reset()

    # ============================================================
    # UI 构建
    # ============================================================

    def _build_ui(self):
        # 标题
        tk.Label(
            self, text="Pomodoro", font=("Segoe UI", 16, "bold"),
            bg=COLORS["bg"], fg=COLORS["accent"]
        ).pack(pady=(20, 0))

        # 倒计时数字
        self.timer_var = tk.StringVar(value="25:00")
        self.timer_label = tk.Label(
            self, textvariable=self.timer_var,
            font=("Consolas", 56, "bold"),
            bg=COLORS["bg"], fg=COLORS["work"]
        )
        self.timer_label.pack(pady=(8, 0))

        # 阶段标签
        self.phase_var = tk.StringVar(value="WORK")
        self.phase_label = tk.Label(
            self, textvariable=self.phase_var,
            font=("Segoe UI", 11, "bold"),
            bg=COLORS["bg"], fg=COLORS["work"]
        )
        self.phase_label.pack()

        # 进度条
        self.progress = ttk.Progressbar(
            self, length=280, mode="determinate",
            style="Pomodoro.Horizontal.TProgressbar"
        )
        self.progress.pack(pady=(12, 8))

        # 进度条初始样式（颜色在 _update_display 中按阶段动态切换）
        self._style.configure(
            "Pomodoro.Horizontal.TProgressbar",
            troughcolor=COLORS["panel"],
            bordercolor=COLORS["panel"],
        )

        # 番茄计数圆点
        self.dots_frame = tk.Frame(self, bg=COLORS["bg"])
        self.dots_frame.pack()
        self.dots_labels = []
        for _ in range(POMODOROS_BEFORE_LONG):
            dot = tk.Label(
                self.dots_frame, text="○", font=("Segoe UI", 16),
                bg=COLORS["bg"], fg=COLORS["muted"]
            )
            dot.pack(side=tk.LEFT, padx=3)
            self.dots_labels.append(dot)

        # 第一排按钮：Start + Pause
        btn_frame = tk.Frame(self, bg=COLORS["bg"])
        btn_frame.pack(pady=(16, 0))
        self.start_btn = self._make_button(btn_frame, "▶  Start", self._start)
        self.start_btn.pack(side=tk.LEFT, padx=4)
        self.pause_btn = self._make_button(btn_frame, "⏸  Pause", self._pause)
        self.pause_btn.pack(side=tk.LEFT, padx=4)

        # 第二排按钮：Reset + Pin + Skip
        btn_frame2 = tk.Frame(self, bg=COLORS["bg"])
        btn_frame2.pack(pady=(6, 0))
        self.reset_btn = self._make_button(btn_frame2, "↺  Reset", self._reset)
        self.reset_btn.pack(side=tk.LEFT, padx=4)
        self.pin_btn = self._make_button(btn_frame2, "📌 Pin", self._toggle_pin)
        self.pin_btn.pack(side=tk.LEFT, padx=4)
        self.skip_btn = self._make_button(btn_frame2, "⏭  Skip", self._skip, accent=True)
        self.skip_btn.pack(side=tk.LEFT, padx=4)

    def _make_button(self, parent, text, command, accent=False):
        """创建统一风格的按钮。"""
        bg = COLORS["accent"] if accent else COLORS["button"]
        fg = COLORS["bg"] if accent else COLORS["text"]
        return tk.Button(
            parent, text=text, command=command,
            font=("Segoe UI", 10), bg=bg, fg=fg,
            activebackground=COLORS["button_hover"],
            activeforeground=COLORS["text"],
            borderwidth=0, padx=14, pady=6, cursor="hand2"
        )

    # ============================================================
    # 按钮回调
    # ============================================================

    def _start(self):
        if self._running:
            return
        self._running = True
        self._deadline = time.monotonic() + self._remaining
        self._set_button_states(running=True)
        self._tick()

    def _pause(self):
        self._running = False
        self._set_button_states(running=False)

    def _reset(self):
        self._running = False
        self._phase = "work"
        self._pomodoro_count = 0
        self._remaining = PHASE_DURATIONS["work"]
        self._total = PHASE_DURATIONS["work"]
        self._deadline = None
        self._set_button_states(running=False)
        self._update_display()

    def _skip(self):
        self._running = False
        self._set_button_states(running=False)
        self._switch_phase()

    def _toggle_pin(self):
        self.attributes("-topmost", not self.attributes("-topmost"))

    # ============================================================
    # 统一的状态切换
    # ============================================================

    def _set_button_states(self, *, running):
        """根据计时器是否在运行，统一设置按钮启用状态。"""
        self.start_btn["state"] = "disabled" if running else "normal"
        self.pause_btn["state"] = "normal" if running else "disabled"

    def _set_phase(self, phase):
        """切换到指定阶段，设置对应的时长。"""
        self._phase = phase
        self._remaining = PHASE_DURATIONS[phase]
        self._total = PHASE_DURATIONS[phase]

    def _switch_phase(self):
        """推进到下一阶段（计时期满或 Skip 时调用）。"""
        self._play_alarm()

        if self._phase == "work":
            self._pomodoro_count += 1
            if self._pomodoro_count % POMODOROS_BEFORE_LONG == 0:
                self._set_phase("long_break")
            else:
                self._set_phase("short_break")
        else:
            self._set_phase("work")

        self._update_display()
        self.lift()

    # ============================================================
    # 倒计时核心（基于 wall-clock，无子线程）
    # ============================================================

    def _tick(self):
        """每次 tick 由 after() 调度，计算 wall-clock 差值更新剩余秒数。"""
        if not self._running:
            return

        elapsed = time.monotonic() - (self._deadline - self._total)
        self._remaining = max(0, self._total - int(elapsed))
        self._update_display()

        if self._remaining <= 0:
            self._running = False
            self._set_button_states(running=False)
            self._switch_phase()
        else:
            self.after(TICK_MS, self._tick)

    # ============================================================
    # UI 刷新
    # ============================================================

    def _update_display(self):
        """刷新倒计时文字、阶段颜色、进度条、番茄圆点。"""
        mins, secs = divmod(self._remaining, 60)
        self.timer_var.set(f"{mins:02d}:{secs:02d}")

        color = COLORS[self._phase]
        self.timer_label.configure(fg=color)
        self.phase_label.configure(fg=color)
        self.phase_var.set(PHASE_LABELS[self._phase])

        self.progress["maximum"] = self._total
        self.progress["value"] = self._remaining

        self._style.configure(
            "Pomodoro.Horizontal.TProgressbar",
            background=color, lightcolor=color, darkcolor=color,
        )

        # 番茄圆点（与整体显示一起更新，不再需要单独 _update_dots）
        for i, dot in enumerate(self.dots_labels):
            if i < self._pomodoro_count % POMODOROS_BEFORE_LONG:
                dot.configure(text="●", fg=COLORS["work"])
            else:
                dot.configure(text="○", fg=COLORS["muted"])

    # ============================================================
    # 提示音（通过 after 链避免阻塞主线程）
    # ============================================================

    def _play_alarm(self):
        """播放 3 轮高低音，通过 after 链避免阻塞主线程。"""
        beeps = [(800, 200), (1000, 300)] * 3

        def play_next(i=0):
            if i >= len(beeps):
                return
            freq, duration = beeps[i]
            winsound.Beep(freq, duration)
            self.after(180, play_next, i + 1)

        play_next()

    # ============================================================
    # 窗口关闭
    # ============================================================

    def _on_close(self):
        self._running = False
        self.destroy()


if __name__ == "__main__":
    PomodoroTimer().mainloop()
