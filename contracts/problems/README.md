# Propuesta de respuesta por evidencia protegida — #258 / #272

DELETE del vínculo mantiene 204 para eliminación y 404 para recurso ausente.
La adición propuesta es 409 `vinculo_protegido`, con el esquema `Error` existente,
cuando una pertenencia local de `EpisodeIncident` conserva evidencia del vínculo.
La denegación no debe borrar observaciones, episodios, patrones o pertenencias.

El esquema de episodios #310 ya está integrado; esta propuesta no implementa el
handler HTTP ni ejecuta el registro automático. Su complemento del servicio se
revisa separado sobre la ruta existente, sin duplicar endpoints o modelos.
La API actual no maneja `ProtectedError` y puede devolver500 aunque la BD conserva
la evidencia; la conversión a409 es la alineación propuesta, no una garantía acordada.
La incorporación del código de error necesita revisión de consumidores y no se
considera acordada por disponer de esta propuesta o por integrar el esquema.
