# Guía de uso y despliegue

Esta guía es un recorrido de punta a punta, en orden: instalar,
configurar, tu primer uso, y después desplegarlo en producción. El
`README.md` es la referencia (qué hace cada pieza); esta guía es el
camino paso a paso para alguien que nunca usó el proyecto.

---

## 1. Requisitos previos

- Python 3.11 o superior (`python3 --version`).
- Para desarrollar el propio proyecto (no solo instalarlo como
  dependencia): Git y, si vas a correr `examples/demo/` o
  `tests/integracion/`, Docker y Docker Compose.
- Acceso a los motores de base de datos que de verdad vayas a usar
  (Postgres, Mongo, Redis, etc.) — o ninguno, si vas a empezar con
  `tipo: sqlite` o `tipo: memoria` (ver el paso 3).

---

## 2. Instalación

### 2.1. Para usarlo dentro de otra app (como dependencia)

```bash
python3 -m venv .venv
source .venv/bin/activate          # En Windows: .venv\Scripts\activate

pip install oneconnector[postgresql,mongodb,redis]   # cambia la lista por los motores que uses
```

Verifica que quedó instalado:

```bash
oneconnector --version
```

### 2.2. Para desarrollar el propio proyecto, en local

```bash
git clone https://github.com/tu-usuario/oneconnector.git
cd oneconnector

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements-dev.txt   # instala requirements.txt + herramientas de desarrollo
```

Verifica que todo quedó instalado corriendo las pruebas (no necesitan
Docker ni ninguna base real):

```bash
pytest tests --ignore=tests/integracion
```

Debería terminar con algo como `191 passed`.

---

## 3. Configuración, paso a paso

OneConnector separa dos archivos, a propósito: uno con la *forma* de
tu configuración (qué bases hay y de qué tipo), que sí se sube a Git;
y otro con las credenciales reales, que nunca se sube.

### 3.1. Copia las plantillas

```bash
cp config/databases.example.yaml config/databases.yaml
cp .env.example .env
```

(`config/databases.yaml` y `.env` ya están en `.gitignore` — no los
vas a subir a Git por accidente.)

### 3.2. Decide con qué vas a empezar

Si todavía no tienes Postgres/Mongo/Redis a mano, o solo quieres
probar la forma de la librería, usa SQLite (archivo local, sin
servidor) o el adaptador en memoria (ni siquiera un archivo). Abre
`config/databases.yaml`, borra el contenido de ejemplo y deja algo
así:

```yaml
bases_datos:
  pruebas:
    tipo: sqlite
    url: sqlite:///./pruebas.db
```

Si ya tienes una base real (digamos, Postgres), en cambio:

```yaml
bases_datos:
  ventas:
    tipo: postgresql
    url: ${PG_VENTAS_URL}
```

Y en `.env`:

```bash
PG_VENTAS_URL=postgresql+psycopg2://usuario:clave@localhost:5432/ventas
```

El patrón `${ALGO}` en el YAML se reemplaza con la variable `ALGO` de
tu `.env` — así las credenciales reales nunca quedan escritas en el
archivo que sí versionas.

### 3.3. Prueba la conexión

```bash
oneconnector probar
```

Si ves `FALLA` en vez de `OK`, revisa: que el `.env` tenga la variable
correcta, que la URL tenga el formato que esa base espera (cada tipo
lo documenta en `config/databases.example.yaml`), y que el servidor de
esa base esté de verdad corriendo y aceptando conexiones desde donde
estás parado (si estás en Docker, `localhost` adentro del contenedor
no es tu máquina — ver la sección 6).

---

## 4. Tu primer uso

### 4.1. Como librería, en un script

Crea un archivo `primer_uso.py`:

```python
from oneconnector import GestorBases

gestor = GestorBases()
gestor.cargar_desde_config(ruta_yaml="config/databases.yaml", ruta_env=".env")

print(gestor.probar_todas())  # {"ventas": True} o {"pruebas": True}, según lo que hayas configurado

# Inserta un registro
id_creado = gestor.obtener("ventas").insertar("pedidos", {"cliente": "Ana", "estado": "pagado"})
print("Insertado con id:", id_creado)

# Búscalo de vuelta
pedidos_pagados = gestor.obtener("ventas").buscar("pedidos", {"estado": "pagado"})
print(pedidos_pagados)

gestor.cerrar_todas()
```

```bash
python3 primer_uso.py
```

(Si tu base es SQL y la tabla `pedidos` no existe todavía, créala antes
a mano — el adaptador SQL refleja tablas que ya existen (vía
`autoload_with` de SQLAlchemy), no las crea por su cuenta: es a
propósito, para que ningún cambio de esquema en producción pase sin
que alguien lo haya decidido explícitamente, con una migración. Por
ejemplo, directamente con SQL:

```sql
CREATE TABLE pedidos (id SERIAL PRIMARY KEY, cliente TEXT, estado TEXT);
```

Si tu base es Mongo, Redis, Firebase o el adaptador en memoria, no hace
falta — la primera escritura ya crea lo que haga falta.)

### 4.2. Con la CLI, sin escribir código

```bash
oneconnector listar                                           # bases configuradas y si responden
oneconnector consultar ventas pedidos --filtro '{"estado": "pagado"}'
oneconnector consultar ventas pedidos --formato json           # para scripts/jq
```

### 4.3. Ejemplos más completos, listos para copiar

- `examples/ejemplo_basico.py` — lo mismo que el paso 4.1, un poco más desarrollado.
- `examples/ejemplo_consulta.py` — filtros con `Consulta` (`mayor_que`, orden, paginación).
- `examples/ejemplo_lotes_y_transacciones.py` — lotes, `upsert`, transacciones.
- `examples/demo/` — Postgres + Mongo + Redis juntos, con un solo comando: `./examples/demo/ejecutar_demo.sh`.

---

## 5. Correr las pruebas

```bash
# Rápido, sin Docker (pruebas unitarias):
pytest tests --ignore=tests/integracion

# Con cobertura:
pytest tests --ignore=tests/integracion --cov=src/oneconnector --cov-report=term-missing --cov-fail-under=0

# Con Docker corriendo, contra Postgres/Mongo/Redis/etc. reales y efímeros:
pytest tests/integracion -m integracion -v

# Lint, formato y tipos:
ruff check src tests api scripts migrations benchmarks examples
ruff format --check src tests api scripts migrations benchmarks examples
mypy src/oneconnector api

# Seguridad:
bandit -r src/oneconnector api -ll
pip-audit -r requirements.txt
pip-audit -r requirements-dev.txt
```

---

## 6. Despliegue

Hay dos formas bien distintas de "desplegar" esto, según tu caso.

### 6.1. Como librería embebida en tu propia app

Si tu app (Django, Flask, un worker, un script programado) ya importa
`oneconnector` directamente, no hay nada especial que desplegar aparte
de tu propia app: `pip install oneconnector[...]` en tu imagen/entorno
de producción, con `config/databases.yaml` y `.env` (o las variables de
entorno equivalentes) puestos ahí por tu propio proceso de despliegue
— nunca horneados dentro de la imagen de Docker. Salta a la sección 6.4
(checklist de seguridad) y 6.5 (observabilidad).

### 6.2. Como servicio HTTP (`api/main.py`), con Docker Compose

Este repositorio trae un `docker-compose.yml` de ejemplo (Postgres +
Mongo + la propia app). Para adaptarlo a tu caso:

1. Copia y ajusta la configuración, igual que en el paso 3, pero
   pensando en nombres de host DENTRO de la red de Docker, no
   `localhost`:

   ```yaml
   # config/databases.yaml
   bases_datos:
     ventas:
       tipo: postgresql
       url: ${PG_VENTAS_URL}
   ```

   ```bash
   # Variables de entorno del servicio "app" en docker-compose.yml,
   # no tu .env local: "postgres" es el nombre del servicio de Postgres
   # en el mismo docker-compose.yml, que Docker resuelve como hostname.
   PG_VENTAS_URL=postgresql+psycopg2://usuario:clave@postgres:5432/ventas
   ```

2. El `Dockerfile` que trae el repo corre, por defecto,
   `examples/ejemplo_basico.py` — para servir la API HTTP de verdad,
   cambia el `CMD` (o pásalo al correr el contenedor):

   ```dockerfile
   CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
   ```

   y agrega `api/` al `COPY` del Dockerfile si no está, y el extra
   `api` al instalar (`pip install -e ".[postgresql,mongodb,api]"`, o
   lista los paquetes de `requirements.txt` + el extra `api` en el
   `requirements.txt` que use tu imagen).

3. Agrega `config/clientes.yaml` (ver sección 6.4) y las variables
   `API_KEY_*` al `environment:` del servicio `app`.

4. Levanta todo:

   ```bash
   docker compose up --build
   ```

5. Probar que responde:

   ```bash
   curl http://localhost:8000/salud/viva
   curl http://localhost:8000/salud/lista
   curl -H "X-API-Key: tu-api-key" -X POST http://localhost:8000/ventas/pedidos/buscar -d '{"filtro": {}}'
   ```

### 6.3. Como servicio HTTP, sin Docker (systemd + uvicorn)

1. En el servidor: `pip install oneconnector[postgresql,mongodb,api]` (ajusta los extras) dentro de un virtualenv.
2. Pon `config/databases.yaml`, `config/clientes.yaml` y las variables
   de entorno (vía `.env` o el gestor de secretos de tu plataforma —
   ver sección 6.4) en el servidor, fuera del control de versiones.
3. Un servicio de `systemd` típico:

   ```ini
   # /etc/systemd/system/oneconnector-api.service
   [Unit]
   Description=OneConnector API
   After=network.target

   [Service]
   User=oneconnector
   WorkingDirectory=/opt/oneconnector
   EnvironmentFile=/opt/oneconnector/.env
   ExecStart=/opt/oneconnector/.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 4
   Restart=on-failure

   [Install]
   WantedBy=multi-user.target
   ```

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now oneconnector-api
   sudo systemctl status oneconnector-api
   ```

4. Pon un proxy inverso delante (nginx, Caddy, el *load balancer* de tu
   nube) para TLS/HTTPS — `uvicorn` solo no debería quedar expuesto
   directo a internet sin TLS por delante.

### 6.4. Checklist de seguridad antes de producción

- [ ] `config/clientes.yaml` tiene un cliente por cada consumidor real
      de la API, con permisos acotados a las bases/tablas/operaciones
      que de verdad necesita (nunca `"*"` por comodidad) — ver la
      sección "Seguridad" del `README.md`.
- [ ] Cada `API_KEY_*` es un valor largo y aleatorio
      (`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`),
      no una palabra fácil de adivinar.
- [ ] `campos_sensibles` está declarado para cualquier base que guarde
      contraseñas, tokens u otro dato que no deba salir en una
      respuesta ni en el log de auditoría.
- [ ] `RATE_LIMIT_POR_MINUTO` tiene un valor pensado para tu tráfico
      real, no el default de desarrollo.
- [ ] Nada de `config/databases.yaml`/`config/clientes.yaml`/`.env`
      quedó commiteado a Git (son plantillas con
      `.example` las que sí se versionan).
- [ ] El proxy inverso delante de la API fuerza HTTPS.
- [ ] Revisaste `bandit -r src/oneconnector api -ll` y
      `pip-audit -r requirements.txt` antes de la primera vez que
      desplegás, y los repetís cuando actualices dependencias.

### 6.5. Observabilidad en producción

- `/metricas` expone contadores/histogramas de Prometheus — apunta tu
  Prometheus ahí (ver `grafana/prometheus-scrape-ejemplo.yml`) e
  importa `grafana/dashboard-ejemplo.json` como punto de partida.
- Trazas distribuidas: instala el extra `api` (trae
  `opentelemetry-instrumentation-fastapi`) y configura
  `OTEL_EXPORTER_OTLP_ENDPOINT` apuntando a tu colector (Jaeger,
  Tempo, el backend de tu nube) — sin esa variable, las trazas se
  generan igual pero no se exportan a ningún lado.
- Logs: cada línea trae un `request_id` — correlaciona logs de una
  misma petición buscando por ese valor (y por el header
  `X-Request-ID` que la API devuelve en la respuesta).
- `/salud/viva` (¿el proceso está vivo?) y `/salud/lista` (¿las bases
  responden?) son los dos endpoints para el *health check* de tu
  orquestador (Kubernetes, ECS, el *load balancer*...) — apunta el
  *liveness probe* al primero y el *readiness probe* al segundo.

### 6.6. Gestión de secretos

Ninguna credencial (`PG_VENTAS_URL`, `API_KEY_*`, etc.) debería vivir
en un archivo `.env` en el propio servidor de producción si tu
plataforma ofrece algo mejor: AWS Secrets Manager / Parameter Store,
HashiCorp Vault, Google Secret Manager, o los "secrets" nativos de
Kubernetes/Docker Swarm. El código no cambia: `config.py` solo necesita
que esas variables existan como variables de entorno del proceso al
arrancar, sin importar de dónde las haya puesto tu plataforma ahí.

---

## 7. Solución de problemas comunes

**`oneconnector probar` dice `FALLA` y no sé por qué.**
Corre `oneconnector probar --base <nombre>` para ver el error completo
de esa base puntual (el resumen de `listar`/`probar` sin `--base` no
muestra el detalle). Las causas más comunes: la variable del `.env`
está vacía o mal escrita, la URL tiene un typo, o el servidor de esa
base no está corriendo / no acepta conexiones desde donde estás.

**Funciona en mi máquina pero no dentro de Docker (o al revés).**
`localhost` significa cosas distintas en cada lado: dentro de un
contenedor de Docker Compose, el host de otro servicio es su *nombre de
servicio* (`postgres`, `mongo`...), no `localhost`. Ver la sección 6.2.

**`BaseDeDatosNoRegistrada` al llamar `gestor.obtener("algo")`.**
Esa base no está en `config/databases.yaml`, o el nombre no coincide
exactamente (sensible a mayúsculas/minúsculas).

**Un error de SQLAlchemy al hacer `buscar()`/`insertar()` en una base SQL.**
Lo más común: la tabla no existe todavía (el adaptador SQL refleja
tablas existentes, no las crea — ver el paso 4.1) o un nombre de
columna no coincide con la tabla real.

**`ErrorDeAutenticacion` / `ErrorDePermiso` al llamar la API HTTP.**
401 es API key ausente o que no existe en `config/clientes.yaml`; 403
es una API key válida pero sin permiso para esa base/tabla/operación
puntual (y, a propósito, una base que ni siquiera existe también da
403 si tampoco hay permiso configurado para ella — no 404, para no
revelarle a quien no tiene acceso si una base existe o no).

**Quiero ver qué tablas/columnas soporta cada motor para qué operador de `Consulta`.**
Sección "Bases de datos soportadas" del `README.md`.

**Algo de esto no está cubierto aquí.**
El `README.md` es la referencia completa (arquitectura, cada fase del
roadmap, seguridad, observabilidad, esquemas, Saga...); esta guía es
el recorrido paso a paso, no un reemplazo de esa referencia.
