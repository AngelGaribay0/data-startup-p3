#!/usr/bin/env bash
# =============================================================================
# Gamer House Colima · Instalación en la VM EC2 (Amazon Linux 2023, t3.micro)       E2
# Conéctate por SSH (o EC2 Instance Connect) y ejecuta:
#   curl -fsSL https://raw.githubusercontent.com/AngelGaribay0/data-startup-p3/main/infra/ec2/instalar_vm.sh | bash
# Deja corriendo 3 servicios de systemd que arrancan solos si la VM se reinicia:
#   gh-ingesta (API FastAPI, puerto 8000) · gh-worker (consume SQS) · gh-tablero (Streamlit, puerto 8501)
# =============================================================================
set -euo pipefail
APP=/opt/gamer-house
REPO=${REPO:-https://github.com/AngelGaribay0/data-startup-p3.git}

sudo dnf install -y git python3.11 python3.11-pip
sudo dnf install -y postgresql15 || sudo dnf install -y postgresql16 || true   # cliente psql para cargar el esquema

if [ ! -d "$APP/.git" ]; then
  sudo git clone "$REPO" "$APP"
  sudo chown -R ec2-user:ec2-user "$APP"
else
  git -C "$APP" pull --ff-only
fi

python3.11 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install --upgrade pip -q
"$APP/.venv/bin/pip" install -r "$APP/requirements.txt" -q

if [ ! -f "$APP/.env" ]; then
  cp "$APP/.env.example" "$APP/.env"
  chmod 600 "$APP/.env"
  echo "⚠  Edita $APP/.env con los valores que imprimió crear_infra_e2.sh y la DATABASE_URL (sin llaves de AWS)."
fi

sudo cp "$APP"/infra/ec2/gh-*.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable gh-ingesta gh-worker gh-tablero
echo "Listo. Cuando el .env esté completo:  sudo systemctl restart gh-ingesta gh-worker gh-tablero"
echo "Revisar:  systemctl status gh-worker   ·   journalctl -u gh-worker -f"
