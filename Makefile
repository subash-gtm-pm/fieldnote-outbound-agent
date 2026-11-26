.PHONY: install demo eval test lint format ci api ui

PYTHON ?= python3
export PYTHONPATH := src:$(PYTHONPATH)

.DEFAULT_GOAL := demo

install:
	$(PYTHON) -m pip install -e ".[dev,ui]"

demo:
	$(PYTHON) -m fieldnote demo

eval:
	$(PYTHON) -m fieldnote eval --fail-under 0.85

test:
	$(PYTHON) -m pytest

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

format:
	$(PYTHON) -m ruff check --fix .
	$(PYTHON) -m ruff format .

ci: lint test eval

api:
	$(PYTHON) -m fieldnote serve --host 0.0.0.0 --port 8741

ui:
	$(PYTHON) -m streamlit run ui/streamlit_app.py --server.port 8742 --server.address 0.0.0.0 --server.headless true
