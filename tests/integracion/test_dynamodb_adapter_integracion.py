"""
Pruebas de integración de `AdaptadorDynamoDB` contra DynamoDB Local real
(testcontainers), usando la suite de contrato (Fase 8).
"""

import boto3
import pytest

from oneconnector.adapters.dynamodb_adapter import AdaptadorDynamoDB

from ..contrato_adaptador import ContratoAdaptador
from .conftest import requiere_docker

pytestmark = [pytest.mark.integracion, requiere_docker]

_NOMBRE_TABLA = "contrato_pruebas"
_CREDENCIAL_LOCAL = "local"


@pytest.fixture(autouse=True)
def credenciales_emulador_dynamodb(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", _CREDENCIAL_LOCAL)
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", _CREDENCIAL_LOCAL)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)


@pytest.fixture(scope="module")
def tabla_creada(dynamodb_local_url):
    """DynamoDB Local no crea tablas solo: hay que declarar el esquema de antemano."""
    cliente = boto3.client(
        "dynamodb",
        region_name="us-east-1",
        endpoint_url=dynamodb_local_url,
        aws_access_key_id=_CREDENCIAL_LOCAL,
        aws_secret_access_key=_CREDENCIAL_LOCAL,
    )
    cliente.create_table(
        TableName=_NOMBRE_TABLA,
        KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST",
    )
    cliente.get_waiter("table_exists").wait(TableName=_NOMBRE_TABLA)
    return dynamodb_local_url


class TestAdaptadorDynamoDB(ContratoAdaptador):
    @pytest.fixture
    def tabla(self):
        return _NOMBRE_TABLA

    @pytest.fixture
    def adaptador(self, tabla_creada):
        adaptador = AdaptadorDynamoDB(region="us-east-1", endpoint_url=tabla_creada, prefijo_tabla="")
        yield adaptador
        adaptador.cerrar()


def test_insertar_muchos_es_atomico_con_id_duplicado(tabla_creada):
    """Prueba propia de este adaptador: transact_write_items rechaza todo el lote si un id ya existe."""
    from oneconnector.exceptions import ErrorDeConsulta

    adaptador = AdaptadorDynamoDB(region="us-east-1", endpoint_url=tabla_creada)
    id_existente = adaptador.insertar(_NOMBRE_TABLA, {"marca": "atomico-dynamo"})
    try:
        with pytest.raises(ErrorDeConsulta):
            adaptador.insertar_muchos(_NOMBRE_TABLA, [{"id": "otro-nuevo-id"}, {"id": id_existente}])
        # El primer item de la transacción NO quedó insertado: todo o nada.
        assert adaptador.buscar(_NOMBRE_TABLA, {"id": "otro-nuevo-id"}) == []
    finally:
        adaptador.eliminar(_NOMBRE_TABLA, {"id": id_existente})
        adaptador.cerrar()
