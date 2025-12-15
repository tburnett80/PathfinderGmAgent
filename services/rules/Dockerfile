FROM python:3.12-slim

WORKDIR /app

COPY services/shared/ /app/services/shared/
COPY services/rules/ /app/services/rules/

RUN pip install --no-cache-dir -r /app/services/rules/requirements.txt

ENV PYTHONPATH=/app

CMD ["python", "-m", "services.rules.main"]
