# Backup nocturn: pg_dump (aceeasi versiune ca serverul) + upload in R2.
ARG PG_VERSION=17
FROM postgres:${PG_VERSION}
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-boto3 \
 && rm -rf /var/lib/apt/lists/*
COPY backup.py /backup.py
ENTRYPOINT ["python3", "-u", "/backup.py"]
