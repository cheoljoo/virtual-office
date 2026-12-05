"""사무실 평면도를 그리는 위젯."""

from __future__ import annotations

from datetime import datetime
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
# 아무 판정도 없는 shell. 에이전트와 같은 얼굴 표시를 쓰되 한 줄로 줄여 보여준다.
EMPTY = ("빈 shell", "bright_black", "(·_·)", (" |   | ",))
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def look(status: str) -> tuple:
    return EMPTY if status == "shell" else STATUS.get(status, STATUS["unknown"])


def short_path(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def fit(text: str, width: int) -> str:
    text = " ".join(text.split())
    if Text(text).cell_len <= width:
        return text
    return set_cell_size(text, max(width - 1, 0)).rstrip() + "…"


def stamp(since: datetime | None) -> str:
    """상태가 바뀐 시각. 앱을 켜기 전에 바뀐 것은 알 수 없다."""
    if since is None:
        return "--:--"
    return since.strftime("%H:%M" if since.date() == datetime.now().date() else "%m-%d %H:%M")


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

    def __init__(self, desk: Desk, role: str, is_self: bool, since: datetime | None = None) -> None:
        super().__init__(classes="desk")
        self.desk = desk
        self.role = role
        self.since = since
        self.is_self = is_self
        self.frame = 0
        self._apply_classes()

    def _apply_classes(self) -> None:
        for name in (*STATUS, "shell"):
            self.set_class(self.desk.status == name, f"-{name}")

    def set_desk(self, desk: Desk, role: str, since: datetime | None = None) -> None:
        if desk != self.desk or role != self.role or since != self.since:
            self.desk, self.role, self.since = desk, role, since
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
        name, color, face, bodies = look(desk.status)
        if desk.agent is None and desk.status == "shell":
            label = "shell" + (f" · {self.role}" if self.role else "") + me
            note = "voffice (이 앱)" if self.is_self else name
            return Text(fit(f" {face}  {label} · {note}  {short_path(desk.cwd)}", width), style="dim", no_wrap=True)

        body = bodies[self.frame % len(bodies)]
        spin = f"{SPINNER[self.frame % len(SPINNER)]} " if desk.status == "working" else "● "
        head = (desk.agent or "shell") + (f" · {self.role}" if self.role else "") + me
        text = Text(no_wrap=True, overflow="crop")
        text.append(f" {face}  ", style=f"bold {color}")
        text.append(fit(head, width - 9) + "\n", style="bold")
        text.append(f"{set_cell_size(body, 7)}  ", style=color)
        text.append(spin + name + "\n", style=color)
        text.append(" ▔▔▔▔▔  ", style="#8b6b4a")
        title = desk.title or short_path(desk.cwd)
        if desk.agent:  # shell 의 마지막 줄은 보통 프롬프트라 시각이 이미 들어 있다
            title = f"{stamp(self.since)}  {title}"
        text.append(fit(title, width - 9), style="italic")
        return text


class RoomWidget(Vertical):
    def __init__(self, room: Room, desks: list[DeskWidget], number: int) -> None:
        super().__init__(*desks, classes="room")
        self.border_title = escape(f"{number}. {room.label}")
