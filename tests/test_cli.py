from __future__ import annotations

import argparse
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from oneconnector import cli
from oneconnector.exceptions import BaseDeDatosNoRegistrada, ErrorDeConsulta


def _args(*argv: str) -> argparse.Namespace:
    return cli.construir_parser().parse_args(list(argv))


class GestorFalso:
    def __init__(self, adaptador=None, estados=None, error=None):
        self.adaptador = adaptador
        self.estados = estados or {}
        self.error = error
        self.cerrado = False

    def obtener(self, nombre):
        if self.error:
            raise self.error
        return self.adaptador

    def probar_todas(self):
        return self.estados

    def cerrar_todas(self):
        self.cerrado = True


def test_gestor_carga_configuracion(monkeypatch):
    gestor = Mock()
    monkeypatch.setattr(cli, "GestorBases", Mock(return_value=gestor))
    args = _args("listar", "--config", "bases.yml", "--env", "local.env")

    assert cli._gestor(args) is gestor
    gestor.cargar_desde_config.assert_called_once_with(ruta_yaml="bases.yml", ruta_env="local.env")


def test_main_muestra_version(capsys):
    with pytest.raises(SystemExit) as salida:
        cli.main(["--version"])

    assert salida.value.code == 0
    assert "oneconnector " in capsys.readouterr().out


def test_listar_imprime_estados_ordenados_y_cierra(monkeypatch, capsys):
    gestor = GestorFalso(estados={"zeta": False, "alfa": True})
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["listar"]) == 0
    assert capsys.readouterr().out.splitlines() == ["OK    alfa", "FALLA  zeta"]
    assert gestor.cerrado


def test_listar_sin_bases(monkeypatch, capsys):
    gestor = GestorFalso()
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["listar"]) == 0
    assert capsys.readouterr().out.strip() == "(no hay bases configuradas)"
    assert gestor.cerrado


@pytest.mark.parametrize(
    ("ok", "codigo", "salida"),
    [(True, 0, "OK    ventas"), (False, 1, "FALLA  ventas")],
)
def test_probar_base_especifica(monkeypatch, capsys, ok, codigo, salida):
    adaptador = Mock()
    adaptador.probar_conexion.return_value = ok
    gestor = GestorFalso(adaptador=adaptador)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["probar", "--base", "ventas"]) == codigo
    assert capsys.readouterr().out.strip() == salida
    assert gestor.cerrado


def test_probar_base_inexistente(monkeypatch, capsys):
    gestor = GestorFalso(error=BaseDeDatosNoRegistrada("no existe"))
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["probar", "--base", "fantasma"]) == 1
    assert "error: no existe" in capsys.readouterr().err
    assert gestor.cerrado


@pytest.mark.parametrize(
    ("estados", "codigo"),
    [({"a": True, "b": True}, 0), ({"a": True, "b": False}, 1), ({}, 0)],
)
def test_probar_todas(monkeypatch, capsys, estados, codigo):
    gestor = GestorFalso(estados=estados)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["probar"]) == codigo
    assert gestor.cerrado
    if estados:
        assert len(capsys.readouterr().out.splitlines()) == len(estados)


def test_consultar_imprime_tabla_y_aplica_limite(monkeypatch, capsys):
    adaptador = Mock()
    adaptador.buscar.return_value = [{"id": "1", "nombre": "Ana"}, {"id": "2"}]
    gestor = GestorFalso(adaptador=adaptador)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["consultar", "ventas", "clientes", "--filtro", '{"activo": true}', "--limite", "5"]) == 0
    salida = capsys.readouterr().out
    assert "id | nombre" in salida
    assert "2  |       " in salida
    consulta = adaptador.buscar.call_args.args[1]
    assert consulta.limite == 5
    assert gestor.cerrado


def test_consultar_imprime_json_y_resultado_vacio(monkeypatch, capsys):
    adaptador = Mock()
    adaptador.buscar.return_value = []
    gestor = GestorFalso(adaptador=adaptador)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["consultar", "ventas", "clientes", "--formato", "json"]) == 0
    assert capsys.readouterr().out.strip() == "[]"
    assert gestor.cerrado


@pytest.mark.parametrize(
    ("error", "filtro", "mensaje"),
    [
        (BaseDeDatosNoRegistrada("no existe"), None, "no existe"),
        (None, "{no es json}", "--filtro no es JSON válido"),
    ],
)
def test_consultar_reporta_errores(monkeypatch, capsys, error, filtro, mensaje):
    adaptador = Mock()
    gestor = GestorFalso(adaptador=adaptador, error=error)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)
    argv = ["consultar", "ventas", "clientes"]
    if filtro:
        argv.extend(["--filtro", filtro])

    assert cli.main(argv) == 1
    assert mensaje in capsys.readouterr().err
    assert gestor.cerrado


def test_consultar_reporta_error_del_adaptador(monkeypatch, capsys):
    adaptador = Mock()
    adaptador.buscar.side_effect = ErrorDeConsulta("consulta inválida")
    gestor = GestorFalso(adaptador=adaptador)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["consultar", "ventas", "clientes"]) == 1
    assert "consulta inválida" in capsys.readouterr().err
    assert gestor.cerrado


def test_generar_esquema_desenvuelve_adaptador_y_entrega_codigo(monkeypatch, capsys):
    real = SimpleNamespace(_tabla=Mock())
    envuelto = SimpleNamespace(adaptador=SimpleNamespace(adaptador=real))
    gestor = GestorFalso(adaptador=envuelto)
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)
    generar = Mock(return_value="class Cliente:\n    pass\n")
    monkeypatch.setattr(cli, "generar_modelo_desde_tabla", generar)

    assert cli.main(["generar-esquema", "--base", "ventas", "--tabla", "clientes", "--clase", "Cliente"]) == 0
    assert capsys.readouterr().out == "class Cliente:\n    pass\n"
    generar.assert_called_once_with(real, "clientes", nombre_clase="Cliente")
    assert gestor.cerrado


def test_generar_esquema_rechaza_adaptador_no_sql(monkeypatch, capsys):
    gestor = GestorFalso(adaptador=SimpleNamespace())
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)

    assert cli.main(["generar-esquema", "--base", "cache", "--tabla", "items"]) == 1
    assert "solo sirve para bases SQL" in capsys.readouterr().err
    assert gestor.cerrado


@pytest.mark.parametrize("error_en_generacion", [False, True])
def test_generar_esquema_reporta_errores(monkeypatch, capsys, error_en_generacion):
    adaptador = SimpleNamespace(_tabla=Mock())
    gestor = GestorFalso(
        adaptador=adaptador,
        error=BaseDeDatosNoRegistrada("base ausente") if not error_en_generacion else None,
    )
    monkeypatch.setattr(cli, "_gestor", lambda args: gestor)
    generar = Mock(side_effect=ErrorDeConsulta("tabla ausente") if error_en_generacion else None)
    monkeypatch.setattr(cli, "generar_modelo_desde_tabla", generar)

    assert cli.main(["generar-esquema", "--base", "ventas", "--tabla", "clientes"]) == 1
    salida = capsys.readouterr().err
    assert ("tabla ausente" if error_en_generacion else "base ausente") in salida
    assert gestor.cerrado


def test_imprimir_tabla_vacia(capsys):
    cli._imprimir_tabla([])

    assert capsys.readouterr().out.strip() == "(sin resultados)"
