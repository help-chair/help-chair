# Guía de Usuario y Manual Operativo · Help Chair

Manual oficial de uso de **Help Chair** (Service Desk multiempresa alineado a **ITIL v4**) para administradores de empresa, agentes de soporte (N1 y N2) y usuarios finales solicitantes.

---

## Índice

1. [Cómo registrar y activar tu empresa](#1-cómo-registrar-y-activar-tu-empresa)
2. [Manual para solicitantes (Usuario final)](#2-manual-para-solicitantes-usuario-final)
3. [Manual para agentes de soporte (N1 y N2)](#3-manual-para-agentes-de-soporte-n1-y-n2)
4. [Manual para administradores del tenant](#4-manual-para-administradores-del-tenant)
5. [Acceso móvil y accesibilidad](#5-acceso-móvil-y-accesibilidad)

---

## 1. Cómo registrar y activar tu empresa

Cada empresa opera en su propio subdominio (`<tu-empresa>.<dominio-base>`) con infraestructura y bases de datos aisladas.

### Paso 1 · Elegir tu subdominio en la página principal
1. Ingresa al portal público de Help Chair.
2. En el campo **«Elige el subdominio de tu empresa»**, escribe el identificador deseado (3 a 30 caracteres en minúsculas, números o guiones).
3. El sistema verifica en tiempo real si el subdominio está disponible y te lleva al formulario de registro con ese valor precargado.

![Portada del sitio público de Help Chair](../public/landing-portada-1024.png)

### Paso 2 · Completar el registro mínimo (`/registro`)
1. Captura el **nombre de la empresa**, verifica el **subdominio** y completa opcionalmente sector, tamaño y país.
2. Ingresa el **nombre y correo del administrador inicial**, acepta los términos y haz clic en **Registrar empresa**.

![Formulario de registro de empresa](../public/reg_mi_empresa.png)

### Paso 3 · Verificar el correo y seguir el aprovisionamiento (`/verificar` → `/estado/:id`)
1. Abre el correo de verificación y entra al enlace de un solo uso.
2. La pantalla de **Estado de tu registro** muestra el avance en tiempo real mientras Plataforma crea tus bases de datos, servicios del Service Desk y cuenta de administrador.

![Seguimiento de aprovisionamiento en tiempo real](../public/estado-aprovisionando.png)

![Aprovisionamiento listo para activar](../public/estado-listo.png)

### Paso 4 · Activar tu cuenta y completar el asistente inicial (`/activar`)
1. Al terminar el aprovisionamiento, abre el enlace de activación en tu subdominio (`<tu-empresa>.<dominio-base>/activar#token=...`) y define una contraseña segura (el enlace es de un solo uso y se limpia automáticamente de la URL).
2. Inicia sesión en tu subdominio. En el primer ingreso, el **Asistente de configuración inicial** te guía en tres pasos:
   - Crear los **departamentos** de tu organización.
   - Invitar a los primeros **usuarios** con su rol (`Administrador`, `Agente N1`, `Agente N2` o `Usuario final`).
   - Confirmar para entrar al Service Desk.

![Inicio de sesión en el subdominio de la empresa](../access/login-subdominio.png)

![Asistente de configuración: departamentos](../access/asistente-departamentos.png)

> **¿Tu empresa ya existe?** Usa la opción **Entrar a mi empresa** (`/entrar`) con tu correo corporativo o directamente con el subdominio de tu empresa.

![Entrar a mi empresa](../public/entrar_mi_empresa.png)

---

## 2. Manual para solicitantes (Usuario final)

Al iniciar sesión con el rol **Usuario final**, el menú muestra **Mi espacio**: Dashboard, **Peticiones** y **Base de Conocimiento**.

### 2.1 Solicitar un servicio desde el catálogo (`Peticiones`)
1. Abre **Peticiones** en el menú lateral.
2. Filtra por categoría o busca en el **Catálogo de Servicios** (cada tarjeta muestra el tiempo estimado de entrega y si requiere aprobación).
3. Selecciona el servicio, completa los detalles solicitados y pulsa **Enviar petición**.

![Catálogo de servicios de peticiones](../requests/peticiones-catalogo.png)

### 2.2 Consultar el avance, cancelar o responder la encuesta de satisfacción
* En la pestaña **Mis peticiones** puedes revisar el estado actual de cada solicitud (`Registrada`, `En aprobación`, `En atención`, `Resuelta`, `Cerrada` o `Cancelada`).
* Si ya no necesitas una petición abierta, selecciona **Cancelar** e indica el motivo.
* Cuando un agente marca tu petición como **Resuelta**, aparece la **Encuesta de satisfacción**: califica la atención (1 a 5 estrellas) y deja un comentario opcional para cerrar la petición, o reábrela si el requerimiento no quedó completo.

![Seguimiento de estados de peticiones](../requests/peticiones-estados.png)

![Encuesta de satisfacción de petición](../requests/encuesta-satisfaccion.png)

### 2.3 Autoservicio en la Base de Conocimiento (`Base de Conocimiento`)
1. Abre **Base de Conocimiento** desde el menú lateral.
2. Usa el buscador por palabra clave (tolera acentos y guiones) o filtra por categoría.
3. Abre cualquier artículo publicado para consultar el paso a paso de solución antes de levantar una solicitud.

![Buscador de la Base de Conocimiento](../knowledge/conocimiento-buscador.png)

![Vista de artículo publicado en la Base de Conocimiento](../knowledge/conocimiento-articulo.png)

---

## 3. Manual para agentes de soporte (N1 y N2)

Los agentes cuentan con el bloque **Operación** en el menú lateral: **Dashboard Principal**, **Gestión de Eventos**, **Incidencias**, **Problemas** y la cola de atención de **Peticiones**.

### 3.1 Dashboard Principal
Muestra los KPIs operacionales del stack y accesos directos según tu rol (`Agente N1` ve su panel de primera línea; `Agente N2` ve su panel de escalamiento y problemas).

![Dashboard principal del Service Desk](../dashboard/dashboard_principal.png)

### 3.2 Gestión de Eventos y Monitoreo
1. Entra a **Gestión de Eventos** para consultar el flujo paginado de eventos del stack.
2. Usa las tarjetas de severidad (**Informativos**, **Advertencias**, **Excepciones**), los selectores de **Estado** / **Categoría** y el buscador para filtrar.
3. Haz clic en **Ver** en cualquier fila para abrir el modal de detalle:
   - Consulta mensaje, servicio afectado, tiempos de SLA, historial de enrutamiento, historial de cambios y `payload` JSON.
   - Si cuentas con permiso `tickets:atender`, usa **Gestión y Triage** para reclasificar categoría/impacto/urgencia o asignar responsable/grupo, y **Cambiar Estado** para avanzar el ciclo de vida.
   - Si el evento recibió una **Auto-respuesta de la KB (Regla 2)**, se muestra el artículo sugerido y el estado de la encuesta.
4. Revisa la **campana de notificaciones** en el encabezado superior para ver eventos asignados y sus vencimientos SLA, y marcarlos como leídos.

![Consola de Gestión de Eventos](../events/events-docker-lista.png)

![Detalle y triage de un evento](../events/events-docker-detalle.png)

![Notificaciones in-app de Eventos](../events/events-docker-notificaciones.png)

### 3.3 Gestión de Incidencias
1. En **Incidencias**, consulta las métricas activas y filtra la tabla por estado o prioridad.
2. Pulsa **Nuevo ticket** para registrar una incidencia indicando servicio afectado, impacto y urgencia (la prioridad se calcula automáticamente con la matriz `Impacto × Urgencia`).
3. Desde cada fila puedes **Escalar a Nivel 2** (reasigna el grupo de atención) o **Cerrar** con código de resolución.

![Gestión de Incidencias](../incidents/incidencias-escritorio-1280.png)

![Modal de nueva incidencia](../incidents/modal-nuevo-ticket.png)

### 3.4 Gestión de Problemas y Errores Conocidos (KEDB)
1. En **Problemas**, visualiza patrones recurrentes y errores conocidos documentados.
2. Los agentes N1 pueden registrar un problema y vincular incidencias relacionadas; los agentes N2 pueden **tomar problemas libres**, documentar el análisis de causa raíz (5 porqués), avanzar su ciclo de vida y publicar un **Error Conocido** con solución temporal.

![Lista de Problemas y Errores Conocidos](../problems/problemas-lista.png)

![Detalle de problema y análisis de causa raíz](../problems/problemas-detalle.png)

### 3.5 Atención de la cola de Peticiones
En **Peticiones → Cola de atención**, los agentes visualizan las solicitudes de la empresa, filtran por estado y las atienden o aprueban hasta marcarlas como resueltas.

![Cola de atención de peticiones](../requests/peticiones-cola-escritorio-1280.png)

---

## 4. Manual para administradores del tenant

El rol **Administrador** tiene acceso adicional al bloque **Administración** en la barra lateral: **Accesos** y **Configuración**.

### 4.1 Gestión de Accesos (`Accesos`)
* Lista todos los usuarios de la empresa con su departamento, rol y estado de cuenta.
* Permite **invitar nuevos usuarios** (se envía correo de invitación automáticamente), **reasignar departamento**, **cambiar rol** y **desbloquear cuentas** bloqueadas por intentos fallidos de inicio de sesión.

![Directorio de usuarios y gestión de accesos](../access/usuarios-directorio.png)

### 4.2 Configuración Operativa del Tenant (`Configuración`)
Centraliza la configuración que utiliza el motor de reglas de Eventos:
1. **Catálogo de Servicios de Negocio:** alta, edición y desactivación de servicios con su importancia (`Crítica`, `Alta`, `Media`, `Baja`) y departamento responsable.
2. **Matriz de Prioridad (Impacto × Urgencia):** ajuste directo de las 9 celdas (`P1–P4`) con guardado inmediato.
3. **Políticas de SLA:** definición de tiempos objetivo de respuesta y resolución en minutos (generales o por servicio, 24×7 u horario laboral).
4. **Políticas y Umbrales de Recurrencia (R3 y R7):** configuración de cuántas ocurrencias (`N`) en `T` días generan una alerta de vigilancia (`WATCH_ALERT`) o un Problema automático (`CREATE_PROBLEM`).

![Configuración operativa del tenant](../events/events-docker-config.png)

---

## 5. Acceso móvil y accesibilidad

* **Diseño responsivo:** todas las vistas del sitio público y del Service Desk se adaptan a **móvil (375 px)**, **tablet (768 px)** y **escritorio (1280 px)** sin desbordamiento horizontal; en pantallas menores a `1024 px`, el menú lateral se abre desde el botón hamburguesa y las tablas se muestran como tarjetas legibles.
* **Accesibilidad WCAG 2.1 AA:** navegación completa por teclado (`Tab`, `Shift+Tab`, `Escape` en modales y menú móvil), contraste mínimo `4.5:1` y anuncios dinámicos para lectores de pantalla.

![Menú móvil del Service Desk a 375 px](../dashboard/menu-movil-375.png)
