# Interfaz de línea de comandos

Al instalar el paquete se incluyen `oneconnector` y su alias `oc`:

```bash
oneconnector listar
oneconnector probar --base ventas
oneconnector consultar ventas pedidos --limite 5
oneconnector generar-esquema --base ventas --tabla pedidos
```

Los comandos leen `config/databases.yaml` y `.env` por defecto. Usa
`--config` y `--env` para indicar rutas alternativas. `consultar` acepta
`--filtro` con un objeto JSON, `--limite` y `--formato tabla|json`.

También puedes invocar la CLI sin instalar el comando:

```bash
python -m oneconnector.cli --help
```
