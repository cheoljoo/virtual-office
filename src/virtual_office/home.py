"""spaces 맨 위의 tab 1 을 virtual-office 자리로 유지한다 (herdr 의 prefix+t)."""

from __future__ import annotations

import os
import shlex

from .herdr import HerdrBackend, HerdrError, top_tab

HOME_LABEL = "office"


def is_office(process: dict) -> bool:
    """화면을 띄운 voffice 프로세스인지 (--top 같은 일회성 실행과 demo 는 제외)."""
    argv = process.get("argv") or []
    if any(flag in argv for flag in ("--top", "--ensure-top", "--demo", "--help")):
        return False
    return any(os.path.basename(arg) == "voffice" for arg in argv)


def ensure_home(backend: HerdrBackend, command: str) -> dict:
    """맨 위 tab 1 에서 voffice 가 돌도록 만들고 그 tab 을 돌려준다. focus 는 옮기지 않는다.

    다른 작업 중인 space 는 건드리지 않고, 필요하면 전용 space 를 만들어 맨 위로 올린다.
    """
    snapshot = backend.raw_snapshot()
    top = top_tab(snapshot)
    if _office_pane(backend, snapshot, top):
        return top

    home = next((w for w in snapshot["workspaces"] if w.get("label") == HOME_LABEL), None)
    if home is None:
        workspace_id = backend.create_workspace(HOME_LABEL, os.path.expanduser("~"))
        fresh = True
    else:
        workspace_id, fresh = home["workspace_id"], False
    backend.move_workspace(workspace_id, 0)

    snapshot = backend.raw_snapshot()
    tab = top_tab(snapshot)
    if tab["workspace_id"] != workspace_id:
        raise HerdrError(f"'{HOME_LABEL}' space 를 맨 위로 옮기지 못했습니다")
    if _office_pane(backend, snapshot, tab):
        return tab
    pane_id = _panes(snapshot, tab)[0]
    # 방금 만든 shell 은 초기화 중인 프로그램이 보일 수 있어 검사하지 않는다.
    running = None if fresh else backend.foreground_command(pane_id)
    if running:
        raise HerdrError(f"'{HOME_LABEL}' 의 tab 1 에서 '{running}' 이(가) 실행 중이라 시작하지 않았습니다")
    backend.run_command(pane_id, command)
    return tab


def _panes(snapshot: dict, tab: dict) -> list[str]:
    return [p["pane_id"] for p in snapshot["panes"] if p["tab_id"] == tab["tab_id"]]


def _office_pane(backend: HerdrBackend, snapshot: dict, tab: dict) -> bool:
    return any(is_office(p) for pane_id in _panes(snapshot, tab) for p in backend.processes(pane_id))


def voffice_command(argv0: str, options: tuple[str, ...] = ()) -> str:
    return shlex.join([os.path.abspath(argv0), *options])
