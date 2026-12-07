"""Datos sintéticos para la prueba de carga de #268 (solo en una BD de ensayo).

300 problemas, ~900 vínculos a incidentes y 90 errores conocidos, con semilla fija. BORRA los
problemas existentes. Uso: python manage.py shell < tests/load/datos_carga.py
"""

import random

from django.utils import timezone

from problems.models import KnownError, Problem, ProblemIncident

random.seed(268)
TEMAS = [
    ("Wi-Fi", "red inalámbrica", "punto de acceso con firmware defectuoso"),
    ("VPN", "túnel VPN", "tiempo de inactividad del concentrador mal configurado"),
    ("correo", "servidor SMTP", "certificado TLS sin renovación automática"),
    ("impresora", "cola de impresión", "controlador desactualizado en el servidor"),
    ("ERP", "módulo de cierre", "consultas sin índice en el reporte mensual"),
    ("contraseña", "directorio de usuarios", "sincronización con dispositivos móviles"),
    ("disco", "servidor de archivos", "rotación de logs deshabilitada"),
    ("telefonía", "central IP", "códec incompatible tras la actualización"),
]
ESTADOS = [s for s, _ in Problem.Status.choices]
PRIORIDADES = [p for p, _ in Problem.Priority.choices]
CON_CAUSA = {"causa_identificada", "error_conocido", "resuelto", "cerrado"}

ProblemIncident.objects.all().delete()
KnownError.objects.all().delete()
Problem.objects.all().delete()

problemas = []
for i in range(300):
    corto, sistema, causa = random.choice(TEMAS)
    estado = random.choices(ESTADOS, weights=[20, 20, 15, 15, 15, 15])[0]
    problemas.append(
        Problem(
            title=f"Fallas recurrentes de {corto} en el sitio {i % 12 + 1}",
            description=f"Incidencias repetidas en el {sistema} del sitio {i % 12 + 1}.",
            status=estado,
            priority=random.choice(PRIORIDADES),
            origin=random.choice(["manual", "patron"]),
            root_cause=f"El {sistema} tiene {causa}." if estado in CON_CAUSA else "",
            resolved_at=timezone.now() if estado in {"resuelto", "cerrado"} else None,
        )
    )
Problem.objects.bulk_create(problemas)

vinculos, errores, n = [], [], 1
for problema in Problem.objects.all():
    for _ in range(random.randint(1, 5)):
        vinculos.append(ProblemIncident(problem=problema, incident_id=f"INC-{n:06d}"))
        n += 1
    if problema.status in {"error_conocido", "resuelto", "cerrado"} and len(errores) < 90:
        errores.append(
            KnownError(
                problem=problema,
                title=f"Error conocido: {problema.title}",
                description=problema.description,
                root_cause=problema.root_cause,
                workaround="Reiniciar el componente afectado y avisar al Service Desk.",
                is_active=problema.status == "error_conocido",
            )
        )
ProblemIncident.objects.bulk_create(vinculos)
KnownError.objects.bulk_create(errores)
print(
    Problem.objects.count(),
    "problemas,",
    ProblemIncident.objects.count(),
    "vínculos,",
    KnownError.objects.count(),
    "errores conocidos",
)
