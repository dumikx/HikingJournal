"""Backup zilnic al bazei: pg_dump pe SSD + o copie in Cloudflare R2.

Copia din R2 conteaza: baza si backup-urile locale stau pe acelasi SSD,
deci daca moare SSD-ul, numai copia din R2 te salveaza.

Ruleaza ca serviciu permanent (docker compose): face un backup la pornire
daca nu exista unul de azi, apoi in fiecare noapte la BACKUP_HOUR_UTC.
Manual:  docker compose run --rm backup --now
"""
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOCAL_DIR = Path("/backups")
KEEP_LOCAL = int(os.environ.get("BACKUP_KEEP_LOCAL", 14))
KEEP_REMOTE = int(os.environ.get("BACKUP_KEEP_REMOTE", 30))
HOUR_UTC = int(os.environ.get("BACKUP_HOUR_UTC", 1))   # 1 UTC = 3-4 dimineata in Romania
PREFIX = "backups/db/"


def log(msg):
    print(f"[backup {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z] {msg}", flush=True)


def r2_client():
    acc = os.environ.get("R2_ACCOUNT_ID")
    key = os.environ.get("R2_ACCESS_KEY_ID")
    secret = os.environ.get("R2_SECRET_ACCESS_KEY")
    if not (acc and key and secret):
        return None
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3", endpoint_url=f"https://{acc}.r2.cloudflarestorage.com",
        aws_access_key_id=key, aws_secret_access_key=secret,
        config=Config(signature_version="s3v4"), region_name="auto",
    )


def run_backup():
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    name = f"hikingjournal-{datetime.now(timezone.utc):%Y%m%d-%H%M}.dump"
    path = LOCAL_DIR / name
    tmp = path.with_suffix(".tmp")
    subprocess.run(["pg_dump", "-Fc", "--no-owner", "--no-acl", "-f", str(tmp)], check=True)
    tmp.rename(path)
    log(f"local: {path} ({path.stat().st_size // 1024} KB)")

    dumps = sorted(LOCAL_DIR.glob("hikingjournal-*.dump"))
    for old in dumps[:-KEEP_LOCAL]:
        old.unlink()

    s3 = r2_client()
    if s3 is None:
        log("ATENTIE: fara credentiale R2 — backup doar pe SSD")
        return
    bucket = os.environ.get("R2_BUCKET", "trail-journal")
    s3.upload_file(str(path), bucket, PREFIX + name)
    log(f"R2: {bucket}/{PREFIX}{name}")
    objs = s3.list_objects_v2(Bucket=bucket, Prefix=PREFIX).get("Contents", [])
    for o in sorted(objs, key=lambda o: o["Key"])[:-KEEP_REMOTE]:
        s3.delete_object(Bucket=bucket, Key=o["Key"])


def has_backup_today():
    today = f"hikingjournal-{datetime.now(timezone.utc):%Y%m%d}"
    return any(LOCAL_DIR.glob(today + "-*.dump"))


def seconds_until_next():
    now = datetime.now(timezone.utc)
    nxt = now.replace(hour=HOUR_UTC, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


def safe_backup():
    try:
        run_backup()
    except Exception as e:  # un backup ratat nu trebuie sa opreasca serviciul
        log(f"EROARE: {e}")


if __name__ == "__main__":
    if "--now" in sys.argv:
        run_backup()
        sys.exit(0)
    if not has_backup_today():
        safe_backup()
    while True:
        wait = seconds_until_next()
        log(f"urmatorul backup peste {wait / 3600:.1f} h")
        time.sleep(wait)
        safe_backup()
