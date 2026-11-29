# Tipos de entrada de problemas — aporte parcial de #256

La creación y edición de problemas exigen cadenas JSON para sus propiedades
conocidas, como declara OpenAPI. Números, booleanos, null, arrays y objetos ya
no se convierten silenciosamente en texto. Los errores conservan `codigo`,
`detalle` y `campos`; un rechazo no modifica el problema.

Se conserva el contrato JSON español y la correspondencia existente hacia
campos ingleses del modelo. Las cadenas vacías de propiedades opcionales
siguen su validación actual; prioridades y orígenes usan el catálogo existente.

Esta contribución no cierra los DTO ni añade `additionalProperties: false`.
La creación conserva el comportamiento actual de ignorar propiedades desconocidas;
la edición conserva su rechazo actual de propiedades no editables/desconocidas.
El cierre contractual propuesto en la fuente histórica permanece fuera del PR y
requiere su revisión separada. No se activa autenticación ni se cambian rutas.

Las pruebas HTTP usan la API actual, sin `force_authenticate`, y verifican tipos,
valores válidos, errores atómicos y el manejo previo de propiedades desconocidas.
