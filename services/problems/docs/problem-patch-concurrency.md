# Edición de contenido concurrente — aporte parcial de #256

PATCH bloquea la fila local del problema dentro de una transacción antes de
validar y escribir. Comparte así el bloqueo que ya usa el cambio de estado;
dos escritores HTTP esperan el commit previo en PostgreSQL.

El serializador actualiza únicamente las propiedades enviadas y `updated_at`.
Una instancia cargada antes de otra escritura no vuelve a guardar campos ajenos
como estado o prioridad. Se conservan el contrato JSON y los nombres internos
en inglés, sin alterar las reglas de transición ni activar autenticación.

Las pruebas verifican una espera real de bloqueo con conexiones independientes,
preservación de campos no enviados y rollback de una escritura fallida. No prueban
todavía interacción con el registro de episodios ni aportan orden causal entre
peticiones; prevalece la serialización de las transacciones procesadas.
