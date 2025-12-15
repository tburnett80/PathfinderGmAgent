FROM python:3.12-slim

WORKDIR /app

COPY services/shared/ /app/services/shared/
COPY services/critic/ /app/services/critic/

RUN pip install --no-cache-dir -r /app/services/critic/requirements.txt

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.critic.main"]
