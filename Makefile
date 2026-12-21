PYTHON ?= python3

.PHONY: start stop restart update ask login status logs

start stop restart update ask:
	@$(PYTHON) wiki_request.py $@

login:
	docker compose exec wiki codex login --device-auth

status:
	docker compose ps --all

logs:
	docker compose logs --tail 100
