# Built with build context = repo root (see docker-compose.yml), not
# ./simulator, because `simulator.services.*` imports need `simulator/`
# to be a top-level package relative to the working directory.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /repo

RUN groupadd --system --gid 10001 tracemind \
    && useradd --system --uid 10001 --gid tracemind --home-dir /nonexistent tracemind

COPY simulator/requirements.txt simulator/requirements.txt
RUN pip install --no-cache-dir -r simulator/requirements.txt

COPY simulator/ simulator/

USER 10001:10001

# SERVICE_NAME and PORT are set per-service in docker-compose.yml.
CMD ["python", "-m", "simulator.run"]
