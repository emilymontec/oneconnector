"""
Pruebas del factory: solo revisan que elija el adaptador correcto y
que lance errores claros si falta configuración, sin conectar de
verdad a ninguna base (eso se prueba en test_adapters.py).
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from oneconnector.exceptions import ErrorDeConfiguracion, TipoDeBaseNoSoportado
from oneconnector.factory import FabricaAdaptadores


def test_tipo_no_soportado_lanza_error():
    # "cassandra" es un tipo soportado desde la Fase 8; se usa un tipo
    # que no existe en ningún adaptador para probar este caso.
    with pytest.raises(TipoDeBaseNoSoportado):
        FabricaAdaptadores.crear("rara", {"tipo": "motor_inexistente"})


def test_falta_tipo_lanza_error_de_configuracion():
    with pytest.raises(ErrorDeConfiguracion):
        FabricaAdaptadores.crear("sin_tipo", {"url": "algo"})


def test_mongo_sin_base_lanza_error_de_configuracion():
    with pytest.raises(ErrorDeConfiguracion):
        FabricaAdaptadores.crear("logs", {"tipo": "mongodb", "url": "mongodb://localhost"})


def test_postgres_sin_url_lanza_error_de_configuracion():
    with pytest.raises(ErrorDeConfiguracion):
        FabricaAdaptadores.crear("ventas", {"tipo": "postgresql"})


def test_redis_sin_url_lanza_error_de_configuracion():
    with pytest.raises(ErrorDeConfiguracion):
        FabricaAdaptadores.crear("cache_sesiones", {"tipo": "redis"})
