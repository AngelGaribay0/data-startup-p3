# Tablero v3 · desde la raíz:  docker build -f services/tablero/Dockerfile -t gamer-house/tablero .
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY services/tablero/requirements.txt services/tablero/requirements.txt
RUN pip install --no-cache-dir -r services/tablero/requirements.txt
# El tablero usa series.py (regresión y descomposición de E2)
COPY services/modelos/series.py services/modelos/series.py
COPY .streamlit .streamlit
COPY services/tablero/app.py services/tablero/tecnico.py services/tablero/
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data/clean && chown -R app /app/data
USER app
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "services/tablero/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--server.headless=true"]
