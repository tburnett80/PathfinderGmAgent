FROM python:3.12-slim

WORKDIR /app

COPY services/shared/ /app/services/shared/
COPY services/narrative/ /app/services/narrative/

RUN pip install --no-cache-dir -r /app/services/narrative/requirements.txt

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.narrative.main"]
