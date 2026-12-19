"""Pruebas de `api/main.py` (Fase 9 lo expone, Fase 4 lo asegura).

Usa `tipo: memoria` para no depender de Postgres/Mongo/Redis reales
(esas quedan para `tests/integracion/`). Un solo cliente HTTP para todo
el módulo: cada test deja la base "ventas" con los datos que creó, así
que se ordenan con cuidado y no asumen un estado vacío entre sí salvo
donde se indica.
"""

import importlib
import os
import sys

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def cliente_http(tmp_path_factory):
    directorio = tmp_path_factory.mktemp("config_api")

    ruta_yaml = directorio / "databases.yaml"
    ruta_yaml.write_text(
        "bases_datos:\n" "  ventas:\n" "    tipo: memoria\n",
        encoding="utf-8",
    )

    ruta_clientes = directorio / "clientes.yaml"
    ruta_clientes.write_text(
        "clientes:\n"
        "  app_pruebas:\n"
        "    api_key: clave-de-pruebas\n"
        "    permisos:\n"
        "      ventas:\n"
        '        tablas: "*"\n'
        "        operaciones: [buscar, insertar, actualizar, eliminar]\n"
        "  app_solo_lectura:\n"
        "    api_key: clave-solo-lectura\n"
        "    permisos:\n"
        "      ventas:\n"
        "        tablas: [pedidos]\n"
        "        operaciones: [buscar]\n"
        "  app_base_fantasma:\n"
        "    api_key: clave-base-fantasma\n"
        "    permisos:\n"
        "      fantasma:\n"
        '        tablas: "*"\n'
        "        operaciones: [buscar]\n",
        encoding="utf-8",
    )

    ruta_env = directorio / ".env"
    ruta_env.write_text("", encoding="utf-8")

    os.environ["RUTA_CONFIG_YAML"] = str(ruta_yaml)
    os.environ["RUTA_CONFIG_CLIENTES"] = str(ruta_clientes)
    os.environ["RUTA_ENV"] = str(ruta_env)

    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    import api.main as modulo_api

    importlib.reload(modulo_api)  # por si un test anterior (en otro módulo) ya importó api.main

    with TestClient(modulo_api.app) as client:
        yield client


HEADERS_RW = {"X-API-Key": "clave-de-pruebas"}
HEADERS_SOLO_LECTURA = {"X-API-Key": "clave-solo-lectura"}
HEADERS_BASE_FANTASMA = {"X-API-Key": "clave-base-fantasma"}


# --- salud / métricas: no requieren API key -----------------------------


def test_salud_viva_no_requiere_api_key(cliente_http):
    respuesta = cliente_http.get("/salud/viva")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"vivo": True}


def test_salud_lista_reporta_la_base_memoria_arriba(cliente_http):
    respuesta = cliente_http.get("/salud/lista")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"ventas": True}


def test_metricas_no_requiere_api_key(cliente_http):
    respuesta = cliente_http.get("/metricas")
    assert respuesta.status_code == 200


# --- autenticación / autorización ---------------------------------------


def test_sin_api_key_devuelve_401(cliente_http):
    respuesta = cliente_http.post("/ventas/pedidos/buscar", json={"filtro": {}})
    assert respuesta.status_code == 401


def test_api_key_invalida_devuelve_401(cliente_http):
    respuesta = cliente_http.post(
        "/ventas/pedidos/buscar", json={"filtro": {}}, headers={"X-API-Key": "no-existe"}
    )
    assert respuesta.status_code == 401


def test_cliente_de_solo_lectura_no_puede_insertar(cliente_http):
    respuesta = cliente_http.post(
        "/ventas/pedidos", json={"datos": {"cliente": "Ana"}}, headers=HEADERS_SOLO_LECTURA
    )
    assert respuesta.status_code == 403


def test_base_inexistente_sin_permiso_devuelve_403_no_404(cliente_http):
    """La autorización se revisa ANTES de buscar la base (ver `_autorizar`
    vs. `_obtener_adaptador` en cada endpoint): a propósito, para no
    revelarle a un cliente sin permiso si una base existe o no — un 404
    distinguiría "no existe" de "existe pero no tienes acceso"."""
    respuesta = cliente_http.post("/no_existe/algo/buscar", json={"filtro": {}}, headers=HEADERS_RW)
    assert respuesta.status_code == 403


def test_base_inexistente_con_permiso_de_otra_base_tambien_devuelve_403(cliente_http):
    # app_pruebas solo tiene permisos sobre "ventas" (y dentro de ella,
    # cualquier tabla) -- "no_existe" nunca aparece en su config de
    # permisos, así que cae en el mismo "deny by default".
    respuesta = cliente_http.post("/no_existe/pedidos/buscar", json={"filtro": {}}, headers=HEADERS_RW)
    assert respuesta.status_code == 403


def test_base_con_permiso_pero_no_registrada_en_el_gestor_devuelve_404(cliente_http):
    """Caso distinto del anterior: aquí SÍ hay permiso configurado para
    "fantasma" (así que pasa `_autorizar`), pero esa base nunca se
    registró en `databases.yaml`/el gestor -- ahí sí corresponde 404."""
    respuesta = cliente_http.post("/fantasma/algo/buscar", json={"filtro": {}}, headers=HEADERS_BASE_FANTASMA)
    assert respuesta.status_code == 404


def test_base_existente_tabla_sin_permiso_devuelve_403(cliente_http):
    respuesta = cliente_http.post("/ventas/pedidos/buscar", json={"filtro": {}}, headers=HEADERS_SOLO_LECTURA)
    assert respuesta.status_code == 200  # este cliente SÍ puede "buscar" en "pedidos"
    respuesta = cliente_http.post(
        "/ventas/otra_tabla_no_permitida/buscar", json={"filtro": {}}, headers=HEADERS_SOLO_LECTURA
    )
    assert respuesta.status_code == 403


# --- CRUD básico (tipo: memoria) ----------------------------------------


def test_insertar_y_buscar(cliente_http):
    respuesta = cliente_http.post(
        "/ventas/pedidos", json={"datos": {"cliente": "Ana", "estado": "pagado"}}, headers=HEADERS_RW
    )
    assert respuesta.status_code == 200
    id_creado = respuesta.json()["id"]

    respuesta = cliente_http.post(
        "/ventas/pedidos/buscar", json={"filtro": {"estado": "pagado"}}, headers=HEADERS_RW
    )
    assert respuesta.status_code == 200
    encontrados = respuesta.json()
    assert any(p["id"] == id_creado and p["cliente"] == "Ana" for p in encontrados)


def test_actualizar(cliente_http):
    id_creado = cliente_http.post(
        "/ventas/pedidos", json={"datos": {"cliente": "Beto", "estado": "pendiente"}}, headers=HEADERS_RW
    ).json()["id"]

    respuesta = cliente_http.put(
        "/ventas/pedidos",
        json={"filtro": {"id": id_creado}, "datos": {"estado": "pagado"}},
        headers=HEADERS_RW,
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"modificados": 1}


def test_eliminar(cliente_http):
    id_creado = cliente_http.post(
        "/ventas/pedidos", json={"datos": {"cliente": "Caro"}}, headers=HEADERS_RW
    ).json()["id"]

    respuesta = cliente_http.request(
        "DELETE", "/ventas/pedidos", json={"filtro": {"id": id_creado}}, headers=HEADERS_RW
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"eliminados": 1}


def test_upsert_requiere_permiso_de_insertar_y_actualizar(cliente_http):
    # app_solo_lectura solo tiene "buscar": debe rechazar el upsert.
    respuesta = cliente_http.post(
        "/ventas/pedidos/upsert",
        json={"filtro": {"codigo": "x"}, "datos": {"n": 1}},
        headers=HEADERS_SOLO_LECTURA,
    )
    assert respuesta.status_code == 403


def test_upsert_con_permisos_completos(cliente_http):
    respuesta = cliente_http.post(
        "/ventas/pedidos/upsert",
        json={"filtro": {"codigo": "unico-1"}, "datos": {"codigo": "unico-1", "n": 1}},
        headers=HEADERS_RW,
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["operacion"] in ("insertar", "actualizar")


# --- validación de entrada: actualizar_muchos (hallazgo de la Fase 11) --


def test_actualizar_muchos_con_par_valido(cliente_http):
    id1 = cliente_http.post("/ventas/pedidos", json={"datos": {"n": 1}}, headers=HEADERS_RW).json()["id"]
    respuesta = cliente_http.put(
        "/ventas/pedidos/lote",
        json={"actualizaciones": [[{"id": id1}, {"n": 2}]]},
        headers=HEADERS_RW,
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {"modificados": 1}


def test_actualizar_muchos_con_par_incompleto_devuelve_422_no_500(cliente_http):
    """Antes de la corrección, una entrada con 1 elemento pasaba la
    validación de Pydantic y reventaba con IndexError (500) al hacer
    `par[1]` en el endpoint — ahora el validador lo rechaza con 422."""
    respuesta = cliente_http.put(
        "/ventas/pedidos/lote",
        json={"actualizaciones": [[{"id": 1}]]},  # falta 'datos'
        headers=HEADERS_RW,
    )
    assert respuesta.status_code == 422


def test_actualizar_muchos_con_tres_elementos_tambien_devuelve_422(cliente_http):
    respuesta = cliente_http.put(
        "/ventas/pedidos/lote",
        json={"actualizaciones": [[{"id": 1}, {"n": 1}, {"sobra": True}]]},
        headers=HEADERS_RW,
    )
    assert respuesta.status_code == 422
