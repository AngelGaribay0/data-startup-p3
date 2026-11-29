# API de ingesta · se construye desde la RAÍZ del repo:  docker build -f services/ingesta/Dockerfile -t gamer-house/ingesta .
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/services/ingesta
# Capa de dependencias primero: si solo cambia el código, Docker reutiliza esta capa (builds en segundos)
COPY services/ingesta/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/ingesta/ .
COPY services/comun/*.py ./   # E4: autenticación y límite de peticiones
RUN useradd --create-home --uid 10001 app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]  # E4: el límite por cliente vive en memoria; se escala con tareas
