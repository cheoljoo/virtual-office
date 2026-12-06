# virtual-office

**virtual office for herdr**

> virtual-office 는 [herdr](https://herdr.dev) 와 반드시 짝으로 사용합니다. 방, 책상, 상태, 지시 전달이 모두 실행 중인 herdr 세션에서 오므로 herdr 없이는 동작하지 않습니다(화면을 둘러보는 `make demo` 만 예외). herdr 0.9.0 에서 개발했습니다.

여러 AI 에이전트가 역할을 나눠 일하는 가상 사무실을 만들고, 진행 상황을 한눈에 보며 지시할 수 있게 하는 프로젝트입니다. 대상 환경은 Linux에서 herdr로 여러 프로젝트를 동시에 작업하는 방식으로, 일부 pane은 shell만 띄워 두고 일부는 claude, agy, codex, copilot 같은 LLM에 접속해 있습니다.

## 설치와 실행

[uv](https://docs.astral.sh/uv/) 와 실행 중인 herdr 가 필요합니다.

```bash
make run       # 현재 herdr 세션의 사무실 열기
make demo      # herdr 없이 가짜 데이터로 둘러보기
make install   # 어디서든 voffice 명령으로 실행 (uv tool install)
make test
```

herdr 안에서 `prefix+t` 로 바로 오게 하려면 아래 [설정](#herdr-에서-언제든-virtual-office-로-prefixt)을 따릅니다.

`voffice --interval 5` 로 갱신 주기(기본 2초)를 바꿀 수 있습니다.

기본 모양은 그림 문자 아이콘, 책상 한 줄, 3열입니다. `voffice --icon=default --status=3 --column=auto` 처럼 바꿀 수 있습니다(아래 [아이콘](#아이콘)).

## herdr 에서 언제든 virtual-office 로 (`prefix+t`)

어느 project 를 보고 있든 `prefix+t`(herdr 기본 prefix 라면 `Ctrl+b` 다음 `t`) 한 번으로 virtual-office 로 돌아오기 위한 설정입니다. 이를 위해 **spaces 최상단의 tab 1 에는 항상 virtual-office 가 실행**됩니다.

```text
spaces
 1. office          ← tab 1 에서 voffice 실행 (prefix+t 의 목적지)
 2. 나의 project A
 3. 나의 project B
```

### 설정 (처음 한 번)

1. 설치합니다.

   ```bash
   make install
   ```

2. `~/.config/herdr/config.toml` 에 `prefix+t` 가 이미 쓰이고 있지 않은지 확인하고 아래를 추가합니다. `command` 의 경로는 `which voffice` 결과를 절대 경로로 적습니다.

   ```toml
   [[keys.command]]
   key = "prefix+t"
   type = "shell"
   command = "/home/<사용자>/.local/bin/voffice --top"
   description = "맨 위 space 의 tab 1 (virtual-office) 로 이동"
   ```

3. 한글 입력 상태에서도 쓰려면 같은 `command` 로 두 개를 더 추가합니다.

   ```toml
   [[keys.command]]
   key = "prefix+ㅅ"
   type = "shell"
   command = "/home/<사용자>/.local/bin/voffice --top"

   [[keys.command]]
   key = "prefix+ctrl+t"
   type = "shell"
   command = "/home/<사용자>/.local/bin/voffice --top"
   ```

4. 설정을 검사하고 다시 읽은 뒤, office 자리를 만듭니다.

   ```bash
   herdr config check
   herdr server reload-config
   voffice --ensure-top      # 화면은 옮기지 않고 맨 위에 office 를 준비
   ```

### 한글 입력 상태에서

| 입력 | 설명 |
|---|---|
| `Ctrl+b`, `Ctrl+t` | `Ctrl` 조합은 보통 한글 입력기를 거치지 않으므로 가장 확실함 |
| `Ctrl+b`, `ㅅ` | 입력기가 `ㅅ` 을 조합 중으로 붙잡으면 `Space` 등으로 확정해야 전달됨 |

한글 입력기는 herdr 를 보는 컴퓨터에서 동작합니다. herdr 의 `[experimental] switch_ascii_input_source_in_prefix = true` 는 prefix 를 누르면 입력기를 영문으로 바꿔 주지만 macOS 와 Windows 전용이라, Linux 서버에 SSH 로 접속해 herdr 를 실행하는 구성에는 적용되지 않습니다. 그 컴퓨터에서 `herdr --remote <ssh 대상>` 으로 붙고 그쪽 설정에 켜는 방법이 있습니다.

### `prefix+t` 의 동작

| 상황 | 동작 |
|---|---|
| 맨 위 tab 1 에서 voffice 실행 중 | 그리로 이동 |
| `q` 로 종료했거나 herdr 를 다시 시작함 | `office` 의 tab 1 에서 다시 실행하고 이동 |
| `office` 가 맨 위에서 밀려남 | 맨 위로 다시 올리고 이동 |
| `office` space 가 없음 | 새로 만들어 맨 위에 두고 실행한 뒤 이동 |
| `office` 의 tab 1 에서 다른 프로그램이 실행 중 | 아무것도 입력하지 않고 herdr 알림만 표시 |

다른 space 에서 작업 중인 pane 은 건드리지 않습니다. 다만 `office` 가 맨 위에 들어가면서 다른 space 의 번호는 하나씩 밀립니다.

## 화면

| herdr | 사무실 |
|---|---|
| workspace | 방 |
| 에이전트가 있는 pane | 직원이 앉은 책상 (상태, 역할, 현재 작업 제목) |
| shell pane | 에이전트와 같은 모양의 책상, 이름은 `shell` (출력 변화로 상태 판정) |

오른쪽에는 선택한 책상의 터미널 화면과 상태 변화를 기록하는 업무 일지가 있습니다. 에이전트가 **승인 필요**나 **완료**가 되면 알림이 뜹니다.

### 아이콘

상태 아이콘은 에이전트와 shell 이 같습니다.

| 상태 | `--icon=default` | `emoji` (기본) |
|---|---|---|
| 작업 중 | `(•ᴗ•)` | 🔨 |
| 승인 필요 | `(°□°)` | ✋ |
| 완료 | `(^‿^)` | ✅ |
| 확인 중 | `(o_o)` | 🔍 |
| 멈춤 | `(-_-;)` | 🛑 |
| 대기 | `(-‿-)` | ⏳ |
| 알 수 없음 | `(?_?)` | ❓ |
| 빈 shell | `(·_·)` | 💤 |

`emoji` 에서는 이름 앞의 작은 점 `●`(작업 중에는 회전 점)의 색이 에이전트 종류를 나타냅니다. 상태는 그림과 상태 이름의 색으로 알 수 있습니다. `default` 의 점은 상태 색 그대로이고, shell 의 점은 `emoji` 에서도 상태 색입니다.

| 점의 색 | 노랑 | 파랑 | 초록 | 보라 | 흰색 |
|---|---|---|---|---|---|
| 에이전트 | claude | agy | codex | copilot | 그 밖 |

```text
 ✅    claude
\| ✓ |/  ● 완료          ← ● 가 노랑
 ▔▔▔▔▔  16:35 결제 API 구현
```

그림 문자는 터미널과 글꼴이 지원해야 제대로 보입니다. 글자 얼굴을 쓰려면 `voffice --icon=default` 로 실행합니다. `prefix+t` 로 띄우는 office 에도 적용하려면 herdr 설정의 `command` 를 `.../voffice --top --icon=default` 로 적습니다. 이미 실행 중인 voffice 는 바뀌지 않으므로 `q` 로 종료한 뒤 다시 띄웁니다.

에이전트 책상의 셋째 줄은 상태가 마지막으로 바뀐 시각(`15:26`, 날짜가 지났으면 `12-05 15:26`)으로 시작합니다. 앱을 켠 뒤 아직 상태가 바뀌지 않았으면 `--:--` 입니다. shell 책상의 셋째 줄은 pane 의 마지막 출력 줄 그대로이며, 시각이 보인다면 shell 프롬프트에 들어 있는 것입니다.

### 책상 줄 수 (`--status`)

`voffice --status=2` 처럼 책상 하나가 차지하는 줄 수를 고릅니다. 기본은 `1` 이고 `--icon` 과 함께 쓸 수 있습니다.

```text
--status=3                      --status=2
 (•ᴗ•)  claude · 개발            (•ᴗ•)  claude · 개발  ⠋ 작업 중
/|⌨ |\   ⠋ 작업 중              /|⌨ |\  16:35 결제 API 구현
 ▔▔▔▔▔  16:35 결제 API 구현

--status=1
🔨 ⠋ claude·개발  16:35 결제 API 구현
(•ᴗ•)  ⠋ claude·개발  16:35 결제 API…   (--icon=default)
```

| 항목 | 3 | 2 | 1 |
|---|---|---|---|
| 상태 이름 | 있음 | 있음 | 없음 (아이콘과 색으로 구분) |
| 작업 중 움직임 | 몸통, 회전 점 | 몸통, 회전 점 | 회전 점 |

실행 중에는 `v` 키로 바꿉니다. 아이콘은 `e` 키로 `default` 와 `emoji` 를 번갈아 바꿉니다. 바꾼 값은 저장하지 않으며, 다시 실행하면 `--status` 값(없으면 1)으로 시작합니다.

빈 shell 은 언제나 한 줄입니다. `prefix+t` 로 띄우는 office 에도 적용하려면 herdr 설정의 `command` 에 옵션을 붙입니다.

### 방의 열 수 (`--column`)

기본은 `3` 열입니다. `voffice --column=2` 로 바꾸거나 `--column=auto` 로 터미널 너비에 맞춘 자동 배치(사무실 영역 약 38칸마다 한 열, project 수와는 무관)를 쓸 수 있습니다. 실행 중에는 `c` 키로 2열과 3열을 번갈아 바꿉니다. 고른 열 수는 **최대값**입니다. 방 하나가 38칸보다 좁아지면 읽기 어려우므로 열을 줄입니다(3열은 사무실 영역이 116칸, 2열은 78칸 이상일 때). 사무실 영역은 터미널 너비의 절반 남짓입니다.

### 한 화면 맞춤 (`--fit`, `z` 키)

`voffice --fit` 은 사무실 영역의 너비와 높이, 책상 수를 보고 **스크롤 없이 모두 보이는 배치**를 고릅니다. 실행 중에는 `z` 키로 켜고 끄며, 켜져 있으면 맨 위 요약줄에 `[맞춤]` 이 보입니다.

- 책상 줄 수(`--status`)는 되도록 지키고, 담기는 것 중 가장 적은 열을 씁니다. 열이 적을수록 제목이 덜 잘립니다.
- 열을 늘려도 안 되면 줄 수를 줄입니다.
- 열은 방 하나가 38칸 이상이 되는 데까지만 씁니다. `--column` 값과는 관계없습니다.
- 1줄로도 다 담기지 않으면 가장 짧은 배치로 보여주고 스크롤합니다.
- project 가 늘거나 필터, 터미널 크기가 바뀌면 다시 맞춥니다.
- `c` 로 열 수를 직접 고르면 맞춤이 꺼집니다. 맞춤을 끄면 원래의 열 수와 줄 수로 돌아갑니다.

`c`, `e`, `v`, `z` 로 바꾼 값은 저장하지 않으며, 다시 실행하면 옵션 값으로 시작합니다.

## 자동 갱신

herdr 에 project(workspace), tab, pane 이 늘거나 줄면 다음 갱신(기본 2초) 때 방과 책상이 따라서 바뀝니다. 앱을 다시 켤 필요가 없습니다.

## shell pane 상태

herdr 는 shell pane 의 상태를 알려주지 않으므로, 갱신할 때마다 최근 출력을 읽어 바뀌었는지 비교합니다.

| 상태 | 판정 |
|---|---|
| 확인 중 | 앱을 켠 직후, 프로그램이 떠 있어 변화를 지켜보는 중 (최대 10초) |
| 작업 중 | 출력이 바뀌거나 화면 위로 밀려난 줄 수가 늘고 있음 (같은 내용을 반복 출력해도 감지) |
| 완료 | 바뀌던 출력이 10초 이상 그대로이고 shell 프롬프트로 돌아옴 |
| 멈춤 | 10초 이상 그대로인데 프로그램이 아직 떠 있음 (입력 대기, 조용한 작업, 서버, ssh 등) |
| 대기 (idle) | 멈춤이나 완료 상태의 pane 을 herdr 에서 한 번이라도 선택해 본 것. 새 출력이 나오면 다시 작업 중 |
| 빈 shell | 앱이 켜진 뒤 작업이라 할 만한 변화가 없고, 지금 실행 중인 프로그램도 없음. 한 줄로 표시 |

- 프로그램이 보이지 않았고 15초 안에 끝난 변화(명령 입력, 아주 짧은 명령)는 완료로 치지 않습니다.
- herdr 에서 선택한 tab 의 pane 은 모두 본 것으로 칩니다. 갱신 주기(2초)보다 짧게 스쳐 지나간 것은 놓칠 수 있습니다.
- 보고 있는 동안 끝난 작업은 완료를 거치지 않고 바로 대기가 됩니다.
- 이 앱 안에서 책상을 고르거나 둘러보는 것은 상태를 바꾸지 않습니다. 대기는 herdr 에서 선택했을 때만 됩니다.
- 시계나 `top` 처럼 화면을 계속 다시 그리는 프로그램은 작업 중으로 보입니다.
- 앱을 켜기 전에 이미 끝난 작업은 알 수 없습니다. 판정은 앱이 켜져 있는 동안의 변화를 기준으로 합니다.
- `voffice --quiet 30` 으로 기준 시간(기본 10초)을 바꿀 수 있습니다.

## 조작

마우스 클릭과 방향키로 책상을 고릅니다.

| 키 | 동작 |
|---|---|
| 숫자 `1`~`9` | project 번호 입력창이 열림. 두 자리는 이어서 입력하고 `Enter` 하면 그 project 로 선택 이동 |
| `Enter` | herdr 화면을 선택한 pane 으로 옮김 (`g` 와 같음) |
| `/` | project 찾기: 단어를 입력하면 지금 위치 다음의 방으로 이동. 아무것도 안 쓰고 `Enter` 하면 직전 단어를 계속 찾음 |
| `i` | 선택한 책상에 지시 (shell 책상이면 명령 실행) |
| `b` | 승인 필요 → 완료 → 멈춤 순으로 다음 책상 찾기 |
| `k` | 에이전트 화면을 보며 승인 키(1, 2, y, enter, esc 등) 보내기 |
| `g` | herdr 에서 그 pane 으로 이동 |
| `r` | 역할 맡기기 (팀장, 기획, 개발, 리뷰, 테스트, 문서, 직접 입력) |
| `a` | 같은 방 또는 같은 역할의 에이전트에게 단체 지시 |
| `s` | shell 책상에서 에이전트 시작 (claude, agy, codex, copilot 중 설치된 것) |
| `h` | 채용: 선택한 방에 새 tab 을 만들고 에이전트 시작 |
| `f` | 필터: 전체 / 에이전트만 / 확인 필요 |
| `c` | 방의 열 수를 2 ↔ 3 으로 변경 |
| `z` | 한 화면 맞춤 켬/끔 ([`--fit`](#한-화면-맞춤---fit-z-키)) |
| `e` | 아이콘을 `default` ↔ `emoji` 로 변경 |
| `v` | 책상 줄 수를 3 → 2 → 1 → 3 순서로 변경 ([`--status`](#책상-줄-수---status)) |
| `Esc` | 입력 취소, 사무실로 돌아가기 |
| `q` | 종료 |

## project 번호로 이동

각 방의 제목에는 herdr spaces 목록과 같은 번호가 붙습니다. space 순서를 바꾸면 번호도 따라 바뀝니다.

```text
1 2 Enter     → 12번 project 선택
↑ ↓           → 그 안에서 원하는 pane 선택
Enter         → herdr 화면이 그 pane 으로 이동
```

돌아올 때는 `prefix+t` 를 누릅니다. shell pane 은 그 pane 이 있는 tab 으로 이동합니다.

## project 찾기

```text
/ wiki Enter     → 다음에 있는 'wiki' 가 든 project 로 이동   (1/5)
/ Enter          → 그 다음 'wiki' project 로 이동            (2/5)
```

- space 이름이나 pane 의 작업 디렉터리 이름에 단어가 들어 있으면 찾습니다. 대소문자는 구분하지 않습니다.
- herdr 의 spaces 순서대로 찾고, 끝에 닿으면 처음부터 다시 찾습니다.
- 찾은 뒤 `g` 를 누르면 herdr 화면도 그 pane 으로 이동합니다. `Esc` 는 찾기를 취소합니다.

## 실수 방지

- 앱이 실행 중인 pane(`★나`)에는 지시를 보내지 않습니다.
- 지시를 쓰는 동안 그 자리의 에이전트가 종료되거나 바뀌면 보내지 않습니다.
- shell 책상에서 다른 프로그램(vim 등)이 실행 중이면 보내기 전에 확인합니다.
- 단체 지시는 대기/완료 상태인 에이전트에게만, 대상 목록을 확인한 뒤 보냅니다.

역할은 `~/.config/virtual-office/roles.json` 에 저장됩니다. 역할은 사무실에서의 표시와 단체 지시 대상 구분에 쓰이며, 에이전트에게 자동으로 전달되지는 않습니다.

## 라이선스

Apache License 2.0 (`LICENSE` 참고)
