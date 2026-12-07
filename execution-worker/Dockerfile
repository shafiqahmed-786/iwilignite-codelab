# Build context: project root (see docker-compose.yml).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    CANDIDATE_UID_BASE=10002 HARNESS_UID_BASE=10102 CANDIDATE_NETNS=required
WORKDIR /app
COPY execution-worker/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10002 candidate
COPY execution-worker/app ./app
# Worker code (incl. the trusted test runner) is root-owned and read-only
# for the candidate UID; candidate code can never modify it.
RUN chmod -R a+rX /app && chmod 0555 /app/app/trusted_runner.py /app/app/candidate_agent_runner.py /app/app/launcher.py
# The worker supervisor runs as root ONLY so it can setuid-drop every
# candidate/harness job to a dedicated unprivileged UID and unshare a
# per-job network namespace before dropping. Candidate code never runs
# as root or as the worker identity.
#
# Network: in Compose this container runs network_mode: none and serves
# its API over a Unix socket on a shared volume (WORKER_UDS_PATH), so
# there is no network for candidate code to reach even if a per-job
# netns unshare were to fail. TCP (8001) is only a local-dev fallback
# when WORKER_UDS_PATH is unset. No published ports in Compose, no
# Docker socket, read-only root filesystem, no secrets besides the
# worker token (unreadable by job UIDs via /proc).
USER root
EXPOSE 8001
# Healthcheck works in both modes: UDS via httpx transport, else TCP.
HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
  CMD python -c "import os,httpx; u=os.environ.get('WORKER_UDS_PATH'); t=httpx.HTTPTransport(uds=u) if u else None; r=httpx.Client(transport=t,timeout=3).get('http://worker/health' if u else 'http://localhost:8001/health'); assert r.status_code==200 and r.json().get('ready') is True, r.text"
CMD ["python", "-m", "app"]
