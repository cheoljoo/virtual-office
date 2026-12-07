from datetime import datetime

from rich.cells import cell_len

from virtual_office.app import OfficeApp
from virtual_office.config import Roles
from virtual_office.demo import DemoBackend
from virtual_office.herdr import Desk, HerdrBackend, Room, parse_snapshot, top_tab
from virtual_office.screens import ConfirmScreen, KeysScreen
import pytest
from virtual_office.widgets import (EMOJI, KIND_COLORS, OTHER_COLOR, SPINNER, STATUS, DeskWidget, dot_color,
                                    face_of)

SIZE = (160, 45)
WIDE = (220, 45)  # 3열이 들어가는 너비


def make(**kwargs):
    backend = DemoBackend()
    return backend, OfficeApp(backend, Roles(None), interval=0.5, **kwargs)


async def settle(app, pilot):
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


def test_parse_snapshot():
    rooms = parse_snapshot({
        "workspaces": [{"workspace_id": "w2", "label": "b", "number": 2},
                       {"workspace_id": "w1", "label": "a", "number": 1}],
        "panes": [
            {"pane_id": "w1:p1", "tab_id": "w1:t1", "workspace_id": "w1", "cwd": "/x",
             "agent": "claude", "agent_status": "working", "terminal_title_stripped": "t"},
            {"pane_id": "w1:p2", "tab_id": "w1:t2", "workspace_id": "w1", "cwd": "/x",
             "agent_status": "unknown"},
        ],
    })
    assert [r.label for r in rooms] == ["a", "b"]
    assert [d.status for d in rooms[0].desks] == ["working", "shell"]


def test_top_tab_is_first_tab_of_first_space():
    snapshot = {
        "workspaces": [{"workspace_id": "w9", "number": 2}, {"workspace_id": "w5", "number": 1}],
        "tabs": [{"tab_id": "w9:t1", "workspace_id": "w9", "number": 1},
                 {"tab_id": "w5:t3", "workspace_id": "w5", "number": 3},
                 {"tab_id": "w5:t2", "workspace_id": "w5", "number": 2}],
    }
    assert top_tab(snapshot)["tab_id"] == "w5:t2"


def test_focus_switches_workspace_and_tab_before_agent():
    backend, calls = HerdrBackend(), []
    backend._run = lambda *args, **kwargs: calls.append(args)
    backend.focus(Desk("w2:p3", "w2:t1", "w2", "/a", agent="claude"))
    assert calls == [("workspace", "focus", "w2"), ("tab", "focus", "w2:t1"), ("agent", "focus", "w2:p3")]
    calls.clear()
    backend.focus(Desk("w2:p4", "w2:t2", "w2", "/a"))
    assert calls == [("workspace", "focus", "w2"), ("tab", "focus", "w2:t2")]


def test_roles_persist_and_check_cwd(tmp_path):
    path = tmp_path / "roles.json"
    desk = Desk("w1:p1", "w1:t1", "w1", "/a")
    Roles(path).set(desk, "개발")
    assert Roles(path).get(desk) == "개발"
    assert Roles(path).get(Desk("w1:p1", "w1:t1", "w1", "/other")) == ""


def test_broken_roles_file_is_kept(tmp_path):
    path = tmp_path / "roles.json"
    path.write_text("{broken")
    Roles(path)
    assert (tmp_path / "roles.json.bak").read_text() == "{broken"


async def test_blocked_desk_selected_and_key_sent():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        assert len(app.query(DeskWidget)) == 7
        assert app.selected == "w1:p2"  # 승인 대기 자리를 먼저 고른다
        await pilot.press("k")
        await settle(app, pilot)
        assert isinstance(app.screen, KeysScreen)
        await pilot.press("1")
        await settle(app, pilot)
        assert ("key", "w1:p2", "1") in backend.calls


async def test_instruct_agent():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        app.focus_desk("w3:p1")
        await pilot.pause()
        await pilot.press("i", *"go", "enter")
        await settle(app, pilot)
        assert ("prompt", "w3:p1", "go") in backend.calls


async def test_instruction_not_run_in_shell_when_agent_left():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        app.focus_desk("w3:p1")
        await pilot.pause()
        await pilot.press("i", *"rm")
        backend._update("w3:p1", agent=None, status="shell")
        await pilot.press("enter")
        await settle(app, pilot)
        assert not [c for c in backend.calls if c[0] in ("run", "prompt")]


async def test_own_pane_is_protected():
    backend, app = make(own_pane="w3:p1")
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        app.focus_desk("w3:p1")
        await pilot.pause()
        await pilot.press("i", *"go", "enter")
        await settle(app, pilot)
        assert not [c for c in backend.calls if c[0] != "focus"]


async def test_broadcast_confirms_and_skips_busy():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        app.focus_desk("w2:p1")
        await pilot.pause()
        await pilot.press("a")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press(*"hi", "enter")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert not backend.calls
        await pilot.click("#yes")
        await settle(app, pilot)
        assert sorted(c[1] for c in backend.calls) == ["w2:p1", "w2:p2"]


async def test_hire_and_filter_and_navigation():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await pilot.press("h")
        await pilot.pause()
        await pilot.press("enter")
        await settle(app, pilot)
        assert ("start", "w1:p4", "claude") in backend.calls
        await pilot.press("f")
        await settle(app, pilot)
        assert all(w.desk.agent for w in app.query(DeskWidget))
        before = app.selected
        await pilot.press("down")
        await pilot.pause()
        assert app.selected != before


async def test_updates_while_dialog_open():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.pause()
        dialog = app.screen
        await pilot.press("h", "a")  # 사무실 단축키는 대화상자 위에서 동작하지 않는다
        assert app.screen is dialog
        backend._update("w1:p1", status="done")
        app.poll()
        await settle(app, pilot)
        assert app.find("w1:p1").status == "done"
        await pilot.press("escape")
        await settle(app, pilot)
        assert app.screen is not dialog


async def test_assign_role():
    _, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.pause()
        await pilot.press("down", "down", "enter")
        await settle(app, pilot)
        assert app.roles.get(app.find("w1:p2")) == "개발"


async def test_slash_search_moves_forward_and_repeats():
    _, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)

        async def search(*keys):
            await pilot.press("slash")
            await pilot.pause()
            await pilot.press(*keys, "enter")
            await settle(app, pilot)
            return app.find(app.selected).workspace_id

        app.focus_desk("w1:p1")
        await pilot.pause()
        assert await search("D") == "w2"  # data-pipeline, 대소문자 무시
        assert await search() == "w3"  # 빈 입력: docs
        assert await search("slash") == "w2"  # 끝에서 처음으로
        assert await search(*"zzz") == "w2"  # 없으면 그대로
        await pilot.press("slash")
        await pilot.pause()
        await pilot.press("escape")
        await settle(app, pilot)
        assert app.find(app.selected).workspace_id == "w2"


async def test_number_selects_project_and_enter_goes_to_herdr():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        titles = [str(w.border_title) for w in app.query(".room")]
        assert sorted(titles) == ["1. web-shop", "2. data-pipeline", "3. docs"]
        await pilot.press("3")
        await pilot.pause()
        await pilot.press("enter")
        await settle(app, pilot)
        assert app.selected == "w3:p1"
        assert not backend.calls  # 번호 선택만으로는 herdr 화면을 옮기지 않는다
        await pilot.press("down", "enter")
        await settle(app, pilot)
        assert backend.calls == [("focus", "w3:p2")]


async def test_two_digit_project_number():
    backend, app = make()
    backend.rooms = [Room(f"w{n}", f"p{n}", (Desk(f"w{n}:p1", f"w{n}:t1", f"w{n}", "~"),), n)
                     for n in range(1, 15)]
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await pilot.press("1")
        await pilot.pause()
        await pilot.press("2", "enter")
        await settle(app, pilot)
        assert app.selected == "w12:p1"


async def test_narrow_terminal():
    _, app = make()
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        assert len(app.columns) == 1


async def test_shell_and_agent_share_status_icons():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)

        def drawn(pane_id):
            return next(w for w in app.query(DeskWidget) if w.desk.pane_id == pane_id).render().plain

        assert "(·_·)" in drawn("w1:p3") and "빈 shell" in drawn("w1:p3")
        backend._update("w1:p3", status="done")
        app.poll()
        await settle(app, pilot)
        assert "(^‿^)" in drawn("w1:p3") and "shell" in drawn("w1:p3") and "완료" in drawn("w1:p3")


async def test_agent_desk_shows_time_of_last_status_change():
    backend, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)

        def third_line():
            widget = next(w for w in app.query(DeskWidget) if w.desk.pane_id == "w1:p1")
            return widget.render().plain.splitlines()[2]

        assert "--:--" in third_line()  # 앱을 켜기 전의 변화 시각은 모른다
        before = datetime.now().strftime("%H:%M")
        backend._update("w1:p1", status="done")
        app.poll()
        await settle(app, pilot)
        assert {before, datetime.now().strftime("%H:%M")} & set(third_line().split())


async def test_icon_option_switches_faces_and_keeps_width():
    for icons, working, empty in (("default", "(•ᴗ•)", "(·_·)"), ("emoji", "🔨", "💤")):
        _, app = make(icons=icons)
        async with app.run_test(size=SIZE) as pilot:
            await settle(app, pilot)
            drawn = {w.desk.pane_id: w.render().plain for w in app.query(DeskWidget)}
            assert working in drawn["w1:p1"] and empty in drawn["w1:p3"]
    assert cell_len(face_of("working", "emoji")) == cell_len(face_of("working"))
    assert set(EMOJI) == {*STATUS, "shell"}
    assert EMOJI["idle"] == "⏳"
    # 폭이 다르면 책상의 줄이 어긋난다
    assert all(cell_len(face) == 2 and "\ufe0f" not in face for face in EMOJI.values())


async def test_status_option_sets_desk_height():
    for icons in ("default", "emoji"):
        for lines in (1, 2, 3):
            backend, app = make(icons=icons, desk_lines=lines)
            async with app.run_test(size=SIZE) as pilot:
                await settle(app, pilot)
                desks = {w.desk.pane_id: w for w in app.query(DeskWidget)}
                agent = desks["w1:p1"]
                assert agent.size.height == lines
                assert desks["w1:p3"].size.height == 1  # 빈 shell
                drawn = agent.render().plain.splitlines()
                assert len(drawn) == lines and all(cell_len(row) <= agent.content_size.width for row in drawn)
                assert "claude" in drawn[0]
                assert ("작업 중" in "".join(drawn)) == (lines > 1)
                before = agent.render().plain
                agent.tick()
                assert agent.render().plain != before  # 작업 중은 어느 모양에서나 움직인다


async def test_v_key_cycles_desk_lines_and_keeps_selection():
    _, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        app.focus_desk("w3:p1")
        await pilot.pause()
        for lines in (2, 1, 3):
            await pilot.press("v")
            await settle(app, pilot)
            widget = next(w for w in app.query(DeskWidget) if w.desk.pane_id == "w3:p1")
            assert app.desk_lines == lines and widget.size.height == lines
            assert app.selected == "w3:p1" and app.focused is widget
        await pilot.press("down")
        await pilot.pause()
        assert app.selected == "w3:p2"


async def test_c_key_toggles_columns():
    _, app = make(floor_columns=3)
    async with app.run_test(size=WIDE) as pilot:
        await settle(app, pilot)
        assert len(app.columns) == 3
        app.focus_desk("w3:p1")
        await pilot.pause()
        for count in (2, 3, 2):
            await pilot.press("c")
            await settle(app, pilot)
            assert len(app.columns) == count and len(app.query(".column")) == count
            assert app.selected == "w3:p1" and isinstance(app.focused, DeskWidget)


async def test_c_key_starts_from_automatic_layout():
    _, app = make()
    async with app.run_test(size=WIDE) as pilot:
        await settle(app, pilot)
        assert len(app.columns) == 3
        await pilot.press("c")
        await settle(app, pilot)
        assert app.floor_columns == 2 and len(app.columns) == 2


async def test_e_key_toggles_icons():
    _, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)

        def drawn():
            return next(w for w in app.query(DeskWidget) if w.desk.pane_id == "w1:p1").render().plain

        for face in ("🔨", "(•ᴗ•)"):
            await pilot.press("e")
            await pilot.pause()
            assert face in drawn()


async def test_emoji_colors_the_small_dot_by_agent_kind():
    expected = {"w1:p1": "claude", "w1:p2": "codex", "w2:p1": "agy", "w2:p2": "copilot"}
    for lines in (1, 2, 3):
        _, app = make(icons="emoji", desk_lines=lines)
        async with app.run_test(size=SIZE) as pilot:
            await settle(app, pilot)
            desks = {w.desk.pane_id: w.render() for w in app.query(DeskWidget)}
            for pane, agent in expected.items():
                text = desks[pane]
                dots = [text.plain[s.start:s.end] for s in text.spans if s.style == KIND_COLORS[agent]]
                assert len(dots) == 1 and dots[0].strip() in ("●", *SPINNER)

    _, app = make()  # 기본 아이콘의 점은 상태 색이다
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        styles = {s.style for w in app.query(DeskWidget) for s in w.render().spans}
        assert not styles & set(KIND_COLORS.values())
    assert dot_color("idle", "emoji", "gemini") == OTHER_COLOR
    assert dot_color("done", "emoji") == STATUS["done"][1]  # 상태가 있는 shell
    assert cell_len(face_of("idle", "emoji")) == 5


@pytest.mark.parametrize("height, columns, lines", [(45, 1, 3), (20, 2, 3), (14, 3, 3), (10, 3, 1)])
async def test_fit_shows_everything_without_scrolling(height, columns, lines):
    _, app = make(desk_lines=3, floor_columns=3, fit=True)  # 이 너비의 자동 상한은 2열
    async with app.run_test(size=(220, height)) as pilot:
        await settle(app, pilot)
        floor = app.query_one("#floor")
        assert (len(app.columns), app.shown_lines) == (columns, lines), floor.outer_size
        assert floor.max_scroll_y == 0
        assert {w.render().plain.count("\n") + 1 for w in app.query(DeskWidget) if w.desk.agent} == {lines}


async def test_z_key_toggles_fit_and_c_ends_it():
    _, app = make(desk_lines=3, floor_columns=3)
    async with app.run_test(size=(220, 45)) as pilot:
        await settle(app, pilot)
        app.focus_desk("w3:p1")
        await pilot.press("z")
        await settle(app, pilot)
        assert app.fit and len(app.columns) == 1
        assert app.selected == "w3:p1" and isinstance(app.focused, DeskWidget)
        await pilot.resize_terminal(220, 10)  # 낮아지면 다시 맞춘다
        await settle(app, pilot)
        assert (len(app.columns), app.shown_lines) == (3, 1)
        await pilot.press("z")
        await settle(app, pilot)
        assert not app.fit and (len(app.columns), app.shown_lines, app.desk_lines) == (3, 3, 3)
        await pilot.press("z")
        await settle(app, pilot)
        await pilot.press("c")
        await settle(app, pilot)
        assert not app.fit and app.shown_lines == 3 and len(app.columns) == 2


@pytest.mark.parametrize("width, columns", [(220, 3), (160, 2), (104, 1)])
async def test_narrow_terminal_reduces_columns(width, columns):
    for fit in (False, True):
        _, app = make(desk_lines=1, floor_columns=3, fit=fit)
        async with app.run_test(size=(width, 8)) as pilot:  # 낮아서 맞춤은 열을 다 쓰고 싶어 한다
            await settle(app, pilot)
            assert len(app.columns) == columns


def test_snapshot_marks_open_tab_and_focused_pane_of_each_project():
    rooms = parse_snapshot({
        "workspaces": [{"workspace_id": "a", "number": 1, "active_tab_id": "a:t2"},
                       {"workspace_id": "b", "number": 2, "active_tab_id": "b:t1"}],
        "panes": [{"pane_id": "a:p1", "tab_id": "a:t1", "workspace_id": "a"},
                  {"pane_id": "a:p2", "tab_id": "a:t2", "workspace_id": "a"},
                  {"pane_id": "a:p3", "tab_id": "a:t2", "workspace_id": "a"},
                  {"pane_id": "b:p1", "tab_id": "b:t1", "workspace_id": "b"}],
        "layouts": [{"tab_id": "a:t1", "focused_pane_id": "a:p1"}, {"tab_id": "a:t2", "focused_pane_id": "a:p3"},
                    {"tab_id": "b:t1", "focused_pane_id": "b:p1"}],
    })
    marks = {d.pane_id: (d.current_tab, d.current_pane) for r in rooms for d in r.desks}
    assert marks == {"a:p1": (False, False), "a:p2": (True, False), "a:p3": (True, True), "b:p1": (True, True)}


async def test_open_tab_and_current_pane_get_background_classes():
    _, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        marks = {w.desk.pane_id: (w.has_class("-open"), w.has_class("-current")) for w in app.query(DeskWidget)}
        assert marks["w1:p2"] == (True, True) and marks["w1:p1"] == (False, False)
        assert sum(open_ for open_, _ in marks.values()) == 3  # project 마다 하나


def _rooms(*sizes):
    from virtual_office.herdr import Desk, Room
    return [(Room(f"w{i}", f"r{i}", ()), [Desk(f"w{i}:p{n}", "t", f"w{i}", "/", "claude", "idle") for n in range(size)])
            for i, size in enumerate(sizes)]


def test_vertical_order_fills_a_column_before_the_next_one():
    from virtual_office.app import place_rooms
    shown = _rooms(2, 2, 2, 2, 2, 2, 2)  # 방 7개, 열 3개
    placed, _ = place_rooms(shown, 3, 1, "vertical")
    assert placed == sorted(placed) and set(placed) == {0, 1, 2}  # 번호 순서가 열을 따라 이어진다
    assert place_rooms(_rooms(1, 1, 1, 1), 3, 1, "vertical")[0] == [0, 0, 1, 2]  # 빈 열이 없다
    assert place_rooms(shown, 3, 1, "horizontal")[0] == [0, 1, 2, 0, 1, 2, 0]


async def test_default_order_is_vertical_and_o_key_toggles():
    _, app = make(floor_columns=2, desk_lines=1)
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        ids = lambda: [[w.desk.workspace_id for w in column] for column in app.columns]  # noqa: E731
        assert ids() == [["w1"] * 3, ["w2"] * 2 + ["w3"] * 2]  # 번호 순서가 열을 따라 이어진다
        app.focus_desk("w3:p1")
        await pilot.press("o")
        await settle(app, pilot)
        assert app.order == "horizontal"
        assert app.selected == "w3:p1" and isinstance(app.focused, DeskWidget)
        await pilot.press("o")
        await settle(app, pilot)
        assert app.order == "vertical"


async def test_follows_the_real_terminal_size_when_the_resize_report_never_comes(monkeypatch):
    from virtual_office import app as appmod
    _, app = make()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        monkeypatch.setattr(appmod, "terminal_size", lambda: (100, 30))  # pty 는 줄었지만 알림이 오지 않은 상태
        await pilot.pause(0.8)
        assert tuple(app.size) == (100, 30)
        assert app.query_one("#floor").outer_size.width < 100


async def test_arrow_at_the_edge_goes_to_the_next_project_or_stops():
    # 열 2개: [w1] [w2 w3]. 책상 1줄.
    _, app = make(floor_columns=2, desk_lines=1)
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        assert app.edge == "next"
        app.focus_desk("w1:p3")
        await pilot.press("down")  # 첫 열의 맨 아래
        await pilot.pause()
        assert app.selected == "w2:p1"
        await pilot.press("up")  # 둘째 열의 맨 위
        await pilot.pause()
        assert app.selected == "w1:p1"
        await pilot.press("left")  # 맨 왼쪽: 앞 project 가 없으니 멈춘다
        await pilot.pause()
        assert app.selected == "w1:p1"
        app.focus_desk("w2:p1")
        await pilot.press("right")  # 맨 오른쪽 열의 끝: 오른쪽은 다음 번호
        await pilot.pause()
        assert app.selected == "w3:p1"
        app.focus_desk("w3:p2")
        await pilot.press("down", "right")  # 마지막 project 의 끝: 더 갈 곳이 없다
        await pilot.pause()
        assert app.selected == "w3:p2"

        await pilot.press("w")
        assert app.edge == "stop"
        app.focus_desk("w1:p3")
        await pilot.press("down")
        await pilot.pause()
        assert app.selected == "w1:p3"


async def test_rebuilds_when_the_floor_size_changed_without_a_resize_report():
    _, app = make(floor_columns=3)
    async with app.run_test(size=WIDE) as pilot:
        await settle(app, pilot)
        assert len(app.columns) == 3
        app._laid_out_size = app.query_one("#floor").outer_size.__class__(10, 10)  # 배치 때의 크기가 옛것인 상태
        app._layout_key = None
        await pilot.pause(0.8)
        assert len(app.columns) == 3 and app._laid_out_size == app.query_one("#floor").outer_size


async def test_summary_explains_the_emoji_only_in_emoji_mode():
    for icons, wide in (("emoji", (200, 30)), ("default", (200, 30))):
        _, app = make(icons=icons)
        async with app.run_test(size=wide) as pilot:
            await settle(app, pilot)
            summary = str(app.query_one("#summary").render())
            shown = [e for e in EMOJI.values() if e in summary]
            if icons == "emoji":
                assert len(shown) == len(EMOJI)  # 모든 상태의 그림이 이름과 함께 나온다
                assert "🔨 작업 중" in summary and "💤 빈 shell" in summary and "●claude" in summary
            else:
                assert shown == []
    _, app = make(icons="default")
    async with app.run_test(size=(200, 30)) as pilot:
        await settle(app, pilot)
        await pilot.press("e")
        await pilot.pause()
        assert "🔨 작업 중" in str(app.query_one("#summary").render())


async def test_legend_counts_only_empty_shells_as_empty():
    backend, app = make(icons="emoji")
    async with app.run_test(size=(200, 30)) as pilot:
        await settle(app, pilot)
        assert "💤 빈 shell 2" in str(app.query_one("#summary").render())
        backend._update("w1:p3", status="done")  # 상태가 생긴 shell 은 '완료' 에 센다
        app.poll()
        await settle(app, pilot)
        summary = str(app.query_one("#summary").render())
        assert "💤 빈 shell 1" in summary and "✅ 완료 2" in summary
