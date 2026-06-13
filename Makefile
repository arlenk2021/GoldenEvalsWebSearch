.PHONY: install pump verify split probe report test lint snapshot clean

install:
	python -m pip install -e ".[dev]"

# --- pipeline stages ---
pump:            ## poll registries -> data/candidates/*.jsonl
	python -m src.cli pump --source all

verify:          ## verify candidates -> golden rows + rejection log
	python -m src.cli verify

split:           ## HMAC 70/30 per stratum -> data/splits/
	python -m src.cli split

probe:           ## query vendors 3x -> data/results/
	python -m src.cli probe --vendor all

report:          ## Wilson / McNemar / CMH / CUSUM -> report
	python -m src.cli report

snapshot:        ## freeze v1 -> data/snapshots/<version>/ + SHA256 manifest
	python -m src.cli snapshot --version v1.0

# --- dev ---
test:
	pytest -q

lint:
	ruff check src tests

clean:
	rm -rf data/raw/* data/candidates/* data/results/* data/eval.duckdb
