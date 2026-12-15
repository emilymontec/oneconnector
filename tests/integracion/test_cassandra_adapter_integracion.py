"""
Pruebas de integración de `AdaptadorCassandra` contra una Cassandra
real (testcontainers), usando la suite de contrato (Fase 8).
"""

import pytest

from universal_db.adapters.cassandra_adapter import AdaptadorCassandra

from ..contrato_adaptador import ContratoAdaptador
from .conftest import requiere_docker

pytestmark = [pytest.mark.integracion, requiere_docker]

_KEYSPACE = "pruebas_contrato"
_TABLA = "contrato_pruebas"


@pytest.fixture(scope="module")
def keyspace_y_tabla_creados(cassandra_contact_points):
    """Cassandra no crea keyspaces/tablas solo: hay que declarar el esquema de antemano."""
    from cassandra.cluster import Cluster

    contact_points, puerto = cassandra_contact_points
    cluster = Cluster(contact_points, port=puerto)
    sesion = cluster.connect()
    sesion.execute(
        f"CREATE KEYSPACE IF NOT EXISTS {_KEYSPACE} "
        f"WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}}"
    )
    sesion.execute(
        f'CREATE TABLE IF NOT EXISTS {_KEYSPACE}."{_TABLA}" ('
        f'id text PRIMARY KEY, marca text, valor int, n int, estado text, '
        f'pais text, texto text, secreto text, publico text)'
    )
    cluster.shutdown()
    return contact_points, puerto


class TestAdaptadorCassandra(ContratoAdaptador):
    @pytest.fixture
    def tabla(self):
        return _TABLA

    @pytest.fixture
    def adaptador(self, keyspace_y_tabla_creados):
        contact_points, puerto = keyspace_y_tabla_creados
        adaptador = AdaptadorCassandra(
            puntos_contacto=contact_points, keyspace=_KEYSPACE, puerto=puerto
        )
        yield adaptador
        adaptador.cerrar()


def test_insertar_rechaza_id_duplicado_con_lwt(keyspace_y_tabla_creados):
    """Prueba propia: el IF NOT EXISTS (LWT) de insertar() detecta duplicados."""
    from universal_db.exceptions import ErrorDeConsulta

    contact_points, puerto = keyspace_y_tabla_creados
    adaptador = AdaptadorCassandra(puntos_contacto=contact_points, keyspace=_KEYSPACE, puerto=puerto)
    try:
        id_creado = adaptador.insertar(_TABLA, {"id": "id-fijo-de-prueba", "marca": "lwt"})
        with pytest.raises(ErrorDeConsulta):
            adaptador.insertar(_TABLA, {"id": id_creado, "marca": "otro intento"})
    finally:
        adaptador.eliminar(_TABLA, {"marca": "lwt"})
        adaptador.cerrar()
