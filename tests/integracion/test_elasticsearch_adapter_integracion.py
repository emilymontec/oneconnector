"""
Pruebas de integración de `AdaptadorElasticsearch` contra un
Elasticsearch real (testcontainers), usando la suite de contrato
(Fase 8).
"""

import pytest

from universal_db.adapters.elasticsearch_adapter import AdaptadorElasticsearch
from universal_db.consulta import Consulta

from ..contrato_adaptador import ContratoAdaptador
from .conftest import requiere_docker

pytestmark = [pytest.mark.integracion, requiere_docker]


class TestAdaptadorElasticsearch(ContratoAdaptador):
    @pytest.fixture
    def adaptador(self, elasticsearch_url):
        adaptador = AdaptadorElasticsearch(url_conexion=elasticsearch_url, prefijo_indice="pruebas_")
        yield adaptador
        adaptador.cliente.indices.delete(index="pruebas_*", ignore_unavailable=True)
        adaptador.cerrar()


def test_contiene_es_busqueda_de_texto_completo_real(elasticsearch_url):
    """Prueba propia: 'contiene' encuentra por palabras, no solo por subcadena literal."""
    adaptador = AdaptadorElasticsearch(url_conexion=elasticsearch_url, prefijo_indice="pruebas_texto_")
    try:
        adaptador.insertar(
            "articulos", {"titulo": "Cómo migrar una base de datos sin tiempo de inactividad"}
        )
        adaptador.insertar("articulos", {"titulo": "Receta de pan de queso"})

        encontrados = adaptador.buscar("articulos", Consulta().contiene("titulo", "migrar base datos"))
        assert len(encontrados) == 1
        assert "migrar" in encontrados[0]["titulo"].lower()
    finally:
        adaptador.cliente.indices.delete(index="pruebas_texto_*", ignore_unavailable=True)
        adaptador.cerrar()
