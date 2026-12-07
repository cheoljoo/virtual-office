"""herdr 없이 화면을 둘러보고 테스트하기 위한 가짜 백엔드."""

from __future__ import annotations

from dataclasses import replace

from .herdr import AGENT_KINDS, Desk, HerdrError, Room


def _desk(ws: str, n: int, cwd: str, agent: str | None = None, status: str = "shell", title: str = "",
          current: bool = False) -> Desk:
    # 데모에서는 pane 마다 tab 이 하나씩이므로 열려 있는 tab 은 곧 입력이 향하는 pane 이다.
    return Desk(f"{ws}:p{n}", f"{ws}:t{n}", ws, cwd, agent, status, title, current_tab=current, current_pane=current)


class DemoBackend:
    def __init__(self, animate: bool = False) -> None:
        self.calls: list[tuple] = []
        self.animate = animate
        self.programs: dict[str, str] = {"w3:p2": "ssh"} if animate else {}
        self._ticks = 0
        self.rooms = [
            Room("w1", "web-shop", (
                _desk("w1", 1, "~/web-shop", "claude", "working", "결제 API 구현"),
                _desk("w1", 2, "~/web-shop", "codex", "blocked", "테스트 실행 승인 대기", current=True),
                _desk("w1", 3, "~/web-shop"),
            )),
            Room("w2", "data-pipeline", (
                _desk("w2", 1, "~/data-pipeline", "agy", "done", "수집기 리팩터링"),
                _desk("w2", 2, "~/data-pipeline", "copilot", "idle", "리뷰 대기", current=True),
            )),
            Room("w3", "docs", (
                _desk("w3", 1, "~/docs", "claude", "idle", "README 정리", current=True),
                _desk("w3", 2, "~/docs"),
            )),
        ]

    def snapshot(self) -> list[Room]:
        return list(self.rooms)

    def _find(self, pane_id: str) -> Desk:
        for room in self.rooms:
            for desk in room.desks:
                if desk.pane_id == pane_id:
                    return desk
        raise HerdrError(f"없는 pane: {pane_id}")

    def _update(self, pane_id: str, **changes) -> None:
        self._find(pane_id)
        self.rooms = [
            replace(r, desks=tuple(replace(d, **changes) if d.pane_id == pane_id else d for d in r.desks))
            for r in self.rooms
        ]

    def read(self, pane_id: str, lines: int = 200) -> str:
        desk = self._find(pane_id)
        if not desk.agent:
            return f"$ cd {desk.cwd}\n$ git status\nOn branch main\nnothing to commit, working tree clean\n$ "
        body = f"\x1b[1m{desk.agent}\x1b[0m  {desk.title}\n\n● 작업 내용을 살펴보는 중입니다.\n"
        if desk.status == "blocked":
            body += "\n\x1b[33mAllow command: pytest -q ?\x1b[0m\n  1. Yes\n  2. No\n"
        return body

    def prompt(self, pane_id: str, text: str) -> None:
        if self._find(pane_id).status == "blocked":
            raise HerdrError("agent_blocked: 승인 대기 중인 에이전트입니다")
        self.calls.append(("prompt", pane_id, text))
        self._update(pane_id, status="working", title=text[:40])

    def run_command(self, pane_id: str, command: str) -> None:
        self.calls.append(("run", pane_id, command))

    def foreground_command(self, pane_id: str) -> str | None:
        return self.programs.get(pane_id)

    def read_screen(self, pane_id: str) -> str:
        # 데모: 한 shell 은 20번 동안 출력을 내다가 끝나고, 다른 shell 은 조용한 프로그램이 떠 있다.
        if self.animate and pane_id == "w1:p3":
            self._ticks += 1
            if self._ticks <= 20:
                self.programs[pane_id] = "make"
                return f"$ make build\n[{self._ticks * 5:3}%] compiling..."
            self.programs.pop(pane_id, None)
            return "$ make build\nBuild finished.\n$"
        return self.read(pane_id)

    def send_key(self, pane_id: str, key: str) -> None:
        self.calls.append(("key", pane_id, key))
        if self._find(pane_id).status == "blocked" and key in ("1", "2", "enter", "esc"):
            self._update(pane_id, status="working")

    def focus(self, desk: Desk) -> None:
        self.calls.append(("focus", desk.pane_id))

    def available_kinds(self) -> list[str]:
        return list(AGENT_KINDS)

    def start_agent(self, pane_id: str, kind: str) -> None:
        self.calls.append(("start", pane_id, kind))
        self._update(pane_id, agent=kind, status="idle", title="새로 출근")

    def new_desk(self, workspace_id: str, cwd: str, label: str) -> str:
        for index, room in enumerate(self.rooms):
            if room.workspace_id == workspace_id:
                desk = _desk(workspace_id, len(room.desks) + 1, cwd)
                self.rooms[index] = replace(room, desks=(*room.desks, desk))
                return desk.pane_id
        raise HerdrError(f"없는 workspace: {workspace_id}")
