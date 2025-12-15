FROM python:3.12-slim

WORKDIR /app

# Copy shared package
COPY services/shared/ /app/services/shared/

# Copy agent code
COPY services/orchestrator/ /app/services/orchestrator/

# Install dependencies
RUN pip install --no-cache-dir -r /app/services/orchestrator/requirements.txt

# Set Python path
ENV PYTHONPATH=/app

# Run the agent
CMD ["python", "-m", "services.orchestrator.main"]
