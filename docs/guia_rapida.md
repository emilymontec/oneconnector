# Guía rápida

Define las conexiones en `config/databases.yaml`. Por ejemplo, una base
SQLite local:

```yaml
bases_datos:
  local:
    tipo: sqlite
    url: sqlite:///./datos.db
```

Carga esa configuración y utiliza el gestor para acceder a la base:

```python
from oneconnector import GestorBases

gestor = GestorBases()
gestor.cargar_desde_config("config/databases.yaml", ".env")

adaptador = gestor.obtener("local")
adaptador.insertar("usuarios", {"nombre": "Ada"})
usuarios = adaptador.buscar("usuarios")

gestor.cerrar_todas()
```

Los adaptadores exponen también métodos para actualizar y eliminar
registros. Los motores que requieren controladores adicionales se instalan
con el extra correspondiente.
