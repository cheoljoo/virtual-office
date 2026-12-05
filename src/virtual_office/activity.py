"""shell pane 의 화면 변화를 지켜보고 작업 중 / 멈춤 / 완료를 판정한다.

herdr 는 shell pane 의 상태를 알려주지 않으므로 출력이 바뀌는지를 직접 본다.

- 출력이 바뀌면                          → 작업 중
- 잠잠해졌는데 프로그램이 아직 떠 있으면 → 멈춤
- 잠잠해졌고 shell 로 돌아왔으면         → 완료
- 멈춤/완료를 사용자가 herdr 에서 봤으면  → 대기(idle)
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from .herdr import Desk, HerdrError, Room

QUIET_SECONDS = 10.0  # 이만큼 변화가 없으면 잠잠해졌다고 본다
LONG_BURST = 15.0     # 프로그램이 안 보였어도 이만큼 이어진 변화는 작업으로 친다
PROBE_EVERY = 10.0    # 잠잠한 pane 의 프로세스를 다시 확인하는 간격


@dataclass
class _Pane:
    screen: str
    changed_at: float
    scrollback: int = 0
    status: str = "shell"
    before: str = "shell"  # 이번 변화가 시작되기 전의 상태
    burst_at: float = 0.0
    saw_program: bool = False
    program: str | None = None
    probed_at: float | None = None


def duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}초"
    if seconds < 3600:
        return f"{seconds // 60}분"
    return f"{seconds // 3600}시간 {seconds % 3600 // 60}분"


def last_line(screen: str) -> str:
    return next((line.strip() for line in reversed(screen.splitlines()) if line.strip()), "")


class ShellMonitor:
    def __init__(self, quiet: float = QUIET_SECONDS, clock=time.monotonic) -> None:
        self.quiet = quiet
        self.clock = clock
        self._panes: dict[str, _Pane] = {}

    def apply(self, rooms: list[Room], backend, skip: str | None = None) -> list[Room]:
        """shell 책상에 판정한 상태를 채운 새 목록을 돌려준다. skip 은 이 앱의 pane."""
        shells = [d for r in rooms for d in r.desks if d.agent is None and d.pane_id != skip]
        with ThreadPoolExecutor(max_workers=8) as pool:
            updated = {d.pane_id: d for d in pool.map(lambda d: self._watch(d, backend), shells)}
        # 사라졌거나 에이전트가 들어온 pane 의 기록은 버린다.
        for pane_id in set(self._panes) - set(updated):
            del self._panes[pane_id]
        return [replace(r, desks=tuple(updated.get(d.pane_id, d) for d in r.desks)) for r in rooms]

    def _watch(self, desk: Desk, backend) -> Desk:
        try:
            screen = backend.read_screen(desk.pane_id)
        except HerdrError:
            pane = self._panes.get(desk.pane_id)
        else:
            screen = "\n".join(line.rstrip() for line in screen.rstrip().splitlines())
            pane = self.observe(desk.pane_id, screen, lambda: backend.foreground_command(desk.pane_id),
                                viewed=desk.viewed, scrollback=desk.scrollback)
        if pane is None or pane.status == "shell":
            return desk
        quiet_for = self.clock() - pane.changed_at
        detail = ""
        if pane.status == "stalled":
            detail = f"{pane.program} · {duration(quiet_for)}째 변화 없음"
        elif pane.status == "done":
            detail = f"{duration(quiet_for)} 전에 멈춤"
        elif pane.status == "idle":
            detail = (f"{pane.program} · " if pane.program else "") + "확인함"
        elif pane.program:
            detail = pane.program
        return replace(desk, status=pane.status, title=last_line(pane.screen), detail=detail)

    def observe(self, pane_id: str, screen: str, probe, viewed: bool = False,
                scrollback: int = 0) -> _Pane:
        now = self.clock()
        pane = self._panes.get(pane_id)
        if pane is None:
            pane = self._panes[pane_id] = _Pane(screen, now, scrollback)
            self._probe(pane, probe, now)
            if pane.program:  # 판정하려면 잠시 지켜봐야 하지만, 프로그램이 있다는 것은 바로 보여준다
                pane.status = "watching"
            return pane

        if screen != pane.screen or scrollback != pane.scrollback:
            if pane.status != "working":
                # 떠 있던 프로그램이 다시 출력한 것이면, 마지막 출력이 프롬프트뿐이어도 완료로 이어져야 한다.
                resumed = pane.status in ("watching", "stalled", "idle") and pane.program is not None
                pane.before, pane.status = pane.status, "working"
                pane.burst_at, pane.saw_program = now, resumed
            pane.screen, pane.scrollback, pane.changed_at = screen, scrollback, now
            self._probe(pane, probe, now)
            pane.saw_program |= pane.program is not None
        elif now - pane.changed_at >= self.quiet:
            due = pane.probed_at is None or now - pane.probed_at >= PROBE_EVERY
            if pane.status == "working":
                self._probe(pane, probe, now)
                if pane.program:
                    pane.status = "stalled"
                elif pane.saw_program or pane.changed_at - pane.burst_at >= LONG_BURST:
                    pane.status = "done"
                else:
                    # 명령 입력이나 화면 다시 그리기 같은 짧은 변화는 이전 상태를 지우지 않는다
                    pane.status = pane.before if pane.before in ("done", "idle") else "shell"
            elif pane.status == "watching":
                self._probe(pane, probe, now)
                pane.status = "stalled" if pane.program else "shell"
            elif due:
                self._probe(pane, probe, now)
                if pane.status == "stalled" and not pane.program:
                    pane.status = "done"  # 출력 없이 끝났다
                elif pane.status == "shell" and pane.program:
                    pane.status = "stalled"
        if viewed and pane.status in ("stalled", "done"):
            pane.status = "idle"
        return pane

    @staticmethod
    def _probe(pane: _Pane, probe, now: float) -> None:
        try:
            pane.program = probe()
            pane.probed_at = now
        except HerdrError:
            pass  # 확인하지 못하면 마지막으로 알던 값을 유지한다
