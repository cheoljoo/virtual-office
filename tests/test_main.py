import sys

import pytest

from virtual_office import __main__ as cli


@pytest.mark.parametrize("argv, expected", [
    ([], ("emoji", 1, 3)),
    (["--icon=default", "--status=3", "--column=2"], ("default", 3, 2)),
    (["--column=auto"], ("emoji", 1, None)),
])
def test_look_options(monkeypatch, argv, expected):
    seen = {}

    class App:
        def __init__(self, *args, **kwargs):
            seen.update(kwargs)

        def run(self):
            pass

    monkeypatch.setattr(cli, "OfficeApp", App)
    monkeypatch.setattr(sys, "argv", ["voffice", "--demo", *argv])
    cli.main()
    assert (seen["icons"], seen["desk_lines"], seen["floor_columns"]) == expected
    assert seen["fit"] is False and seen["order"] == "vertical" and seen["edge"] == "next"


@pytest.mark.parametrize("argv, options", [
    ([], ()),
    (["--icon=emoji", "--status=1", "--column=3"], ()),  # 기본값은 넘기지 않는다
    (["--icon=default", "--status=2", "--column=auto"], ("--icon=default", "--status=2", "--column=auto")),
    (["--fit"], ("--fit",)),
    (["--order=horizontal"], ("--order=horizontal",)),
    (["--edge=stop"], ("--edge=stop",)),
])
def test_top_passes_only_changed_options(monkeypatch, argv, options):
    seen = []
    monkeypatch.setattr(cli, "go_home", lambda focus, options=(): seen.append(options))
    monkeypatch.setattr(sys, "argv", ["voffice", "--top", *argv])
    cli.main()
    assert seen == [options]
