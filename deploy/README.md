# Deployment Runbook

SpineXR deploys 3 services (backend, agent, frontend — each its own repo) to
**one shared VPS** running **both staging and production** side by side, behind
one shared **edge Caddy** (automatic HTTPS), with **GitHub Actions** in each
repo driving build → push → deploy. AI inference runs separately on Modal.

```
PR ─▶ CI ─▶ merge to main ─▶ build image :sha ─▶ deploy STAGING
                              tag v1.2.0 ─▶ deploy PROD (same image, backend/agent)
```

Key principle: for **backend and agent**, the image is built once and the
*same* artifact is promoted to production. The **frontend** is the one
exception — `NEXT_PUBLIC_*` vars are baked in at build time, so it is rebuilt
per environment (see `spinexr-frontend/.github/workflows/deploy.yml`).

Full design rationale: `docs/superpowers/specs/2026-07-26-vps-deployment-design.md`.

---

## 1. Server layout

One VPS, two environments, one shared edge Caddy that neither env's CI touches:

```
/opt/spinexr/
├── edge/                        (managed by hand — see deploy/edge/)
│   ├── docker-compose.yml
│   └── Caddyfile                #   routes 4 hostnames to staging/prod by
│                                 #   their `edge` network alias
├── staging/
│   ├── docker-compose.prod.yml  (pushed by each repo's CI)
│   ├── backup_db.sh             (pushed by backend CI)
│   └── .env                     (you create this once, by hand — NEVER committed)
└── prod/                        (same layout as staging)
```

Each of `staging/` and `prod/` runs 4 containers from the **same**
`docker-compose.prod.yml`: `db`, `backend`, `agent`, `frontend`. Only
`backend` and `frontend` join the external `edge` Docker network (with a fixed
alias — `prod-backend`, `prod-frontend`, `staging-backend`, `staging-frontend`)
so the edge Caddy can reach them; `db` and `agent` are internal-only.

## 2. One-time server bootstrap

On a fresh Ubuntu VPS:

```bash
# Install Docker Engine + compose plugin
curl -fsSL https://get.docker.com | sh

# Firewall: SSH + web only
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable

# Directory layout + shared network the edge Caddy and both envs join
sudo mkdir -p /opt/spinexr/{edge,staging,prod}
sudo chown -R "$USER" /opt/spinexr
docker network create edge

# Edge Caddy — copy deploy/edge/{docker-compose.yml,Caddyfile} to /opt/spinexr/edge,
# edit the Caddyfile's 4 hostnames to your VPS IP (or real domain), then:
cd /opt/spinexr/edge && docker compose up -d

# Env files — copy deploy/env.{staging,production}.example to
# /opt/spinexr/{staging,prod}/.env and fill in real secrets (chmod 600 .env).
# Each needs its own POSTGRES_PASSWORD, JWT_SECRET_KEY, AWS creds, Modal token,
# AGENT_SERVICE_TOKEN + MISTRAL_API_KEY (shared secret/key with the agent
# container in the SAME .env — see docker-compose.prod.yml's `agent` service).
chmod 600 /opt/spinexr/staging/.env /opt/spinexr/prod/.env
```

**DNS:** using **nip.io** (no domain purchased yet) needs no DNS setup —
`<hostname>.<VPS_IP>.nip.io` resolves automatically. Caddy obtains a Let's
Encrypt cert per hostname on first start. When a real domain is bought, only
`deploy/edge/Caddyfile` + each `.env`'s `*_URL` vars need to change.

## 3. GitHub setup (one-time, per repo)

Repeat for all 3 repos (`SpineXR-backend`, `SpineXR-agent`, `SpineXR-frontend`):

1. **Settings → Environments** → create `staging` and `production`.
   - For `production`, add **Required reviewers** so prod deploys need a click
     to approve. ⚠️ On a **free** org plan with **private** repos, GitHub does
     not offer required reviewers on environments — the only gate on
     production is then the deliberate act of pushing a `v*` tag. Revisit if
     the org upgrades to Team/Enterprise.
2. Add these **secrets to each environment** (same `SSH_HOST`/`SSH_USER`/`SSH_KEY`
   across all 3 repos — one server, one deploy user — but `DEPLOY_PATH` differs
   by environment, not by repo):
   | Secret | Example |
   |---|---|
   | `SSH_HOST` | `203.0.113.10` |
   | `SSH_USER` | `deploy` |
   | `SSH_KEY` | contents of a private key whose public half is in the server's `~/.ssh/authorized_keys` |
   | `DEPLOY_PATH` | `/opt/spinexr/prod` (staging env → `/opt/spinexr/staging`) |
   | `SSH_PORT` | `22` (optional) |
3. The image registry uses the built-in `GITHUB_TOKEN` — no PAT needed. The
   pushed package appears under the repo's **Packages**. If you want the server
   to pull a *private* package long-term, either keep it linked to the repo or
   create a read-only PAT; the workflow currently logs in with the job token,
   which is valid for the duration of the deploy.

## 4. Deploying

- **Staging:** merge to `main`. CI runs tests, builds the image, deploys to staging automatically.
- **Production:** create a release tag:
  ```bash
  git tag v1.0.0 && git push origin v1.0.0
  ```
  The workflow waits for approval (production environment), then deploys the
  same image that staging validated.
- **Manual:** Actions → Deploy → Run workflow → pick environment.

### Manual deploy / emergency (on the server, backend only)

```bash
cd /opt/spinexr/prod
export BACKEND_IMAGE=ghcr.io/vn-if/spinexr-backend BACKEND_IMAGE_TAG=sha-abc1234
docker login ghcr.io -u <github-user>          # paste a token with read:packages
docker compose -f docker-compose.prod.yml pull backend
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head
docker compose -f docker-compose.prod.yml up -d backend
```

(Or from a repo checkout: `make prod-deploy`.) Agent and frontend are deployed
the same way from their own repos, substituting `AGENT_IMAGE*` / `FRONTEND_IMAGE*`
and the service name.

## 5. Database backups

`backup_db.sh` runs `pg_dump`, gzips, keeps the newest 14 locally, and uploads
to S3 when `S3_BACKUP_BUCKET` is set in `.env`. Schedule it via host cron:

```bash
crontab -e
# Nightly at 03:00 server time:
0 3 * * * cd /opt/spinexr/prod && ./backup_db.sh >> /var/log/spinexr-backup.log 2>&1
```

### Restore

```bash
cd /opt/spinexr/prod
gunzip -c backups/spinexr-2026-06-07_030000.sql.gz \
  | docker compose -f docker-compose.prod.yml exec -T db psql -U spinexr -d spinexr
```

> The dump uses `--clean --if-exists`, so restoring overwrites existing objects.
> Test a restore into a throwaway DB before you ever need it for real.

## 6. Rollback

Deploys are immutable images tagged by SHA, so rolling back = redeploying an
older tag:

```bash
cd /opt/spinexr/prod
export BACKEND_IMAGE_TAG=sha-<previous>      # BACKEND_IMAGE already in .env
docker compose -f docker-compose.prod.yml up -d backend
```

⚠️ If the bad release ran a forward migration, roll the DB back first
(`alembic downgrade -1`) **or** restore from backup — code rollback alone does
not undo schema changes.

## 7. Recommended next steps (Phase 2)

- **Sentry** (free tier) for error tracking — add the SDK + `SENTRY_DSN`.
- **UptimeRobot** pinging `https://<domain>/health` for downtime alerts.
- Branch protection on `main` requiring the CI check to pass before merge.
- Verify the nightly backup actually lands in S3 (check the log + bucket).
