"""
Adaptador para Apache Cassandra, vía `cassandra-driver` (Fase 8). Pensado
para el caso que menciona el roadmap: "datos masivos de escritura" —
Cassandra está diseñada para escribir rápido y a gran escala, a costa
de ofrecer MUCHO menos que SQL/Mongo del lado de las consultas
arbitrarias; este adaptador refleja esa realidad en vez de esconderla.

Convención de `id`: cada tabla usa `"id"` (tipo `text`) como PRIMARY
KEY. El adaptador NO crea tablas ni keyspaces — eso es DDL de
Cassandra, fuera de su alcance (créalas tú con el esquema que
corresponda a tus patrones de acceso, como recomienda Cassandra).

Lo que CQL no permite, y cómo se compensa:
  - `distinto` NO está soportado: CQL no admite la relación `!=` en
    una cláusula `WHERE`; el contrato lo omite en vez de enviar una
    consulta que el servidor rechaza.
  - `contiene` NO está soportado: CQL no tiene búsqueda de subcadena
    genérica (`CONTAINS` en CQL es solo para columnas de tipo colección
    — listas/sets/maps —, no para texto libre). Si necesitas búsqueda
    de texto completo, usa el adaptador de Elasticsearch.
  - Filtrar por una columna que no es la clave de partición/clustering
    exige `ALLOW FILTERING` en CQL — Cassandra lo permite, pero
    literalmente significa "recorre más de lo que te gustaría": sin un
    índice secundario o una tabla modelada para ese acceso, cada
    `buscar()` con un filtro así es, en la práctica, un escaneo. Se usa
    igual (es lo que hace que el conector funcione de forma genérica),
    documentado para que no sea una sorpresa en producción.
  - `UPDATE`/`DELETE` de CQL exigen la PRIMARY KEY completa en el
    `WHERE` (no se puede, a diferencia de SQL, actualizar/borrar por
    cualquier columna directamente): `actualizar()`/`eliminar()` primero
    hacen un `buscar()` para encontrar los `id` que cumplen el filtro, y
    después una sentencia por cada `id` encontrado.
  - `ordenar_por` se aplica del lado del CLIENTE (CQL solo ordena por
    columnas de *clustering*, que este adaptador no asume) — mismo
    patrón honesto que `redis_adapter.py`/`dynamodb_adapter.py`.

`insertar()` usa `INSERT ... IF NOT EXISTS` (una transacción ligera,
LWT) para no pisar en silencio un `id` que ya existe — tiene un costo
de rendimiento real (usa Paxos por debajo), aceptable para una
inserción individual.

`insertar_muchos()`/`actualizar_muchos()` usan un `BatchStatement`
LOGGED: Cassandra garantiza que, eventualmente, TODAS las sentencias
del batch se aplican o NINGUNA (ni siquiera si el coordinador se cae a
mitad de camino) — pero esto es una garantía de "todo se aplica
tarde o temprano", no de aislamiento tipo SQL (otro cliente podría leer
un estado a medias mientras el batch todavía se está aplicando), y
DataStax recomienda explícitamente NO usar batches grandes que crucen
muchas particiones (sobrecargan al nodo coordinador) — por eso hay un
tope bajo (`_MAX_OPERACIONES_BATCH`). Además, un batch con `INSERT`
normales (sin `IF NOT EXISTS`, que tiene restricciones serias dentro de
un batch con varias particiones) NO detecta `id` duplicados como sí lo
hace `insertar()` individual — limitación real de Cassandra, no un
descuido del adaptador.

Seguridad: CQL, igual que SQL, no permite parametrizar identificadores
(nombres de tabla/columna) — solo valores. Por eso cada método valida
`tabla_o_coleccion` y cada nombre de columna con
`validar_identificador()` (`consulta.py`, compartido con
`sql_adapter.py`) ANTES de interpolarlos en el CQL; de ahí los
comentarios `# nosec B608` en cada sentencia armada con f-string más
abajo — bandit no puede ver esa validación previa, así que marca el
patrón igual, pero ya está mitigado.
"""

from __future__ import annotations

import uuid
from typing import Any

from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster
from cassandra.query import BatchStatement, BatchType

from ..base_adapter import AdaptadorBase
from ..consulta import Condicion, Consulta, FiltroCompatible, Operador, clave_ordenamiento
from ..consulta import validar_identificador as _validar_identificador
from ..exceptions import ErrorDeConexion, ErrorDeConsulta

# Tope recomendado por DataStax para no sobrecargar al coordinador con un
# batch LOGGED que cruza varias particiones (no es un límite duro de
# Cassandra, es una guía de buenas prácticas que este adaptador adopta).
_MAX_OPERACIONES_BATCH = 50

_OPERADOR_CQL = {
    Operador.IGUAL: "=",
    Operador.MAYOR_QUE: ">",
    Operador.MENOR_QUE: "<",
}


class AdaptadorCassandra(AdaptadorBase):
    OPERADORES_SOPORTADOS = frozenset(
        {Operador.IGUAL, Operador.MAYOR_QUE, Operador.MENOR_QUE, Operador.EN_LISTA}
    )
    # CONTIENE no está en la lista a propósito: ver el docstring del módulo.
    SOPORTA_CURSOR = True  # del lado del cliente

    def __init__(
        self,
        puntos_contacto: list[str],
        keyspace: str,
        puerto: int = 9042,
        usuario: str | None = None,
        clave: str | None = None,
    ):
        try:
            auth_provider = PlainTextAuthProvider(username=usuario, password=clave) if usuario else None
            self._cluster = Cluster(puntos_contacto, port=puerto, auth_provider=auth_provider)
            self._sesion = self._cluster.connect(keyspace)
        except Exception as error:
            raise ErrorDeConexion(f"No se pudo conectar a Cassandra: {error}") from error

        self.keyspace = keyspace

    @staticmethod
    def _condicion_cql(condicion: Condicion, valores: list[Any]) -> str:
        campo = _validar_identificador(condicion.campo, "nombre de columna")
        if condicion.operador is Operador.EN_LISTA:
            marcadores = ", ".join(["%s"] * len(condicion.valor))
            valores.extend(condicion.valor)
            return f'"{campo}" IN ({marcadores})'
        valores.append(condicion.valor)
        return f'"{campo}" {_OPERADOR_CQL[condicion.operador]} %s'

    def _where(self, consulta: Consulta) -> tuple[str, list[Any]]:
        if not consulta.condiciones:
            return "", []
        valores: list[Any] = []
        partes = [self._condicion_cql(c, valores) for c in consulta.condiciones]
        return "WHERE " + " AND ".join(partes), valores

    def buscar(self, tabla_o_coleccion: str, filtro: FiltroCompatible = None) -> list[dict[str, Any]]:
        tabla_o_coleccion = _validar_identificador(tabla_o_coleccion, "nombre de tabla")
        consulta = self._normalizar(filtro)
        clausula_where, valores = self._where(consulta)

        if consulta.proyeccion:
            campos = {_validar_identificador(campo, "nombre de columna") for campo in consulta.proyeccion} | {
                "id"
            }
            columnas = ", ".join(f'"{campo}"' for campo in campos)
        else:
            columnas = "*"

        cql = f'SELECT {columnas} FROM "{tabla_o_coleccion}" {clausula_where}'.strip()  # nosec B608
        if clausula_where:
            # Filtrar por una columna que no es la clave de partición/clustering
            # exige esto en CQL (ver docstring del módulo: implica recorrido).
            cql += " ALLOW FILTERING"

        filas = self._sesion.execute(cql, valores)
        registros = [dict(fila._asdict()) for fila in filas]

        if consulta.ordenar_por:
            campo = consulta.ordenar_por.campo
            registros.sort(
                key=lambda r: clave_ordenamiento(r, campo), reverse=(consulta.ordenar_por.direccion == "desc")
            )

        if consulta.cursor is not None:
            assert consulta.ordenar_por is not None  # garantizado por _validar_cursor
            campo = consulta.ordenar_por.campo
            if consulta.ordenar_por.direccion == "desc":
                registros = [r for r in registros if r.get(campo) < consulta.cursor]
            else:
                registros = [r for r in registros if r.get(campo) > consulta.cursor]
        elif consulta.desde:
            registros = registros[consulta.desde :]

        limite = self._limite_efectivo(consulta)
        if limite is not None:
            registros = registros[:limite]

        return registros

    def insertar(self, tabla_o_coleccion: str, datos: dict[str, Any]) -> Any:
        tabla_o_coleccion = _validar_identificador(tabla_o_coleccion, "nombre de tabla")
        registro = dict(datos)
        registro.setdefault("id", str(uuid.uuid4()))
        columnas = list(registro.keys())
        marcadores = ", ".join(["%s"] * len(columnas))
        nombres_columnas = ", ".join(f'"{_validar_identificador(c, "nombre de columna")}"' for c in columnas)
        cql = f'INSERT INTO "{tabla_o_coleccion}" ({nombres_columnas}) VALUES ({marcadores}) IF NOT EXISTS'  # nosec B608
        resultado = self._sesion.execute(cql, list(registro.values()))
        fila = resultado.one()
        if fila is not None and not fila.applied:
            raise ErrorDeConsulta(f"Ya existe un registro con id={registro['id']!r} en '{tabla_o_coleccion}'")
        return registro["id"]

    def actualizar(self, tabla_o_coleccion: str, filtro: FiltroCompatible, datos: dict[str, Any]) -> int:
        tabla_o_coleccion = _validar_identificador(tabla_o_coleccion, "nombre de tabla")
        coincidencias = self.buscar(tabla_o_coleccion, self._con_todos(self._normalizar(filtro)))
        asignaciones = ", ".join(
            f'"{_validar_identificador(campo, "nombre de columna")}" = %s' for campo in datos
        )
        cql = f'UPDATE "{tabla_o_coleccion}" SET {asignaciones} WHERE "id" = %s'  # nosec B608
        for doc in coincidencias:
            self._sesion.execute(cql, [*datos.values(), doc["id"]])
        return len(coincidencias)

    def eliminar(self, tabla_o_coleccion: str, filtro: FiltroCompatible) -> int:
        tabla_o_coleccion = _validar_identificador(tabla_o_coleccion, "nombre de tabla")
        coincidencias = self.buscar(tabla_o_coleccion, self._con_todos(self._normalizar(filtro)))
        cql = f'DELETE FROM "{tabla_o_coleccion}" WHERE "id" = %s'  # nosec B608
        for doc in coincidencias:
            self._sesion.execute(cql, [doc["id"]])
        return len(coincidencias)

    def insertar_muchos(self, tabla_o_coleccion: str, lista_de_datos: list[dict[str, Any]]) -> list[Any]:
        """`BatchStatement` LOGGED (ver docstring del módulo): NO comprueba `id` duplicados."""
        tabla_o_coleccion = _validar_identificador(tabla_o_coleccion, "nombre de tabla")
        if len(lista_de_datos) > _MAX_OPERACIONES_BATCH:
            raise ErrorDeConsulta(
                f"Se recomienda como máximo {_MAX_OPERACIONES_BATCH} operaciones en un batch de "
                f"Cassandra que cruza varias particiones; se pidieron {len(lista_de_datos)}. "
                f"Divide el lote en partes más pequeñas."
            )
        lote = BatchStatement(batch_type=BatchType.LOGGED)
        ids = []
        for datos in lista_de_datos:
            registro = dict(datos)
            registro.setdefault("id", str(uuid.uuid4()))
            ids.append(registro["id"])
            columnas = list(registro.keys())
            marcadores = ", ".join(["%s"] * len(columnas))
            nombres_columnas = ", ".join(
                f'"{_validar_identificador(c, "nombre de columna")}"' for c in columnas
            )
            lote.add(
                f'INSERT INTO "{tabla_o_coleccion}" ({nombres_columnas}) VALUES ({marcadores})',  # nosec B608
                list(registro.values()),
            )
        self._sesion.execute(lote)
        return ids

    def actualizar_muchos(
        self, tabla_o_coleccion: str, actualizaciones: list[tuple[FiltroCompatible, dict[str, Any]]]
    ) -> int:
        """`BatchStatement` LOGGED (ver docstring del módulo)."""
        tabla_o_coleccion = _validar_identificador(tabla_o_coleccion, "nombre de tabla")
        lote = BatchStatement(batch_type=BatchType.LOGGED)
        total = 0
        for filtro, datos in actualizaciones:
            coincidencias = self.buscar(tabla_o_coleccion, self._con_todos(self._normalizar(filtro)))
            asignaciones = ", ".join(
                f'"{_validar_identificador(campo, "nombre de columna")}" = %s' for campo in datos
            )
            cql = f'UPDATE "{tabla_o_coleccion}" SET {asignaciones} WHERE "id" = %s'  # nosec B608
            for doc in coincidencias:
                if total >= _MAX_OPERACIONES_BATCH:
                    raise ErrorDeConsulta(
                        f"Este lote de actualizaciones coincide con más de {_MAX_OPERACIONES_BATCH} "
                        f"registros (el máximo recomendado para un batch de Cassandra). "
                        f"Divide el lote en partes más pequeñas."
                    )
                lote.add(cql, [*datos.values(), doc["id"]])
                total += 1
        if total == 0:
            return 0
        self._sesion.execute(lote)
        return total

    def probar_conexion(self) -> bool:
        try:
            self._sesion.execute("SELECT now() FROM system.local")
            return True
        except Exception:
            return False

    def cerrar(self) -> None:
        self._cluster.shutdown()
