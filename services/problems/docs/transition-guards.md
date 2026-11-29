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

Las mutaciones PATCH/transición delegan a OperationPermission de PR392. Si falta
ese módulo fallan cerradas; sin activar autenticación392 no adquieren identidad.
Matriz y visibilidad siguen denegadas, incluso para administrador. No se copia
JWT381 ni se negocian privilegios. Uso operativo requiere integrar381/382/392 y
acordar permisos/visibilidad; el menú de Frontend no constituye ese acuerdo.

PR389 registra episodios con orden empresa→Problem. HTTP solo bloquea Problem,
sin solicitar después el lock de empresa. Resuelto sigue activo hasta cerrado;
la frontera es el primer cierre observado tras bloquear, no updated_at ni
resolved_at ni el corte histórico. Si el registro ocurre antes del cierre,
lo observará en la siguiente evaluación. Se conservan guardas ante reapertura
histórica y el requisito de incidentes nuevos para un sucesor, sin copiar389.

QA crítica en snapshot privado de PR381/382/389/392: JWT RS256 firmado en memoria,
JWKS simulado y política positiva solo fixtures; PostgreSQL real, concurrencia
HTTP/HTTP, PATCH/transición, cierre/registro en ambos órdenes, rollback y
respuesta PATCH coincidente con BD. En develop sin392 se comprueba denegación.
Las pruebas positivas indican explícitamente su dependencia si faltan esos PR.
No es evidencia de Jenkins, navegador, Accesos desplegado o aceptación del equipo.
Frontend conserva su secuencia y payloads; no se modifica ni se atribuye una
prueba UI a estos ensayos HTTP. No se alteran modelos, migraciones o dependencias.
