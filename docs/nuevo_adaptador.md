# Agregar un adaptador

Un adaptador implementa el contrato `AdaptadorBase` de
`src/oneconnector/base_adapter.py`. Debe proporcionar las operaciones de
búsqueda, inserción, actualización y eliminación, además de comprobar la
conexión y cerrar los recursos que posea. Mantén el formato de resultados y
los errores coherentes con los adaptadores existentes.

Para integrarlo en OneConnector:

1. Implementa el adaptador en un módulo bajo `src/oneconnector/adapters/`.
2. Añade la selección del nuevo tipo en `factory.py`.
3. Añade las dependencias como un extra de `pyproject.toml`.
4. Cubre el contrato común y las particularidades del motor con pruebas.

Las operaciones por lotes y las transacciones deben respetar las garantías
que realmente ofrece el motor; no declares atomicidad si el backend no la
proporciona.
