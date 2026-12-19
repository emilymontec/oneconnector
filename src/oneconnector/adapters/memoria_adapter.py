"""
Adaptador en memoria (Fase 8).

Hasta la Fase 7, los "adaptadores falsos" usados en las pruebas
unitarias vivían sueltos, uno distinto por archivo de prueba, sin
documentar ni garantizar que cumplieran el contrato completo. Este es
el reemplazo OFICIAL: un adaptador real (no un doble de prueba
improvisado) que vive todo en un diccionario de Python, sin ninguna
dependencia externa (ni SQLAlchemy, ni un servidor corriendo).

Para qué sirve:
  - Pruebas: `tests/contrato_adaptador.py` lo usa como referencia — es
    el adaptador contra el cual es más fácil demostrar que la suite de
    contrato funciona, porque no depende de Docker ni de una red.
  - Prototipado rápido: `tipo: memoria` en `config/databases.yaml`, sin
    credenciales ni URL, para probar la forma de tus datos antes de
    conectar una base real.
  - Ejemplo de referencia: es el adaptador más corto y más simple del
    proyecto — si vas a escribir uno nuevo (ver
    `docs/nuevo_adaptador.md`), este es el punto de partida más fácil
    de leer de principio a fin.

Soporta el contrato COMPLETO, incluyendo las partes que en los motores
reales son más difíciles de dar con garantías fuertes:
  - Los 6 operadores de `Consulta`, orden, paginación (`limite`/
    `desde`), cursor, y proyección — todo evaluado en Python puro
    sobre los dicts en memoria.
  - `insertar_muchos()`/`actualizar_muchos()`/`transaccion()` son
    ATÓMICOS DE VERDAD: como todo vive en un solo proceso protegido por
    un lock, se guarda una copia de respaldo antes de la operación y se
    restaura entera si algo falla a mitad de camino — no hay ningún
    "pero solo si tu servidor es tal configuración" como sí pasa en
    Mongo/Redis/Firebase.
  - `upsert()` es atómico de verdad por la misma razón (todo el
    "comprobar y decidir" ocurre sin soltar el lock).

Lo que NO hace, a propósito: no persiste a disco (al cerrar el
proceso, los datos desaparecen) y no es seguro para compartir entre
procesos distintos (el lock es de un solo proceso Python) — para eso
ya está SQLite como motor real más liviano (`tipo: sqlite` en el YAML,
vía `AdaptadorSQL`).
"""

from __future__ import annotations

import copy
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..base_adapter import AdaptadorBase, ResultadoUpsert
from ..consulta import Consulta, FiltroCompatible, Operador, clave_ordenamiento, normalizar_consulta
from ..exceptions import ErrorDeConsulta


class AdaptadorMemoria(AdaptadorBase):
    OPERADORES_SOPORTADOS = frozenset(Operador)  # soporta los 6, sin excepción
    SOPORTA_TRANSACCION = True  # el único adaptador NoSQL/genérico con esto en True

    def __init__(self):
        self._tablas: dict[str, list[dict[str, Any]]] = {}
        self._lock = threading.RLock()  # reentrante: upsert()/transaccion() se anidan sobre sí mismos

    def _tabla(self, nombre: str) -> list[dict[str, Any]]:
        return self._tablas.setdefault(nombre, [])

    @staticmethod
    def _cumple(registro: dict[str, Any], consulta: Consulta) -> bool:
        for condicion in consulta.condiciones:
            valor = registro.get(condicion.campo)
            if condicion.operador is Operador.IGUAL:
                if valor != condicion.valor:
                    return False
            elif condicion.operador is Operador.DISTINTO:
                if valor == condicion.valor:
                    return False
            elif condicion.operador is Operador.MAYOR_QUE:
                if valor is None or not (valor > condicion.valor):
                    return False
            elif condicion.operador is Operador.MENOR_QUE:
                if valor is None or not (valor < condicion.valor):
                    return False
            elif condicion.operador is Operador.EN_LISTA:
                if valor not in condicion.valor:
                    return False
            elif condicion.operador is Operador.CONTIENE:
                if valor is None or condicion.valor not in valor:
                    return False
            else:
                raise AssertionError(
                    f"Operador sin traducción en memoria: {condicion.operador}"
                )  # pragma: no cover
        return True

    def buscar(self, tabla_o_coleccion: str, filtro: FiltroCompatible = None) -> list[dict[str, Any]]:
        with self._lock:
            consulta = self._normalizar(filtro)
            registros = [r for r in self._tabla(tabla_o_coleccion) if self._cumple(r, consulta)]

            if consulta.ordenar_por:
                campo = consulta.ordenar_por.campo
                registros.sort(
                    key=lambda r: clave_ordenamiento(r, campo),
                    reverse=(consulta.ordenar_por.direccion == "desc"),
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
                registros = [
                    {campo: valor for campo, valor in r.items() if campo in campos} for r in registros
                ]

            return copy.deepcopy(
                registros
            )  # copia defensiva: nadie debe poder mutar el estado interno desde afuera

    def insertar(self, tabla_o_coleccion: str, datos: dict[str, Any]) -> Any:
        with self._lock:
            registro = dict(datos)
            registro.setdefault("id", str(uuid.uuid4()))
            tabla = self._tabla(tabla_o_coleccion)
            if any(r["id"] == registro["id"] for r in tabla):
                raise ErrorDeConsulta(
                    f"Ya existe un registro con id={registro['id']!r} en '{tabla_o_coleccion}'"
                )
            tabla.append(registro)
            return registro["id"]

    def actualizar(self, tabla_o_coleccion: str, filtro: FiltroCompatible, datos: dict[str, Any]) -> int:
        if "id" in datos:
            raise ErrorDeConsulta("No se puede modificar el 'id' de un registro existente.")
        with self._lock:
            consulta = self._normalizar(filtro)
            modificados = 0
            for registro in self._tabla(tabla_o_coleccion):
                if self._cumple(registro, consulta):
                    registro.update(datos)
                    modificados += 1
            return modificados

    def eliminar(self, tabla_o_coleccion: str, filtro: FiltroCompatible) -> int:
        with self._lock:
            consulta = self._normalizar(filtro)
            tabla = self._tabla(tabla_o_coleccion)
            restantes = [r for r in tabla if not self._cumple(r, consulta)]
            eliminados = len(tabla) - len(restantes)
            tabla[:] = restantes
            return eliminados

    def insertar_muchos(self, tabla_o_coleccion: str, lista_de_datos: list[dict[str, Any]]) -> list[Any]:
        """Atómico de verdad: si algo falla a mitad del lote, no queda NADA insertado."""
        with self._lock:
            tabla = self._tabla(tabla_o_coleccion)
            respaldo = copy.deepcopy(tabla)
            try:
                return [self.insertar(tabla_o_coleccion, datos) for datos in lista_de_datos]
            except Exception:
                tabla[:] = respaldo
                raise

    def actualizar_muchos(
        self, tabla_o_coleccion: str, actualizaciones: list[tuple[FiltroCompatible, dict[str, Any]]]
    ) -> int:
        """Atómico de verdad: si algo falla a mitad del lote, ninguna actualización queda aplicada."""
        with self._lock:
            tabla = self._tabla(tabla_o_coleccion)
            respaldo = copy.deepcopy(tabla)
            try:
                total = 0
                for filtro, datos in actualizaciones:
                    total += self.actualizar(tabla_o_coleccion, filtro, datos)
                return total
            except Exception:
                tabla[:] = respaldo
                raise

    def upsert(
        self, tabla_o_coleccion: str, filtro: FiltroCompatible, datos: dict[str, Any]
    ) -> ResultadoUpsert:
        """Atómico de verdad: todo el 'comprobar y decidir' ocurre sin soltar el lock."""
        with self._lock:
            consulta = normalizar_consulta(filtro)
            valores_filtro: dict[str, Any] = {}
            for condicion in consulta.condiciones:
                if condicion.operador is not Operador.IGUAL:
                    raise ErrorDeConsulta(
                        "upsert() solo acepta condiciones de igualdad en 'filtro': son los "
                        "valores que identifican el registro a crear si no existe. "
                        f"Se recibió el operador '{condicion.operador.value}'."
                    )
                valores_filtro[condicion.campo] = condicion.valor

            coincide = self.buscar(
                tabla_o_coleccion, Consulta(condiciones=list(consulta.condiciones)).paginar(limite=1)
            )
            if coincide:
                modificados = self.actualizar(tabla_o_coleccion, filtro, datos)
                return ResultadoUpsert(operacion="actualizar", modificados=modificados)
            id_creado = self.insertar(tabla_o_coleccion, {**valores_filtro, **datos})
            return ResultadoUpsert(operacion="insertar", id=id_creado)

    def iterar(
        self,
        tabla_o_coleccion: str,
        filtro: FiltroCompatible = None,
        tamano_lote: int = 1000,
        campo_cursor: str = "id",
    ) -> Iterator[dict[str, Any]]:
        # Todo ya está en memoria: no hace falta paginar por lotes para
        # ahorrar memoria (la "memoria extra" de iterar() es exactamente
        # cero aquí). Se sobreescribe el genérico de AdaptadorBase solo
        # para evitar el costo de ida y vuelta de armar Consultas de
        # paginación sin necesidad. `_con_todos()` copia la consulta en
        # vez de mutarla (importa si `filtro` ya era un objeto Consulta
        # de quien llama: normalizar_consulta() devuelve el MISMO objeto
        # cuando ya es una Consulta, no una copia).
        consulta = self._con_todos(normalizar_consulta(filtro))
        yield from self.buscar(tabla_o_coleccion, consulta)

    @contextmanager
    def transaccion(self):
        """Transacción real: una copia de respaldo de TODAS las tablas, restaurada entera si algo falla."""
        with self._lock:
            respaldo = copy.deepcopy(self._tablas)
            try:
                yield self  # el propio adaptador cumple la API de la transacción: ya está protegido por el lock
            except Exception:
                self._tablas.clear()
                self._tablas.update(respaldo)
                raise

    def probar_conexion(self) -> bool:
        return True

    def cerrar(self) -> None:
        pass  # no hay ninguna conexión externa que cerrar

    def limpiar(self) -> None:
        """Vacía TODAS las tablas. No es parte del contrato de AdaptadorBase — solo para pruebas."""
        with self._lock:
            self._tablas.clear()
