# Decisión de publicación por revisión — aporte parcial #88

Extrae la decisión existente de la contribución local de #88. No construye ni
publica imágenes, crea etiquetas o configura Jenkins. Refs #88.

```bash
python3 -m unittest discover -s platform/templates/ci -p test_revisions.py -v
python3 platform/templates/ci/revisions.py knowledge
```

La salida true indica que la revisión satisface la decisión de este módulo:
develop sin PR, o tag propio servicio/vX.Y.Z sobre un commit alcanzable desde
origin/main. PR siempre prevalece; etiquetas ajenas, inválidas, prerelease o
metadata no habilitan publicación. El SHA se obtiene de HEAD y se compara con
GIT_COMMIT si existe. Los tags se resuelven como commit, incluidos los anotados.
Se necesitan las referencias locales origin/main y tags pertinentes; no se hace
fetch ni se acepta un fallo de ancestry como autorización.

Los siete perfiles conservan las rutas originales de servicios y frontend.
No son una lista de issues ni acreditan adopción de pipelines en esos componentes.
El módulo usa listas de argumentos y solo incorpora un tag después de validar
componente y formato. Los errores CLI no muestran salida Git o valores privados.

Esta decisión no es una barrera de seguridad frente a Jenkinsfiles modificables.
La configuración trusted, las credenciales y la ejecución/publicación real siguen
pendientes de su flujo autorizado. Las pruebas son offline mediante mocks; no
acreditan un job Jenkins, un paquete GHCR o la resolución global de #88.
