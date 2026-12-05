"""모달 대화상자."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, OptionList, Static
from textual.widgets.option_list import Option


class Dialog(ModalScreen):
    AUTO_FOCUS = "*"  # 앱의 AUTO_FOCUS=None 을 덮어쓴다
    BINDINGS = [Binding("escape", "cancel", "취소")]

    def action_cancel(self) -> None:
        self.dismiss(None)


class ConfirmScreen(Dialog):
    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Static(Text(self.message))
            with Horizontal(classes="buttons"):
                yield Button("취소", id="no")
                yield Button("실행", id="yes", variant="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


class ChoiceScreen(Dialog):
    def __init__(self, title: str, choices: list[tuple[str, str]]) -> None:
        super().__init__()
        self.heading = title
        self.choices = choices

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(Text(self.heading))
            yield OptionList(*(Option(Text(label), id=value) for value, label in self.choices))

    def on_mount(self) -> None:
        self.query_one(OptionList).highlighted = 0

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


class TextScreen(Dialog):
    def __init__(self, title: str, value: str = "", placeholder: str = "", append: bool = False) -> None:
        super().__init__()
        self.heading, self.value, self.placeholder = title, value, placeholder
        self.append = append  # True 면 처음 값을 선택하지 않고 이어서 입력한다

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog"):
            yield Label(Text(self.heading))
            yield Input(value=self.value, placeholder=self.placeholder, select_on_focus=not self.append)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)


class KeysScreen(Dialog):
    """승인 질문 화면을 보면서 키를 하나 골라 보낸다."""

    AUTO_FOCUS = ""  # 키 입력은 모두 화면의 단축키로 받는다
    KEYS = ("1", "2", "3", "y", "n", "up", "down", "enter", "esc")
    BINDINGS = [
        Binding("escape", "cancel", "닫기"),
        *(Binding(key, f"pick('{key}')", key, show=False) for key in KEYS if key != "esc"),
        Binding("x", "pick('esc')", "esc 보내기"),
    ]

    def __init__(self, title: str, screen_text: Text) -> None:
        super().__init__()
        self.heading, self.screen_text = title, screen_text

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog wide"):
            yield Label(Text(self.heading))
            with VerticalScroll(id="keys-view", can_focus=False):
                yield Static(self.screen_text)
            yield Label("1 2 3 y n ↑ ↓ enter: 해당 키 보내기 · x: esc 보내기 · Esc: 닫기")
            with Horizontal(classes="buttons"):
                for key in self.KEYS:
                    yield Button(key, name=key, compact=True)

    def on_mount(self) -> None:
        self.set_focus(None)
        self.query_one("#keys-view", VerticalScroll).scroll_end(animate=False)

    def action_pick(self, key: str) -> None:
        self.dismiss(key)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.name)
