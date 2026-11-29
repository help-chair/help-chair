# Esquema de almacenamiento de usos de artículos

Este incremento parcial de #263 adapta el esquema local ya existente a los nombres
ingleses integrados. ArticleUsage contiene únicamente id, article, actor_id,
company, interaction_id y recorded_at. Article es una FK local con PROTECT; actor
e interacción son UUID externos almacenados como datos, sin FK a Accesos ni a
bases ajenas. La fecha tiene el mismo default del aporte original.

PostgreSQL exige campos no nulos, company con algún carácter no blanco y unicidad
exacta de company+actor_id+interaction_id. La clave no incluye article: intentar
reutilizarla para otro artículo también viola UNIQUE. La empresa se almacena sin
normalización adicional. Los cambios de nombre conservan las mismas condiciones
del esquema fuente; no agregan estados, contadores o reglas de negocio.

Las restricciones SQL evitan registros estructuralmente inválidos. No autentican
al actor, validan una interacción, autorizan acceso, prueban aislamiento entre
empresas ni implementan RLS. El futuro registro de usos deberá comprobar identidad,
autorización, estado y audiencia antes de escribir; este esquema por sí solo puede
almacenar referencias sobre cualquier estado de Article. No se expone ninguna API.

0004_article_usage depende de 0003_article_search_gin ya integrado. No modifica
Article, Category, GIN o migraciones publicadas. La reversión elimina la tabla
ArticleUsage y sus registros; conserva los artículos y el GIN. No presentarla como
una operación que conserva los usos. La retención y eventual eliminación de datos
requieren una política independiente y autorización operativa.

Las pruebas propuestas ejercitan UNIQUE incluso con otro artículo, diferenciación
de cada componente, CHECK mediante INSERT sin full_clean, campos obligatorios,
FK/PROTECT, rollback y reversión/reaplicación restaurando las hojas vigentes en
finally. Son pruebas de almacenamiento: no acreditan JWT, permisos, personas únicas,
uso real, idempotencia de una API, mediciones o aceptación de consumidores.
