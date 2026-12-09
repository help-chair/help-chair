# Conservación de evidencia al desvincular — #258 / #272

Propuesta complementaria a la ruta DELETE existente: un vínculo referenciado por
`EpisodeIncident` no se elimina. `ProtectedError` se convierte específicamente en
409 `vinculo_protegido`, sin cambiar el problema, patrón, episodio, observación,
vínculo o pertenencia. El resto de errores no se oculta mediante un catch genérico.

La operación obtiene el problema bajo bloqueo de fila dentro de una transacción;
no toma después el lock de empresa ni crea un orden inverso al futuro registro.
Las pruebas usan relaciones SQL reales y observan la espera de una conexión
independiente. No simulan el guard ni ejecutan detector o registro automático.

Los vínculos sin pertenencia conservan 204; los recursos ausentes conservan 404.
No se añade otro endpoint, modelo o serializador. Se requiere revisar por separado
la propuesta contractual de respuesta 409 antes de publicar esta semántica como
acordada; el contrato actual todavía no la declara. El esquema #310 ya integrado
es el único prerrequisito técnico de datos. No depende de JWT o referencias literales.
