"""
Adaptador para Elasticsearch (y OpenSearch, que comparte la misma API
de consultas) — Fase 8. Es, de los adaptadores del proyecto, el que
mejor resuelve `contiene`: en los demás motores es una comparación de
subcadena (o directamente no soportada); acá es búsqueda de texto
completo real, con el analizador y el scoring de relevancia de
Elasticsearch por debajo.

Mapeo de tipos — la ambigüedad texto/`keyword` de Elasticsearch:
Elasticsearch, por mapeo dinámico (el que usa si no defines un mapeo a
mano), indexa los strings como tipo `text` (analizado, para búsqueda de
texto) y además crea automáticamente un sub-campo `<campo>.keyword`
(sin analizar, para comparaciones exactas y orden). Este adaptador usa
esa convención:
  - `igual`/`distinto`/`en_lista` sobre un valor `str` usan
    `<campo>.keyword` (comparación exacta); sobre números/booleanos
    usan el campo tal cual (no tienen sub-campo `.keyword`).
  - `contiene` usa el campo de texto tal cual (`match`, con análisis:
    es la búsqueda de texto completo en sí).
  - `ordenar_por`/el campo de cursor se usan tal como se pasan, salvo
    `id`, que se ordena por `id.keyword`: si otro campo es de texto y no
    tiene `.keyword` (por ejemplo, por un mapeo explícito sin el
    sub-campo), Elasticsearch rechaza el `sort`; en ese caso, ordena o
    pagina por el campo `.keyword` explícitamente
    (`.ordenar("nombre.keyword", "asc")`).

Paginación por cursor: usa `search_after` de Elasticsearch, que es
exactamente el mecanismo de paginación por keyset nativo de
Elasticsearch — no hay traducción que inventar, encaja directo.

`insertar()`/`actualizar()`/`eliminar()` usan `refresh="wait_for"`: por
defecto, Elasticsearch es de consistencia "casi en tiempo real" (un
documento recién escrito puede no aparecer en una búsqueda inmediata
hasta el siguiente refresh del índice, típicamente ~1s); `wait_for`
espera a que ese refresh ocurra antes de devolver el control, para que
quien llama pueda hacer `insertar()` seguido de `buscar()` y ver el
resultado, a costa de algo de rendimiento de escritura.
El campo `id` se guarda también en `_source` para que las consultas,
actualizaciones y el orden del cursor puedan usar `id.keyword`.

`insertar_muchos()` usa la API bulk de Elasticsearch, que es MÁS
EFICIENTE (un solo viaje de red) pero NO es atómica: cada documento del
lote se indexa de forma independiente, así que un fallo a mitad dejaría
los anteriores ya indexados — se documenta así en vez de prometer algo
que Elasticsearch no da. `actualizar`/`eliminar` usan `update_by_query`/
`delete_by_query` (operan sobre todos los documentos que matchean la
consulta en una sola llamada).

`upsert()` no tiene una versión nativa aquí: la API `update()` de
Elasticsearch solo hace upsert atómico por `_id` exacto, y nuestro
contrato de `upsert()` busca por cualquier campo de igualdad, no
necesariamente el id — usa la implementación genérica de
`AdaptadorBase` ("buscar, luego decidir").
"""

from __future__ import annotations

import uuid
from typing import Any

from elasticsearch import Elasticsearch, NotFoundError
from elasticsearch.helpers import bulk

from ..base_adapter import AdaptadorBase
from ..consulta import Consulta, FiltroCompatible, Operador
from ..exceptions import ErrorDeConexion


class AdaptadorElasticsearch(AdaptadorBase):
    OPERADORES_SOPORTADOS = frozenset(Operador)  # los 6; `contiene` es búsqueda de texto completo real
    SOPORTA_CURSOR = True  # vía `search_after`, nativo de Elasticsearch

    def __init__(
        self,
        url_conexion: str,
        prefijo_indice: str = "",
        usuario: str | None = None,
        clave: str | None = None,
    ):
        try:
            # Antes solo se chequeaba "if usuario", pero (usuario, None) no es
            # una tupla de auth válida (ni para el tipo que espera el cliente,
            # ni en la práctica): hace falta usuario Y clave para autenticar.
            self.cliente = Elasticsearch(
                url_conexion, basic_auth=(usuario, clave) if usuario and clave else None
            )
            if not self.cliente.ping():
                raise ErrorDeConexion("Elasticsearch no respondió al ping inicial")
        except ErrorDeConexion:
            raise
        except Exception as error:
            raise ErrorDeConexion(f"No se pudo conectar a Elasticsearch: {error}") from error

        self.prefijo_indice = prefijo_indice

    def _indice(self, tabla_o_coleccion: str) -> str:
        return f"{self.prefijo_indice}{tabla_o_coleccion}"

    @staticmethod
    def _campo_exacto(campo: str, valor: Any) -> str:
        """`<campo>.keyword` para strings (comparación exacta); el campo tal cual para el resto."""
        return f"{campo}.keyword" if isinstance(valor, str) else campo

    def _condicion_es(self, condicion) -> dict[str, Any]:
        campo, valor = condicion.campo, condicion.valor
        if condicion.operador is Operador.IGUAL:
            return {"term": {self._campo_exacto(campo, valor): valor}}
        if condicion.operador is Operador.DISTINTO:
            return {"bool": {"must_not": {"term": {self._campo_exacto(campo, valor): valor}}}}
        if condicion.operador is Operador.MAYOR_QUE:
            return {"range": {campo: {"gt": valor}}}
        if condicion.operador is Operador.MENOR_QUE:
            return {"range": {campo: {"lt": valor}}}
        if condicion.operador is Operador.EN_LISTA:
            valor_muestra = valor[0] if valor else ""
            return {"terms": {self._campo_exacto(campo, valor_muestra): list(valor)}}
        if condicion.operador is Operador.CONTIENE:
            # Búsqueda de texto completo real: analiza tanto el campo indexado
            # como el término buscado (a diferencia de `igual`, que es exacto).
            return {"match": {campo: valor}}
        raise AssertionError(
            f"Operador sin traducción Elasticsearch: {condicion.operador}"
        )  # pragma: no cover

    def _query(self, consulta: Consulta) -> dict[str, Any]:
        condiciones = [self._condicion_es(c) for c in consulta.condiciones]
        if not condiciones:
            return {"match_all": {}}
        return {"bool": {"filter": condiciones}}

    def buscar(self, tabla_o_coleccion: str, filtro: FiltroCompatible = None) -> list[dict[str, Any]]:
        consulta = self._normalizar(filtro)
        cuerpo: dict[str, Any] = {"query": self._query(consulta)}

        if consulta.ordenar_por:
            direccion = "desc" if consulta.ordenar_por.direccion == "desc" else "asc"
            campo = consulta.ordenar_por.campo
            if campo == "id":
                campo = "id.keyword"
            cuerpo["sort"] = [{campo: {"order": direccion}}]

        if consulta.cursor is not None:
            cuerpo["search_after"] = [consulta.cursor]

        limite = self._limite_efectivo(consulta)
        if limite is not None:
            cuerpo["size"] = limite
        if consulta.desde:
            cuerpo["from"] = consulta.desde

        if consulta.proyeccion:
            cuerpo["_source"] = list(set(consulta.proyeccion) | {"id"})

        try:
            respuesta = self.cliente.search(index=self._indice(tabla_o_coleccion), body=cuerpo)
        except NotFoundError:
            return []
        resultado = []
        for hit in respuesta["hits"]["hits"]:
            documento = dict(hit["_source"])
            documento.setdefault("id", hit["_id"])
            resultado.append(documento)
        return resultado

    def insertar(self, tabla_o_coleccion: str, datos: dict[str, Any]) -> Any:
        registro = dict(datos)
        id_documento = registro.pop("id", None) or str(uuid.uuid4())
        registro["id"] = id_documento
        self.cliente.index(
            index=self._indice(tabla_o_coleccion), id=id_documento, document=registro, refresh="wait_for"
        )
        return id_documento

    def actualizar(self, tabla_o_coleccion: str, filtro: FiltroCompatible, datos: dict[str, Any]) -> int:
        consulta = self._normalizar(filtro)
        script = {
            "source": "; ".join(f"ctx._source.{campo} = params.{campo}" for campo in datos),
            "params": datos,
        }
        respuesta = self.cliente.update_by_query(
            index=self._indice(tabla_o_coleccion),
            body={"query": self._query(consulta), "script": script},
            refresh=True,
            conflicts="proceed",
        )
        return respuesta.get("updated", 0)

    def eliminar(self, tabla_o_coleccion: str, filtro: FiltroCompatible) -> int:
        consulta = self._normalizar(filtro)
        respuesta = self.cliente.delete_by_query(
            index=self._indice(tabla_o_coleccion),
            body={"query": self._query(consulta)},
            refresh=True,
            conflicts="proceed",
        )
        return respuesta.get("deleted", 0)

    def insertar_muchos(self, tabla_o_coleccion: str, lista_de_datos: list[dict[str, Any]]) -> list[Any]:
        """Un solo viaje de red (bulk API), pero NO atómico: ver el docstring del módulo."""
        indice = self._indice(tabla_o_coleccion)
        ids = []
        acciones = []
        for datos in lista_de_datos:
            registro = dict(datos)
            id_documento = registro.pop("id", None) or str(uuid.uuid4())
            registro["id"] = id_documento
            ids.append(id_documento)
            acciones.append({"_index": indice, "_id": id_documento, "_source": registro})
        bulk(self.cliente, acciones, refresh="wait_for")
        return ids

    def probar_conexion(self) -> bool:
        try:
            return bool(self.cliente.ping())
        except Exception:
            return False

    def cerrar(self) -> None:
        self.cliente.close()
