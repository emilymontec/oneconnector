<p align="center">
  <strong style="font-size: 2.2em; letter-spacing: 0.08em;">ONECONNECTOR</strong>
</p>

<p align="center">
  <strong>one python interface for SQL and NoSQL databases.</strong><br/>
  switch engines without rewriting the way your application reads and writes data
</p>

<p align="center">
  <a href="https://emilymontec.github.io/oneconnector/en/index.html">Home</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/overview.html">Overview</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/features.html">Features</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/getting-started.html">Getting Started</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/documentation.html">Documentation</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/integrations.html">Integrations</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/architecture.html">Architecture</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/community.html">Community</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/about-ocf.html">About OCF</a> ·
  <a href="https://emilymontec.github.io/oneconnector/en/license.html">License</a>
</p>

<p align="center">
<img src="https://img.shields.io/badge/python-+3.11-c6ff2e?style=flat-square">
<img src="https://img.shields.io/badge/frontend-html5/css3-0b0c0a?style=flat-square">
</p>

<p align="center">
  <strong>configure your data sources once, work with them through the same contract.</strong>
</p>

<!-- IMAGE PLACEHOLDER (hero): captura del proyecto en acción — terminal mostrando `oneconnector listar` con varias bases configuradas, o el flujo de la demo (Postgres + Mongo + Redis) usando la misma interfaz. -->

---

ONECONNECTOR is a python library for applications that use more than
one database — or may need to change engines over time. It provides
consistent CRUD methods, a shared query object, real transactions where
an engine supports them, and optional layers for validation, caching,
redaction, idempotency, auditing, and observability.

It does not hide meaningful differences between databases: unsupported
query features are reported with a clear error, and guarantees such as
batch atomicity depend on the selected adapter and engine.

| | |
|---|---|
| **Multiple engines** | SQL, document, key-value, search, wide-column, graph-ish Firebase, and in-memory adapters behind one interface. |
| **Shared query contract** | Filters, sorting, pagination, cursors, and projections — with honest capability errors when an engine can't comply. |
| **Composable features** | Caching, Pydantic validation, sensitive-field redaction, idempotency, and observability wrappers configured per database. |
| **Consistency tools** | Batch writes, `upsert()`, real single-engine transactions, and Saga orchestration across engines. |
| **Ready-to-use tools** | Installable Python package, `oneconnector`/`oc` CLI, optional FastAPI service, schema introspection, and Prometheus/OpenTelemetry hooks. |
| **Production-minded** | API keys and per-client permissions, rate limiting, audit logging, identifier validation, and security checks in CI. |

## Use OneConnector

<table>
<tr>
<td width="50%" valign="top">

<h3>I'm building a Python application</h3>

Connect one or several databases through `GestorBases`. Keep CRUD calls
consistent while each configured source uses its own adapter, driver,
and wrapper stack.

**[→ Go to Getting Started](https://emilymontec.github.io/oneconnector/en/getting-started.html)**

</td>
<td width="50%" valign="top">

<h3>I want to prototype or test</h3>

Use the in-memory adapter to exercise the same contract without
starting a database server. Its data lasts only for the process.

**[→ Try the in-memory adapter](https://emilymontec.github.io/oneconnector/en/databases.html)**

</td>
</tr>
<tr>
<td width="50%" valign="top">

<h3>I need a command-line or HTTP interface</h3>

Inspect configured connections with the `oneconnector` CLI, or run the
optional FastAPI service included in the repository.

**[→ Explore the CLI and API](https://emilymontec.github.io/oneconnector/en/cli-api.html)**

</td>
<td width="50%" valign="top">

<h3>I want to deploy it</h3>

Follow the end-to-end guide: installation, configuration, first use,
Docker Compose, systemd + uvicorn, secrets, and a production security
checklist.

**[→ Open the deploy guide](https://emilymontec.github.io/oneconnector/en/deploy.html)**

</td>
</tr>
</table>

---

## Quickstart

OneConnector requires Python 3.11 or newer. Install the package and
the optional driver extra for the database you use:

```bash
python -m pip install "oneconnector[postgresql]"
```

Add a database entry to `config/databases.yaml` and keep credentials in
`.env`:

```yaml
bases_datos:
  sales:
    tipo: postgresql
    url: ${PG_SALES_URL}
```

```dotenv
PG_SALES_URL=postgresql+psycopg2://user:password@localhost:5432/sales
```

Use the same interface for everyday operations:

```python
from oneconnector import GestorBases

manager = GestorBases()
manager.cargar_desde_config("config/databases.yaml", ".env")

try:
    sales = manager.obtener("sales")
    order_id = sales.insertar("orders", {"customer": "Ana", "total": 120})
    orders = sales.buscar("orders", {"customer": "Ana"})
    sales.actualizar("orders", {"id": order_id}, {"status": "paid"})
finally:
    manager.cerrar_todas()
```

<!-- IMAGE PLACEHOLDER (quickstart): captura del editor/terminal después de ejecutar el snippet de Quickstart — salida de `sales.buscar("orders", {"customer": "Ana"})` devolviendo el pedido insertado. -->

The table must already exist in the database. OneConnector manages
connections and data operations; it does not provision database
infrastructure. SQL adapters reflect existing tables on purpose so
schema changes always go through an explicit migration.

### Try it without a database

`AdaptadorMemoria` is included and needs no server, URL, or credentials:

```python
from oneconnector import GestorBases
from oneconnector.adapters.memoria_adapter import AdaptadorMemoria

manager = GestorBases()
manager.registrar("local", AdaptadorMemoria())

local = manager.obtener("local")
local.insertar("notes", {"text": "First test"})
print(local.buscar("notes"))
manager.cerrar_todas()
```

The in-memory adapter supports the shared query contract and real
single-process transactions. Its contents disappear when the process
ends; use SQLite or another persistent engine when data must be kept.

---

## Supported databases

Install only the optional driver extras you need. `memoria` is included
in the base package.

| Configuration type | Database | Install extra |
|---|---|---|
| `postgresql` | PostgreSQL | `postgresql` |
| `mysql` | MySQL / MariaDB | `mysql` |
| `sqlite` | SQLite | `sqlite` |
| `mssql`, `oracle` | SQL Server / Oracle via SQLAlchemy | SQLAlchemy-compatible driver |
| `mongodb` | MongoDB | `mongodb` |
| `firebase` | Firestore | `firebase` |
| `redis` | Redis | `redis` |
| `dynamodb` | Amazon DynamoDB | `dynamodb` |
| `elasticsearch`, `opensearch` | Elasticsearch / OpenSearch | `elasticsearch` |
| `cassandra` | Apache Cassandra | `cassandra` |
| `memoria` | In-process Python dictionaries | Included |

Install multiple engines with one command:

```bash
python -m pip install "oneconnector[postgresql,mongodb,redis]"
```

Additional extras:

```bash
python -m pip install "oneconnector[api]"          # FastAPI service dependencies
python -m pip install "oneconnector[migraciones]"  # Alembic migrations
python -m pip install "oneconnector[todos]"        # all engines, API, and migrations
```

Some engines require resources to be created before connecting. For
example, DynamoDB tables use `id` as the partition key; Cassandra
keyspaces and Elasticsearch indexes are also managed outside the
adapter. See [`config/databases.example.yaml`](config/databases.example.yaml)
for a complete configuration reference and [`.env.example`](.env.example)
for environment-variable names.

---

## Query across engines

A plain dictionary means equality filters. Use `Consulta` for richer
queries:

```python
from oneconnector.consulta import Consulta

query = (
    Consulta()
    .mayor_que("total", 50)
    .ordenar("total", "desc")
    .paginar(limite=20)
    .seleccionar("id", "total", "status")
)

orders = manager.obtener("sales").buscar("orders", query)
```

The query object supports equality, inequality, greater/less-than,
membership, contains, ordering, pagination, cursors, and projections.
Support varies by engine. When an adapter cannot honor a requested
operator, it raises a clear error rather than silently changing the
query.

`buscar()` returns at most 100 records by default. Set an explicit
limit, or use `Consulta().todos()` when you intentionally need all
matching records. For incremental processing, use `iterar()`:

```python
for order in manager.obtener("sales").iterar("orders", tamano_lote=500):
    process(order)
```

<!-- IMAGE PLACEHOLDER (queries): captura de una consulta con `Consulta` (filtro + orden + paginación) ejecutada contra dos motores distintos y devolviendo la misma forma de resultado. -->

### Batch writes and transactions

Use `insertar_muchos()`, `actualizar_muchos()`, and `upsert()` for
common write patterns:

```python
sales = manager.obtener("sales")

ids = sales.insertar_muchos("orders", [
    {"customer": "Ana", "total": 120},
    {"customer": "Luis", "total": 80},
])

sales.actualizar_muchos("orders", [
    ({"id": ids[0]}, {"status": "paid"}),
    ({"id": ids[1]}, {"status": "pending"}),
])

sales.upsert("orders", {"id": ids[0]}, {"status": "shipped"})
```

Batch atomicity is engine-specific. SQL, in-memory, and some other
adapters can provide atomic batches; others use bulk or sequential
operations with different guarantees. Check the adapter behavior before
relying on rollback across multiple records.

### Real transactions vs. Saga

| Need | Tool | Guarantee |
|---|---|---|
| Several operations on the **same engine** | `with gestor.transaccion("sales") as tx:` | Real database rollback; nothing is half-written. |
| Sequence of operations **across engines** | `Saga` + `Paso` | Compensating actions in reverse order; not atomic, but no silently orphaned data. |

```python
with manager.transaccion("sales") as tx:
    tx.actualizar("accounts", {"id": origin}, {"balance": origin_balance - amount})
    tx.actualizar("accounts", {"id": target}, {"balance": target_balance + amount})
```

```python
from oneconnector import Paso, Saga

saga = Saga()
saga.agregar(Paso(
    nombre="create_order",
    accion=lambda: manager.obtener("sales").insertar("orders", {"status": "pending"}),
    compensacion=lambda order_id: manager.obtener("sales").eliminar("orders", {"id": order_id}),
    reintentos=2,
    tiempo_max_segundos=5.0,
))
saga.agregar(Paso(
    nombre="log_event",
    accion=lambda: manager.obtener("logs").insertar("events", {"type": "order_created"}),
    compensacion=lambda event_id: manager.obtener("logs").eliminar("events", {"id": event_id}),
))

results = saga.ejecutar()  # raises ErrorDeSaga and undoes completed steps on failure
```

`gestor.transaccion()` is available only where the adapter supports real
transactions. Each Saga step can have its own retry count, backoff, and
total time budget.

---

## Optional capabilities

The factory can wrap an adapter with features configured per database:

| Capability | What it provides |
|---|---|
| **Redis cache** | TTL-based caching for repeated reads; writes invalidate cached table results. |
| **Pydantic schemas** | Validate insert and update data before it reaches the database. |
| **Sensitive-field redaction** | Mask selected fields in returned records and audit output — including inside transactions. |
| **Idempotency** | Reuse a prior write result when a caller retries with the same idempotency key. |
| **Observability** | Prometheus metrics and OpenTelemetry tracing around adapter operations. |
| **Retries** | Automatic retry policies for transient failures on supported adapters. |

<!-- IMAGE PLACEHOLDER (capabilities): captura del dashboard de Grafana de ejemplo (`grafana/dashboard-ejemplo.json`) con métricas de operaciones, latencia y errores por base. -->

### Schemas, validation, and migrations

Define a Pydantic model per table or collection and point to it from
`config/databases.yaml` (`pedidos: "myapp.schemas:Pedido"`). Data is
validated before `insertar()` / `actualizar()` touches the database, and
errors name the offending field. `comparar_esquema_sql()` reports
differences between a model and the real table; Alembic is integrated
under `migrations/`; `oneconnector generar-esquema` introspects an
existing SQL table into a Pydantic model.

See [`config/databases.example.yaml`](config/databases.example.yaml)
for configuration examples and [`.env.example`](.env.example) for
environment-variable names. Never commit real credentials.

---

## CLI and HTTP API

### Command line

The package provides `oneconnector` and the short alias `oc`:

```bash
oneconnector listar
oneconnector probar --base sales
oneconnector consultar sales orders --limite 5 --formato json
oneconnector generar-esquema --base sales --tabla orders
oneconnector --version
```

By default, commands read `config/databases.yaml` and `.env`. Override
them with `--config` and `--env`.

### HTTP API

The repository includes an optional FastAPI service. From a checkout,
install the API extra, configure databases and API clients, then start
the server:

```bash
python -m pip install -e ".[api]"
uvicorn api.main:app --reload --port 8000
```

<!-- IMAGE PLACEHOLDER (HTTP API): captura de Swagger UI (`/docs`) o de `curl` contra `/salud/lista` y `/ventas/pedidos/buscar` con `X-API-Key`. -->

The service exposes database search and write operations, plus:

| Endpoint | Purpose |
|---|---|
| `/salud/viva` | Liveness — is the process alive? |
| `/salud/lista` | Readiness — are the configured databases responding? |
| `/metricas` | Prometheus metrics: operations, latency, errors per database |

Data routes require an `X-API-Key` and can be restricted by database,
table, and operation. Start with
[`config/clientes.example.yaml`](config/clientes.example.yaml) and
replace the example keys before exposing the service. Each response
also carries a request ID for correlating logs.

---

## How it works

```text
Your application
       │
       ▼
   GestorBases ─── configured database name
       │
       ├── SQL adapter ───────── SQLAlchemy engines
       ├── Mongo adapter ─────── MongoDB
       ├── Redis adapter ─────── Redis
       ├── DynamoDB adapter ──── Amazon DynamoDB
       ├── Search adapter ────── Elasticsearch / OpenSearch
       ├── Cassandra adapter ─── Apache Cassandra
       ├── Firebase adapter ──── Firestore
       └── Memory adapter ────── in-process testing and prototypes
       │
       ▼
  Optional wrappers (per database)
   cache · schema validation · redaction · idempotency · observability
```

`GestorBases` loads configuration and returns the adapter registered
under a name such as `"sales"` or `"events"`. Optional wrappers add
features without changing the CRUD calls used by the application, so
switching engines or turning on caching/validation does not rewrite
callsites.

**Memory is not a stub.** The in-memory adapter is a first-class
adapter that passes the shared contract suite, supports `Consulta`
operators, and provides real single-process transactions.

---

## Security and operations

- Keep `.env`, Firebase credentials, and production configuration out
  of version control. Use your deployment platform's secret manager.
- The HTTP API uses API-key authentication and per-client permissions;
  duplicate API keys across clients are rejected at load time.
- SQL and Cassandra table/column identifiers are validated; filter
  values are passed through the database driver's parameter mechanisms.
- Sensitive fields configured per database are redacted from responses
  and audit output, including inside transactions.
- Audit logging records who wrote or deleted what, and when.
- API rate limiting is process-local, not shared across multiple
  workers or replicas.
- `bandit` and `pip-audit` run in CI; database connections should use
  least-privilege accounts and encrypted transport where supported.
- A base you lack permission for returns 403 rather than 404 so the API
  does not reveal whether it exists.

---

## Development

```bash
git clone https://github.com/emilymontec/oneconnector.git
cd oneconnector
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Run unit tests and quality checks:

```bash
pytest tests --ignore=tests/integracion
ruff check src tests api scripts migrations benchmarks
ruff format --check src tests api scripts migrations benchmarks
mypy src/oneconnector
```

Integration tests use real databases in containers and require Docker:

```bash
pytest tests/integracion -m integracion -v
```

GitHub Actions runs lint, type checks, security analysis, unit tests,
and integration tests. The coverage job combines unit and integration
data before enforcing the configured minimum (80%). A `Makefile` also
provides shortcuts: `make test` and `make lint`.

A new engine only needs one adapter file that passes the shared
contract suite (`tests/contrato_adaptador.py`).

## License and attribution

OneConnector is released under the [Apache License 2.0](LICENSE).
See the [License page](https://emilymontec.github.io/oneconnector/en/license.html)
for a summary of the terms and conditions of use.

**Part of One Common Foundation (OCF)** — a collaborative community
ecosystem exploring technology, science and intelligence through
human-AI collaboration. OneConnector is an independent project within
that ecosystem; see [About OCF](https://emilymontec.github.io/oneconnector/en/about-ocf.html).

## Links

- [Website](https://emilymontec.github.io/oneconnector/en/index.html)
- [Releases](https://github.com/emilymontec/oneconnector/releases)
- [Issues and feature requests](https://github.com/emilymontec/oneconnector/issues)

---

<p align="center">
  <strong>one contract<br> multiple database engines</strong>
</p>
