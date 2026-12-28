PYTHON ?= python3
.DEFAULT_GOAL := check

.PHONY: doctor check design bootstrap test docs status proofs verify
doctor check design bootstrap test docs status proofs verify:
	$(PYTHON) -I -B tools/repository.py $@
