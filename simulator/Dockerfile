# Built with build context = repo root (see docker-compose.yml), not
# ./simulator, because `simulator.services.*` imports need `simulator/`
# to be a top-level package relative to the working directory.
FROM python:3.12-slim

WORKDIR /repo

COPY simulator/requirements.txt simulator/requirements.txt
RUN pip install --no-cache-dir -r simulator/requirements.txt

COPY simulator/ simulator/

# SERVICE_NAME and PORT are set per-service in docker-compose.yml.
CMD ["python", "-m", "simulator.run"]
