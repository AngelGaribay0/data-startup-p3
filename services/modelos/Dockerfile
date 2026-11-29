# API de modelos · desde la raíz:  docker build -f services/modelos/Dockerfile -t gamer-house/modelos .
# La imagen trae los modelos versionados de models/ (o los baja de S3 con MODELOS_ORIGEN=s3).
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MODELOS_DIR=/app/models
WORKDIR /app/services/modelos
COPY services/modelos/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/modelos/*.py ./
COPY services/comun/*.py ./   # E4: autenticación y límite de peticiones
COPY models/ /app/models/
RUN useradd --create-home --uid 10001 app
USER app
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health')"
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]  # E4: el límite por cliente vive en memoria; se escala con tareas
