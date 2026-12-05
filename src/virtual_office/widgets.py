"""사무실 평면도를 그리는 위젯."""

from __future__ import annotations

from pathlib import Path

from rich.cells import set_cell_size
from rich.text import Text
from textual.binding import Binding
from textual.containers import Vertical
from textual.markup import escape
from textual.message import Message
from textual.widgets import Static

from .herdr import Desk, Room

# 상태: (표시 이름, 색, 얼굴, 몸통 애니메이션 프레임)
STATUS = {
    "working": ("작업 중", "green", "(•ᴗ•)", ("/|⌨ |\\", "\\|⌨ |/")),
    "blocked": ("승인 필요", "red", "(°□°)", ("\\| ! |/", " | ! | ")),
    "done": ("완료", "cyan", "(^‿^)", ("\\| ✓ |/",)),
    "watching": ("확인 중", "blue", "(o_o)", (" | ? | ",)),
    "stalled": ("멈춤", "dark_orange", "(-_-;)", (" | … | ",)),
    "idle": ("대기", "yellow", "(-‿-)", (" |☕ | ",)),
    "unknown": ("알 수 없음", "magenta", "(?_?)", (" | ? | ",)),
}
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def short_path(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def fit(text: str, width: int) -> str:
    text = " ".join(text.split())
    if Text(text).cell_len <= width:
        return text
    return set_cell_size(text, max(width - 1, 0)).rstrip() + "…"


class DeskWidget(Static, can_focus=True):
    BINDINGS = [
        Binding("up", "app.move(0,-1)", "위", show=False),
        Binding("down", "app.move(0,1)", "아래", show=False),
        Binding("left", "app.move(-1,0)", "왼쪽", show=False),
        Binding("right", "app.move(1,0)", "오른쪽", show=False),
        Binding("enter", "app.goto", "herdr 로 이동"),
    ]

    class Selected(Message):
        def __init__(self, pane_id: str) -> None:
            super().__init__()
            self.pane_id = pane_id

    def __init__(self, desk: Desk, role: str, is_self: bool) -> None:
        super().__init__(classes="desk")
        self.desk = desk
        self.role = role
        self.is_self = is_self
        self.frame = 0
        self._apply_classes()

    def _apply_classes(self) -> None:
        for name in (*STATUS, "shell"):
            self.set_class(self.desk.status == name, f"-{name}")

    def set_desk(self, desk: Desk, role: str) -> None:
        if desk != self.desk or role != self.role:
            self.desk, self.role = desk, role
            self._apply_classes()
            self.refresh(layout=True)

    def tick(self) -> None:
        if self.desk.status in ("working", "blocked"):
            self.frame += 1
            self.refresh()

    def on_focus(self) -> None:
        self.post_message(self.Selected(self.desk.pane_id))

    def render(self) -> Text:
        desk = self.desk
        width = max(self.content_size.width, 24)
        me = " ★나" if self.is_self else ""
        if desk.agent is None and desk.status in STATUS:
            name, color = STATUS[desk.status][:2]
            spin = SPINNER[self.frame % len(SPINNER)] if desk.status == "working" else "●"
            text = Text(no_wrap=True, overflow="crop")
            head = fit("▣ shell" + (f" · {self.role}" if self.role else "") + me, width - 12)
            text.append(head + "  ", style="bold")
            text.append(f"{spin} {name}\n", style=color)
            text.append(fit("  " + (desk.title or short_path(desk.cwd)), width), style="italic dim")
            return text
        if desk.agent is None:
            label = f"▫ shell{me}" + (f" · {self.role}" if self.role else "")
            return Text(fit(f"{label}  {short_path(desk.cwd)}", width), style="dim", no_wrap=True)

        name, color, face, bodies = STATUS.get(desk.status, STATUS["unknown"])
        body = bodies[self.frame % len(bodies)]
        spin = f"{SPINNER[self.frame % len(SPINNER)]} " if desk.status == "working" else "● "
        head = desk.agent + (f" · {self.role}" if self.role else "") + me
        text = Text(no_wrap=True, overflow="crop")
        text.append(f" {face}  ", style=f"bold {color}")
        text.append(fit(head, width - 9) + "\n", style="bold")
        text.append(f"{set_cell_size(body, 7)}  ", style=color)
        text.append(spin + name + "\n", style=color)
        text.append(" ▔▔▔▔▔  ", style="#8b6b4a")
        text.append(fit(desk.title or short_path(desk.cwd), width - 9), style="italic")
        return text


class RoomWidget(Vertical):
    def __init__(self, room: Room, desks: list[DeskWidget], number: int) -> None:
        super().__init__(*desks, classes="room")
        self.border_title = escape(f"{number}. {room.label}")
