FROM python:3.12-slim

WORKDIR /app

COPY services/shared/ /app/services/shared/
COPY services/lore/ /app/services/lore/

RUN pip install --no-cache-dir -r /app/services/lore/requirements.txt

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.lore.main"]
