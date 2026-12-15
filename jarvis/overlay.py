"""Tk: прозрачный оверлей поверх всех окон (клики проходят насквозь) и окно камеры."""

from __future__ import annotations

import sys
import time
import tkinter as tk

import cv2
from PIL import Image, ImageTk

from .engine import EngineState
from .poses import Pose

KEY = "#010101"  # этот цвет на оверлее становится прозрачным
CYAN = "#00E5FF"
ORANGE = "#FF9100"
PANEL = "#06202A"
WHITE = "#FFFFFF"
TOAST_S = 2.0
FONT = ("Segoe UI", 12, "bold")

POSE_NAMES = {
    Pose.POINT: "☝ указательный — курсор",
    Pose.PINCH: "◉ щипок — клик",
    Pose.TWO: "✌ два пальца — прокрутка",
    Pose.PALM: "✋ ладонь — взмах или меню",
    Pose.FIST: "✊ кулак",
    Pose.OTHER: "…",
    None: "руки не видно",
}

# Стили окна Windows для «стеклянного» оверлея
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000


def _toplevel_hwnd(widget: tk.Misc) -> int:
    if sys.platform != "win32":
        return int(widget.winfo_id())
    from .platform_win import root_hwnd

    return root_hwnd(widget.winfo_id())


class Overlay:
    def __init__(self, root: tk.Tk, screen: tuple[int, int], item_radius: int = 60):
        self.root = root
        self.w, self.h = screen
        self.item_radius = item_radius
        root.title("Джарвис — оверлей")
        root.overrideredirect(True)
        root.geometry(f"{self.w}x{self.h}+0+0")
        root.configure(bg=KEY)
        root.attributes("-topmost", True)
        self.canvas = tk.Canvas(root, width=self.w, height=self.h, bg=KEY, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._toast: str | None = None
        self._toast_until = 0.0
        self._toast_id = 0
        if sys.platform == "win32":
            root.attributes("-transparentcolor", KEY)
            root.update_idletasks()
            self._make_click_through()

    def _make_click_through(self) -> None:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = _toplevel_hwnd(self.root)
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)

    def hwnds(self) -> set[int]:
        return {_toplevel_hwnd(self.root)}

    def render(self, state: EngineState, toast: str | None, toast_id: int, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if toast and toast_id != self._toast_id:
            self._toast_id = toast_id
            self._toast, self._toast_until = toast, now + TOAST_S
        c = self.canvas
        c.delete("all")
        if state.menu is not None:
            self._draw_menu(state)
        if state.menu_progress is not None and state.hand is not None:
            self._draw_progress(state.hand, state.menu_progress)
        if state.cursor is not None and state.pose in (Pose.POINT, Pose.PINCH, Pose.TWO):
            self._draw_cursor(state.cursor, state.pinching)
        if state.paused:
            self._label(self.w - 30, 30, "⏸ Пауза — Ctrl+Alt+J", anchor="ne")
        if self._toast and now < self._toast_until:
            self._label(self.w - 30, self.h - 80, self._toast, anchor="se")

    # ---------- элементы ----------

    def _draw_cursor(self, p: tuple[int, int], pinching: bool) -> None:
        x, y = p
        r = 16
        # тёмная обводка — чтобы курсор был виден и на светлом окне, и на подсвеченном пункте меню
        self.canvas.create_oval(x - r - 3, y - r - 3, x + r + 3, y + r + 3, outline=PANEL, width=4)
        if pinching:
            self.canvas.create_oval(x - r, y - r, x + r, y + r, outline=ORANGE, fill=ORANGE, width=3)
        else:
            self.canvas.create_oval(x - r, y - r, x + r, y + r, outline=CYAN, width=3)
            self.canvas.create_oval(x - 3, y - 3, x + 3, y + 3, outline=CYAN, fill=CYAN)

    def _draw_progress(self, p: tuple[int, int], progress: float) -> None:
        x, y = p
        r = 46
        self.canvas.create_oval(x - r, y - r, x + r, y + r, outline=PANEL, width=8)
        self.canvas.create_arc(
            x - r, y - r, x + r, y + r, start=90, extent=-360 * min(progress, 0.999),
            style="arc", outline=CYAN, width=8,
        )

    def _draw_menu(self, state: EngineState) -> None:
        m = state.menu
        cx, cy = m.center
        ir = self.item_radius
        if m.items:
            ix, iy = m.items[0]
            radius = round(((ix - cx) ** 2 + (iy - cy) ** 2) ** 0.5)
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline=CYAN, width=1, dash=(4, 6))
        self.canvas.create_oval(cx - 22, cy - 22, cx + 22, cy + 22, outline=CYAN, width=2)
        for i, ((x, y), label) in enumerate(zip(m.items, m.labels)):
            hovered = i == m.hover
            self.canvas.create_oval(
                x - ir, y - ir, x + ir, y + ir,
                fill=CYAN if hovered else PANEL, outline=CYAN, width=3,
            )
            self.canvas.create_text(x, y, text=label, fill=PANEL if hovered else WHITE, font=FONT, width=2 * ir - 10)

    def _label(self, x: int, y: int, text: str, anchor: str) -> None:
        t = self.canvas.create_text(x, y, text=text, fill=WHITE, font=("Segoe UI", 16, "bold"), anchor=anchor)
        x0, y0, x1, y1 = self.canvas.bbox(t)
        box = self.canvas.create_rectangle(x0 - 14, y0 - 8, x1 + 14, y1 + 8, fill=PANEL, outline=CYAN, width=2)
        self.canvas.tag_lower(box, t)


class CameraWindow:
    """Окно с картинкой с камеры, «скелетом» руки и названием позы. Закрытие — выход."""

    def __init__(self, root: tk.Tk, on_close, width: int = 480):
        self.win = tk.Toplevel(root, bg=PANEL)
        self.win.title("Джарвис — камера")
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", on_close)
        self.width = width
        self.image_label = tk.Label(self.win, bg=PANEL)
        self.image_label.pack()
        self.pose_label = tk.Label(self.win, text="", fg=CYAN, bg=PANEL, font=FONT)
        self.pose_label.pack(fill="x", pady=4)
        self._photo = None
        self.win.geometry(f"+{20}+{20}")

    def hwnds(self) -> set[int]:
        self.win.update_idletasks()
        return {_toplevel_hwnd(self.win)}

    def show(self, frame_bgr, state: EngineState) -> None:
        h, w = frame_bgr.shape[:2]
        small = cv2.resize(frame_bgr, (self.width, round(h * self.width / w)))
        self._photo = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB)))
        self.image_label.configure(image=self._photo)
        text = "⏸ пауза" if state.paused else POSE_NAMES.get(state.pose, "")
        if state.menu is not None:
            text = "меню: наведи пальцем и сведи пальцы"
        self.pose_label.configure(text=text)
