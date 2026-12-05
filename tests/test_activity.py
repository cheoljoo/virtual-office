from virtual_office.activity import ShellMonitor
from virtual_office.app import OfficeApp
from virtual_office.config import Roles
from virtual_office.demo import DemoBackend
from virtual_office.herdr import Desk, Room
from virtual_office.widgets import DeskWidget


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Sim:
    def __init__(self):
        self.clock = Clock()
        self.monitor = ShellMonitor(quiet=10, clock=self.clock)
        self.program = None

    def at(self, now, screen, viewed=False, scrollback=0):
        self.clock.now = now
        return self.monitor.observe("p", screen, lambda: self.program, viewed, scrollback).status


def test_untouched_shell_stays_quiet():
    sim = Sim()
    assert [sim.at(t, "$") for t in (0, 10, 60)] == ["shell"] * 3


def test_program_output_then_exit_is_done():
    sim = Sim()
    sim.at(0, "$")
    sim.program = "make"
    assert sim.at(2, "1") == "working"
    assert sim.at(4, "2") == "working"
    assert sim.at(8, "2") == "working"  # 아직 잠잠하다고 보기 이르다
    sim.program = None
    assert sim.at(14, "2") == "done"
    assert sim.at(100, "2") == "done"


def test_silent_running_program_is_stalled_then_done():
    sim = Sim()
    sim.at(0, "$")
    sim.program = "sleep"
    sim.at(2, "$ sleep 99")
    assert sim.at(12, "$ sleep 99") == "stalled"
    assert sim.at(14, "more") == "working"  # 출력이 다시 나오면 작업 중
    assert sim.at(24, "more") == "stalled"
    sim.program = None
    assert sim.at(40, "more") == "done"  # 출력 없이 끝나도 완료


def test_silent_program_finishing_with_new_prompt_is_done():
    sim = Sim()
    sim.at(0, "$")
    sim.program = "sleep"
    sim.at(2, "$ sleep 99")
    assert sim.at(12, "$ sleep 99") == "stalled"
    sim.program = None
    assert sim.at(100, "$ sleep 99\n$") == "working"
    assert sim.at(110, "$ sleep 99\n$") == "done"


def test_already_running_silent_program_is_stalled():
    sim = Sim()
    sim.program = "ssh"
    assert sim.at(0, "x") == "watching"  # 켜자마자 프로그램이 있음을 보여준다
    assert sim.at(10, "x") == "stalled"


def test_loop_repeating_identical_output_stays_working():
    sim = Sim()
    sim.program = "sleep"
    sim.at(0, "same tail", scrollback=100)
    for step, t in enumerate(range(6, 60, 6), 1):
        assert sim.at(t, "same tail", scrollback=100 + 22 * step) == "working"
        assert sim.at(t + 4, "same tail", scrollback=100 + 22 * step) == "working"


def test_short_typing_is_not_done():
    sim = Sim()
    sim.at(0, "$")
    sim.at(2, "$ l")
    sim.at(4, "$ ls")
    assert sim.at(14, "$ ls") == "shell"


def test_long_activity_without_visible_program_is_done():
    sim = Sim()
    sim.at(0, "$")
    for t in range(2, 22, 2):
        sim.at(t, str(t))
    assert sim.at(30, "20") == "done"


def test_stalled_becomes_idle_once_viewed_in_herdr():
    sim = Sim()
    sim.program = "ssh"
    sim.at(0, "x")
    assert sim.at(10, "x") == "stalled"
    assert sim.at(12, "x", viewed=True) == "idle"
    assert sim.at(100, "x") == "idle"  # 다른 곳으로 가도 유지
    assert sim.at(102, "y") == "working"  # 새 출력
    assert sim.at(112, "y") == "stalled"  # 다시 확인이 필요


def test_done_becomes_idle_once_viewed_and_survives_redraw():
    sim = Sim()
    sim.at(0, "$")
    sim.program = "make"
    sim.at(2, "1")
    sim.program = None
    assert sim.at(12, "1") == "done"
    assert sim.at(14, "1", viewed=True) == "idle"
    sim.at(16, "1 redrawn", viewed=True)
    assert sim.at(30, "1 redrawn") == "idle"


def test_finishing_while_watched_is_idle_not_done():
    sim = Sim()
    sim.at(0, "$")
    sim.program = "make"
    assert sim.at(2, "1", viewed=True) == "working"
    sim.program = None
    assert sim.at(12, "1", viewed=True) == "idle"


async def test_shell_activity_shown_in_office():
    backend, clock = DemoBackend(), Clock()
    screens = {"w1:p3": "$"}
    backend.read_screen = lambda pane_id: screens.get(pane_id, "$")
    app = OfficeApp(backend, Roles(None), own_pane="w3:p2", interval=999,
                    monitor=ShellMonitor(quiet=10, clock=clock))
    async with app.run_test(size=(160, 45)) as pilot:

        async def step(now):
            clock.now = now
            await app.workers.wait_for_complete()
            app.poll()
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            return app.find("w1:p3").status

        await step(0)
        backend.programs["w1:p3"] = "make"
        screens["w1:p3"] = "building"
        screens["w3:p2"] = "own pane redraw"
        assert await step(2) == "working"
        assert app.find("w3:p2").status == "shell"  # 앱 자신의 pane 은 보지 않는다
        backend.programs.clear()
        assert await step(20) == "done"
        app.focus_desk("w1:p3")
        await pilot.pause()
        app.focus_desk("w1:p1")
        await pilot.pause()
        assert await step(22) == "done"  # 앱 안에서 둘러보는 것은 상태를 바꾸지 않는다


async def test_new_rooms_and_panes_appear_without_restart():
    backend = DemoBackend()
    app = OfficeApp(backend, Roles(None), interval=999)
    async with app.run_test(size=(160, 45)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        before = len(app.query(DeskWidget))
        backend.new_desk("w3", "~/docs", "more")
        backend.rooms.append(Room("w4", "new-project", (Desk("w4:p1", "w4:t1", "w4", "~/new"),)))
        app.poll()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(app.query(DeskWidget)) == before + 2
        del backend.rooms[-1]
        app.poll()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(app.query(DeskWidget)) == before + 1
