"""사무실 평면도를 그리는 위젯."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from rich.cells import cell_len, set_cell_size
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
# --icon 으로 고르는 얼굴 모음. emoji 는 그림 문자(폭 2칸)를 쓴다.
ICON_SETS = ("default", "emoji")
COLUMN_CHOICES = (2, 3)  # --column 과 c 키로 고르는 방의 열 수
DESK_LINES = (1, 2, 3)  # --status: 책상 하나가 차지하는 줄 수 (빈 shell 은 늘 한 줄)
# 동작이 바로 읽히는 것으로 고른다: 만드는 중, 손들고 승인 요청, 체크, 살펴보기, 정지, 기다림, 물음표, 잠.
EMOJI = {"working": "🔨", "blocked": "✋", "done": "✅", "watching": "🔍", "stalled": "🛑",
             "idle": "⏳", "unknown": "❓", "shell": "💤"}


# 그림 문자일 때 이름 앞의 작은 점(작업 중에는 회전 점)에 칠하는 에이전트 종류의 색
KIND_COLORS = {"claude": "#ffd700", "agy": "#3b8eff", "codex": "#23d160", "copilot": "#b66dff"}
OTHER_COLOR = "#e0e0e0"


def look(status: str) -> tuple:
    return EMPTY if status == "shell" else STATUS.get(status, STATUS["unknown"])


def face_of(status: str, icons: str = "default") -> str:
    if icons == "emoji":
        # 기본 얼굴과 같은 5칸으로 맞춰 줄이 어긋나지 않게 한다.
        return f" {EMOJI.get(status, EMOJI['unknown'])}  "
    return look(status)[2]


def dot_color(status: str, icons: str = "default", agent: str | None = None) -> str:
    """이름 앞 작은 점의 색. 그림 문자는 상태를 그림으로 알 수 있으므로 점으로 종류를 나타낸다."""
    if icons == "emoji" and agent:
        return KIND_COLORS.get(agent, OTHER_COLOR)
    return look(status)[1]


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
        # herdr 에서 그 project 가 지금 보여주는 tab 과, 그 안에서 입력이 향하는 pane
        self.set_class(self.desk.current_tab, "-open")
        self.set_class(self.desk.current_pane, "-current")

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
        name, color, _, bodies = look(desk.status)
        icons = getattr(self.app, "icons", "default")
        face = face_of(desk.status, icons)
        dot = dot_color(desk.status, icons, desk.agent)
        lines = getattr(self.app, "shown_lines", 3)
        empty = desk.agent is None and desk.status == "shell"
        if lines == 1:
            return self._one_line(face.strip(), color, dot, empty, width)
        if empty:
            label = "shell" + (f" · {self.role}" if self.role else "") + me
            note = "voffice (이 앱)" if self.is_self else name
            return Text(fit(f" {face}  {label} · {note}  {short_path(desk.cwd)}", width), style="dim", no_wrap=True)

        body = bodies[self.frame % len(bodies)]
        if icons == "emoji":
            body = body.replace("☕", EMOJI["idle"])  # 몸통에 든 그림도 얼굴과 맞춘다
        spin = f"{SPINNER[self.frame % len(SPINNER)]} " if desk.status == "working" else "● "
        head = (desk.agent or "shell") + (f" · {self.role}" if self.role else "") + me
        text = Text(no_wrap=True, overflow="crop")
        text.append(f" {face}  ", style=f"bold {color}")
        if lines == 2:
            state = spin + name
            text.append(fit(head, width - 10 - cell_len(state)), style="bold")
            text.append("  ")
            text.append(spin, style=dot)
            text.append(name + "\n", style=color)
            text.append(f"{set_cell_size(body, 7)} ", style=color)
            text.append(fit(self._what(), width - 8), style="italic")
            return text
        text.append(fit(head, width - 9) + "\n", style="bold")
        text.append(f"{set_cell_size(body, 7)}  ", style=color)
        text.append(spin, style=dot)
        text.append(name + "\n", style=color)
        text.append(" ▔▔▔▔▔  ", style="#8b6b4a")
        text.append(fit(self._what(), width - 9), style="italic")
        return text

    def _what(self) -> str:
        """언제부터 무슨 일인지."""
        title = self.desk.title or short_path(self.desk.cwd)
        if self.desk.agent:  # shell 의 마지막 줄은 보통 프롬프트라 시각이 이미 들어 있다
            return f"{stamp(self.since)} {title}"
        return title

    def _one_line(self, face: str, color: str, dot: str, empty: bool, width: int) -> Text:
        """상태 이름 없이 아이콘과 색으로 구분한다."""
        desk = self.desk
        # 글자 얼굴은 폭이 서로 다르므로 뒤의 열을 맞춘다.
        face = set_cell_size(face, 6 if getattr(self.app, "icons", "default") == "default" else 2)
        if empty:
            spin = "·"
        else:
            spin = SPINNER[self.frame % len(SPINNER)] if desk.status == "working" else "●"
        head = (desk.agent or "shell") + (f"·{self.role}" if self.role else "") + (" ★나" if self.is_self else "")
        text = Text(no_wrap=True, overflow="crop")
        text.append(f"{face} ", style="dim" if empty else color)
        text.append(f"{spin} ", style="dim" if empty else dot)
        text.append(fit(head, width - text.cell_len), style="dim" if empty else "bold")
        rest = width - text.cell_len - 2
        if rest > 1:
            what = short_path(desk.cwd) if empty else self._what()
            text.append("  " + fit(what, rest), style="dim" if empty else "italic")
        return text


class RoomWidget(Vertical):
    def __init__(self, room: Room, desks: list[DeskWidget], number: int) -> None:
        super().__init__(*desks, classes="room")
        self.border_title = escape(f"{number}. {room.label}")
