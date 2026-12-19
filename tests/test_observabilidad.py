"""Pruebas de `AdaptadorConObservabilidad` (Fase 7): métricas y trazas por operación."""

import pytest

from oneconnector.base_adapter import AdaptadorBase, ResultadoUpsert
from oneconnector.consulta import Operador
from oneconnector.observabilidad import (
    ERRORES_TOTAL,
    LATENCIA_SEGUNDOS,
    OPERACIONES_TOTAL,
    AdaptadorConObservabilidad,
)


class AdaptadorMemoria(AdaptadorBase):
    OPERADORES_SOPORTADOS = frozenset(Operador)

    def __init__(self):
        self.registros = [{"id": 1}, {"id": 2}, {"id": 3}]

    def buscar(self, t, filtro=None):
        if t == "falla":
            raise RuntimeError("boom")
        return list(self.registros)

    def iterar(self, t, filtro=None, tamano_lote=1000, campo_cursor="id"):
        yield from self.registros

    def insertar(self, t, d):
        return 1

    def actualizar(self, t, f, d):
        return 1

    def eliminar(self, t, f):
        return 1

    def insertar_muchos(self, t, lista):
        return [1, 2]

    def actualizar_muchos(self, t, actualizaciones):
        return len(actualizaciones)

    def upsert(self, t, f, d):
        return ResultadoUpsert(operacion="insertar", id=1)

    def probar_conexion(self):
        return True

    def cerrar(self):
        pass


def _contador(metrica, *etiquetas):
    """Lee el valor acumulado de un Counter/Histogram de prometheus_client por sus etiquetas."""
    for muestra in metrica.collect()[0].samples:
        coincide = muestra.labels == dict(zip(metrica._labelnames, etiquetas, strict=True))
        if coincide and (muestra.name.endswith("_total") or muestra.name.endswith("_count")):
            return muestra.value
    return 0


@pytest.fixture
def envuelto():
    return AdaptadorConObservabilidad(AdaptadorMemoria(), nombre_base="pruebas_obs")


def test_buscar_exitoso_incrementa_contador_ok_y_registra_latencia(envuelto):
    antes = _contador(OPERACIONES_TOTAL, "pruebas_obs", "buscar", "ok")
    resultado = envuelto.buscar("pedidos")
    assert len(resultado) == 3
    despues = _contador(OPERACIONES_TOTAL, "pruebas_obs", "buscar", "ok")
    assert despues == antes + 1
    assert _contador(LATENCIA_SEGUNDOS, "pruebas_obs", "buscar") >= 1


def test_buscar_con_error_incrementa_contador_de_error(envuelto):
    antes_error = _contador(OPERACIONES_TOTAL, "pruebas_obs", "buscar", "error")
    antes_tipo = _contador(ERRORES_TOTAL, "pruebas_obs", "buscar", "RuntimeError")
    with pytest.raises(RuntimeError):
        envuelto.buscar("falla")
    assert _contador(OPERACIONES_TOTAL, "pruebas_obs", "buscar", "error") == antes_error + 1
    assert _contador(ERRORES_TOTAL, "pruebas_obs", "buscar", "RuntimeError") == antes_tipo + 1


def test_buscar_crea_un_span_con_los_atributos_correctos(envuelto):
    spans_capturados = []

    class ExportadorDePrueba:
        def export(self, spans):
            spans_capturados.extend(spans)
            return None

        def shutdown(self):
            pass

        def force_flush(self, timeout_millis=None):
            return True

    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor

    # Se pide el tracer directo del TracerProvider de la prueba
    # (`proveedor.get_tracer(...)`), NO vía `trace.get_tracer(...)` /
    # `trace.set_tracer_provider(...)` (el registro GLOBAL de
    # OpenTelemetry): ese registro solo se puede fijar una vez por
    # proceso, así que si algo más en la sesión de pytest ya lo fijó
    # antes (p. ej. `tests/test_api.py`, al importar `api/main.py`, que
    # llama `configurar_observabilidad()`), fijarlo de nuevo aquí no
    # tendría ningún efecto y la prueba terminaría sin capturar ningún
    # span, sin importar el orden en que corran los archivos de prueba.
    proveedor = TracerProvider()
    proveedor.add_span_processor(SimpleSpanProcessor(ExportadorDePrueba()))

    import oneconnector.observabilidad as obs

    tracer_original = obs._tracer
    obs._tracer = proveedor.get_tracer("oneconnector")
    try:
        envuelto.buscar("pedidos")
    finally:
        obs._tracer = tracer_original

    assert len(spans_capturados) == 1
    span = spans_capturados[0]
    assert span.name == "oneconnector.buscar"
    assert span.attributes["db.base"] == "pruebas_obs"
    assert span.attributes["db.tabla"] == "pedidos"


def test_iterar_mide_el_recorrido_completo(envuelto):
    antes = _contador(OPERACIONES_TOTAL, "pruebas_obs", "iterar", "ok")
    total = list(envuelto.iterar("pedidos"))
    assert len(total) == 3
    assert _contador(OPERACIONES_TOTAL, "pruebas_obs", "iterar", "ok") == antes + 1


@pytest.mark.parametrize(
    "operacion,llamar",
    [
        ("insertar", lambda a: a.insertar("x", {})),
        ("actualizar", lambda a: a.actualizar("x", {}, {})),
        ("eliminar", lambda a: a.eliminar("x", {})),
        ("insertar_muchos", lambda a: a.insertar_muchos("x", [{}])),
        ("actualizar_muchos", lambda a: a.actualizar_muchos("x", [({}, {})])),
        ("upsert", lambda a: a.upsert("x", {}, {})),
    ],
)
def test_cada_operacion_de_escritura_queda_instrumentada(envuelto, operacion, llamar):
    antes = _contador(OPERACIONES_TOTAL, "pruebas_obs", operacion, "ok")
    llamar(envuelto)
    assert _contador(OPERACIONES_TOTAL, "pruebas_obs", operacion, "ok") == antes + 1


def test_hereda_las_capacidades_del_adaptador_envuelto():
    real = AdaptadorMemoria()
    envuelto = AdaptadorConObservabilidad(real, nombre_base="x")
    assert envuelto.OPERADORES_SOPORTADOS == real.OPERADORES_SOPORTADOS
    assert envuelto.adaptador is real
