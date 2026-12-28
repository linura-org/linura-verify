PYTHON ?= python3
.DEFAULT_GOAL := check

.PHONY: doctor check test docs status
doctor check test docs status:
	$(PYTHON) -I -B tools/repository.py $@
