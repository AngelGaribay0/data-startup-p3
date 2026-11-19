# Worker como proceso que escucha SQS (para docker compose en local)
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/services/worker
COPY services/worker/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/worker/*.py ./
RUN useradd --create-home --uid 10001 app
USER app
CMD ["python", "worker.py"]
