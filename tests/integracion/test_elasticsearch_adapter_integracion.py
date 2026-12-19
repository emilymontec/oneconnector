"""
Pruebas de integración de `AdaptadorElasticsearch` contra un
Elasticsearch real (testcontainers), usando la suite de contrato
(Fase 8).
"""

import pytest

from oneconnector.adapters.elasticsearch_adapter import AdaptadorElasticsearch
from oneconnector.consulta import Consulta

from ..contrato_adaptador import ContratoAdaptador
from .conftest import requiere_docker

pytestmark = [pytest.mark.integracion, requiere_docker]


def _eliminar_indices_de_prueba(cliente, prefijo: str) -> None:
    indices = cliente.cat.indices(index=f"{prefijo}*", format="json")
    nombres = [indice["index"] for indice in indices]
    if nombres:
        cliente.indices.delete(index=nombres, ignore_unavailable=True)


class TestAdaptadorElasticsearch(ContratoAdaptador):
    @pytest.fixture
    def adaptador(self, elasticsearch_url):
        adaptador = AdaptadorElasticsearch(url_conexion=elasticsearch_url, prefijo_indice="pruebas_")
        yield adaptador
        try:
            _eliminar_indices_de_prueba(adaptador.cliente, "pruebas_")
        finally:
            adaptador.cerrar()


def test_contiene_es_busqueda_de_texto_completo_real(elasticsearch_url):
    """Prueba propia: 'contiene' encuentra por palabras, no solo por subcadena literal."""
    adaptador = AdaptadorElasticsearch(url_conexion=elasticsearch_url, prefijo_indice="pruebas_texto_")
    try:
        adaptador.insertar("articulos", {"titulo": "Cómo migrar una base de datos sin tiempo de inactividad"})
        adaptador.insertar("articulos", {"titulo": "Receta de pan de queso"})

        encontrados = adaptador.buscar("articulos", Consulta().contiene("titulo", "migrar base datos"))
        assert len(encontrados) == 1
        assert "migrar" in encontrados[0]["titulo"].lower()
    finally:
        try:
            _eliminar_indices_de_prueba(adaptador.cliente, "pruebas_texto_")
        finally:
            adaptador.cerrar()
