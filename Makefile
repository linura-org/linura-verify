PYTHON ?= python3
.DEFAULT_GOAL := check

.PHONY: doctor check design bootstrap test docs status
doctor check design bootstrap test docs status:
	$(PYTHON) -I -B tools/repository.py $@
