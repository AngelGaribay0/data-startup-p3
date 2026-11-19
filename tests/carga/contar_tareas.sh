#!/usr/bin/env bash
# Registra cada 15 s cuántas tareas (contenedores) tiene corriendo el servicio de modelos en ECS
# mientras corre Locust:  bash tests/carga/contar_tareas.sh > docs/evidencias/e3/tareas.csv
CLUSTER="${CLUSTER:-gamer-house}"; SERVICIO="${SERVICIO:-gamer-house-modelos}"
echo "hora,tareas_deseadas,tareas_corriendo"
while true; do
  aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICIO" \
    --query 'services[0].[desiredCount,runningCount]' --output text | \
    awk -v h="$(date +%H:%M:%S)" '{print h","$1","$2}'
  sleep 15
done
