#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────────────────────
# Back up the production Postgres container: pg_dump → gzip → rotate locally →
# (optional) upload to S3.
#
# Designed to live NEXT TO docker-compose.prod.yml + .env on the server and be
# run by host cron, e.g.:
#
#   0 3 * * *  cd /opt/spinexr/prod && ./backup_db.sh >> /var/log/spinexr-backup.log 2>&1
#
# S3 upload uses a throwaway amazon/aws-cli container, so the host needs no AWS
# CLI installed — only Docker. Set S3_BACKUP_BUCKET in .env to enable upload.
# ──────────────────────────────────────────────────────────────────────────────
set -euo pipefail

# Run from the script's own directory (where the compose file + .env live).
cd "$(dirname "$0")"

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_LOCAL="${KEEP_LOCAL:-14}"        # number of local dumps to retain

# Load .env so S3_BACKUP_BUCKET / AWS_* are available to this script.
if [ -f .env ]; then
  set -a; . ./.env; set +a
fi

mkdir -p "$BACKUP_DIR"
ts="$(date +%Y-%m-%d_%H%M%S)"
file="$BACKUP_DIR/spinexr-${ts}.sql.gz"

echo "[backup] dumping database → $file"
docker compose -f "$COMPOSE_FILE" exec -T db \
  pg_dump -U spinexr -d spinexr --no-owner --clean --if-exists \
  | gzip > "$file"

echo "[backup] local dump size: $(du -h "$file" | cut -f1)"

# ── Rotate local copies (keep newest $KEEP_LOCAL) ─────────────────────────────
ls -1t "$BACKUP_DIR"/spinexr-*.sql.gz 2>/dev/null \
  | tail -n +$((KEEP_LOCAL + 1)) \
  | xargs -r rm -f

# ── Optional S3 upload ────────────────────────────────────────────────────────
if [ -n "${S3_BACKUP_BUCKET:-}" ]; then
  echo "[backup] uploading to s3://${S3_BACKUP_BUCKET}/"
  docker run --rm \
    -e AWS_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID:-}" \
    -e AWS_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY:-}" \
    -e AWS_DEFAULT_REGION="${AWS_REGION:-ap-southeast-1}" \
    -v "$(pwd)/${BACKUP_DIR#./}:/backups" \
    amazon/aws-cli s3 cp "/backups/$(basename "$file")" \
    "s3://${S3_BACKUP_BUCKET}/$(basename "$file")"
  echo "[backup] uploaded."
else
  echo "[backup] S3_BACKUP_BUCKET not set — skipping upload (local only)."
fi

echo "[backup] done."
