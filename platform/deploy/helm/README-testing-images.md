# Referencias de imagen en testing — aporte parcial #94

El perfil testing requiere una referencia explícita mediante global.imageTag.
El chart conserva su soporte de serviceOverrides.<servicio>.image.tag: se puede
actualizar un componente manteniendo las referencias comprobadas de los demás.
No se presume que un solo SHA tenga imágenes publicadas para todos los servicios.

La referencia general sigue siendo obligatoria aunque existan overrides; el helper
de imágenes vigente ya aplica este requisito. No se cambia aquí ese helper ni se
impone un formato nuevo: SHA y SemVer permanecen admitidos. Una referencia
explícita no acredita existencia, digest, visibilidad o permisos de descarga GHCR.

Pruebas de integración local con Python 3, PyYAML y Helm disponible en PATH
(o ruta del ejecutable mediante HC94_HELM), desde la raíz:

```bash
python3 -m unittest discover -s platform/deploy/helm/tests -p test_testing_images.py -v
```

Las tres pruebas ejecutan Helm real; si falta Helm fallan en lugar de omitirse.
Usan secrets.create=false, capturan el render y revisan solo imágenes/ausencia
de Secret. Los tags numéricos sintéticos solo sirven como entradas del render
offline; no son una configuración para ejecutar ni imágenes acreditadas.

Este cambio no despliega, modifica cuotas, recoge métricas ni cambia el pipeline
de Plataforma. Conserva el manifiesto y el informe aportados en PR248.
Refs #94; los criterios operativos y mediciones siguen su flujo autorizado.
