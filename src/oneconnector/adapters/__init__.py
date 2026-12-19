"""
Importación PEREZOSA de cada adaptador (Fase 9).

Cada adaptador depende de una librería de terceros distinta
(SQLAlchemy, pymongo, firebase-admin, redis, boto3, elasticsearch,
cassandra-driver). Antes de la Fase 9, `requirements.txt` instalaba
TODAS esas librerías sin importar cuál ibas a usar — mala experiencia
de desarrollo para quien solo necesita, por ejemplo, SQLite. Ahora son
"extras" opcionales de instalación (`pip install
oneconnector[postgresql]`, `[mongodb]`, `[dynamodb]`...;
`[todos]` para instalarlas todas de una vez — ver `pyproject.toml`).

Para que `import oneconnector` siga funcionando aunque falten algunas
de esas librerías, este módulo NUNCA lanza `ImportError` al cargarse:
si la librería de un adaptador no está instalada, `AdaptadorEseMotor`
sigue existiendo como nombre importable, pero es un "adaptador no
disponible" que lanza un `ImportError` con un mensaje claro — recién
al intentar CREARLO (`AdaptadorEseMotor(...)`), no al importar el
paquete. Así, un proyecto que solo usa Postgres puede
`from oneconnector.adapters import AdaptadorDynamoDB` sin tener boto3
instalado; el error (si de verdad intenta usar DynamoDB sin boto3)
llega en el momento y con el mensaje correctos.
"""

from __future__ import annotations

import importlib
from typing import Any


def _cargar(nombre_modulo: str, nombre_clase: str, extra: str) -> Any:
    try:
        modulo = importlib.import_module(f"oneconnector.adapters.{nombre_modulo}")
        return getattr(modulo, nombre_clase)
    except ImportError as error_import:
        # OJO: la variable de "except ... as X" se borra sola al salir de
        # este bloque (lo hace el propio intérprete, para evitar ciclos de
        # referencia) — si la clase de abajo la capturara directamente en
        # su closure, fallaría más tarde con "free variable not associated
        # with a value" al intentar instanciarla (ocurrió al escribir esto:
        # ver el commit que lo corrige). Por eso se guarda la causa en otro
        # nombre (`causa`), que sí sobrevive en el closure.
        causa = error_import
        mensaje = (
            f"{nombre_clase} necesita dependencias que no están instaladas. "
            f"Instálalas con: pip install oneconnector[{extra}]"
        )

        class _AdaptadorNoDisponible:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                raise ImportError(mensaje) from causa

        _AdaptadorNoDisponible.__name__ = nombre_clase
        _AdaptadorNoDisponible.__qualname__ = nombre_clase
        return _AdaptadorNoDisponible


AdaptadorSQL = _cargar("sql_adapter", "AdaptadorSQL", "postgresql")
AdaptadorMongo = _cargar("mongo_adapter", "AdaptadorMongo", "mongodb")
AdaptadorFirebase = _cargar("firebase_adapter", "AdaptadorFirebase", "firebase")
AdaptadorRedis = _cargar("redis_adapter", "AdaptadorRedis", "redis")
AdaptadorDynamoDB = _cargar("dynamodb_adapter", "AdaptadorDynamoDB", "dynamodb")
AdaptadorElasticsearch = _cargar("elasticsearch_adapter", "AdaptadorElasticsearch", "elasticsearch")
AdaptadorCassandra = _cargar("cassandra_adapter", "AdaptadorCassandra", "cassandra")

# AdaptadorMemoria no tiene dependencias externas (solo stdlib): se importa directo.
from .memoria_adapter import AdaptadorMemoria  # noqa: E402

__all__ = [
    "AdaptadorSQL",
    "AdaptadorMongo",
    "AdaptadorFirebase",
    "AdaptadorRedis",
    "AdaptadorMemoria",
    "AdaptadorDynamoDB",
    "AdaptadorElasticsearch",
    "AdaptadorCassandra",
]
