# Migraciones compatibles con el rollback

## Objetivo

Que cualquier versión se pueda revertir con `helm rollback` sin perder datos ni dejar un servicio a medias. Aplica a todos los servicios con base de datos. Relacionado con el issue #372, con [`rollback.md`](rollback.md) y con [`despliegue-produccion.md`](despliegue-produccion.md).

## Por qué hace falta

`helm rollback` regresa las imágenes, no la base de datos. Cuando la versión anterior (N-1) vuelve a arrancar:

- su initContainer corre `manage.py migrate`, que no hace nada porque N-1 no conoce las migraciones de N;
- los workers esperan con `manage.py migrate --check`, que también pasa;
- los pods quedan `Running` y listos, pero el código de N-1 trabaja sobre el esquema que dejó N.

Si N quitó o renombró una columna, o agregó una obligatoria, N-1 falla en cuanto la toca, no al arrancar. Lo comprobamos con Peticiones (Django 5.2.19, SQLite en local): se aplicó una migración nueva, se borró el archivo como si se regresara a N-1 y se volvió a arrancar.

| Migración de la versión N | `migrate` de N-1 | `migrate --check` | N-1 inserta | N-1 lee el objeto |
| --- | --- | --- | --- | --- |
| `AddField(CharField(default="caja"))` | sin cambios | pasa | **falla**: `NOT NULL constraint failed` | sí |
| `AddField(CharField(db_default="caja"))` | sin cambios | pasa | sí | sí |
| `RemoveField("description")` | sin cambios | pasa | **falla**: `no column named description` | **falla**: `no such column` |

El `default=` de un campo de Django solo se usa para llenar las filas que ya existen al migrar; después la columna queda `NOT NULL` y sin valor por omisión en la base, así que los `INSERT` de N-1 (que no conoce la columna) fallan. PostgreSQL se comporta igual. `db_default=` sí deja el valor en la base.

## La regla

N-1 tiene que seguir funcionando con el esquema que deja N. En la práctica: **primero se amplía y después se recorta, en versiones distintas**. Cuando llega el recorte (N+1), su rollback regresa a N, que ya no usaba lo que se quita.

### Se puede en una sola versión

- Crear modelos nuevos, índices o extensiones.
- Agregar un campo con `null=True` o con `db_default=...`.
- Agregar un `ManyToManyField` (crea su propia tabla).
- Quitar índices o restricciones.
- Cambiar el nombre solo en Python con `db_column` o `db_table` apuntando al nombre actual (no genera SQL).

### Va en dos versiones

| Cambio | Versión N (ampliar) | Versión N+1 (recortar) |
| --- | --- | --- |
| Quitar un campo | El código deja de usarlo. Si es obligatorio, se pasa a `null=True` o se le da `db_default` | `RemoveField` |
| Quitar un modelo | El código deja de usarlo | `DeleteModel` |
| Renombrar un campo | Se agrega el nuevo, se escribe en los dos y se copian los datos (`RunPython` con `reverse_code`) | Se lee solo el nuevo y se quita el viejo |
| Volver obligatorio un campo | Se agrega con `null=True` y se llena | `AlterField` con `null=False` |
| Agregar un campo obligatorio | Se agrega con `db_default` | (opcional) quitar el `db_default` cuando N-1 ya no se use |

### Cuando no hay otra salida

Si una migración destructiva es inevitable:

1. Se justifica en el mismo archivo con un comentario `# migracion-destructiva: <motivo e issue>`. Sin él, el verificador la rechaza.
2. Antes de desplegarla se saca un respaldo y se comprueba que restaura ([`respaldos-restauracion.md`](respaldos-restauracion.md)).
3. El rollback de esa versión ya no es solo `helm rollback`: hay que restaurar el respaldo y se pierde lo que se escribió después. Se avisa en el PR y en la nota de la versión, antes de aprobar el despliegue.

## Límites

- `helm rollback` nunca revierte migraciones. Revertir el esquema a mano (`manage.py migrate <app> <migración>`) solo se puede con la imagen de N, que es la que conoce esas migraciones, y puede borrar datos. Solo con el equipo dueño y con respaldo.
- Lo que N escribió en columnas nuevas, N-1 lo ignora; al volver a desplegar N reaparece. Las filas que N-1 crea mientras tanto quedan con `NULL` o con el `db_default` en esas columnas.
- Las migraciones de datos (`RunPython`, `RunSQL`) no se deshacen con el rollback. Si cambian valores que N-1 interpreta (estados, catálogos), N-1 puede encontrarse datos que no conoce.
- `AlterField`, `RunSQL`, `RunPython`, `AddConstraint`, `AlterUniqueTogether` y las operaciones que arma una función del propio archivo pueden ser compatibles o no. El verificador las lista para que alguien las revise; no las bloquea.
- El verificador solo ve migraciones de Django en `services/`. Un cambio de contrato, de mensaje del broker o de variables de entorno también puede romper a N-1 y se revisa aparte.

## Verificador automático

[`platform/deploy/release/migrations.py`](../../platform/deploy/release/migrations.py) lee las migraciones sin instalar Django y clasifica cada operación:

- **bloquea**: `RemoveField`, `DeleteModel`, `RenameField`, `RenameModel`, `AlterModelTable` y `AddField` obligatorio sin `db_default` en una tabla que ya existía. Sale con código 1 si alguna no está justificada.
- **revisar**: las del apartado anterior; se listan, pero no detienen nada.
- Lo demás pasa sin comentario.

```bash
make migrations-check                                              # agregadas desde origin/develop
make migrations-check BASE=v1.0.0                                  # agregadas desde una versión
python3 platform/deploy/release/migrations.py services/requests    # todas las de un servicio
```

Dónde corre:

- **Producción** ([`Jenkinsfile.production`](../../platform/deploy/Jenkinsfile.production)): en la etapa "Validar etiqueta e imágenes" compara la etiqueta que se va a desplegar con la anterior. Si algo bloquea, el build se detiene antes de pedir aprobación. Mientras no exista una etiqueta anterior (antes de v1.0.0) no hay contra qué comparar y solo lo avisa.
- **CI de Peticiones** ([`requests-ci.yml`](../../.github/workflows/requests-ci.yml)): en cada PR, contra la rama destino. Otros equipos pueden agregar el mismo paso a su CI.
- **`make production-check`** corre sus pruebas (`platform/deploy/release/tests/test_migrations.py`).

## Migraciones que ya están en develop

Al 2026-12-08 hay 43 migraciones. Revisadas todas (`python3 platform/deploy/release/migrations.py`), estas quedarían como "bloquea":

| Servicio | Migración | Qué hace |
| --- | --- | --- |
| Eventos | `0011` | `AddField` obligatorio sin `db_default` (`event.recurrence_action`) |
| Incidencias | `0007`, `0008` | 7 `AddField` obligatorios sin `db_default` |
| Knowledge | `0002` | Renombra modelos y campos a inglés (17 operaciones) |
| Problems | `0002` | Renombra modelos y campos a inglés (24 operaciones) |
| Peticiones | `0002` | `DeleteModel` de `Peticion` y `ServicioSolicitable` |

No se reescriben: ya están aplicadas y cambiarlas sería peor. Como todavía no hay ninguna versión publicada, ninguna afecta un rollback en producción; la primera versión etiquetada es la base y la regla aplica de ahí en adelante. En testing sí: no se puede regresar con `helm rollback` a un despliegue anterior a esas migraciones.
