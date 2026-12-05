from textual import events

from virtual_office.app import OfficeApp
from virtual_office.config import Roles
from virtual_office.demo import DemoBackend
from virtual_office.herdr import Desk, Room
from virtual_office.widgets import DeskWidget


async def settle(app, pilot):
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


async def test_arrows_work_after_office_changed_while_tab_was_away():
    """다른 tab 을 보는 동안(app blur) 책상이 다시 그려져도 돌아오면 방향키가 먹어야 한다."""
    backend = DemoBackend()
    app = OfficeApp(backend, Roles(None), interval=999)
    async with app.run_test(size=(160, 45)) as pilot:
        await settle(app, pilot)
        app.post_message(events.AppBlur())
        await pilot.pause()
        backend.rooms.append(Room("w4", "new", (Desk("w4:p1", "w4:t1", "w4", "~/new"),)))
        app.poll()
        await settle(app, pilot)
        app.post_message(events.AppFocus())
        await pilot.pause()
        assert isinstance(app.focused, DeskWidget), app.focused
        before = app.selected
        await pilot.press("down")
        await pilot.pause()
        assert app.selected != before


async def test_arrow_recovers_when_nothing_has_focus():
    app = OfficeApp(DemoBackend(), Roles(None), interval=999)
    async with app.run_test(size=(160, 45)) as pilot:
        await settle(app, pilot)
        selected = app.selected
        app.set_focus(None)
        await pilot.press("down")
        await pilot.pause()
        assert isinstance(app.focused, DeskWidget)
        assert app.selected == selected


async def test_empty_filter_does_not_trap_keys_in_the_input():
    """'확인 필요' 필터에 해당하는 책상이 없어도 f 로 빠져나오고 q 로 끌 수 있어야 한다."""
    backend = DemoBackend()
    for room in list(backend.rooms):
        for desk in room.desks:
            backend._update(desk.pane_id, status="idle" if desk.agent else "shell")
    app = OfficeApp(backend, Roles(None), interval=999)
    async with app.run_test(size=(160, 45)) as pilot:
        await settle(app, pilot)
        await pilot.press("f", "f")
        await settle(app, pilot)
        assert not app.query(DeskWidget) and app.focused is None
        await pilot.press("escape", "f")
        await settle(app, pilot)
        assert app.filter_index == 0 and isinstance(app.focused, DeskWidget)
        assert app.query_one("#command").value == ""
        await pilot.press("f", "f", "q")
        await pilot.pause()
    assert not app.is_running


async def test_own_pane_is_not_mirrored():
    backend = DemoBackend()
    read = []
    original = backend.read
    backend.read = lambda pane_id, *args: read.append(pane_id) or original(pane_id, *args)
    app = OfficeApp(backend, Roles(None), own_pane="w1:p1", interval=999)
    async with app.run_test(size=(160, 45)) as pilot:
        await settle(app, pilot)
        assert app.selected != "w1:p1"  # 처음부터 자기 자리를 고르지 않는다
        app.focus_desk("w1:p1")
        await settle(app, pilot)
        app.poll()
        await settle(app, pilot)
        assert "w1:p1" not in read
        assert "비춰 보여주지 않습니다" in str(app.query_one("#output").render())
