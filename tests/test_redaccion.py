"""Pruebas de la redacción de campos sensibles (Fase 4)."""

from contextlib import contextmanager

from oneconnector.base_adapter import AdaptadorBase
from oneconnector.consulta import Operador
from oneconnector.redaccion import MARCADOR_REDACTADO, AdaptadorConRedaccion, redactar_registro


def test_redactar_registro_oculta_solo_los_campos_indicados():
    registro = {"id": 1, "nombre": "Ana", "password": "1234"}
    redactado = redactar_registro(registro, frozenset({"password"}))
    assert redactado == {"id": 1, "nombre": "Ana", "password": MARCADOR_REDACTADO}


def test_redactar_registro_no_muta_el_original():
    registro = {"password": "1234"}
    redactar_registro(registro, frozenset({"password"}))
    assert registro == {"password": "1234"}


def test_redactar_registro_sin_campos_sensibles_devuelve_igual():
    registro = {"id": 1}
    assert redactar_registro(registro, frozenset()) == registro


class AdaptadorMemoria(AdaptadorBase):
    OPERADORES_SOPORTADOS = frozenset({Operador.IGUAL})

    def __init__(self):
        self.escrituras = []

    def buscar(self, t, filtro=None):
        return [{"id": 1, "nombre": "Ana", "password": "1234"}]

    def iterar(self, t, filtro=None, tamano_lote=1000, campo_cursor="id"):
        yield from self.buscar(t, filtro)

    def insertar(self, t, datos):
        self.escrituras.append(("insertar", datos))
        return 1

    def actualizar(self, t, f, datos):
        self.escrituras.append(("actualizar", datos))
        return 1

    def eliminar(self, t, f):
        self.escrituras.append(("eliminar", None))
        return 1

    def probar_conexion(self):
        return True

    def cerrar(self):
        pass

    @contextmanager
    def transaccion(self):
        yield _TransaccionFalsa(self)


class _TransaccionFalsa:
    """Doble de lo que entrega `transaccion()`: misma API que el adaptador."""

    def __init__(self, adaptador):
        self._adaptador = adaptador

    def buscar(self, t, filtro=None):
        return self._adaptador.buscar(t, filtro)

    def actualizar(self, t, f, datos):
        return self._adaptador.actualizar(t, f, datos)


def test_buscar_oculta_campos_sensibles():
    envuelto = AdaptadorConRedaccion(AdaptadorMemoria(), ["password"])
    resultado = envuelto.buscar("usuarios")
    assert resultado == [{"id": 1, "nombre": "Ana", "password": MARCADOR_REDACTADO}]


def test_iterar_oculta_campos_sensibles():
    envuelto = AdaptadorConRedaccion(AdaptadorMemoria(), ["password"])
    resultado = list(envuelto.iterar("usuarios"))
    assert resultado == [{"id": 1, "nombre": "Ana", "password": MARCADOR_REDACTADO}]


def test_insertar_no_se_redacta_lo_que_se_guarda():
    real = AdaptadorMemoria()
    envuelto = AdaptadorConRedaccion(real, ["password"])
    envuelto.insertar("usuarios", {"nombre": "Ana", "password": "1234"})
    # Lo guardado en la base NO se toca: la redacción es solo de salida.
    assert real.escrituras == [("insertar", {"nombre": "Ana", "password": "1234"})]


def test_buscar_dentro_de_una_transaccion_tambien_oculta_campos_sensibles():
    """Sin el envoltorio de la transacción, esto se saltaba la redacción
    por completo: `tx.buscar()` devolvía los campos sensibles en claro,
    a diferencia de `envuelto.buscar()` fuera de la transacción."""
    envuelto = AdaptadorConRedaccion(AdaptadorMemoria(), ["password"])
    with envuelto.transaccion() as tx:
        resultado = tx.buscar("usuarios")
        tx.actualizar("usuarios", {"id": 1}, {"nombre": "Ana2"})
    assert resultado == [{"id": 1, "nombre": "Ana", "password": MARCADOR_REDACTADO}]


def test_hereda_las_capacidades_del_adaptador_envuelto():
    real = AdaptadorMemoria()
    envuelto = AdaptadorConRedaccion(real, ["password"])
    assert envuelto.OPERADORES_SOPORTADOS == real.OPERADORES_SOPORTADOS
    assert envuelto.LIMITE_POR_DEFECTO == real.LIMITE_POR_DEFECTO
    assert envuelto.adaptador is real
