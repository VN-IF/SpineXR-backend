# Deployment Runbook

Professional-but-cheap deployment for SpineXR: **one VPS per environment**
running the immutable Docker image built by CI, behind **Caddy** (automatic
HTTPS), with **GitHub Actions** driving build → push → deploy.

```
PR ─▶ CI (pytest) ─▶ merge to main ─▶ build image :sha + :staging ─▶ deploy STAGING
                                       tag v1.2.0 ─▶ (approval) ─▶ deploy PROD (same image)
```

Key principle: the **image is built once** and the *same* artifact is promoted
to production. Code never runs directly on the server.

---

## 1. Server layout

Each environment lives in its own directory (and ideally its own VPS):

```
/opt/spinexr/staging/      /opt/spinexr/prod/
├── docker-compose.prod.yml   (pushed by CI)
├── Caddyfile                 (pushed by CI)
├── backup_db.sh              (pushed by CI)
├── .env                      (you create this once, by hand — NEVER committed)
└── backups/                  (created by backup_db.sh)
```

## 2. One-time server bootstrap

On a fresh Ubuntu VPS (e.g. Hetzner CX22, or Oracle Cloud free tier):

```bash
# Install Docker Engine + compose plugin
curl -fsSL https://get.docker.com | sh

# Create the deploy directory and a deploy user (optional but recommended)
sudo mkdir -p /opt/spinexr/prod && sudo chown "$USER" /opt/spinexr/prod

# Create the env file from the template in this repo, then EDIT it
cd /opt/spinexr/prod
# (copy deploy/env.production.example here → .env and fill in real secrets)
chmod 600 .env

# Open the firewall to web traffic + SSH only
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
```

**DNS:** point an A record (e.g. `api.spinexr.example.com`) at the VPS IP.
Caddy will obtain a Let's Encrypt cert automatically on first start.

## 3. GitHub setup (one-time)

1. **Settings → Environments** → create `staging` and `production`.
   - For `production`, add **Required reviewers** so prod deploys need a click to approve.
2. Add these **secrets to each environment** (values differ per server):
   | Secret | Example |
   |---|---|
   | `SSH_HOST` | `203.0.113.10` |
   | `SSH_USER` | `deploy` |
   | `SSH_KEY` | contents of a private key whose public half is in the server's `~/.ssh/authorized_keys` |
   | `DEPLOY_PATH` | `/opt/spinexr/prod` |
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

### Manual deploy / emergency (on the server)

```bash
cd /opt/spinexr/prod
export IMAGE_NAME=ghcr.io/your-org/spinexr-backend IMAGE_TAG=sha-abc1234
docker login ghcr.io -u <github-user>          # paste a token with read:packages
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head
docker compose -f docker-compose.prod.yml up -d
```

(Or from a repo checkout: `make prod-deploy`.)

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
export IMAGE_TAG=sha-<previous>      # IMAGE_NAME already in .env
docker compose -f docker-compose.prod.yml up -d
```

⚠️ If the bad release ran a forward migration, roll the DB back first
(`alembic downgrade -1`) **or** restore from backup — code rollback alone does
not undo schema changes.

## 7. Recommended next steps (Phase 2)

- **Sentry** (free tier) for error tracking — add the SDK + `SENTRY_DSN`.
- **UptimeRobot** pinging `https://<domain>/health` for downtime alerts.
- Branch protection on `main` requiring the CI check to pass before merge.
- Verify the nightly backup actually lands in S3 (check the log + bucket).
