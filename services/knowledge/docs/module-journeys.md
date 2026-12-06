# Recorrido integrado de Knowledge — #267

`tests/test_module_journeys.py` recorre borrador → edición → publicación →
búsqueda/soluciones → uso/reintento → archivo sobre las rutas reales de KB.
Complementa las suites por operación y #135. **Valoración pendiente de #264**:
no crea votos, simula su API ni acredita el recorrido completo de #267.

## Ejecución reproducible

Aplicar la [preparación y limpieza de QA](../../problems/docs/module-journeys.md)
a una copia privada de `services/knowledge`, con su propio PostgreSQL desechable,
rol y `.env` de ensayo según [dotenv.md](dotenv.md). Nunca reutilizar la BD,
credenciales o `.env` de Problems ni el archivo operativo de KB. Las migraciones
de KB deben incluir el almacenamiento de usos. Desde esa copia:

```bash
uv sync --frozen
uv run --frozen pytest -o addopts= -q --tb=short tests/test_module_journeys.py
```

Se esperan **2 pruebas aprobadas**, sin skips y con PostgreSQL. Se requiere la
composición de rutas integrada por PR #402; estas pruebas no dependen de PR #404
ni incorporan sus regresiones de paginación. No se ejecuta cobertura global ni
se altera el umbral de `make test`. Retirar recursos propios también ante error.

| Paso | Comprobación |
|---|---|
| Sin JWT / administrador sin matriz | 401/403, sin filas nuevas |
| Crear y editar borrador | 201/200; autor del JWT, categoría local y visibilidad persistidas |
| Consultar borrador como lector / buscar | 404 y ambas búsquedas vacías |
| Publicar como lector / editor y repetir | 403 sin cambio / 200; reintento conserva representación |
| Detalle y búsqueda de publicado | 200; ID correcto en artículos y soluciones, sin crear usos |
| Editar publicado | 409 |
| Confirmar uso y repetir misma interacción | 201/200, mismo ID/fecha; una fila con actor/empresa del JWT |
| Confirmar sin permiso | 403; contador sin cambios |
| Archivar → detalle/búsqueda/uso | 200 → 404/listas vacías/404, incluido reintento; uso anterior preservado |

`signed_client` y `article_test_policy` existentes aportan firma RSA efímera,
JWT verificado y transporte JWKS simulado. Las asociaciones positivas de
permisos/audiencias se agregan **solo en fixtures**, sin conceder privilegios
de producción ni usar `force_authenticate`. El fixture de categorías prepara
datos de dominio locales; no afirma que exista un catálogo HTTP nuevo.

APIClient pasa por rutas y lógica reales en proceso y persiste en PostgreSQL;
no acredita TCP, Accesos remoto, UI, consumidores, Jenkins ni testing. No importa
código ni accede a bases de otros servicios. Registrar commit, versiones,
comandos, resultados y fallos; la evidencia de estas dos pruebas no se suma a
corridas históricas. Los permisos acordados, valoración y ensayo externo siguen
pendientes: no cerrar #267 por este incremento.
