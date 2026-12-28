PYTHON ?= python3
.DEFAULT_GOAL := check

.PHONY: doctor check design bootstrap test docs status proofs verify plan-source verify-source
doctor check design bootstrap test docs status proofs verify plan-source verify-source:
	$(PYTHON) -I -B tools/repository.py $@
