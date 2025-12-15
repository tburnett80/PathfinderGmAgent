FROM python:3.12-slim

WORKDIR /app

COPY services/shared/ /app/services/shared/
COPY services/intent/ /app/services/intent/

RUN pip install --no-cache-dir -r /app/services/intent/requirements.txt

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.intent.main"]
