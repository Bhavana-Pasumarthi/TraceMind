FROM python:3.12-slim

WORKDIR /repo

RUN groupadd --system --gid 10001 tracemind \
    && useradd --system --uid 10001 --gid tracemind --home-dir /nonexistent tracemind

COPY simulator/requirements.txt simulator/requirements.txt
RUN pip install --no-cache-dir -r simulator/requirements.txt

COPY simulator/ simulator/

USER 10001:10001
EXPOSE 8100
CMD ["uvicorn", "simulator.validation_runner:app", "--host", "0.0.0.0", "--port", "8100"]
