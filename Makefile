PYTHON ?= python3

.PHONY: start stop restart update status logs

start stop restart update status logs:
	@$(PYTHON) wiki_request.py $@
