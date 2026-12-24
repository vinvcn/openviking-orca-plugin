.PHONY: test integration
test:
	node --test tests/*.test.mjs
	python3 tests/lifecycle.py
	python3 tests/passthrough.py
	python3 tests/worker-trial.py
	python3 tests/recall.py
	python3 tests/monitoring.py

integration:
	python3 tests/native.py
	python3 tests/recall-live.py --mock-bot
	python3 tests/recall-live.py --mock-bot-policy
	python3 tests/recall-live.py --mock-worker
	python3 tests/recall-live.py --mock-find
	python3 tests/recall-live.py --mock-find-pending
	python3 tests/integration.py

.PHONY: hooks
hooks:
	python3 tests/check-hooks.py
	python3 tests/check-hooks.py --recall --capture
