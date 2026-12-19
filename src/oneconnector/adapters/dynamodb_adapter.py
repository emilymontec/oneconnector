"""
Adaptador para Amazon DynamoDB, vía `boto3` (Fase 8).

Convención de `id`: igual que Mongo/Redis/Firebase, cada tabla usa
`"id"` (string) como clave de partición. Si `insertar()` no recibe
`"id"`, se genera un `uuid4`. Esto significa que las tablas DynamoDB
reales que uses con este adaptador deben crearse con `id` (tipo `S`)
como clave de partición — el adaptador NO crea tablas por ti (eso es
infraestructura, fuera de su alcance).

`buscar()` traduce los operadores de `Consulta` a un `FilterExpression`
de DynamoDB (vía `boto3.dynamodb.conditions.Attr`), así que el filtrado
SÍ ocurre del lado del servidor — pero `FilterExpression` se evalúa
DESPUÉS de leer cada página del `Scan` (no usa ningún índice), así que
para tablas grandes conviene tener un GSI apropiado si el filtro es
frecuente; este adaptador, como el resto del proyecto, es genérico y
no asume ningún índice en particular. `ordenar_por`, `cursor` y
`proyeccion` se aplican del lado del CLIENTE, después de recolectar
todas las páginas que cumplen el filtro (DynamoDB no ofrece orden
arbitrario del lado del servidor fuera de la clave de ordenamiento, que
este adaptador no asume) — mismo patrón honesto que `redis_adapter.py`.

`insertar_muchos()`/`actualizar_muchos()` usan `transact_write_items`
(transacciones nativas de DynamoDB, hasta 100 operaciones), que SÍ son
atómicas de verdad — si una falla, TODAS se deshacen. `insertar()`
individual usa una `ConditionExpression` para no pisar en silencio un
`id` que ya existe (el comportamiento por defecto de `put_item` sería
sobreescribirlo sin avisar).

DynamoDB no acepta `float` de Python directamente (solo `Decimal`):
este adaptador convierte automáticamente en ambas direcciones, así que
quien lo use sigue trabajando con `float` normales.
"""

from __future__ import annotations

import contextlib
import decimal
import uuid
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr
from boto3.dynamodb.types import TypeSerializer

from ..base_adapter import AdaptadorBase
from ..consulta import Consulta, FiltroCompatible, Operador, clave_ordenamiento
from ..exceptions import ErrorDeConexion, ErrorDeConsulta

_MAX_OPERACIONES_TRANSACCION = 100  # límite que impone DynamoDB a transact_write_items

_serializador = TypeSerializer()


def _decimalizar(valor: Any) -> Any:
    """DynamoDB no acepta `float`: lo convierte a `Decimal` (recursivo en dicts/listas)."""
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, float):
        return decimal.Decimal(str(valor))
    if isinstance(valor, dict):
        return {clave: _decimalizar(v) for clave, v in valor.items()}
    if isinstance(valor, list):
        return [_decimalizar(v) for v in valor]
    return valor


def _desdecimalizar(valor: Any) -> Any:
    """El camino inverso: `Decimal` -> `int`/`float` de Python normales.

    No se puede decidir por el VALOR (2 == 2.0, así que "valor % 1 == 0"
    no alcanza para distinguirlos): se usa el exponente del `Decimal`,
    que SÍ preserva cómo se escribió originalmente (DynamoDB guarda
    "2.0" y "2" como números distintos en su representación interna,
    aunque sean numéricamente iguales).
    """
    if isinstance(valor, decimal.Decimal):
        exponente = valor.as_tuple().exponent
        # El exponente normalmente es int; solo es uno de los literales especiales
        # "n"/"N"/"F" (NaN/infinito) en casos que _decimalizar() nunca produce,
        # pero el tipo de la librería estándar contempla esos casos igual.
        return float(valor) if isinstance(exponente, int) and exponente < 0 else int(valor)
    if isinstance(valor, dict):
        return {clave: _desdecimalizar(v) for clave, v in valor.items()}
    if isinstance(valor, list):
        return [_desdecimalizar(v) for v in valor]
    return valor


def _expresion_actualizacion(datos: dict[str, Any]) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Arma un `UpdateExpression` tipo `SET #c0 = :v0, #c1 = :v1, ...`.

    Usa nombres de marcador (`#c0`) en vez del nombre real de la
    columna porque varias palabras comunes (`status`, `name`, `size`...)
    son palabras reservadas en DynamoDB y romperían la expresión si se
    usaran tal cual.
    """
    nombres: dict[str, str] = {}
    valores: dict[str, Any] = {}
    partes = []
    for indice, (campo, valor) in enumerate(datos.items()):
        marcador_nombre = f"#c{indice}"
        marcador_valor = f":v{indice}"
        nombres[marcador_nombre] = campo
        valores[marcador_valor] = valor
        partes.append(f"{marcador_nombre} = {marcador_valor}")
    return "SET " + ", ".join(partes), nombres, valores


class AdaptadorDynamoDB(AdaptadorBase):
    OPERADORES_SOPORTADOS = frozenset(Operador)  # los 6, vía FilterExpression
    SOPORTA_ORDEN = True  # del lado del cliente (ver docstring del módulo)
    SOPORTA_CURSOR = True  # ídem

    def __init__(self, region: str | None = None, endpoint_url: str | None = None, prefijo_tabla: str = ""):
        try:
            self._recurso = boto3.resource("dynamodb", region_name=region, endpoint_url=endpoint_url)
            self._cliente = self._recurso.meta.client
            self._cliente.list_tables(Limit=1)  # conexión de prueba inmediata
        except Exception as error:
            raise ErrorDeConexion(f"No se pudo conectar a DynamoDB: {error}") from error

        self.prefijo_tabla = prefijo_tabla

    def _nombre_tabla(self, tabla_o_coleccion: str) -> str:
        return f"{self.prefijo_tabla}{tabla_o_coleccion}"

    def _tabla(self, tabla_o_coleccion: str):
        return self._recurso.Table(self._nombre_tabla(tabla_o_coleccion))

    def _expresion_filtro(self, consulta: Consulta):
        expresion = None
        for condicion in consulta.condiciones:
            atributo = Attr(condicion.campo)
            if condicion.operador is Operador.IGUAL:
                parte = atributo.eq(condicion.valor)
            elif condicion.operador is Operador.DISTINTO:
                parte = atributo.ne(condicion.valor)
            elif condicion.operador is Operador.MAYOR_QUE:
                parte = atributo.gt(condicion.valor)
            elif condicion.operador is Operador.MENOR_QUE:
                parte = atributo.lt(condicion.valor)
            elif condicion.operador is Operador.EN_LISTA:
                parte = atributo.is_in(list(condicion.valor))
            elif condicion.operador is Operador.CONTIENE:
                parte = atributo.contains(condicion.valor)
            else:
                raise AssertionError(
                    f"Operador sin traducción DynamoDB: {condicion.operador}"
                )  # pragma: no cover
            expresion = parte if expresion is None else expresion & parte
        return expresion

    def buscar(self, tabla_o_coleccion: str, filtro: FiltroCompatible = None) -> list[dict[str, Any]]:
        consulta = self._normalizar(filtro)
        tabla = self._tabla(tabla_o_coleccion)
        expresion_filtro = self._expresion_filtro(consulta)

        argumentos: dict[str, Any] = {}
        if expresion_filtro is not None:
            argumentos["FilterExpression"] = expresion_filtro

        registros: list[dict[str, Any]] = []
        while True:
            respuesta = tabla.scan(**argumentos)
            registros.extend(_desdecimalizar(item) for item in respuesta["Items"])
            clave_continuacion = respuesta.get("LastEvaluatedKey")
            if not clave_continuacion:
                break
            argumentos["ExclusiveStartKey"] = clave_continuacion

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

        if consulta.proyeccion:
            campos = set(consulta.proyeccion) | {"id"}
            registros = [{campo: valor for campo, valor in r.items() if campo in campos} for r in registros]

        return registros

    def insertar(self, tabla_o_coleccion: str, datos: dict[str, Any]) -> Any:
        tabla = self._tabla(tabla_o_coleccion)
        registro = dict(datos)
        registro.setdefault("id", str(uuid.uuid4()))
        try:
            tabla.put_item(Item=_decimalizar(registro), ConditionExpression=Attr("id").not_exists())
        except self._cliente.exceptions.ConditionalCheckFailedException as error:
            raise ErrorDeConsulta(
                f"Ya existe un registro con id={registro['id']!r} en '{tabla_o_coleccion}'"
            ) from error
        return registro["id"]

    def actualizar(self, tabla_o_coleccion: str, filtro: FiltroCompatible, datos: dict[str, Any]) -> int:
        tabla = self._tabla(tabla_o_coleccion)
        coincidencias = self.buscar(tabla_o_coleccion, self._con_todos(self._normalizar(filtro)))
        expresion, nombres, valores = _expresion_actualizacion(datos)
        for doc in coincidencias:
            tabla.update_item(
                Key={"id": doc["id"]},
                UpdateExpression=expresion,
                ExpressionAttributeNames=nombres,
                ExpressionAttributeValues=_decimalizar(valores),
            )
        return len(coincidencias)

    def eliminar(self, tabla_o_coleccion: str, filtro: FiltroCompatible) -> int:
        tabla = self._tabla(tabla_o_coleccion)
        coincidencias = self.buscar(tabla_o_coleccion, self._con_todos(self._normalizar(filtro)))
        for doc in coincidencias:
            tabla.delete_item(Key={"id": doc["id"]})
        return len(coincidencias)

    def insertar_muchos(self, tabla_o_coleccion: str, lista_de_datos: list[dict[str, Any]]) -> list[Any]:
        """Atómico de verdad: `transact_write_items` (hasta 100 operaciones)."""
        if len(lista_de_datos) > _MAX_OPERACIONES_TRANSACCION:
            raise ErrorDeConsulta(
                f"DynamoDB permite como máximo {_MAX_OPERACIONES_TRANSACCION} operaciones por "
                f"transacción atómica; se pidieron {len(lista_de_datos)}. Divide el lote en partes más pequeñas."
            )
        nombre_tabla = self._nombre_tabla(tabla_o_coleccion)
        ids = []
        items_transaccion = []
        for datos in lista_de_datos:
            registro = dict(datos)
            registro.setdefault("id", str(uuid.uuid4()))
            ids.append(registro["id"])
            items_transaccion.append(
                {
                    "Put": {
                        "TableName": nombre_tabla,
                        "Item": {k: _serializador.serialize(v) for k, v in _decimalizar(registro).items()},
                        "ConditionExpression": "attribute_not_exists(id)",
                    }
                }
            )
        try:
            self._cliente.transact_write_items(TransactItems=items_transaccion)
        except self._cliente.exceptions.TransactionCanceledException as error:
            raise ErrorDeConsulta(
                f"La transacción de inserción se canceló (probablemente un id duplicado): {error}"
            ) from error
        return ids

    def actualizar_muchos(
        self, tabla_o_coleccion: str, actualizaciones: list[tuple[FiltroCompatible, dict[str, Any]]]
    ) -> int:
        """Atómico de verdad: `transact_write_items` (hasta 100 operaciones)."""
        nombre_tabla = self._nombre_tabla(tabla_o_coleccion)
        items_transaccion = []
        for filtro, datos in actualizaciones:
            coincidencias = self.buscar(tabla_o_coleccion, self._con_todos(self._normalizar(filtro)))
            expresion, nombres, valores = _expresion_actualizacion(datos)
            valores_serializados = {k: _serializador.serialize(v) for k, v in _decimalizar(valores).items()}
            for doc in coincidencias:
                items_transaccion.append(
                    {
                        "Update": {
                            "TableName": nombre_tabla,
                            "Key": {"id": _serializador.serialize(doc["id"])},
                            "UpdateExpression": expresion,
                            "ExpressionAttributeNames": nombres,
                            "ExpressionAttributeValues": valores_serializados,
                        }
                    }
                )

        if len(items_transaccion) > _MAX_OPERACIONES_TRANSACCION:
            raise ErrorDeConsulta(
                f"Este lote de actualizaciones coincide con más de {_MAX_OPERACIONES_TRANSACCION} "
                f"registros (el máximo de una transacción atómica de DynamoDB). "
                f"Divide el lote en partes más pequeñas."
            )
        if not items_transaccion:
            return 0

        try:
            self._cliente.transact_write_items(TransactItems=items_transaccion)
        except self._cliente.exceptions.TransactionCanceledException as error:
            raise ErrorDeConsulta(f"La transacción de actualización se canceló: {error}") from error
        return len(items_transaccion)

    def probar_conexion(self) -> bool:
        try:
            self._cliente.list_tables(Limit=1)
            return True
        except Exception:
            return False

    def cerrar(self) -> None:
        with contextlib.suppress(AttributeError):
            # versiones de boto3 anteriores a la que añadió close() en el cliente
            self._cliente.close()
