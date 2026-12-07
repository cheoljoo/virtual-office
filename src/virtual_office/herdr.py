"""herdr CLI 를 감싼 백엔드와 사무실 데이터 모델."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
from dataclasses import dataclass

AGENT_KINDS = ("claude", "agy", "codex", "copilot")
SHELLS = {"bash", "zsh", "fish", "sh", "dash"}


class HerdrError(RuntimeError):
    pass


@dataclass(frozen=True)
class Desk:
    """pane 하나 = 책상 하나. agent 가 없으면 shell 책상."""

    pane_id: str
    tab_id: str
    workspace_id: str
    cwd: str
    agent: str | None = None
    status: str = "shell"  # working | blocked | done | idle | unknown | shell
    title: str = ""
    detail: str = ""  # shell 책상의 상태 설명
    scrollback: int = 0  # 화면 위로 밀려난 줄 수. 같은 내용이 반복 출력되는 것도 알 수 있다
    viewed: bool = False  # herdr 에서 지금 선택된 tab 에 있어 사용자에게 보이는 pane
    current_tab: bool = False  # 그 project(space)에서 지금 열려 있는 tab 의 pane
    current_pane: bool = False  # 그중에서도 입력이 향하는 pane


@dataclass(frozen=True)
class Room:
    """workspace 하나 = 방 하나."""

    workspace_id: str
    label: str
    desks: tuple[Desk, ...]
    number: int = 0  # herdr spaces 목록의 번호. 0 이면 목록 순서를 쓴다


def parse_snapshot(snapshot: dict) -> list[Room]:
    desks: dict[str, list[Desk]] = {}
    open_tabs = {w["workspace_id"]: w.get("active_tab_id") for w in snapshot.get("workspaces", [])}
    focused = {layout["tab_id"]: layout.get("focused_pane_id") for layout in snapshot.get("layouts", [])}
    for pane in snapshot.get("panes", []):
        agent = pane.get("agent")
        current_tab = pane["tab_id"] == open_tabs.get(pane["workspace_id"])
        desks.setdefault(pane["workspace_id"], []).append(
            Desk(
                pane_id=pane["pane_id"],
                tab_id=pane["tab_id"],
                workspace_id=pane["workspace_id"],
                cwd=pane.get("foreground_cwd") or pane.get("cwd") or "",
                agent=agent,
                status=(pane.get("agent_status") or "unknown") if agent else "shell",
                title=pane.get("terminal_title_stripped") or pane.get("label") or "",
                scrollback=(pane.get("scroll") or {}).get("max_offset_from_bottom", 0),
                viewed=pane["tab_id"] == snapshot.get("focused_tab_id"),
                current_tab=current_tab,
                current_pane=current_tab and pane["pane_id"] == focused.get(pane["tab_id"]),
            )
        )
    workspaces = sorted(snapshot.get("workspaces", []), key=lambda w: w.get("number", 0))
    return [
        Room(w["workspace_id"], w.get("label") or w["workspace_id"], tuple(desks.get(w["workspace_id"], ())),
             w.get("number", 0))
        for w in workspaces
    ]


def top_tab(snapshot: dict) -> dict:
    workspaces = sorted(snapshot.get("workspaces", []), key=lambda w: w.get("number", 0))
    if workspaces:
        top = workspaces[0]["workspace_id"]
        tabs = [t for t in snapshot.get("tabs", []) if t["workspace_id"] == top]
        if tabs:
            return min(tabs, key=lambda t: t.get("number", 0))
    raise HerdrError("이동할 tab 이 없습니다")


class HerdrBackend:
    def __init__(self, binary: str = "herdr") -> None:
        self.binary = binary

    def _run(self, *args: str, timeout: float = 10) -> str:
        try:
            proc = subprocess.run(
                [self.binary, *args], capture_output=True, text=True, errors="replace", timeout=timeout
            )
        except FileNotFoundError as error:
            raise HerdrError("herdr 실행 파일이 없습니다") from error
        except subprocess.TimeoutExpired as error:
            raise HerdrError(f"herdr {' '.join(args[:2])}: 시간 초과") from error
        if proc.returncode != 0:
            raise HerdrError(_error_message(proc.stderr or proc.stdout))
        return proc.stdout

    def _json(self, *args: str, **kwargs) -> dict:
        out = self._run(*args, **kwargs)
        try:
            return json.loads(out)["result"]
        except (ValueError, KeyError) as error:
            raise HerdrError(f"herdr 응답을 해석할 수 없습니다: {out[:200]}") from error

    def raw_snapshot(self) -> dict:
        return self._json("api", "snapshot")["snapshot"]

    def snapshot(self) -> list[Room]:
        return parse_snapshot(self.raw_snapshot())

    def read(self, pane_id: str, lines: int = 200) -> str:
        return self._run("pane", "read", pane_id, "--source", "recent-unwrapped",
                         "--lines", str(lines), "--format", "ansi")

    def read_screen(self, pane_id: str) -> str:
        """변화 감지용. 사용자의 스크롤 위치와 무관한 최근 출력."""
        return self._run("pane", "read", pane_id, "--source", "recent", "--lines", "60", "--format", "text")

    def prompt(self, pane_id: str, text: str) -> None:
        # '-' 로 시작하는 지시가 옵션으로 해석되지 않게 한다.
        self._run("agent", "prompt", pane_id, _positional(text), timeout=60)

    def run_command(self, pane_id: str, command: str) -> None:
        self._run("pane", "run", pane_id, _positional(command))

    def processes(self, pane_id: str) -> list[dict]:
        return self._process_info(pane_id).get("foreground_processes", [])

    def _process_info(self, pane_id: str) -> dict:
        return self._json("pane", "process-info", "--pane", pane_id)["process_info"]

    def create_workspace(self, label: str, cwd: str) -> str:
        result = self._json("workspace", "create", "--label", label, "--cwd", cwd, "--no-focus")
        return result["workspace"]["workspace_id"]

    def move_workspace(self, workspace_id: str, index: int) -> None:
        """CLI 에 없는 기능이라 herdr socket API 를 직접 부른다."""
        path = os.environ.get("HERDR_SOCKET_PATH") or os.path.expanduser("~/.config/herdr/herdr.sock")
        request = {"id": "voffice:workspace.move", "method": "workspace.move",
                   "params": {"workspace_id": workspace_id, "insert_index": index}}
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(5)
                sock.connect(path)
                sock.sendall((json.dumps(request) + "\n").encode())
                reply = sock.makefile("rb").readline()
            response = json.loads(reply)
        except (OSError, ValueError) as error:
            raise HerdrError(f"space 이동 실패: {error}") from error
        if "error" in response:
            raise HerdrError(_error_message(reply.decode(errors="replace")))

    def notify(self, title: str, body: str) -> None:
        self._run("notification", "show", title, "--body", body)

    def foreground_command(self, pane_id: str) -> str | None:
        """shell 이 아닌 프로그램이 pane 앞에 떠 있으면 그 이름."""
        info = self._process_info(pane_id)
        for process in info.get("foreground_processes", []):
            if process.get("pid") == info.get("shell_pid"):
                continue
            # 인자 없는 shell 은 중첩해서 띄운 대화형 shell, 인자가 있으면 실행 중인 스크립트
            if process.get("name") in SHELLS and len(process.get("argv") or []) <= 1:
                continue
            return process.get("name")
        return None

    def send_key(self, pane_id: str, key: str) -> None:
        self._run("agent", "send-keys", pane_id, key)

    def focus(self, desk: Desk) -> None:
        # agent focus 만으로는 요청은 성공해도 보고 있는 화면이 넘어가지 않는다.
        # prefix+t 와 같은 workspace → tab 순서로 옮기고, 분할 화면 안의 에이전트는 그다음에 고른다.
        self.focus_tab({"workspace_id": desk.workspace_id, "tab_id": desk.tab_id})
        if desk.agent:
            self._run("agent", "focus", desk.pane_id)

    def focus_tab(self, tab: dict) -> None:
        self._run("workspace", "focus", tab["workspace_id"])
        self._run("tab", "focus", tab["tab_id"])

    def available_kinds(self) -> list[str]:
        return [kind for kind in AGENT_KINDS if shutil.which(kind)]

    def start_agent(self, pane_id: str, kind: str) -> None:
        name = f"{kind}-{secrets.token_hex(3)}"
        self._run("agent", "start", name, "--kind", kind, "--pane", pane_id,
                  "--timeout", "60000", timeout=75)

    def new_desk(self, workspace_id: str, cwd: str, label: str) -> str:
        """새 tab 을 만들고 그 pane id 를 돌려준다. 사용자의 focus 는 옮기지 않는다."""
        args = ["tab", "create", "--workspace", workspace_id, "--label", label, "--no-focus"]
        if cwd:
            args += ["--cwd", cwd]
        return self._json(*args)["root_pane"]["pane_id"]


def _positional(text: str) -> str:
    return f" {text}" if text.startswith("-") else text


def _error_message(raw: str) -> str:
    raw = raw.strip()
    try:
        error = json.loads(raw)["error"]
        return f"{error.get('code', 'error')}: {error.get('message', '')}"
    except (ValueError, KeyError, TypeError, AttributeError):
        return raw[:300] or "알 수 없는 오류"
