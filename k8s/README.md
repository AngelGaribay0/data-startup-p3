# Kubernetes local con kind · Gamer House Colima (E3)

Un clúster de un nodo en tu computadora (costo $0). Requisitos: Docker, `kind` y `kubectl`.

```bash
# 1. Clúster que publica el tablero en http://localhost:8501
kind create cluster --name gamer-house --config k8s/extra/kind-config.yaml

# 2. Imágenes (desde la raíz del repo) y cargarlas al nodo de kind
docker build -f services/modelos/Dockerfile -t gamer-house/modelos:e3 .
docker build -f services/ingesta/Dockerfile -t gamer-house/ingesta:e3 .
docker build -f services/tablero/Dockerfile -t gamer-house/tablero:e3 .
kind load docker-image gamer-house/modelos:e3 gamer-house/ingesta:e3 gamer-house/tablero:e3 --name gamer-house

# 3. metrics-server: sin métricas de CPU el HPA no puede escalar (en kind hay que aceptar el certificado del kubelet)
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

# 4. Namespace, configuración, secreto (desde tu .env, nunca desde un archivo en Git) y servicios
kubectl apply -f k8s/00-namespace.yaml
kubectl -n gamer-house create secret generic aws-credenciales --from-env-file=.env
kubectl apply -f k8s/

# 5. Revisar
kubectl -n gamer-house get pods,svc,hpa
kubectl -n gamer-house port-forward svc/modelos 8001:8001     # API de modelos en http://localhost:8001/docs
```

## Ver el escalado horizontal en vivo

```bash
# Terminal 1: observar réplicas y CPU
kubectl -n gamer-house get hpa modelos -w
# Terminal 2: 50 usuarios simultáneos contra el port-forward
locust -f tests/carga/locustfile.py --host http://localhost:8001 --headless -u 50 -r 5 -t 3m
```

El HPA sube de 1 a hasta 5 pods cuando la CPU promedio pasa de 60% del `request` (100m) y, al terminar la carga,
espera 1 minuto antes de regresar a 1.

| Concepto | Dónde se ve |
| :--- | :--- |
| **Pod** | `kubectl get pods`: cada copia en ejecución de un contenedor |
| **Deployment** | Mantiene N réplicas idénticas y las reemplaza si mueren (`livenessProbe`) |
| **Service** | Nombre DNS y IP estables (`http://modelos:8001`) que balancean entre las réplicas |
| **HPA** | Cambia el número de réplicas según la CPU |

Limpiar: `kind delete cluster --name gamer-house`
