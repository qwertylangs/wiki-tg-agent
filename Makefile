PYTHON ?= python3

TEST_TARGETS := test-start test-stop test-restart test-ask test-logs

.PHONY: start stop restart update ask login status logs $(TEST_TARGETS)

start stop restart update ask:
	@$(PYTHON) scripts/wiki_request.py $@

login:
	docker compose exec wiki codex login --device-auth

status:
	docker compose --profile telegram ps --all

logs:
	docker compose --profile telegram logs --tail 100

$(TEST_TARGETS):
	@$(MAKE) --no-print-directory $(@:test-%=%) \
		COMPOSE_PROJECT_NAME=wiki-agent-check \
		WIKI_NOTES_VOLUME=wiki-check-notes \
		WIKI_STATE_VOLUME=wiki-check-state \
		WIKI_B2_FILE="$(HOME)/.config/wiki-sync-test.env" \
		WIKI_TELEGRAM_FILE="$(HOME)/.config/wiki-telegram.env"
