"""책상(pane)에 맡긴 역할을 저장한다."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .herdr import Desk

ROLE_PRESETS = ("팀장", "기획", "개발", "리뷰", "테스트", "문서")


class Roles:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._data: dict[str, dict[str, str]] = {}
        if path and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self._data = {k: v for k, v in data.get("roles", {}).items() if isinstance(v, dict)}
            except (OSError, ValueError, AttributeError):
                # 깨진 파일은 덮어쓰기 전에 옆에 보관한다.
                path.replace(path.with_suffix(".json.bak"))

    @classmethod
    def default(cls) -> Roles:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return cls(base / "virtual-office" / "roles.json")

    def get(self, desk: Desk) -> str:
        # pane id 가 다른 디렉터리의 pane 에 재사용되면 역할을 붙이지 않는다.
        entry = self._data.get(desk.pane_id)
        return entry.get("role", "") if entry and entry.get("cwd") == desk.cwd else ""

    def set(self, desk: Desk, role: str) -> None:
        role = role.strip()
        if role:
            self._data[desk.pane_id] = {"role": role, "cwd": desk.cwd}
        else:
            self._data.pop(desk.pane_id, None)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"roles": self._data}, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
