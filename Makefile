.PHONY: install build-overrides ingest data serve eval test clean

install:
	pip install -e ".[dev]"

# Step 1 of data pipeline: emit overrides.json + metros.json from
# scripts/build_data.py (the curated Python source of truth).
build-overrides:
	python scripts/build_data.py

# Step 2: merge OurAirports CSVs (data/raw/) with overrides.json,
# emit the final data/curated/airports.json.
ingest:
	python scripts/ingest.py

# Convenience: rebuild the whole data pipeline.
data: build-overrides ingest

serve:
	uvicorn flyfairly.api:app --reload --port 8000

eval:
	python -m eval.runner

test:
	pytest -v

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .pytest_cache -exec rm -rf {} +
