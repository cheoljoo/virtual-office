"""가상 사무실 메인 화면."""

from __future__ import annotations

import os
import re
import sys
from collections import Counter
from datetime import datetime

from rich.text import Text
from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.geometry import Size
from textual.widgets import Footer, Input, RichLog, Static

from .activity import ShellMonitor
from .config import ROLE_PRESETS, Roles
from .herdr import Desk, HerdrError, Room
from .screens import ChoiceScreen, ConfirmScreen, KeysScreen, TextScreen
from .widgets import COLUMN_CHOICES, DESK_LINES, EMOJI, ICON_SETS, KIND_COLORS, STATUS, DeskWidget, RoomWidget, look, short_path

EDGES = ("next", "stop")  # 화살표가 화면 끝에 닿았을 때: 다음 번호 project 로 / 멈춤
ORDERS = ("vertical", "horizontal")  # 방 나열: 세로 순(기본) / 가로 순
ROOM_WIDTH = 38  # 읽을 수 있는 가장 좁은 방. 이보다 좁아지면 열을 줄인다
SELF_NOTE = "이 앱(voffice)이 실행 중인 pane 이라 화면을 비춰 보여주지 않습니다."
FILTERS = (("all", "전체"), ("agents", "에이전트만"), ("attention", "확인 필요"))
RULER = re.compile(r"([─━═▔▁-])\1{30,}")


def terminal_size() -> tuple[int, int] | None:
    """터미널(pty)의 실제 크기. 터미널이 아니면 None."""
    try:
        return tuple(os.get_terminal_size(sys.__stdout__.fileno()))
    except (OSError, ValueError, AttributeError):
        return None


def room_heights(shown, lines: int) -> list[int]:
    return [2 + sum(lines if d.agent or d.status in STATUS else 1 for d in desks) for _, desks in shown]


def place_rooms(shown, count: int, lines: int, order: str = "vertical") -> tuple[list[int], int]:
    """방마다 놓을 열 번호와 가장 긴 열의 높이.

    horizontal: 방을 차례대로 가장 낮은 열에 놓는다 (1, 2, 3 번이 가로로 놓인다).
    vertical: 방의 순서를 지킨 채 위에서 아래로 채우고 다음 열로 넘어간다.
    """
    sizes = room_heights(shown, lines)
    if not sizes:
        return [], 0
    if order == "horizontal":
        heights = [0] * count
        placed = []
        for size in sizes:
            index = heights.index(min(heights))
            placed.append(index)
            heights[index] += size
        return placed, max(heights)

    def split(limit: int) -> list[int] | None:
        placed, column, filled = [], 0, 0
        for position, size in enumerate(sizes):
            left = len(sizes) - position  # 이 방을 포함해 남은 방
            # 남은 방이 남은 열 수와 같아지면 열마다 하나씩 놓아 빈 열이 생기지 않게 한다.
            if filled and (filled + size > limit or left <= count - column - 1):
                column, filled = column + 1, 0
            if column >= count:
                return None
            placed.append(column)
            filled += size
        return placed

    low, high = max(sizes), sum(sizes)
    while low < high:  # 가장 긴 열이 가장 짧아지는 높이
        middle = (low + high) // 2
        if split(middle) is None:
            low = middle + 1
        else:
            high = middle
    placed = split(low)
    heights = [0] * count
    for index, size in zip(placed, sizes):
        heights[index] += size
    return placed, max(heights)


def terminal_text(raw: str) -> Text:
    """pane 출력을 화면용 Text 로 바꾼다. 긴 가로줄은 줄여 좁은 패널에서 접히지 않게 한다."""
    return Text.from_ansi(RULER.sub(lambda m: m.group(1) * 30, raw.rstrip()))


class Floor(VerticalScroll):
    """사무실 평면도. 크기가 정해지거나 바뀐 뒤에 방을 다시 배치한다."""

    def on_resize(self) -> None:
        # App 의 resize 시점에는 아직 이전 크기라 --fit 이 옛 높이로 맞춰진다.
        self.app.call_after_refresh(self.app.render_office)


class OfficeApp(App):
    CSS_PATH = "office.tcss"
    TITLE = "Virtual Office"
    AUTO_FOCUS = None  # 처음 focus 는 책상에 준다 (입력창이 아니라)
    BINDINGS = [
        Binding("slash", "search", "찾기", key_display="/"),
        Binding("1", "number('1')", "번호 이동", key_display="1-9"),
        *(Binding(str(n), f"number('{n}')", show=False) for n in range(2, 10)),
        Binding("i", "instruct", "지시"),
        Binding("b", "next_attention", "다음 확인필요"),
        Binding("k", "keys", "키 보내기"),
        Binding("g", "goto", "이동"),
        Binding("r", "role", "역할"),
        Binding("a", "broadcast", "단체 지시"),
        Binding("s", "start", "에이전트 시작"),
        Binding("h", "hire", "채용"),
        Binding("f", "filter", "필터"),
        Binding("v", "lines", "줄 수"),
        Binding("c", "columns", "열 수"),
        Binding("z", "fit", "맞춤"),
        Binding("o", "order", "나열 순서"),
        Binding("w", "edge", "끝에서 이동"),
        Binding("e", "icons", "아이콘"),
        Binding("q", "quit", "종료"),
        Binding("escape", "floor", "사무실로", show=False),
        Binding("up", "move(0,-1)", show=False),
        Binding("down", "move(0,1)", show=False),
        Binding("left", "move(-1,0)", show=False),
        Binding("right", "move(1,0)", show=False),
    ]

    def __init__(self, backend, roles: Roles, own_pane: str | None = None, interval: float = 2.0,
                 monitor: ShellMonitor | None = None, icons: str = "default", desk_lines: int = 3,
                 floor_columns: int | None = None, fit: bool = False, order: str = "vertical",
                 edge: str = "next") -> None:
        super().__init__()
        self.icons = icons  # 책상의 얼굴 모음 (widgets.ICON_SETS)
        self.desk_lines = desk_lines  # 책상 하나의 줄 수 (widgets.DESK_LINES)
        self.floor_columns = floor_columns  # 방의 열 수. None 이면 터미널 너비에 맞춘다
        self.edge = edge  # 화살표가 끝에 닿았을 때의 동작 (EDGES)
        self._laid_out_size: Size | None = None  # 마지막으로 방을 배치할 때의 평면도 크기
        self.order = order  # 방을 놓는 순서 (ORDERS)
        self.fit = fit  # 스크롤 없이 한 화면에 담도록 열 수와 줄 수를 고른다
        self.shown_lines = desk_lines  # 지금 그리고 있는 줄 수 (fit 이면 desk_lines 보다 작을 수 있다)
        self.monitor = monitor or ShellMonitor()
        self.backend = backend
        self.roles = roles
        self.own_pane = own_pane
        self.interval = interval
        self.rooms: list[Room] = []
        self.selected: str | None = None
        self.filter_index = 0
        self.columns: list[list[DeskWidget]] = []
        self._layout_key: tuple | None = None
        self._statuses: dict[str, str] | None = None
        self._since: dict[str, datetime] = {}  # 앱이 본 마지막 상태 변화 시각
        self._input_target: Desk | None = None
        self._broadcast: tuple[list[Desk], str] | None = None
        self._refreshing = False
        self._error = ""
        self._scroll_to_end = True
        self._query = ""  # 마지막으로 찾은 단어

    def check_action(self, action: str, parameters: tuple) -> bool:
        # 대화상자가 떠 있는 동안에는 사무실 단축키를 막는다.
        ours = {b.action for b in self.BINDINGS} | {"move"}
        return not (len(self.screen_stack) > 1 and action.split("(")[0] in ours - {"quit"})

    def compose(self) -> ComposeResult:
        yield Static(id="summary")
        with Horizontal(id="main"):
            yield Floor(id="floor", can_focus=False)
            with Vertical(id="side"):
                yield Static(id="info")
                with VerticalScroll(id="screen"):
                    yield Static(id="output")
                yield RichLog(id="log", wrap=True, max_lines=200)
        yield Input(id="command", placeholder="i 로 지시 입력")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#screen").border_title = "화면"
        self.query_one("#log").border_title = "업무 일지"
        self.query_one("#log").can_focus = False
        self.set_interval(self.interval, self.poll)
        self.set_interval(0.3, self.animate_desks)
        self.poll()

    # ── 갱신 ────────────────────────────────────────────────

    def poll(self) -> None:
        if not self._refreshing:
            self._refreshing = True
            self._fetch(self.selected)

    @work(thread=True, group="fetch")
    def _fetch(self, pane_id: str | None) -> None:
        rooms, output, error = None, None, ""
        try:
            rooms = self.monitor.apply(self.backend.snapshot(), self.backend, skip=self.own_pane)
            if pane_id and any(d.pane_id == pane_id for r in rooms for d in r.desks):
                output = self._pane_output(pane_id)
        except HerdrError as exc:
            error = str(exc)
        finally:
            self.call_from_thread(self._apply, rooms, pane_id, output, error)

    async def _apply(self, rooms, pane_id, output, error) -> None:
        self._refreshing = False
        if error and error != self._error:
            self.write_log(f"오류: {error}", "red")
        self._error = error
        if rooms is not None:
            self.rooms = rooms
            self._track_changes()
            await self.render_office()
        if output is not None and pane_id == self.selected:
            self._show_output(output)
        self._update_summary()

    def desks(self) -> list[Desk]:
        return [d for r in self.rooms for d in r.desks]

    def find(self, pane_id: str | None) -> Desk | None:
        return next((d for d in self.desks() if d.pane_id == pane_id), None)

    def describe(self, desk: Desk) -> str:
        room = next((r.label for r in self.rooms if r.workspace_id == desk.workspace_id), desk.workspace_id)
        role = self.roles.get(desk)
        return f"{room} / {desk.agent or 'shell'}" + (f"({role})" if role else "") + f" [{desk.pane_id}]"

    def _track_changes(self) -> None:
        current = {d.pane_id: d.status for d in self.desks()}
        if self._statuses is not None:
            for desk in self.desks():
                old = self._statuses.get(desk.pane_id)
                if old == desk.status or desk.pane_id == self.own_pane:
                    continue
                self._since[desk.pane_id] = datetime.now()
                # shell 은 입력만 해도 바뀌므로 멈춤과 완료만 알린다.
                if desk.agent is None and desk.status not in ("stalled", "done"):
                    continue
                new_name, color = look(desk.status)[:2]
                old_name = look(old)[0] if old else "새 자리"
                self.write_log(f"{self.describe(desk)} {old_name} → {new_name}", color)
                if desk.status in ("blocked", "done"):
                    self.notify(f"{self.describe(desk)}: {new_name}", markup=False,
                                severity="warning" if desk.status == "blocked" else "information")
                    if desk.status == "blocked":
                        self.bell()
        self._statuses = current
        self._since = {pane_id: at for pane_id, at in self._since.items() if pane_id in current}

    def write_log(self, message: str, color: str = "white") -> None:
        line = Text(f"{datetime.now():%H:%M:%S} ", style="dim")
        line.append(message, style=color)
        self.screen_stack[0].query_one("#log", RichLog).write(line)

    def _update_summary(self) -> None:
        counts = Counter(d.status for d in self.desks())
        shells = sum(d.agent is None for d in self.desks())
        emoji = self.icons == "emoji"
        text = Text(" 🏢 Virtual Office ", style="bold")
        text.append(f" 방 {len(self.rooms)} ", style="dim")
        for key, (name, color, *_) in STATUS.items():
            # 그림 문자일 때는 앞의 그림이 무슨 뜻인지 보이도록 모든 상태를 그림과 함께 늘어놓는다.
            if emoji:
                text.append(f"  {EMOJI[key]} {name} {counts[key]}", style=color if counts[key] else "dim")
            elif counts[key] or key not in ("unknown", "stalled", "watching"):
                text.append(f"  ● {name} {counts[key]}", style=color)
        # 그림 범례의 '빈 shell' 은 판정이 없는 shell 만 센다. 상태가 있는 shell 은 위의 상태에 들어 있다.
        text.append(f"  {EMOJI['shell']} 빈 shell {counts['shell']}" if emoji else f"  ▫ shell {shells}", style="dim")
        if emoji and self.size.width >= 150:  # 이름 앞 점의 색은 에이전트 종류
            text.append("  ")
            for kind, color in KIND_COLORS.items():
                text.append(f"●{kind} ", style=color)
        text.append(f"   [필터: {FILTERS[self.filter_index][1]}]")
        if self.fit:
            text.append(" [맞춤]")
        if self._error:
            text.append("  ⚠ 연결 오류", style="bold red")
        self.screen_stack[0].query_one("#summary", Static).update(text)

    # ── 평면도 ──────────────────────────────────────────────

    def _visible(self, desk: Desk) -> bool:
        mode = FILTERS[self.filter_index][0]
        if mode == "agents":
            return desk.agent is not None
        if mode == "attention":
            return desk.status in ("blocked", "done", "stalled")
        return True

    async def render_office(self) -> None:
        try:
            floor = self.screen_stack[0].query_one("#floor", VerticalScroll)
        except (NoMatches, IndexError):
            return
        shown = [(r, [d for d in r.desks if self._visible(d)]) for r in self.rooms]
        shown = [(r, ds) for r, ds in shown if ds]
        # 스크롤 막대가 생기고 사라져도 답이 흔들리지 않게 바깥 크기로 잰다 (좌우 여백 2칸).
        most = max(1, (floor.outer_size.width - 2) // ROOM_WIDTH)
        self._laid_out_size = floor.outer_size
        count = min(self.floor_columns or most, most)  # 고른 열 수는 너비가 허용하는 만큼만
        lines = self.desk_lines
        if self.fit and floor.outer_size.height > 0:
            count, lines = self._fit_layout(shown, most, floor.outer_size.height)
        self.shown_lines = lines
        key = (count, lines, self.order, tuple((r.workspace_id, r.label, self.room_number(r), tuple((d.pane_id, d.agent is None) for d in ds))
                            for r, ds in shown))
        if key == self._layout_key:
            for widget in floor.query(DeskWidget):
                desk = self.find(widget.desk.pane_id)
                if desk:
                    widget.set_desk(desk, self.roles.get(desk), self._since.get(desk.pane_id))
            self._update_info()
            return
        self._layout_key = key

        # 다른 tab 을 보는 동안에는 Textual 이 focus 를 비워 둔다. 그때 다시 그려도 책상에 돌려준다.
        had_focus = isinstance(self.screen_stack[0].focused, DeskWidget | None)
        # 다시 그리면 Textual 이 focus 를 입력창으로 옮길 수 있으므로 그 전에 확인한다.
        typing = self.screen_stack[0].focused is self.screen_stack[0].query_one("#command")
        first_time = not any(self.columns)
        offset = floor.scroll_y
        columns: list[list[RoomWidget]] = [[] for _ in range(count)]
        desk_columns: list[list[DeskWidget]] = [[] for _ in range(count)]
        placed, _ = place_rooms(shown, count, lines, self.order)
        for (room, desks), index in zip(shown, placed):
            widgets = [DeskWidget(d, self.roles.get(d), d.pane_id == self.own_pane, self._since.get(d.pane_id))
                       for d in desks]
            columns[index].append(RoomWidget(room, widgets, self.room_number(room)))
            desk_columns[index].extend(widgets)
        self.columns = desk_columns

        with self.batch_update():
            await floor.remove_children()
            if shown:
                await floor.mount(Horizontal(*(Vertical(*c, classes="column") for c in columns), id="columns"))
            else:
                await floor.mount(Static("표시할 책상이 없습니다. f 로 필터를 바꾸세요.", id="empty"))
        floor.scroll_to(y=offset, animate=False)

        widgets = [w for column in desk_columns for w in column]
        target = next((w for w in widgets if w.desk.pane_id == self.selected), None)
        if target is None and widgets and not typing:
            others = [w for w in widgets if w.desk.pane_id != self.own_pane]
            target = next((w for w in others if w.desk.status == "blocked"), (others or widgets)[0])
            self.select(target.desk.pane_id)
        if target and (had_focus or first_time):
            target.focus(scroll_visible=first_time)
        elif not widgets and not typing:
            # 책상이 하나도 없을 때 입력창에 갇히면 f 나 q 가 글자로 입력된다.
            self.screen_stack[0].set_focus(None)
        self._update_info()

    def _fit_layout(self, shown, most: int, height: int) -> tuple[int, int]:
        """스크롤 없이 담기는 (열 수, 줄 수). 줄 수는 되도록 지키고, 열은 적을수록 글이 덜 잘린다."""
        for lines in range(self.desk_lines, 0, -1):
            for count in range(1, most + 1):
                if place_rooms(shown, count, lines, self.order)[1] <= height:
                    return count, lines
        # 다 담을 수 없으면 가장 짧아지는 배치
        return min(range(1, most + 1), key=lambda count: place_rooms(shown, count, 1, self.order)[1]), 1

    def check_terminal_size(self) -> None:
        """실제 터미널 크기와 앱이 아는 크기가 다르면 바로잡는다.

        herdr 는 크기 변화를 SIGWINCH 가 아니라 터미널 안의 알림(in-band resize)으로만 알리는데,
        다른 tab 에 가려져 있다가 보이는 순간에는 그 알림이 키 입력이 있어야 도착하곤 한다.
        그러면 이전 크기로 그려진 채 남아 있으므로 pty 의 크기를 직접 읽어 확인한다.
        """
        actual = terminal_size()
        if actual and actual != tuple(self.size):
            size = Size(*actual)
            self.post_message(events.Resize(size, size))

    def on_app_focus(self) -> None:
        # 다른 tab 에서 돌아오면 크기가 맞는지 보고, 배치와 화면을 처음부터 다시 만든다.
        self.check_terminal_size()
        self._layout_key = None
        self.call_after_refresh(self.render_office)
        self.screen.refresh(layout=True)

    def _check_layout_size(self) -> None:
        """평면도 크기가 배치할 때와 달라졌는데 크기 알림을 놓쳤다면 다시 배치한다."""
        try:
            floor = self.screen_stack[0].query_one("#floor")
        except (NoMatches, IndexError):
            return
        if self._laid_out_size is not None and floor.outer_size != self._laid_out_size and floor.outer_size.width:
            self.call_after_refresh(self.render_office)

    def animate_desks(self) -> None:
        if not self.screen_stack:  # 종료하는 중
            return
        self.check_terminal_size()
        self._check_layout_size()
        for widget in self.screen_stack[0].query(DeskWidget):
            widget.tick()

    def on_desk_widget_selected(self, event: DeskWidget.Selected) -> None:
        self.select(event.pane_id)

    def _mark_selected(self) -> None:
        for widget in self.screen_stack[0].query(DeskWidget):
            widget.set_class(widget.desk.pane_id == self.selected, "-selected")

    def select(self, pane_id: str) -> None:
        if pane_id != self.selected:
            self.selected = pane_id
            self.screen_stack[0].query_one("#output", Static).update(Text("불러오는 중…", style="dim"))
            self._scroll_to_end = True
            self._read(pane_id)
        self._update_info()

    @work(thread=True, group="read", exclusive=True)
    def _read(self, pane_id: str) -> None:
        try:
            output = self._pane_output(pane_id)
        except HerdrError as exc:
            output = f"화면을 읽을 수 없습니다: {exc}"
        self.call_from_thread(self._show_output, output, pane_id)

    def _pane_output(self, pane_id: str) -> str:
        # 자기 화면을 비추면 그 안에 또 자기 화면이 담겨, 갱신할 때마다 달라지며 계속 껌벅인다.
        return SELF_NOTE if pane_id == self.own_pane else self.backend.read(pane_id)

    def _show_output(self, output: str, pane_id: str | None = None) -> None:
        if pane_id is not None and pane_id != self.selected:
            return
        view = self.screen_stack[0].query_one("#screen", VerticalScroll)
        follow = self._scroll_to_end or view.scroll_y >= view.max_scroll_y - 1
        self._scroll_to_end = False
        self.screen_stack[0].query_one("#output", Static).update(terminal_text(output))
        if follow:
            self.call_after_refresh(view.scroll_end, animate=False)

    def _update_info(self) -> None:
        self._mark_selected()
        base = self.screen_stack[0]
        info = base.query_one("#info", Static)
        desk = self.find(self.selected)
        command = base.query_one("#command", Input)
        if desk is None:
            info.update("선택한 책상이 없습니다")
            return
        text = Text(self.describe(desk) + "\n", style="bold")
        name, color = look(desk.status)[:2]
        text.append(f"● {name}  ", style=color)
        if desk.detail:
            text.append(desk.detail + "  ", style=color)
        text.append(short_path(desk.cwd) + "\n", style="dim")
        text.append(desk.title or "-", style="italic")
        info.update(text)
        if base.focused is not command:
            kind = "셸 명령" if desk.agent is None else "지시"
            command.placeholder = f"{desk.pane_id} 에 보낼 {kind} (i) · Enter: herdr 로 이동"

    def action_move(self, dx: int, dy: int) -> None:
        focused = self.focused
        if focused is None:  # focus 를 잃었으면 첫 방향키로 선택해 둔 책상을 되찾는다
            self.action_floor()
            return
        for x, column in enumerate(self.columns):
            if focused in column:
                break
        else:
            return
        if dy:
            index = column.index(focused) + dy
            if 0 <= index < len(column):
                column[index].focus()
            else:
                self._beyond_edge(dy > 0)
        else:
            x += dx
            if 0 <= x < len(self.columns) and self.columns[x]:
                min(self.columns[x], key=lambda w: abs(w.region.y - focused.region.y)).focus()
            elif not 0 <= x < len(self.columns):
                self._beyond_edge(dx > 0)

    def _beyond_edge(self, forward: bool) -> None:
        """끝에 닿았을 때 설정에 따라 다음(또는 이전) 번호의 project 로 간다. 맨 끝 project 에서는 멈춘다."""
        current = self.find(self.selected)
        if self.edge != "next" or current is None:
            return
        rooms = sorted((r for r in self.rooms if any(self._visible(d) for d in r.desks)), key=self.room_number)
        ids = [r.workspace_id for r in rooms]
        if current.workspace_id in ids:
            target = ids.index(current.workspace_id) + (1 if forward else -1)
            if 0 <= target < len(rooms):
                self.focus_room(rooms[target])

    def action_edge(self) -> None:
        """화면 끝에서 방향키를 누르면 다음 번호의 project 로 갈지, 멈출지 바꾼다."""
        self.edge = EDGES[(EDGES.index(self.edge) + 1) % len(EDGES)]
        self.notify("끝에서: " + ("다음 번호의 project 로 이동" if self.edge == "next" else "멈춤"), timeout=2)

    def focus_desk(self, pane_id: str) -> None:
        for widget in self.query(DeskWidget):
            if widget.desk.pane_id == pane_id:
                widget.focus()
                return

    def action_floor(self) -> None:
        self._broadcast = None
        self._input_target = None
        self.query_one("#command", Input).value = ""
        widgets = list(self.query(DeskWidget))
        if widgets:
            next((w for w in widgets if w.desk.pane_id == self.selected), widgets[0]).focus()
        else:
            self.set_focus(None)
        self._update_info()

    def action_next_attention(self) -> None:
        order = [w.desk for column in self.columns for w in column]
        ids = [d.pane_id for d in order]
        start = ids.index(self.selected) + 1 if self.selected in ids else 0
        for status in ("blocked", "done", "stalled"):
            for desk in order[start:] + order[:start]:
                if desk.status == status:
                    self.focus_desk(desk.pane_id)
                    return
        self.notify("확인이 필요한 자리가 없습니다")

    async def action_lines(self) -> None:
        """책상 줄 수를 3 → 2 → 1 순서로 바꾼다."""
        self.desk_lines = DESK_LINES[DESK_LINES.index(self.desk_lines) - 1]
        await self.render_office()
        self.call_after_refresh(self._show_selected)
        note = f" (맞춤: 지금은 {self.shown_lines}줄)" if self.shown_lines != self.desk_lines else ""
        self.notify(f"책상 {self.desk_lines}줄{note}", timeout=2)

    async def action_order(self) -> None:
        """방을 세로 순(위에서 아래로, 다음 열로)과 가로 순(왼쪽에서 오른쪽으로) 사이에서 바꾼다."""
        self.order = ORDERS[(ORDERS.index(self.order) + 1) % len(ORDERS)]
        await self.render_office()
        self.call_after_refresh(self._show_selected)
        self.notify(f"나열: {'세로' if self.order == 'vertical' else '가로'} 순", timeout=2)

    async def action_fit(self) -> None:
        """한 화면 맞춤을 켜고 끈다. 끄면 맞추기 전의 열 수와 줄 수로 돌아간다."""
        self.fit = not self.fit
        await self.render_office()
        self._update_summary()
        self.call_after_refresh(self._show_selected)
        shape = ""
        if self.fit:
            floor = self.screen_stack[0].query_one("#floor", VerticalScroll)
            shown = [(r, [d for d in r.desks if self._visible(d)]) for r in self.rooms]
            over = place_rooms([(r, ds) for r, ds in shown if ds], len(self.columns), self.shown_lines, self.order)[1] > floor.outer_size.height
            shape = f" ({len(self.columns)}열 {self.shown_lines}줄" + (", 다 담을 수 없어 스크롤" if over else "") + ")"
        self.notify(f"한 화면 맞춤 {'켬' if self.fit else '끔'}{shape}", timeout=2)

    async def action_columns(self) -> None:
        """방의 열 수를 2 와 3 사이에서 바꾼다. 자동 배치 중이었다면 지금 보이는 열 수가 기준이다."""
        two, three = COLUMN_CHOICES
        current = len(self.columns) if self.fit else self.floor_columns or len(self.columns)
        self.floor_columns = three if current == two else two
        note, self.fit = " (맞춤 끔)" if self.fit else "", False  # 열 수를 직접 고르면 맞춤은 끝난다
        await self.render_office()
        if len(self.columns) < self.floor_columns:
            note += f" — 너비가 좁아 {len(self.columns)}열로 표시"
        self._update_summary()
        self.call_after_refresh(self._show_selected)
        self.notify(f"{self.floor_columns}열{note}", timeout=2)

    def action_icons(self) -> None:
        """책상 아이콘 모음을 차례로 바꾼다."""
        self.icons = ICON_SETS[(ICON_SETS.index(self.icons) + 1) % len(ICON_SETS)]
        for widget in self.screen_stack[0].query(DeskWidget):
            widget.refresh(layout=True)
        self._update_summary()  # 맨 위 줄의 범례도 아이콘에 맞춘다
        self.notify(f"아이콘: {self.icons}", timeout=2)

    def _show_selected(self) -> None:
        for widget in self.screen_stack[0].query(DeskWidget):
            if widget.desk.pane_id == self.selected:
                widget.scroll_visible(animate=False)

    async def action_filter(self) -> None:
        self.filter_index = (self.filter_index + 1) % len(FILTERS)
        await self.render_office()
        self.action_floor()
        self._update_summary()

    # ── project 찾기 ────────────────────────────────────────

    def action_search(self) -> None:
        def entered(value: str | None) -> None:
            if value is None:
                return
            # '/' 만 한 번 더 치고 Enter 해도 이전 단어를 계속 찾는다.
            query = value.strip().lstrip("/").strip() or self._query
            if query:
                self._query = query
                self.find_next(query)

        hint = f"비워 두고 Enter: '{self._query}' 다음 찾기" if self._query else "project 이름의 일부"
        self.push_screen(TextScreen("/ project 찾기", placeholder=hint), entered)

    def find_next(self, query: str) -> None:
        """지금 있는 방 다음부터 herdr 의 spaces 순서로 찾고, 끝에 닿으면 처음으로 돌아간다."""
        word = query.casefold()

        def matches(room: Room) -> bool:
            names = [room.label, *(os.path.basename(d.cwd.rstrip("/")) for d in room.desks)]
            return any(word in name.casefold() for name in names)

        found = [r for r in self.rooms if matches(r)]
        shown = [r for r in found if any(self._visible(d) for d in r.desks)]
        if not shown:
            reason = "현재 필터에 가려져 있습니다 (f 로 변경)" if found else "찾지 못했습니다"
            self.notify(f"'{query}': {reason}", severity="warning", markup=False)
            return
        order = [r.workspace_id for r in self.rooms]
        current = self.find(self.selected)
        here = order.index(current.workspace_id) if current else -1
        room = next((r for r in shown if order.index(r.workspace_id) > here), shown[0])
        self.focus_room(room)
        self.notify(f"/{query}  {self.room_number(room)}. {room.label}  ({shown.index(room) + 1}/{len(shown)})",
                    markup=False, timeout=3)

    def room_number(self, room: Room) -> int:
        return room.number or self.rooms.index(room) + 1

    def focus_room(self, room: Room) -> bool:
        """방의 첫 에이전트 책상(없으면 첫 책상)을 고른다."""
        desks = [d for d in room.desks if self._visible(d)]
        if not desks:
            return False
        self.focus_desk(next((d for d in desks if d.agent), desks[0]).pane_id)
        return True

    def action_number(self, first: str) -> None:
        def entered(value: str | None) -> None:
            if value is None or not value.strip():
                return
            number = value.strip()
            room = next((r for r in self.rooms if str(self.room_number(r)) == number), None)
            if room is None:
                self.notify(f"{number}번 project 가 없습니다", severity="warning", markup=False)
            elif not self.focus_room(room):
                self.notify(f"{number}번은 현재 필터에 가려져 있습니다 (f 로 변경)", severity="warning")

        self.push_screen(TextScreen("project 번호 (Enter 로 이동)", first, append=True), entered)

    # ── 지시와 조작 ─────────────────────────────────────────

    def _current(self, writable: bool = True) -> Desk | None:
        desk = self.find(self.selected)
        if desk is None:
            self.notify("먼저 책상을 선택하세요", severity="warning")
        elif writable and desk.pane_id == self.own_pane:
            self.notify("이 앱이 실행 중인 자리에는 보낼 수 없습니다", severity="warning")
            return None
        return desk

    def action_instruct(self) -> None:
        desk = self._current()
        if desk is None:
            return
        # 입력을 시작한 시점의 대상을 고정한다.
        self._input_target, self._broadcast = desk, None
        command = self.query_one("#command", Input)
        kind = "셸에서 실행할 명령" if desk.agent is None else "지시"
        command.placeholder = f"▶ {self.describe(desk)} 에게 {kind} · Enter 전송 · Esc 취소"
        command.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "command" or not event.value.strip():
            return
        text, target, group = event.value, self._input_target, self._broadcast
        if group:
            desks, label = group
            names = "\n".join(f"  • {self.describe(d)}" for d in desks)

            def confirmed(ok: bool | None) -> None:
                if ok:
                    self.action_floor()
                    for desk in desks:
                        self._deliver(desk, text)

            self.push_screen(ConfirmScreen(f"{label} {len(desks)}명에게 보냅니다:\n{names}\n\n{text}"), confirmed)
        elif target:
            self.action_floor()
            self._deliver(target, text)
        else:
            self.notify("i 로 대상을 정한 뒤 입력하세요", severity="warning")

    @work(thread=True, group="action")
    def _deliver(self, target: Desk, text: str, force: bool = False) -> None:
        try:
            # 보내기 직전에 자리의 주인이 바뀌지 않았는지 확인한다 (지시가 셸 명령으로 실행되는 것 방지).
            now = next((d for r in self.backend.snapshot() for d in r.desks if d.pane_id == target.pane_id), None)
            if now is None or now.agent != target.agent:
                raise HerdrError("그 사이 자리의 상태가 바뀌어 보내지 않았습니다")
            if target.agent:
                self.backend.prompt(target.pane_id, text)
            else:
                running = None if force else self.backend.foreground_command(target.pane_id)
                if running:
                    self.call_from_thread(self._confirm_busy, target, text, running)
                    return
                self.backend.run_command(target.pane_id, text)
        except HerdrError as exc:
            self.call_from_thread(self._report, f"전송 실패 {target.pane_id}: {exc}", True)
        else:
            self.call_from_thread(self._report, f"{self.describe(target)} ◀ {text}")

    def _confirm_busy(self, target: Desk, text: str, running: str) -> None:
        def confirmed(ok: bool | None) -> None:
            if ok:
                self._deliver(target, text, force=True)

        self.push_screen(ConfirmScreen(
            f"{self.describe(target)} 에서 '{running}' 이(가) 실행 중입니다.\n"
            f"입력이 그 프로그램으로 들어갑니다. 보낼까요?\n\n{text}"), confirmed)

    def _report(self, message: str, failed: bool = False) -> None:
        self.write_log(message, "red" if failed else "white")
        if failed:
            self.notify(message, severity="error", markup=False)
        self.poll()

    @work(thread=True, group="action")
    def _perform(self, description: str, call, *args) -> None:
        try:
            call(*args)
        except HerdrError as exc:
            self.call_from_thread(self._report, f"{description} 실패: {exc}", True)
        else:
            self.call_from_thread(self._report, description)

    def action_goto(self) -> None:
        desk = self._current(writable=False)
        if desk:
            self._perform(f"{self.describe(desk)} 로 이동", self.backend.focus, desk)

    def action_keys(self) -> None:
        desk = self._current()
        if desk is None:
            return
        if desk.agent is None:
            self.notify("키 보내기는 에이전트 자리에서만 됩니다", severity="warning")
            return
        self._open_keys(desk)

    @work(thread=True, group="action")
    def _open_keys(self, desk: Desk) -> None:
        # 오래된 화면을 보고 승인하지 않도록 지금 화면을 새로 읽는다.
        try:
            output = self.backend.read(desk.pane_id, 80)
        except HerdrError as exc:
            self.call_from_thread(self._report, f"화면 읽기 실패: {exc}", True)
            return

        def show() -> None:
            def picked(key: str | None) -> None:
                if key:
                    self._perform(f"{self.describe(desk)} ◀ 키 {key}", self.backend.send_key, desk.pane_id, key)

            self.push_screen(KeysScreen(self.describe(desk), terminal_text(output)), picked)

        self.call_from_thread(show)

    def action_role(self) -> None:
        desk = self._current(writable=False)
        if desk is None:
            return

        def save(role: str | None) -> None:
            if role is None:
                return
            try:
                self.roles.set(desk, role)
            except OSError as exc:
                self._report(f"역할 저장 실패: {exc}", True)
            self._update_info()
            self.poll()

        def chosen(value: str | None) -> None:
            if value == "custom":
                self.push_screen(TextScreen("역할 이름", self.roles.get(desk)), save)
            elif value is not None:
                save("" if value == "none" else value)

        choices = [(r, r) for r in ROLE_PRESETS] + [("custom", "직접 입력…"), ("none", "역할 해제")]
        self.push_screen(ChoiceScreen(f"역할: {self.describe(desk)}", choices), chosen)

    def action_broadcast(self) -> None:
        agents = [d for d in self.desks() if d.agent and d.pane_id != self.own_pane]
        groups: dict[str, tuple[str, list[Desk]]] = {}
        current = self.find(self.selected)
        if current:
            members = [d for d in agents if d.workspace_id == current.workspace_id]
            if members:
                groups["room"] = ("선택한 방 전체", members)
        for role in sorted({self.roles.get(d) for d in agents} - {""}):
            groups[f"role{len(groups)}"] = (f"역할 '{role}'", [d for d in agents if self.roles.get(d) == role])
        # 일하는 중이거나 승인을 기다리는 에이전트에게는 끼어들지 않는다.
        ready = {k: (label, [d for d in ds if d.status in ("idle", "done")]) for k, (label, ds) in groups.items()}
        ready = {k: v for k, v in ready.items() if v[1]}
        if not ready:
            self.notify("지시를 받을 수 있는(대기/완료) 에이전트가 없습니다", severity="warning")
            return

        def chosen(key: str | None) -> None:
            if key:
                label, desks = ready[key]
                self._broadcast, self._input_target = (desks, label), None
                command = self.query_one("#command", Input)
                command.placeholder = f"▶ {label} {len(desks)}명에게 지시 · Enter 확인 · Esc 취소"
                command.focus()

        self.push_screen(ChoiceScreen("단체 지시 대상 (대기/완료 상태만)",
                                      [(k, f"{label} — {len(ds)}명") for k, (label, ds) in ready.items()]), chosen)

    def action_start(self) -> None:
        desk = self._current()
        if desk is None:
            return
        if desk.agent:
            self.notify("shell 자리를 선택하세요. 새 자리는 h(채용)", severity="warning")
            return
        self._pick_kind(f"{self.describe(desk)} 에서 시작할 에이전트",
                        lambda kind: self._start(desk, kind, new_tab=False))

    def action_hire(self) -> None:
        desk = self._current(writable=False)
        if desk:
            self._pick_kind(f"새 tab 을 만들어 채용 ({short_path(desk.cwd)})",
                            lambda kind: self._start(desk, kind, new_tab=True))

    def _pick_kind(self, title: str, then) -> None:
        kinds = self.backend.available_kinds()
        if not kinds:
            self.notify("설치된 에이전트 CLI 가 없습니다", severity="error")
            return
        self.push_screen(ChoiceScreen(title, [(k, k) for k in kinds]), lambda kind: kind and then(kind))

    @work(thread=True, group="action")
    def _start(self, desk: Desk, kind: str, new_tab: bool) -> None:
        self.call_from_thread(self.write_log, f"{kind} 시작 중… ({short_path(desk.cwd)})")
        try:
            pane_id = desk.pane_id
            if new_tab:
                pane_id = self.backend.new_desk(desk.workspace_id, desk.cwd, kind)
            else:
                running = self.backend.foreground_command(pane_id)
                if running:
                    raise HerdrError(f"'{running}' 이(가) 실행 중인 자리입니다")
            self.backend.start_agent(pane_id, kind)
        except HerdrError as exc:
            self.call_from_thread(self._report, f"{kind} 시작 실패: {exc}", True)
        else:
            self.call_from_thread(self._report, f"{kind} 출근 [{pane_id}]")
