.PHONY: install lint test eval eval-plain eval-answers baseline run run-https certs ingest ingest-delta up down

SOURCE ?= data/raw

install:
	pip install -e ".[dev]"

lint:
	ruff check src tests evaluation scripts

test:
	pytest -q

ingest:
	python scripts/ingest.py --source "$(SOURCE)"

ingest-delta:
	python scripts/ingest.py --source magento --since-last-sync

eval:
	python scripts/evaluate.py --mode full

eval-plain:
	python scripts/evaluate.py --mode plain

baseline:
	cp evaluation/results/latest.json evaluation/results/baseline.json

eval-answers:
	python scripts/evaluate_answers.py

run:
	uvicorn helpon.api.main:app --reload

# Local HTTPS (needed when the widget runs on an https:// store such as https://demo.local).
# mkcert creates a certificate trusted by your browsers (run `mkcert -install` once per machine).
certs:
	mkdir -p certs
	mkcert -cert-file certs/helpon.pem -key-file certs/helpon-key.pem localhost 127.0.0.1 ::1

run-https:
	@test -f certs/helpon.pem || (echo "No certificate yet: run 'make certs' first" && exit 1)
	uvicorn helpon.api.main:app --reload --port 8443 \
		--ssl-certfile certs/helpon.pem --ssl-keyfile certs/helpon-key.pem

up:
	docker compose up -d

down:
	docker compose down
