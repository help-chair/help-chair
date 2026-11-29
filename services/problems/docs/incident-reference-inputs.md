# Referencias externas literales — aporte parcial de #258 / #272

La entrada `incidente_id` del vínculo manual exige una cadena JSON de entre
uno y 64 caracteres, como declara el contrato. No convierte números a texto
ni elimina espacios al principio o final: la referencia es opaca y se conserva
literalmente, sin consulta a Incidencias ni lectura de otra base.

Dos referencias con espacios distintos pueden representar vínculos distintos;
repetir la pareja exacta conserva el 409 existente. Se mantienen las rutas,
serializadores de lectura y manejo actual de propiedades desconocidas.

La eliminación usa la ruta publicada; el consumidor debe codificar la referencia
como componente de URL. Las pruebas HTTP cubren espacios y caracteres Unicode
admitidos por esa ruta. Esta contribución no amplía el router para referencias
que contengan separadores de ruta ni agrega respuestas de protección de episodios.
