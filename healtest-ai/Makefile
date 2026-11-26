.PHONY: install test unit browser lint typecheck clean

install:
	python -m pip install -e ".[dev,llm]"
	python -m playwright install chromium

test:
	python -m pytest

unit:
	python -m pytest tests/test_scorer.py tests/test_llm_fallback.py

lint:
	python -m ruff check .

typecheck:
	python -m mypy healtest

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache test-results playwright-report
