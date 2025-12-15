FROM python:3.12-slim

WORKDIR /app

COPY services/shared/ /app/services/shared/
COPY services/foundry_bridge/ /app/services/foundry_bridge/

RUN pip install --no-cache-dir -r /app/services/foundry_bridge/requirements.txt

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.foundry_bridge.main"]
