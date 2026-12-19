# Instalación

Instala el paquete base y los extras correspondientes a los motores que
vayas a utilizar:

```bash
pip install "oneconnector[postgresql,mongodb,redis]"
```

Los extras disponibles incluyen `postgresql`, `mysql`, `sqlite`, `mongodb`,
`firebase`, `redis`, `dynamodb`, `elasticsearch` y `cassandra`. Para
desarrollo desde el repositorio, instala las dependencias con:

```bash
pip install -r requirements-dev.txt
```

La configuración de conexiones se guarda en `config/databases.yaml`; usa
variables de entorno para credenciales y valores sensibles.
