# Transiciones y causa raíz — #257

Complementa el endpoint y la tabla canónicos de PR286, sin cambiarlos. El JSON
sigue en español y los modelos en inglés: seis estados, PK int64 y ruta
`POST /api/problems/v1/problemas/{id}/estado/`. Se rechazan tipos no textuales y
campos fuera de `estado` y `causa_raiz`; omitir causa conserva la existente.
Los errores usan `codigo/detalle/campos`. La restricción de extras se propone a
consumidores en una contribución contractual separada.

PATCH no puede borrar causa si el estado actual es causa_identificada o
error_conocido. Se recarga **la misma instancia** bajo bloqueo antes de validar,
conservando el objeto que la vista serializa al responder. Requiere el atomic
externo de PR382: sin transacción rechaza con400 antes de escribir, sin duplicar
su implementación de PATCH. Su guardado de campos explícitos sigue en PR382.
Repetir estado o salir de cerrado responde409; resolver fija resolved_at,
reabrir resuelto→en_analisis la limpia y cerrar la conserva. No se añade fecha
de cierre a Problem ni se sobrescriben causa/asignación incidentalmente.

Las mutaciones usan la autenticación global y OperationPermission ya integradas
por PR392, con permission_resource canónico; no repiten una delegación diferida.
Matriz y visibilidad siguen denegadas, incluso para administrador y aun si una
operación se habilita solo en ensayo. JWT381 y PATCH382 también están integrados.
Uso operativo requiere acordar permisos/visibilidad; el menú no es ese acuerdo.

PR389 registra episodios con orden empresa→Problem. HTTP solo bloquea Problem,
sin solicitar después el lock de empresa. Resuelto sigue activo hasta cerrado;
la frontera es el primer cierre observado tras bloquear, no updated_at ni
resolved_at ni el corte histórico. Si el registro ocurre antes del cierre,
lo observará en la siguiente evaluación. Se conservan guardas ante reapertura
histórica y el requisito de incidentes nuevos para un sucesor, sin copiar389.

QA crítica sobre develop vigente y solo registro389 en snapshot privado: JWT RS256 firmado en memoria,
JWKS simulado y política positiva solo fixtures; PostgreSQL real, concurrencia
HTTP/HTTP, PATCH/transición, cierre/registro en ambos órdenes, rollback y
respuesta PATCH coincidente con BD y denegación401/403 sin mutación. El reloj
de las carreras de cierre es único para ambos workers, sin parches por hilo.
No es evidencia de Jenkins, navegador, Accesos desplegado o aceptación del equipo.
Frontend conserva su secuencia y payloads; no se modifica ni se atribuye una
prueba UI a estos ensayos HTTP. No se alteran modelos, migraciones o dependencias.
