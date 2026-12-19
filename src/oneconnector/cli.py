"""
CLI `oneconnector` (Fase 9).

Uso:
    oneconnector listar
    oneconnector probar [--base NOMBRE]
    oneconnector consultar BASE TABLA [--filtro '{"campo": "valor"}'] [--limite N] [--formato tabla|json]
    oneconnector generar-esquema --base BASE --tabla TABLA [--clase NombreClase]

Todos los comandos leen `config/databases.yaml` + `.env` por defecto
(usa `--config`/`--env` para otra ruta). Se registra como el comando
`oneconnector` al instalar el paquete (ver `[project.scripts]` en
`pyproject.toml`), con `oc` como alias corto; también se puede correr
sin instalar con `python -m oneconnector.cli`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from . import GestorBases, __version__
from .consulta import normalizar_consulta
from .esquema import generar_modelo_desde_tabla
from .exceptions import ErrorConectorDB


def _adaptador_real(adaptador: Any) -> Any:
    """Si `adaptador` está envuelto (caché, redacción, esquema, idempotencia...), llega hasta el real."""
    while hasattr(adaptador, "adaptador"):
        adaptador = adaptador.adaptador
    return adaptador


def _gestor(args: argparse.Namespace) -> GestorBases:
    gestor = GestorBases()
    gestor.cargar_desde_config(ruta_yaml=args.config, ruta_env=args.env)
    return gestor


def _marca(ok: bool) -> str:
    return "OK  " if ok else "FALLA"


def comando_listar(args: argparse.Namespace) -> int:
    gestor = _gestor(args)
    try:
        estados = gestor.probar_todas()
        if not estados:
            print("(no hay bases configuradas)")
            return 0
        for nombre in sorted(estados):
            print(f"{_marca(estados[nombre])}  {nombre}")
        return 0
    finally:
        gestor.cerrar_todas()


def comando_probar(args: argparse.Namespace) -> int:
    gestor = _gestor(args)
    try:
        if args.base:
            try:
                adaptador = gestor.obtener(args.base)
            except ErrorConectorDB as error:
                print(f"error: {error}", file=sys.stderr)
                return 1
            ok = adaptador.probar_conexion()
            print(f"{_marca(ok)}  {args.base}")
            return 0 if ok else 1

        estados = gestor.probar_todas()
        for nombre in sorted(estados):
            print(f"{_marca(estados[nombre])}  {nombre}")
        return 0 if all(estados.values()) else 1
    finally:
        gestor.cerrar_todas()


def comando_consultar(args: argparse.Namespace) -> int:
    gestor = _gestor(args)
    try:
        try:
            adaptador = gestor.obtener(args.base)
        except ErrorConectorDB as error:
            print(f"error: {error}", file=sys.stderr)
            return 1

        try:
            filtro_dict = json.loads(args.filtro) if args.filtro else {}
        except json.JSONDecodeError as error:
            print(f"error: --filtro no es JSON válido: {error}", file=sys.stderr)
            return 1

        consulta = normalizar_consulta(filtro_dict)
        if args.limite is not None:
            consulta.paginar(limite=args.limite)

        try:
            registros = adaptador.buscar(args.tabla, consulta)
        except ErrorConectorDB as error:
            print(f"error: {error}", file=sys.stderr)
            return 1

        if args.formato == "json":
            print(json.dumps(registros, default=str, ensure_ascii=False, indent=2))
        else:
            _imprimir_tabla(registros)
        return 0
    finally:
        gestor.cerrar_todas()


def _imprimir_tabla(registros: list[dict[str, Any]]) -> None:
    if not registros:
        print("(sin resultados)")
        return
    columnas = list(registros[0].keys())
    anchos = {columna: len(columna) for columna in columnas}
    for registro in registros:
        for columna in columnas:
            anchos[columna] = max(anchos[columna], len(str(registro.get(columna, ""))))

    encabezado = " | ".join(columna.ljust(anchos[columna]) for columna in columnas)
    print(encabezado)
    print("-" * len(encabezado))
    for registro in registros:
        print(" | ".join(str(registro.get(columna, "")).ljust(anchos[columna]) for columna in columnas))


def comando_generar_esquema(args: argparse.Namespace) -> int:
    gestor = _gestor(args)
    try:
        try:
            adaptador = _adaptador_real(gestor.obtener(args.base))
        except ErrorConectorDB as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        if not hasattr(adaptador, "_tabla"):
            print(
                f"error: la base '{args.base}' no es una base SQL "
                f"(este comando solo sirve para bases SQL, que tienen estructura fija)",
                file=sys.stderr,
            )
            return 1
        try:
            codigo = generar_modelo_desde_tabla(adaptador, args.tabla, nombre_clase=args.clase)
        except ErrorConectorDB as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(codigo, end="")
        return 0
    finally:
        gestor.cerrar_todas()


def _agregar_argumentos_comunes(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--config",
        default=os.environ.get("RUTA_CONFIG_YAML", "config/databases.yaml"),
        help="Ruta a databases.yaml (por defecto: config/databases.yaml)",
    )
    subparser.add_argument(
        "--env",
        default=os.environ.get("RUTA_ENV", ".env"),
        help="Ruta al archivo .env (por defecto: .env)",
    )


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oneconnector", description="CLI de OneConnector (conector universal de bases de datos)."
    )
    parser.add_argument("--version", action="version", version=f"oneconnector {__version__}")
    subparsers = parser.add_subparsers(dest="comando", required=True)

    sp_listar = subparsers.add_parser("listar", help="Lista las bases configuradas y si cada una responde.")
    _agregar_argumentos_comunes(sp_listar)
    sp_listar.set_defaults(func=comando_listar)

    sp_probar = subparsers.add_parser("probar", help="Prueba la conexión de una base (o de todas).")
    sp_probar.add_argument("--base", default=None, help="Nombre de la base a probar (por defecto, todas).")
    _agregar_argumentos_comunes(sp_probar)
    sp_probar.set_defaults(func=comando_probar)

    sp_consultar = subparsers.add_parser("consultar", help="Corre buscar() contra una tabla/colección.")
    sp_consultar.add_argument("base", help="Nombre de la base, como está en databases.yaml.")
    sp_consultar.add_argument("tabla", help="Nombre de la tabla/colección.")
    sp_consultar.add_argument(
        "--filtro", default=None, help='Filtro de igualdad como JSON, ej: \'{"estado": "pagado"}\''
    )
    sp_consultar.add_argument("--limite", type=int, default=None, help="Máximo de registros a traer.")
    sp_consultar.add_argument("--formato", choices=["tabla", "json"], default="tabla")
    _agregar_argumentos_comunes(sp_consultar)
    sp_consultar.set_defaults(func=comando_consultar)

    sp_esquema = subparsers.add_parser(
        "generar-esquema", help="Genera un modelo de Pydantic a partir de una tabla SQL existente."
    )
    sp_esquema.add_argument("--base", required=True)
    sp_esquema.add_argument("--tabla", required=True)
    sp_esquema.add_argument("--clase", default=None, help="Nombre de la clase generada.")
    _agregar_argumentos_comunes(sp_esquema)
    sp_esquema.set_defaults(func=comando_generar_esquema)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
