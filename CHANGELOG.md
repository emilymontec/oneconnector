# Changelog

Todos los cambios notables de este proyecto se documentan en este
archivo. El formato sigue, a grandes rasgos,
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/), y el
versionado sigue [SemVer](https://semver.org/lang/es/): `MAJOR.MINOR.PATCH`.

> Las versiones anteriores a la `1.0.0` se reconstruyen a partir del
> roadmap del proyecto, agrupando los cambios por fase para que el
> historial sea legible; no corresponden a tags publicados en su momento.

## Fase 10 — descartada

La Fase 10 del roadmap ("portafolio y difusión": diagrama Mermaid,
video de demo, artículo técnico narrativo, ADRs separados, badges,
sección de limitaciones) se armó en un primer intento y luego se
descartó por completo: este es un proyecto serio/formal, no un
portafolio para reclutadores. Nada de esa fase quedó en el
repositorio (ver `roadmap.md` para el detalle de qué se quitó).

## [1.0.2] - Fase 11: rectificación completa (seguridad y bugs reales)

Revisión end-to-end de todo el proyecto, módulo por módulo, buscando
errores reales más allá de lo que lint/tipos detectan. Se encontraron
y corrigieron 7 problemas concretos, cada uno con una prueba nueva que
lo fija:

### Seguridad

- **Inyección CQL en `cassandra_adapter.py`**: a diferencia de
  `sql_adapter.py` (que desde la Fase 4 valida nombres de tabla/columna
  con `validar_identificador()` antes de interpolarlos en SQL), el
  adaptador de Cassandra (Fase 8) nunca tuvo esa misma validación,
  pese a armar CQL de la misma forma (por interpolación de texto). Se
  movió el validador a `consulta.py` (compartido) y se aplicó en los 7
  puntos de `cassandra_adapter.py` que arman CQL.
- **Dependencias con CVEs vigentes**, detectadas con `pip-audit`
  corriendo contra `requirements.txt`/`requirements-dev.txt` (no
  contra el entorno completo, que mezcla paquetes irrelevantes):
  `pymongo` 4.10.1→4.18.3, `python-dotenv` 1.0.1→1.2.2,
  `opentelemetry-api`/`sdk`/`exporter-otlp-proto-http` 1.29.0→1.46.2,
  `opentelemetry-instrumentation-fastapi` 0.50b0→0.67b2, `fastapi`
  0.115.6→0.168.3 (arrastra `starlette` a 1.10.0, con varios CVEs
  corregidos), `pytest` 8.3.3→9.0.3, `mkdocs-material` 9.5.49→9.7.7 y
  `pymdown-extensions` 10.21.3→11.0.1 (dev). Cada bump se probó
  (import, pruebas, `mypy`, build del paquete, build de los docs)
  antes de fijarlo.
- Se quitó `mongomock` de `requirements.txt`: estaba pineado pero
  nunca se usaba en ningún lado del código — superficie de ataque sin
  ningún beneficio.
- Los bumps de arriba se habían aplicado en `requirements.txt` pero no
  en `pyproject.toml` — que es lo que de verdad instala
  `pip install oneconnector[...]`. Los extras `mongodb` y `api`, y las
  dependencias base (`python-dotenv`, `opentelemetry-api`/`sdk`),
  seguían apuntando a las versiones viejas con CVEs. Ya quedaron
  sincronizados.
- **`ControlAcceso` no detectaba `api_key` duplicadas entre clientes
  distintos**: con un diccionario armado por comprensión, el segundo
  cliente pisaba al primero en silencio — alguien se autenticaría como
  el cliente equivocado, con los permisos equivocados, sin ningún
  aviso. Ahora `ErrorDeConfiguracion` apenas se detecta.

### Bugs

- **`AdaptadorConRedaccion.transaccion()` se saltaba la redacción por
  completo dentro de una transacción**: a diferencia de
  caché/esquema/idempotencia (que delegan la transacción al adaptador
  real por razones propias de cada una, documentadas en su código), la
  redacción de campos sensibles no tiene ninguna relación con
  commit/rollback — no había ninguna razón para que `tx.buscar()`
  dentro de un `with gestor.transaccion()` devolviera contraseñas y
  tokens en claro cuando `buscar()` fuera de la transacción sí los
  oculta. Se agregó un envoltorio (`_TransaccionConRedaccion`) para
  que la transacción también redacte.
- **`AdaptadorConIdempotencia.upsert()` perdía el tipo `ResultadoUpsert`
  en un reintento** cuando el almacén serializa de verdad (como
  `CacheRedis`, a diferencia del doble usado en las pruebas
  anteriores, que guardaba el objeto Python tal cual): `json.dumps(...,
  default=str)` convertía el `ResultadoUpsert` a su `repr()` como
  texto, y `json.loads()` lo devolvía como ese texto plano en vez de
  reconstruir el objeto — cualquier código que accediera a
  `.operacion` en el resultado de un reintento reventaba con
  `AttributeError`. Se agregaron `serializar`/`deserializar` opcionales
  a `_con_clave()` para este caso.
- **Validación de entrada faltante en `PUT /{base}/{coleccion}/lote`**:
  `actualizaciones: list[list[dict]]` no exigía que cada entrada
  tuviera exactamente 2 elementos (`[filtro, datos]`); una entrada con
  1 o 3 elementos pasaba la validación de Pydantic y reventaba más
  abajo con `IndexError` sin capturar (500 genérico) en vez de un 422
  claro. Se agregó un `field_validator`.
- Comentario desactualizado en `saga.py`: decía que `accion` "recibe
  los resultados de los pasos anteriores", pero `paso.accion()` se
  llama sin argumentos (y así es como lo usa el propio ejemplo del
  módulo) — alguien podría haber escrito una acción esperando un
  argumento que nunca llega, y fallaría con `TypeError`. Corregido el
  comentario y el tipo (`Callable[[], Any]`).
- `api/main.py` migrado de `@app.on_event("startup"/"shutdown")`
  (deprecado desde la versión de FastAPI a la que se subió en esta
  misma revisión) al patrón `lifespan` moderno.

### Agregado

- `GUIA.md`: guía paso a paso de instalación, configuración, primer
  uso y despliegue en producción (Docker Compose, systemd + uvicorn,
  checklist de seguridad, observabilidad, gestión de secretos,
  solución de problemas comunes) — distinta del `README.md`, que sigue
  siendo la referencia de cada pieza.
- `tests/test_api.py`: `api/main.py` no tenía ninguna prueba propia
  hasta ahora (las de `tests/integracion/` prueban los adaptadores, no
  la capa HTTP). Cubre autenticación, autorización, los cuatro casos
  de "base no encontrada" vs. "sin permiso" (que no es lo mismo, y el
  código los distingue a propósito — ver los tests), CRUD básico con
  `tipo: memoria`, y el caso de validación de `actualizar_muchos` de
  arriba.
- Pruebas nuevas para cada uno de los bugs de esta entrada
  (`test_auth.py`, `test_redaccion.py`, `test_idempotencia.py`).

## [1.0.1] - Correcciones de calidad tras el cierre de la Fase 9

### Corregido

- **CI**: el job de pruebas unitarias exigía 80% de cobertura por sí
  solo (heredado implícitamente de `fail_under` en `pyproject.toml`,
  aunque no se pasara `--cov-fail-under` en el comando), algo
  imposible de alcanzar sin las pruebas de integración, ya que varios
  adaptadores (Mongo, Redis, Firebase, DynamoDB, Elasticsearch,
  Cassandra) casi no se ejercitan sin una base real. Ahora
  `pruebas_unitarias` y `pruebas_integracion` solo reportan cobertura
  (con `--cov-fail-under=0`), y un job nuevo, `cobertura`, combina
  ambos reportes (`coverage combine`) y exige el 80% una sola vez,
  sobre el total.
- **`ruff check`/`ruff format`**: 21 errores de lint y 24 archivos sin
  formatear, preexistentes en el código entregado para la Fase 9
  (variables sin usar, `with`/`if` anidados que el linter prefiere
  combinados, un `try`/`except`/`pass` reescrito como
  `contextlib.suppress`). Se agregó además un `per-file-ignores` para
  `B008` en `api/main.py`: `Depends(...)` como valor por defecto es el
  patrón correcto de FastAPI, no el antipatrón genérico que esa regla
  busca.
- **`mypy`**: fallaba por completo por un error de sintaxis en
  `deprecated` (dependencia transitiva de OpenTelemetry que usa
  sintaxis de Python 3.12); se excluyó con un override de
  `follow_imports = "skip"`. Eso destapó errores reales en el código
  propio, ya corregidos:
  - Los adaptadores de memoria, DynamoDB y Cassandra (Fase 8) no
    tenían el `assert consulta.ordenar_por is not None # garantizado
    por _validar_cursor` que sí tenían SQL/Mongo/Redis antes de usar
    `consulta.ordenar_por.campo` en la paginación por cursor. No era
    explotable en producción (`_validar_cursor()` ya lo garantiza en
    tiempo de ejecución), pero sí inconsistente entre adaptadores.
  - Esos mismos tres adaptadores podían reventar con `TypeError` al
    ordenar en memoria una tabla/colección con valores `None` en el
    campo de orden mezclados con valores reales. Se agregó un helper
    compartido, `clave_ordenamiento()` en `consulta.py`, que deja los
    `None` siempre al final (o al principio, según la dirección) sin
    compararlos contra nada.
  - `AdaptadorElasticsearch` armaba `basic_auth=(usuario, clave)`
    aunque `clave` fuera `None` con solo chequear `if usuario`; ahora
    exige ambos.
  - Un par de anotaciones de tipo faltantes en `esquema.py`, y un
    chequeo de tipo más estricto en `dynamodb_adapter.py` para el
    exponente de `Decimal` (que la librería estándar tipa como `int`
    o un literal especial de NaN/infinito).
- Un `import` roto (`tests/test_adaptador_memoria.py` importaba
  `contrato_adaptador` como módulo suelto en vez de `tests.contrato_adaptador`)
  que hacía fallar la *colección* de pruebas de `pytest` por completo.
- Una aserción desactualizada en `tests/test_cache.py` (esperaba que
  `AdaptadorConCache` envolviera directo a `AdaptadorSQL`, sin contar
  con que la Fase 7 ya envuelve *todo* adaptador primero en
  `AdaptadorConObservabilidad`).
- Un test de `tests/test_factory.py` que probaba "tipo no soportado"
  con `tipo: cassandra` — tipo que la Fase 8 sí soporta desde hace
  rato, así que en realidad probaba otra cosa (configuración
  incompleta, no tipo inexistente).
- `logging.basicConfig()` en `configurar_logging()` no hacía nada
  cuando el logger raíz ya tenía un handler (por ejemplo, el que
  agrega `pytest` para capturar logs), así que el formato con
  `request_id` quedaba sin aplicar; se agregó `force=True`.

Con esto, `ruff check`, `ruff format --check`, `mypy src/oneconnector`
y las 170 pruebas unitarias quedan en verde de forma reproducible.

## [1.0.0] - Fase 9 — cierre del núcleo del proyecto

### Cambiado

- **Cambio de nombre del proyecto a "OneConnector"** (antes "Conector
  Universal de Bases de Datos" / paquete `universal-db-connector`).
  Esto afecta, de forma coherente en todo el repositorio:
  - el paquete de Python: `universal_db` → `oneconnector`;
  - el nombre de distribución en PyPI: `universal-db-connector` → `oneconnector`;
  - el comando de línea de comandos: `udb` → `oneconnector` (con `oc` como alias corto nuevo);
  - los nombres de las métricas Prometheus: `udb_operaciones_total` → `oneconnector_operaciones_total` (e igual para `_latencia_segundos` y `_errores_total`);
  - los prefijos de claves en Redis (caché e idempotencia): `udb:cache:` → `oneconnector:cache:`, `udb:idemp:` → `oneconnector:idemp:`;
  - el nombre de los *spans* de trazas: `udb.<operacion>` → `oneconnector.<operacion>`;
  - el título de la API HTTP y del dashboard de Grafana.
  - La API pública de Python (`GestorBases`, `FabricaAdaptadores`,
    `Consulta`, los adaptadores, etc.) **no cambió**: solo cambia desde
    dónde se importa (`from oneconnector import ...` en vez de
    `from universal_db import ...`).

### Agregado (Fase 9 del roadmap: experiencia de desarrollo)

- CLI `oneconnector` (alias `oc`) instalable con el paquete: `oneconnector listar`,
  `oneconnector probar`, `oneconnector consultar`, `oneconnector generar-esquema`.
- `pyproject.toml` listo para publicarse en PyPI como `oneconnector`,
  con extras por motor (`[postgresql]`, `[mongodb]`, `[todos]`, etc.) y
  un extra `[docs]` para construir la documentación en local.
- Flujo de publicación automática a PyPI (`.github/workflows/publish.yml`)
  disparado por tags `vX.Y.Z`, usando *trusted publishing* (sin tokens
  guardados en el repositorio).
- Documentación con MkDocs (`mkdocs.yml`, `docs/index.md` y páginas
  nuevas), publicada en GitHub Pages en cada push a `main`
  (`.github/workflows/docs.yml`).
- Demo ejecutable con un solo comando (`examples/demo/ejecutar_demo.sh`,
  también disponible como `make demo`): levanta Postgres (pedidos),
  Mongo (eventos) y Redis (carrito) con Docker Compose y corre un
  flujo real de `insertar`/`buscar` contra las tres bases con la misma
  interfaz de OneConnector.
- `Makefile` con atajos (`make demo`, `make docs`, `make test`, `make lint`).
- Este `CHANGELOG.md`.

## [0.9.0] - Fase 8 — nuevos adaptadores

### Agregado

- Adaptadores para DynamoDB, Elasticsearch/OpenSearch, Cassandra, y un
  adaptador en memoria oficial (antes solo existía como doble falso
  para pruebas).
- Suite de pruebas de contrato (`tests/contrato_adaptador.py`): un
  conjunto único de pruebas que cualquier adaptador debe pasar, con
  salto automático de las pruebas de capacidades no soportadas.
- Guía paso a paso y plantilla para escribir un adaptador nuevo
  (`docs/nuevo_adaptador.md`, `docs/plantilla_adaptador.py`).
- `py.typed` para autocompletado en editores.

## [0.8.0] - Fase 7 — observabilidad

### Agregado

- Métricas Prometheus (`/metricas`): operaciones por segundo, latencia
  y errores por base.
- Dashboard de ejemplo en Grafana (`grafana/dashboard-ejemplo.json`).
- Trazas distribuidas con OpenTelemetry.
- `request_id` en cada línea de log, propagado a través de la API.
- `/salud/viva` y `/salud/lista` (liveness/readiness) separados.

## [0.7.0] - Fase 6 — esquemas, validación y migraciones

### Agregado

- Esquemas por tabla/colección con Pydantic (`AdaptadorConEsquema`),
  validados antes de `insertar`/`actualizar`.
- `comparar_esquema_sql()` para detectar diferencias entre el modelo y
  la tabla real.
- Integración con Alembic para versionar esquemas SQL (`migrations/`).
- Comando de introspección: genera un modelo de Pydantic a partir de
  una tabla existente (`scripts/generar_esquema.py`).

## [0.6.0] - Fase 5 — operadores de escritura y consistencia

### Agregado

- `insertar_muchos()` / `actualizar_muchos()` en lote.
- `upsert()` genérico (nativo en Mongo).
- Transacciones reales dentro de un mismo motor SQL y en el adaptador
  en memoria (`gestor.transaccion()`).
- Orquestador Saga mejorado: reintentos por paso y tiempo máximo de ejecución.
- Idempotencia opcional en operaciones de escritura
  (`AdaptadorConIdempotencia`), respaldada en Redis.

## [0.5.0] - Fase 4 — seguridad

### Agregado

- Autenticación por API key y permisos por cliente (qué bases/tablas/operaciones puede usar).
- Validación de nombres de tabla y columna en el adaptador SQL (anti-inyección).
- Límite de peticiones por cliente (rate limiting).
- Redacción de campos sensibles en respuestas y logs.
- Auditoría de operaciones de escritura y eliminación (quién, qué, cuándo).
- `bandit` y `pip-audit` integrados en CI.

## [0.4.0] - Fase 3 — paginación y rendimiento

### Agregado

- Tope por defecto en `buscar()` si no se pide `limite`.
- Paginación por cursor.
- Generador `iterar()` para procesar grandes volúmenes sin cargarlos en memoria.
- Caché opcional con Redis para consultas repetidas.
- Benchmark de tiempos de respuesta por adaptador.

## [0.3.0] - Fase 2 — contrato de consultas unificado

### Agregado

- Objeto `Consulta` que reemplaza al diccionario simple de filtro, con
  operadores (`igual`, `distinto`, `mayor_que`, `menor_que`, `en_lista`,
  `contiene`), `ordenar_por`, `limite`/`desde` y proyección de campos.
- Pruebas que comparan los resultados de la misma consulta entre
  Postgres y Mongo.

## [0.2.0] - Fase 1 — pruebas de integración y calidad

### Agregado

- Pruebas de integración contra bases reales con `testcontainers`
  (Postgres, MongoDB, Redis efímeros).
- Job de CI separado para pruebas de integración.
- Cobertura de código con `pytest-cov` (mínimo 80%).
- `ruff` y `mypy` en el pipeline de CI, con pre-commit hooks.

## [0.1.0] - Estado inicial

### Agregado

- Adaptadores para PostgreSQL/MySQL/SQLite (vía SQLAlchemy), MongoDB y Firebase.
- `GestorBases`: gestor central de conexiones, con configuración en YAML + `.env`.
- Reintentos automáticos en Mongo y Firebase.
- Patrón Saga para operaciones que tocan varias bases.
- Servicio HTTP con FastAPI (sin autenticación todavía).
- Pruebas unitarias con adaptadores falsos.
- CI con GitHub Actions y Docker Compose.

[1.0.2]: https://github.com/emilymontec/oneconnector/releases/tag/v1.0.2
[1.0.1]: https://github.com/emilymontec/oneconnector/releases/tag/v1.0.1
[1.0.0]: https://github.com/emilymontec/oneconnector/releases/tag/v1.0.0
