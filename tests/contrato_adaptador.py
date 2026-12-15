"""
Suite de pruebas de contrato (Fase 8): lo que CUALQUIER adaptador debe
cumplir para considerarse compatible con el conector — "pasar la suite
de pruebas de contrato" es, literalmente, heredar `ContratoAdaptador`
en el archivo de pruebas del adaptador nuevo.

Cómo usarla (ver también `docs/nuevo_adaptador.md`):

    from contrato_adaptador import ContratoAdaptador

    class TestMiAdaptadorNuevo(ContratoAdaptador):
        @pytest.fixture
        def adaptador(self):
            adaptador = AdaptadorMiMotor(...)
            yield adaptador
            adaptador.cerrar()

Solo hace falta proveer el fixture `adaptador`. El fixture `tabla` ya
tiene un valor por defecto (sobreescríbelo si tu motor necesita un
nombre de tabla/colección que ya exista, por ejemplo en SQL, donde la
tabla debe crearse de antemano).

Las pruebas que dependen de un operador opcional (`distinto`,
`mayor_que`, `menor_que`, `en_lista`, `contiene`), de `ordenar_por`, de
paginación, de proyección, de cursor o de transacciones reales se
SALTAN automáticamente (`pytest.skip`) si el adaptador declara que no
los soporta (`OPERADORES_SOPORTADOS`, `SOPORTA_ORDEN`, etc.) — no hace
falta que un adaptador soporte todo para pasar la suite; solo que
cumpla lo que SÍ declara soportar.

Cada prueba limpia lo que crea (vía `eliminar()` al final, o usando un
valor único por prueba) para poder correr contra un adaptador cuyo
fixture no se reinicia entre pruebas (una base real compartida, no
solo `AdaptadorMemoria`).
"""

import uuid

import pytest

from universal_db.consulta import Consulta, Operador
from universal_db.exceptions import ErrorDeConsulta


def _valor_unico() -> str:
    """Un string único por llamada, para que las pruebas no choquen entre sí ni con datos previos."""
    return uuid.uuid4().hex


class ContratoAdaptador:
    """Hereda esta clase y provee el fixture `adaptador` (ver el docstring del módulo)."""

    @pytest.fixture
    def tabla(self) -> str:
        return "contrato_pruebas"

    # --- CRUD básico ----------------------------------------------------

    def test_insertar_y_buscar(self, adaptador, tabla):
        marca = _valor_unico()
        id_creado = adaptador.insertar(tabla, {"marca": marca, "valor": 1})
        assert id_creado is not None

        encontrados = adaptador.buscar(tabla, {"marca": marca})
        assert len(encontrados) == 1
        assert encontrados[0]["valor"] == 1

        adaptador.eliminar(tabla, {"marca": marca})

    def test_buscar_sin_coincidencias_devuelve_lista_vacia(self, adaptador, tabla):
        assert adaptador.buscar(tabla, {"marca": _valor_unico()}) == []

    def test_actualizar_devuelve_cantidad_modificada(self, adaptador, tabla):
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "valor": 1})
        modificados = adaptador.actualizar(tabla, {"marca": marca}, {"valor": 2})
        assert modificados == 1
        assert adaptador.buscar(tabla, {"marca": marca})[0]["valor"] == 2
        adaptador.eliminar(tabla, {"marca": marca})

    def test_eliminar_devuelve_cantidad_eliminada(self, adaptador, tabla):
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "valor": 1})
        eliminados = adaptador.eliminar(tabla, {"marca": marca})
        assert eliminados == 1
        assert adaptador.buscar(tabla, {"marca": marca}) == []

    def test_operador_igual(self, adaptador, tabla):
        # 'igual' es obligatorio para TODOS los adaptadores (ver consulta.py).
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "n": 5})
        encontrados = adaptador.buscar(tabla, Consulta().igual("marca", marca))
        assert len(encontrados) == 1
        adaptador.eliminar(tabla, {"marca": marca})

    # --- Operadores opcionales -------------------------------------------

    def test_operador_distinto_si_soportado(self, adaptador, tabla):
        if Operador.DISTINTO not in adaptador.OPERADORES_SOPORTADOS:
            pytest.skip("Este adaptador no declara soportar 'distinto'")
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "estado": "activo"})
        encontrados = adaptador.buscar(
            tabla, Consulta().igual("marca", marca).distinto("estado", "inactivo")
        )
        assert len(encontrados) == 1
        adaptador.eliminar(tabla, {"marca": marca})

    def test_operador_mayor_y_menor_que_si_soportado(self, adaptador, tabla):
        if not {Operador.MAYOR_QUE, Operador.MENOR_QUE} <= adaptador.OPERADORES_SOPORTADOS:
            pytest.skip("Este adaptador no declara soportar 'mayor_que'/'menor_que'")
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "n": 10})
        assert len(adaptador.buscar(tabla, Consulta().igual("marca", marca).mayor_que("n", 5))) == 1
        assert len(adaptador.buscar(tabla, Consulta().igual("marca", marca).mayor_que("n", 20))) == 0
        assert len(adaptador.buscar(tabla, Consulta().igual("marca", marca).menor_que("n", 20))) == 1
        adaptador.eliminar(tabla, {"marca": marca})

    def test_operador_en_lista_si_soportado(self, adaptador, tabla):
        if Operador.EN_LISTA not in adaptador.OPERADORES_SOPORTADOS:
            pytest.skip("Este adaptador no declara soportar 'en_lista'")
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "pais": "CO"})
        encontrados = adaptador.buscar(
            tabla, Consulta().igual("marca", marca).en_lista("pais", ["CO", "MX"])
        )
        assert len(encontrados) == 1
        adaptador.eliminar(tabla, {"marca": marca})

    def test_operador_contiene_si_soportado(self, adaptador, tabla):
        if Operador.CONTIENE not in adaptador.OPERADORES_SOPORTADOS:
            pytest.skip("Este adaptador no declara soportar 'contiene'")
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "texto": f"hola {marca} mundo"})
        encontrados = adaptador.buscar(tabla, Consulta().igual("marca", marca).contiene("texto", marca))
        assert len(encontrados) == 1
        adaptador.eliminar(tabla, {"marca": marca})

    # --- Orden, paginación, proyección, cursor ---------------------------

    def test_ordenar_por_si_soportado(self, adaptador, tabla):
        if not adaptador.SOPORTA_ORDEN:
            pytest.skip("Este adaptador no declara soportar ordenar_por")
        marca = _valor_unico()
        for n in (3, 1, 2):
            adaptador.insertar(tabla, {"marca": marca, "n": n})
        encontrados = adaptador.buscar(tabla, Consulta().igual("marca", marca).ordenar("n", "asc"))
        assert [r["n"] for r in encontrados] == [1, 2, 3]
        adaptador.eliminar(tabla, {"marca": marca})

    def test_paginacion_limite_si_soportado(self, adaptador, tabla):
        if not adaptador.SOPORTA_PAGINACION:
            pytest.skip("Este adaptador no declara soportar paginación")
        marca = _valor_unico()
        for n in range(5):
            adaptador.insertar(tabla, {"marca": marca, "n": n})
        pagina = adaptador.buscar(tabla, Consulta().igual("marca", marca).paginar(limite=2))
        assert len(pagina) == 2
        adaptador.eliminar(tabla, {"marca": marca})

    def test_proyeccion_si_soportada(self, adaptador, tabla):
        if not adaptador.SOPORTA_PROYECCION:
            pytest.skip("Este adaptador no declara soportar proyección")
        marca = _valor_unico()
        adaptador.insertar(tabla, {"marca": marca, "secreto": "no debería verse", "publico": "sí"})
        encontrados = adaptador.buscar(
            tabla, Consulta().igual("marca", marca).seleccionar("marca", "publico")
        )
        assert "secreto" not in encontrados[0]
        assert encontrados[0]["publico"] == "sí"
        adaptador.eliminar(tabla, {"marca": marca})

    def test_cursor_si_soportado(self, adaptador, tabla):
        if not adaptador.SOPORTA_CURSOR:
            pytest.skip("Este adaptador no declara soportar paginación por cursor")
        marca = _valor_unico()
        for n in range(3):
            adaptador.insertar(tabla, {"marca": marca, "n": n})

        vistos = []
        cursor = None
        while True:
            consulta = Consulta().igual("marca", marca).ordenar("n", "asc").paginar(limite=1).desde_cursor(cursor)
            pagina = adaptador.buscar(tabla, consulta)
            if not pagina:
                break
            vistos.append(pagina[0]["n"])
            cursor = pagina[0]["n"]
        assert vistos == [0, 1, 2]
        adaptador.eliminar(tabla, {"marca": marca})

    # --- Lotes, upsert, iterar --------------------------------------------

    def test_insertar_muchos(self, adaptador, tabla):
        marca = _valor_unico()
        ids = adaptador.insertar_muchos(tabla, [{"marca": marca, "n": 1}, {"marca": marca, "n": 2}])
        assert len(ids) == 2
        assert len(adaptador.buscar(tabla, {"marca": marca})) == 2
        adaptador.eliminar(tabla, {"marca": marca})

    def test_actualizar_muchos(self, adaptador, tabla):
        marca = _valor_unico()
        id1 = adaptador.insertar(tabla, {"marca": marca, "n": 1})
        id2 = adaptador.insertar(tabla, {"marca": marca, "n": 2})
        total = adaptador.actualizar_muchos(
            tabla, [({"id": id1}, {"n": 10}), ({"id": id2}, {"n": 20})]
        )
        assert total == 2
        adaptador.eliminar(tabla, {"marca": marca})

    def test_upsert_inserta_y_luego_actualiza(self, adaptador, tabla):
        marca = _valor_unico()
        r1 = adaptador.upsert(tabla, {"marca": marca}, {"n": 1})
        assert r1.operacion == "insertar"
        r2 = adaptador.upsert(tabla, {"marca": marca}, {"n": 2})
        assert r2.operacion == "actualizar"
        assert adaptador.buscar(tabla, {"marca": marca})[0]["n"] == 2
        adaptador.eliminar(tabla, {"marca": marca})

    def test_upsert_rechaza_operadores_distintos_de_igual(self, adaptador, tabla):
        with pytest.raises(ErrorDeConsulta):
            adaptador.upsert(tabla, Consulta().mayor_que("n", 1), {"n": 1})

    def test_iterar_recorre_todo(self, adaptador, tabla):
        marca = _valor_unico()
        for n in range(5):
            adaptador.insertar(tabla, {"marca": marca, "n": n})
        vistos = sorted(r["n"] for r in adaptador.iterar(tabla, {"marca": marca}, tamano_lote=2))
        assert vistos == [0, 1, 2, 3, 4]
        adaptador.eliminar(tabla, {"marca": marca})

    # --- Transacciones reales (opcional) ----------------------------------

    def test_transaccion_si_soportada(self, adaptador, tabla):
        if not adaptador.SOPORTA_TRANSACCION:
            pytest.skip("Este adaptador no declara soportar transacciones reales")
        marca = _valor_unico()
        id_creado = adaptador.insertar(tabla, {"marca": marca, "n": 1})
        with adaptador.transaccion() as tx:
            tx.actualizar(tabla, {"id": id_creado}, {"n": 2})
        assert adaptador.buscar(tabla, {"id": id_creado})[0]["n"] == 2
        adaptador.eliminar(tabla, {"marca": marca})

    # --- Lo básico que toda conexión debe cumplir -------------------------

    def test_probar_conexion_devuelve_true(self, adaptador):
        assert adaptador.probar_conexion() is True
