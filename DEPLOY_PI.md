# Carnet de munte pe Raspberry Pi (Cloudflare Tunnel)

Ce rulează pe Pi (`docker-compose.yml`):

| serviciu | ce face |
|---|---|
| `db` | Postgres, cu datele pe SSD (`DATA_DIR/postgres`) |
| `app` | aplicația Flask (gunicorn), aceeași ca pe Railway |
| `tunnel` | `cloudflared`: link public HTTPS, fără porturi deschise în router |
| `backup` | `pg_dump` în fiecare noapte → `DATA_DIR/backups` pe SSD **și** în R2 (`backups/db/`) |

Pozele și GPX-urile rămân în Cloudflare R2, neatinse.

## 0. Verificări pe Pi

```bash
uname -m                 # trebuie sa fie aarch64 (sistem pe 64 de biti)
docker compose version   # Docker Compose v2
df -h                    # unde e montat SSD-ul (ex. /mnt/ssd)
```

## 1. Codul

```bash
cd ~ && git clone https://github.com/dumikx/HikingJournal.git hikingjournal
cd hikingjournal
```

Dacă repo-ul e privat, Git cere user + un *Personal Access Token* (nu parola GitHub).

## 2. `.env`

```bash
cp deploy/env.pi.example .env
nano .env
```

- `DATA_DIR`: un folder pe SSD, ex. `/mnt/ssd/hikingjournal` (apoi `mkdir -p` pe el)
- `POSTGRES_PASSWORD`: `openssl rand -hex 24`
- `TUNNEL_TOKEN`: din Cloudflare (pasul 4)
- restul: din Railway → serviciul web → **Variables** → *Raw Editor* (copiezi valorile).
  Păstrează același `SECRET_KEY`.

## 3. Mutarea datelor de pe Railway

Railway → serviciul **Postgres** → Variables → copiază `DATABASE_PUBLIC_URL`, apoi:

```bash
./deploy/import_railway.sh 'postgresql://postgres:...@....proxy.rlwy.net:PORT/railway'
```

Scriptul verifică versiunea Postgres, descarcă baza (o copie rămâne în
`DATA_DIR/backups/railway-import-*.dump`), o restaurează, afișează câte ture/poze/note
are și pornește tot. Railway doar e citit, nu se modifică nimic acolo.

## 4. Cloudflare

1. **Tunnel:** Zero Trust → Networks → Tunnels → *Create a tunnel* → Cloudflared →
   nume `pi-carnet` → la instalare alege **Docker** și copiază doar tokenul (șirul lung
   de după `--token`) în `.env` la `TUNNEL_TOKEN`.
2. **Public hostname:** în același tunnel → subdomeniu (ex. `munte`) + domeniul tău →
   Service: **HTTP**, URL: **`app:8000`**.
3. **CORS pe R2:** R2 → bucketul `trail-journal` → Settings → CORS policy → adaugă noul
   origin (ex. `https://munte.domeniultau.ro`) în `AllowedOrigins`, lângă cel de Railway.
   Fără asta nu merge upload-ul de poze.

După ce ai pus tokenul: `docker compose up -d`.

## 5. Verificare

```bash
docker compose ps                       # toate "running"/"healthy"
curl -s localhost:8000/health           # {"status":"ok"}
docker compose logs --tail 30 tunnel    # "Registered tunnel connection"
docker compose logs --tail 10 backup    # primul backup, local + R2
```

Apoi pe link: login, o tură cu poze, upload de o poză nouă, recap-ul.

## 6. Oprirea Railway

Lasă Railway pornit încă o săptămână, pentru siguranță. Dacă totul merge pe Pi,
șterge serviciul web și Postgres-ul din Railway și scoate originul vechi din CORS-ul R2.
Atenție: tot ce adaugi pe Railway după import **nu** ajunge pe Pi, deci după import
folosește doar linkul nou.

## Întreținere

```bash
git pull && docker compose up -d --build      # actualizare dupa un push pe main
docker compose run --rm backup --now          # backup manual
```

Restaurare dintr-un backup (de pe SSD sau descărcat din R2):

```bash
docker compose stop app
docker compose exec -T db pg_restore -U hj -d hikingjournal --no-owner --no-acl \
  --clean --if-exists < /cale/catre/hikingjournal-AAAALLZZ-HHMM.dump
docker compose start app
```
