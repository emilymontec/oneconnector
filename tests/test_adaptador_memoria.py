"""
Pruebas de `AdaptadorMemoria` (Fase 8): además de pasar la suite de
contrato completa (lo soporta TODO, incluyendo transacciones reales),
unas pruebas propias para lo que lo hace distinto de los demás
adaptadores — la atomicidad real de sus lotes y transacciones.
"""

import pytest

from universal_db.adapters.memoria_adapter import AdaptadorMemoria
from universal_db.exceptions import ErrorDeConsulta

from contrato_adaptador import ContratoAdaptador


class TestAdaptadorMemoria(ContratoAdaptador):
    @pytest.fixture
    def adaptador(self):
        adaptador = AdaptadorMemoria()
        yield adaptador
        adaptador.cerrar()


# --- Lo que es específico de este adaptador (atomicidad real) ---------------


@pytest.fixture
def adaptador():
    adaptador = AdaptadorMemoria()
    yield adaptador
    adaptador.cerrar()


def test_insertar_muchos_es_atomico_de_verdad(adaptador):
    with pytest.raises(ErrorDeConsulta):
        adaptador.insertar_muchos("x", [{"id": "a"}, {"id": "a"}])  # id duplicado en el 2do
    assert adaptador.buscar("x") == []


def test_actualizar_muchos_es_atomico_de_verdad(adaptador):
    id_a = adaptador.insertar("x", {"nombre": "A", "valor": 1})
    id_b = adaptador.insertar("x", {"nombre": "B", "valor": 1})
    with pytest.raises(ErrorDeConsulta):
        # el 2do par intenta modificar "id", que está prohibido
        adaptador.actualizar_muchos("x", [({"id": id_a}, {"valor": 2}), ({"id": id_b}, {"id": "otro"})])
    assert adaptador.buscar("x", {"id": id_a})[0]["valor"] == 1  # no quedó aplicado


def test_transaccion_deshace_todo_si_algo_falla(adaptador):
    id_creado = adaptador.insertar("cuentas", {"saldo": 1000})
    with pytest.raises(RuntimeError):
        with adaptador.transaccion() as tx:
            tx.actualizar("cuentas", {"id": id_creado}, {"saldo": 500})
            raise RuntimeError("fallo a mitad de la transacción")
    assert adaptador.buscar("cuentas", {"id": id_creado})[0]["saldo"] == 1000


def test_limpiar_vacia_todas_las_tablas(adaptador):
    adaptador.insertar("a", {"x": 1})
    adaptador.insertar("b", {"x": 1})
    adaptador.limpiar()
    assert adaptador.buscar("a") == []
    assert adaptador.buscar("b") == []
