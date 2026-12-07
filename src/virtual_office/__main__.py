import argparse
import os
import sys

from .activity import QUIET_SECONDS, ShellMonitor
from .app import EDGES, ORDERS, OfficeApp
from .config import Roles
from .demo import DemoBackend
from .herdr import HerdrBackend, HerdrError
from .home import ensure_home, voffice_command
from .widgets import COLUMN_CHOICES, DESK_LINES, ICON_SETS


def go_home(focus: bool, options: tuple[str, ...] = ()) -> None:
    backend = HerdrBackend()
    try:
        tab = ensure_home(backend, voffice_command(sys.argv[0], options))
        if focus:
            backend.focus_tab(tab)
    except HerdrError as error:
        # 단축키로 실행하면 출력이 보이지 않으므로 herdr 알림으로도 알린다.
        try:
            backend.notify("virtual-office", str(error))
        except HerdrError:
            pass
        sys.exit(f"virtual-office 로 이동 실패: {error}")


def columns(value: str) -> int | str:
    return value if value == "auto" else int(value)


def main() -> None:
    parser = argparse.ArgumentParser(prog="voffice", description="herdr 가상 사무실")
    parser.add_argument("--demo", action="store_true", help="herdr 없이 가짜 데이터로 실행")
    parser.add_argument("--interval", type=float, default=2.0, help="갱신 주기(초), 기본 2")
    parser.add_argument("--quiet", type=float, default=QUIET_SECONDS,
                        help="shell 출력이 이 시간(초) 동안 그대로면 멈춤/완료로 판정, 기본 10")
    parser.add_argument("--icon", choices=ICON_SETS, default="emoji",
                        help="책상 아이콘: emoji (그림 문자, 기본) 또는 default (글자 얼굴)")
    parser.add_argument("--status", type=int, choices=DESK_LINES, default=1,
                        help="책상 하나의 줄 수: 1 (기본), 2, 3")
    parser.add_argument("--column", type=columns, choices=(*COLUMN_CHOICES, "auto"), default=3,
                        help="방의 열 수: 3 (기본), 2, auto (터미널 너비에 맞춤). 좁으면 열을 줄임")
    parser.add_argument("--order", choices=ORDERS, default="vertical",
                        help="project 나열 순서: vertical (세로 순, 기본) 또는 horizontal (가로 순)")
    parser.add_argument("--edge", choices=EDGES, default="next",
                        help="방향키가 화면 끝에 닿았을 때: next (다음 번호 project 로 이동, 기본) 또는 stop (멈춤)")
    parser.add_argument("--fit", action="store_true",
                        help="스크롤 없이 한 화면에 담도록 열 수(필요하면 줄 수)를 자동 선택")
    parser.add_argument("--top", action="store_true",
                        help="맨 위 space 의 tab 1 에 voffice 를 띄우고 그리로 이동 (herdr 키 설정용)")
    parser.add_argument("--ensure-top", action="store_true",
                        help="--top 과 같지만 화면은 옮기지 않음")
    args = parser.parse_args()

    if args.top or args.ensure_top:
        # 새로 띄우게 되면 같은 모양으로 띄운다.
        options = [f"--{name}={getattr(args, name)}" for name in ("icon", "status", "column", "order", "edge")
                   if getattr(args, name) != parser.get_default(name)]
        if args.fit:
            options.append("--fit")
        go_home(focus=args.top, options=tuple(options))
        return

    if args.demo:
        backend, roles, own_pane = DemoBackend(animate=True), Roles(None), None
    else:
        backend, roles, own_pane = HerdrBackend(), Roles.default(), os.environ.get("HERDR_PANE_ID")
        try:
            backend.snapshot()
        except HerdrError as error:
            sys.exit(f"herdr 에 연결할 수 없습니다: {error}\n둘러보기만 하려면: voffice --demo")

    OfficeApp(backend, roles, own_pane=own_pane, interval=max(args.interval, 0.5),
              monitor=ShellMonitor(quiet=max(args.quiet, 1.0)), icons=args.icon, desk_lines=args.status,
              floor_columns=None if args.column == "auto" else args.column,
              fit=args.fit, order=args.order, edge=args.edge).run()


if __name__ == "__main__":
    main()
