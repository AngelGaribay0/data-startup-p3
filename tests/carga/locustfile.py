"""
Prueba de carga de la API de modelos · Gamer House Colima (E3)

50 usuarios simultáneos (el dueño, el encargado y el tablero de varios locales consultando a la vez):
    locust -f tests/carga/locustfile.py --host http://<ALB>:8001 --headless -u 50 -r 5 -t 10m \
           --csv docs/evidencias/e3/carga --html docs/evidencias/e3/carga.html
Después:  python tests/carga/resumen.py docs/evidencias/e3/carga_stats.csv
"""
import random

from locust import HttpUser, between, task


class DuenoConsultando(HttpUser):
    wait_time = between(1, 3)  # cada usuario espera 1-3 s entre clics, como una persona real

    @task(5)
    def pronostico(self):
        self.client.get("/pronostico", params={"dias": random.choice([7, 14, 21, 30])}, name="/pronostico")

    @task(3)
    def clasificar(self):
        self.client.get("/clasificar", params={"dias": random.choice([7, 14])}, name="/clasificar")

    @task(1)
    def modelos(self):
        self.client.get("/modelos", name="/modelos")

    @task(1)
    def health(self):
        self.client.get("/health", name="/health")
