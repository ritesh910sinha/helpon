# Deployment (single VPS)

1. A small VPS (2 vCPU / 4 GB is enough without the reranker) with Docker. For European stores,
   host in the EU.
2. Point a DNS name at it, e.g. `chat.example.com`.
3. On the server:
   ```bash
   git clone <repo> helpon && cd helpon
   cp .env.example .env   # OPENAI_API_KEY, a random API_KEY, Magento settings (MAGENTO_VERIFY_SSL=true)
   # config/tenants.yaml: the store's site key and allowed_origins (https://www.store.com)
   # config/settings.yaml: security.trust_proxy_headers: true  (Caddy is in front)
   HELPON_DOMAIN=chat.example.com docker compose -f docker-compose.prod.yml up -d --build
   docker compose -f docker-compose.prod.yml exec api python scripts/ingest.py --source magento
   ```
   Caddy obtains the HTTPS certificate automatically. Ingestion runs inside the API container, which
   can reach Qdrant on Docker's internal network.
4. Schedule syncs with cron on the host, e.g. a delta sync every 30 minutes and a full sync nightly:
   ```
   */30 * * * * cd /srv/helpon && docker compose -f docker-compose.prod.yml exec -T api python scripts/ingest.py --source magento --since-last-sync
   15 3 * * *   cd /srv/helpon && docker compose -f docker-compose.prod.yml exec -T api python scripts/ingest.py --source magento
   ```

## Checklist before real customers see it

- [ ] OpenAI spending limit set in the OpenAI dashboard
- [ ] `API_KEY` is long and random; `.env` is not in git
- [ ] tenant `allowed_origins` contains only the store's real domains
- [ ] Qdrant and Redis have no public ports (`docker-compose.prod.yml` publishes none)
- [ ] read-only Magento integration with only the needed resources
- [ ] privacy policy mentions the assistant (questions are processed by OpenAI and stored for 24 hours)
- [ ] widget shown to a small group first (one category or a hidden page), then everyone
