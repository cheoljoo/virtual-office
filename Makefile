.PHONY: run demo test install uninstall

run:        ## 현재 herdr 세션의 사무실 열기
	uv run voffice

demo:       ## herdr 없이 가짜 데이터로 둘러보기
	uv run voffice --demo

test:
	uv run pytest -q

install:    ## 어디서든 voffice 명령으로 실행
	uv tool install --force --reinstall .

uninstall:
	uv tool uninstall virtual-office
