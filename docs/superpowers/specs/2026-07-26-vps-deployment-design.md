# Thiết kế deploy SpineXR lên VPS — staging + production (2026-07-26)

> Đọc kèm `DEPLOY_HANDOFF.md` (root repo backend): bản bàn giao có sẵn liệt kê
> secrets/hạ tầng đã chuẩn bị (Modal staging endpoint, S3 bucket, `.env.staging`)
> và 3 bẫy vận hành. Thiết kế này kế thừa và cập nhật nó cho mô hình 1-VPS/2-env.

## Bối cảnh & quyết định nền

- **Hạ tầng:** 1 VPS duy nhất (4 GB RAM / 2 vCPU, Ubuntu) chạy **cả staging lẫn production**,
  tách bằng compose project + thư mục + hostname riêng. Chấp nhận trade-off: staging sự cố nặng
  (đầy đĩa, ngốn RAM) có thể ảnh hưởng prod.
- **Tên miền:** chưa mua — dùng **nip.io** theo IP của VPS. Khi có bác sĩ dùng thật nên mua
  domain (URL nip.io gắn chặt vào IP; đổi VPS = đổi toàn bộ URL; kém chuyên nghiệp).
- **Agent deploy lên VPS, KHÔNG Fly.io** — user chốt 2026-07-26, **override** quyết định #3
  (2026-06-18, Fly.io Paris) trong `SpineXR-agent/CLAUDE.md`. Agent chỉ nhận JSON đã redact,
  không nhận ảnh, và không expose ra internet nên rủi ro data-residency thấp. Phải cập nhật
  CLAUDE.md + Makefile của agent khi triển khai.
- **AI (YOLO)** đã chạy trên Modal — backend chỉ cần `SPINEXR_AI_URL` + tokens trong `.env`.
- **3 repo GitHub (org VN-IF, private, org gói FREE):** `VN-IF/SpineXR-backend`,
  `VN-IF/SpineXR-frontend`, `VN-IF/SpineXR-agent`. Gói free + repo private ⇒ GitHub Environments
  **không bật được required reviewers** ⇒ cổng chặn production = hành động tạo tag `v*`.
  Nếu org lên gói Team thì bật duyệt tay thêm cho environment `production`.
- Backend đã có sẵn: Dockerfile, `docker-compose.prod.yml`, `deploy/` (Caddyfile, runbook,
  backup script, env templates), workflows `ci.yml` + `deploy.yml`. CI hiện **xanh** (test, lint,
  build + push GHCR); chỉ bước deploy fail vì environment `staging` chưa có secret SSH (chưa từng
  có server). Phương án được duyệt: **mở rộng hạ tầng backend sẵn có** (không tách repo ops,
  không build thủ công trên server).

## 1. Bố trí trên VPS & mạng

```
/opt/spinexr/
├── edge/                      # quản lý THỦ CÔNG, gần như không bao giờ đổi
│   ├── docker-compose.yml     #   Caddy duy nhất, giữ 80/443
│   └── Caddyfile              #   route 4 hostname; bản gốc: spinexr-backend/deploy/edge/
├── staging/
│   ├── docker-compose.prod.yml   # CI của backend đẩy lên
│   └── .env                      # tạo tay 1 lần, chmod 600, KHÔNG commit
└── prod/                         # giống staging
```

- Docker network ngoài tên `edge`, tạo một lần (`docker network create edge`). Mỗi env là một
  compose project riêng (`spinexr-staging`, `spinexr-prod`) với network nội bộ riêng. Chỉ
  **backend** và **frontend** join thêm network `edge`, với alias cố định:
  `prod-backend`, `prod-frontend`, `staging-backend`, `staging-frontend`.
- **Agent và Postgres không bao giờ ra internet** — chỉ nằm trong network nội bộ env của mình.
  Backend gọi agent qua `http://agent:8001` + service token (cơ chế `verify_service_token` sẵn có).
- Routing tại edge Caddy (IP viết dạng gạch ngang, ví dụ `1-2-3-4.nip.io`):

| Hostname | Đích (alias trên network edge) |
|---|---|
| `{IP}.nip.io` | `prod-frontend:3000` |
| `api.{IP}.nip.io` | `prod-backend:8000` |
| `staging.{IP}.nip.io` | `staging-frontend:3000` |
| `staging-api.{IP}.nip.io` | `staging-backend:8000` |

- **TLS:** Caddy tự xin cert (Let's Encrypt, tự fallback ZeroSSL). Lưu ý: nip.io dùng chung
  rate-limit Let's Encrypt toàn dịch vụ — nếu xin cert fail kéo dài, giải pháp là mua domain thật.
  Volume `caddy_data` phải persist (giữ cert).
- Edge stack KHÔNG do CI đụng vào (tránh deploy 1 env làm ảnh hưởng routing env kia); bản gốc
  file nằm ở `spinexr-backend/deploy/edge/`, thay đổi thì copy tay lên server.

## 2. Stack mỗi env — mở rộng `docker-compose.prod.yml` (repo backend)

4 service: `db` (Postgres 16, named volume riêng từng env) + `backend` + `agent` + `frontend`.
Service `caddy` bị **gỡ khỏi file này** (chuyển về edge stack). Biến image tách theo repo:

```
BACKEND_IMAGE / BACKEND_IMAGE_TAG    (ghcr.io/vn-if/spinexr-backend)
AGENT_IMAGE / AGENT_IMAGE_TAG        (ghcr.io/vn-if/spinexr-agent)
FRONTEND_IMAGE / FRONTEND_IMAGE_TAG  (ghcr.io/vn-if/spinexr-frontend)
```

đọc từ `.env`; workflow repo nào chỉ cập nhật tag của repo đó rồi `up -d` đúng service đó.

Memory limits (RAM 4 GB, tổng trần ~3.1 GB, thêm swap 2 GB dự phòng):

| Service | Prod | Staging |
|---|---|---|
| backend (uvicorn) | 768M · 2 workers | 512M · 1 worker |
| db | 384M | 256M |
| agent | 384M | 256M |
| frontend | 256M | 192M |
| edge Caddy | 128M (dùng chung) | — |

Số worker uvicorn cấu hình qua biến env (override `command:` trong compose), không hard-code.

Env vars mới cho backend `.env`: `AGENT_SERVICE_URL=http://agent:8001` (+ token backend↔agent).
Template `deploy/env.{staging,production}.example` hiện **thiếu** các biến agent — phải bổ sung.

## 3. Frontend — đóng gói (repo hiện chưa có gì)

- Thêm `output: "standalone"` vào `next.config.ts`; Dockerfile multi-stage (node alpine,
  non-root, port 3000, chạy `server.js` standalone).
- `NEXT_PUBLIC_*` bị nướng vào bundle lúc build ⇒ **build image riêng cho từng env** qua
  build-args:
  - `NEXT_PUBLIC_API_URL` = `https://staging-api.{IP}.nip.io` (staging) /
    `https://api.{IP}.nip.io` (prod)
  - `NEXT_PUBLIC_ENABLE_MSW=false` (cả 2 env)
  - `NEXT_PUBLIC_DEIDENTIFY=on` (cả 2 env)
- **Điểm lệch có chủ đích** khỏi nguyên tắc "build một lần, promote": image prod của frontend
  được build lại lúc tạo tag (từ đúng commit của tag), vì build-args khác staging. Backend và
  agent vẫn promote đúng image `:sha` đã chạy staging.

## 4. Agent — CI/CD mới

- Thêm `.github/workflows/ci.yml` (ruff + pytest, mirror `make lint` / `make test`) và
  `deploy.yml` cùng pattern backend; image lên GHCR.
- Env cần trên server: `MISTRAL_API_KEY`, service token (khớp biến tương ứng phía backend),
  Langfuse keys (nếu dùng).
- Cập nhật tài liệu: `SpineXR-agent/CLAUDE.md` quyết định #3 (Fly.io → VPS), stub `make deploy`
  trong Makefile (trỏ về pipeline GitHub Actions).

## 5. CI/CD — cả 3 repo cùng pattern

- **Push `main`** → test → build image `:sha-<short>` + `:staging` → SSH deploy **staging**.
- **Tag `v*`** → deploy **production**. Backend & agent: promote (retag) đúng image sha;
  frontend: build lại với build-args prod (mục 3).
- Bước deploy của mỗi repo chỉ đụng service của mình: SSH vào server, ghi tag mới vào `.env`
  (sed), `docker compose -f docker-compose.prod.yml up -d <service>`, `docker image prune -f`.
  Riêng backend: scp `docker-compose.prod.yml` + chạy `alembic upgrade head` trước khi up
  (giữ nguyên hành vi hiện tại).
- GitHub setup: tạo environment `staging` + `production` ở **cả 3 repo**; mỗi environment 4
  secret: `SSH_HOST` (chung), `SSH_USER` (`deploy`), `SSH_KEY`, `DEPLOY_PATH`
  (`/opt/spinexr/staging` hoặc `/opt/spinexr/prod`); `SSH_PORT` tùy chọn.
- GHCR: login bằng `GITHUB_TOKEN` của job lúc deploy (như hiện tại) — đủ vì server chỉ pull
  trong lúc workflow chạy.

## 6. Bootstrap VPS (một lần) + vận hành

Runbook chi tiết từng lệnh sẽ nằm trong implementation plan; đầu việc:

1. Tạo user `deploy` + SSH keypair (private key → GitHub secrets); tắt SSH password sau khi
   xác nhận key vào được; `ufw` chỉ mở OpenSSH/80/443.
2. Cài Docker Engine + compose plugin; tạo swap 2 GB.
3. Tạo `/opt/spinexr/{edge,staging,prod}`; `docker network create edge`.
4. Viết `.env` cho 2 env từ template (chmod 600) — user tự điền secrets thật: `POSTGRES_PASSWORD`,
   `JWT_SECRET_KEY`, AWS/S3, Modal URL + tokens, Mistral key, token backend↔agent.
5. `docker compose up -d` edge stack; xác nhận cert được cấp.
6. Điền secrets vào GitHub environments (3 repo × 2 env) → chạy deploy staging (push/dispatch)
   → smoke test → tag `v0.1.0` → production.
7. **Bootstrap admin đầu tiên** (theo `DEPLOY_HANDOFF.md` §3): hệ thống không có đăng ký công
   khai ⇒ sau lần deploy đầu của mỗi env phải chèn 1 admin bằng SQL (sinh bcrypt hash bằng
   `app.core.security.hash_password` trong container, INSERT qua psql). **KHÔNG** bật
   `SEED_DATA=true` ở prod.
8. **S3 CORS** (bẫy #1 của handoff): bucket app phải cho phép origin frontend — cập nhật
   `AllowedOrigins` thành hostname nip.io (`https://staging.{IP}.nip.io` cho bucket staging,
   `https://{IP}.nip.io` cho prod). Làm ở AWS console, không nằm trong repo.
9. **Modal callback** (bẫy #3): `BACKEND_PUBLIC_URL` = `https://staging-api.{IP}.nip.io` /
   `https://api.{IP}.nip.io` — nip.io public nên Modal callback về được bình thường.
10. Backup: cron hằng đêm `backup_db.sh` cho **prod** (script sẵn có, upload S3 nếu đặt
    `S3_BACKUP_BUCKET`); staging không backup.
11. SMTP: để trống ban đầu ⇒ email reset-password chưa gửi được (chấp nhận ở giai đoạn trial);
    sau này điền SMTP thật (ví dụ Brevo free tier).
12. Ngoài scope (làm sau): UptimeRobot ping `/health`, Sentry, mua domain thật.

Nguồn secrets: `.env.staging` + `.env.production` đã tồn tại local trong repo backend
(gitignored) — dùng làm nguồn điền `.env` trên server, đối chiếu với template
`deploy/env.*.example` (cấu trúc container-Postgres: bỏ `DATABASE_URL` managed-DB nếu có,
chỉ đặt `POSTGRES_PASSWORD`). Giá trị staging đã biết: Modal endpoint
`https://ngohung0704--spinexr-inference-staging-SpineXRInference-predict.modal.run`,
S3 `spinexr-uploads-staging` (us-east-1).

## Thứ tự triển khai

1. Repo backend: tách edge stack, sửa `docker-compose.prod.yml` (bỏ caddy, thêm agent +
   frontend, biến image mới, memory limits, workers qua env), cập nhật env templates +
   `deploy.yml` + runbook `deploy/README.md`.
2. Repo frontend: `output: standalone`, Dockerfile, `ci.yml` + `deploy.yml`.
3. Repo agent: `ci.yml` + `deploy.yml`, cập nhật CLAUDE.md + Makefile.
4. Bootstrap VPS (runbook) → điền GitHub secrets → deploy staging cả 3 → smoke test →
   tag production.

## Thông tin còn thiếu (user cung cấp lúc triển khai)

- **IP của VPS** (điền vào hostname nip.io, Caddyfile, env files, GitHub secrets).
- User tự chạy runbook trên server, hay đưa SSH access để agent chạy trực tiếp.
- Giá trị secrets thật (không commit, không dán vào chat nếu không cần thiết).
- **Xác nhận hạ tầng prod ngoài VPS đã sẵn chưa**: handoff ghi "Prod: cấu hình sẽ cấp sau" —
  cần kiểm tra `.env.production` local xem Modal endpoint prod, S3 bucket prod, token prod
  đã được cấp đủ chưa trước khi tag release đầu tiên.

## Kiểm thử / nghiệm thu

- Staging sau deploy: 4 container up + healthy; `https://staging-api.{IP}.nip.io/health` = 200;
  `https://staging.{IP}.nip.io` load được UI và gọi API thật (MSW off); luồng trial
  upload → YOLO (Modal) → chat agent chạy xuyên suốt; cert hợp lệ.
- Production: lặp lại smoke test trên hostname prod sau khi tag.
- Reboot VPS: mọi container tự lên lại (`restart: unless-stopped`), cert còn nguyên.
