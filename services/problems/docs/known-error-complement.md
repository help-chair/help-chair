# Complemento de errores conocidos — #259 / #273

Se conserva la API canónica integrada por #292: rutas, modelos ingleses,
serializadores JSON españoles, filtros, búsqueda, factories y pruebas previas.
Los cambios propuestos se limitan a tipos de propiedades conocidas, referencia
externa literal y serialización de PATCH; no crean otra API ni activan permisos.

Las cadenas conocidas no se convierten desde otros tipos y `activo` exige un
booleano JSON. `articulo_kb_id` puede ser vacío; desde #265 (contrato 1.1.0) cualquier
otro valor debe ser el UUID de un artículo publicado y se valida contra Knowledge
([política](kb-reference-validation.md)). Se mantiene el manejo anterior de extras y campos de
solo lectura; no se añade `additionalProperties: false` ni un DTO cerrado.

PATCH obtiene el error bajo bloqueo de fila dentro de una transacción y guarda
solo las propiedades enviadas más `updated_at`, sin restaurar campos ajenos.
Las pruebas incluyen espera PostgreSQL real, instancia obsoleta y rollback.

La validación de `problema_id` y la carrera de creación frente a borrado del padre
quedan fuera: se conserva el PrimaryKeyRelatedField canónico y su 400 para padre
ausente. No se copia el rechazo histórico de 1.0: JSON Schema permite números
matemáticamente enteros. La autorización e integración se revisan por separado.
