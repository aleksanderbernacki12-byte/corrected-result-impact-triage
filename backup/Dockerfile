FROM restic/restic:0.19.1 AS restic

# The backend's code and dependencies, so the backup can run the app's
# snapshot and verify-audit commands, plus restic and ssh for the upload.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-client \
    && rm -rf /var/lib/apt/lists/*
COPY --from=restic /usr/bin/restic /usr/bin/restic

WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backup/restic-env.sh backup/run.sh backup/restore.sh backup/healthcheck.py /backup/
RUN chmod +x /backup/run.sh /backup/restore.sh

CMD ["/backup/run.sh"]
