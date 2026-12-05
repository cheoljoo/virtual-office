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
