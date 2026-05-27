GEN_MODEL ?= claude

.PHONY: init
init:
	python3 ai_repo_init.py $(filter-out $@,$(MAKECMDGOALS)) --gen-model $(GEN_MODEL) --parent $(CURDIR)

%:
	@:
