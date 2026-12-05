import pytest

from virtual_office.herdr import HerdrError
from virtual_office.home import HOME_LABEL, ensure_home, is_office, voffice_command


class Fake:
    def __init__(self, spaces):
        """spaces: [(workspace_id, label, [process argv, ...])], 목록 순서가 화면 순서."""
        self.spaces = [list(s) for s in spaces]
        self.ran = []

    def raw_snapshot(self):
        return {
            "workspaces": [{"workspace_id": w, "label": label, "number": n}
                           for n, (w, label, _) in enumerate(self.spaces, 1)],
            "tabs": [{"tab_id": f"{w}:t1", "workspace_id": w, "number": 1} for w, _, _ in self.spaces],
            "panes": [{"pane_id": f"{w}:p1", "tab_id": f"{w}:t1"} for w, _, _ in self.spaces],
        }

    def processes(self, pane_id):
        return [{"argv": argv} for w, _, argvs in self.spaces if pane_id.startswith(w + ":") for argv in argvs]

    def foreground_command(self, pane_id):
        procs = [p for p in self.processes(pane_id) if p["argv"] != ["bash"]]
        return procs[0]["argv"][0] if procs else None

    def create_workspace(self, label, cwd):
        self.spaces.append(["new", label, [["bash"]]])
        return "new"

    def move_workspace(self, workspace_id, index):
        item = next(s for s in self.spaces if s[0] == workspace_id)
        self.spaces.remove(item)
        self.spaces.insert(index, item)

    def run_command(self, pane_id, command):
        self.ran.append((pane_id, command))


def test_creates_office_space_on_top_without_touching_others():
    fake = Fake([("a", "code", [["claude"]])])
    assert ensure_home(fake, "voffice")["tab_id"] == "new:t1"
    assert [s[1] for s in fake.spaces] == [HOME_LABEL, "code"]
    assert fake.ran == [("new:p1", "voffice")]


def test_running_office_on_top_is_reused():
    fake = Fake([("a", "any", [["/x/python", "/x/bin/voffice"]])])
    assert ensure_home(fake, "voffice")["tab_id"] == "a:t1"
    assert fake.ran == [] and len(fake.spaces) == 1


def test_quit_office_is_restarted_and_moved_back_to_top():
    fake = Fake([("a", "code", [["claude"]]), ("o", HOME_LABEL, [["bash"]])])
    ensure_home(fake, "voffice")
    assert fake.spaces[0][0] == "o"
    assert fake.ran == [("o:p1", "voffice")]


def test_does_not_type_into_another_program():
    fake = Fake([("o", HOME_LABEL, [["vim"]])])
    with pytest.raises(HerdrError):
        ensure_home(fake, "voffice")
    assert fake.ran == []


def test_one_shot_runs_are_not_the_office():
    assert not is_office({"argv": ["/x/voffice", "--top"]})
    assert is_office({"argv": ["uv", "run", "voffice"]})


def test_options_are_passed_to_the_new_office():
    assert voffice_command("/x/voffice", ("--icon=emoji",)) == "/x/voffice --icon=emoji"
