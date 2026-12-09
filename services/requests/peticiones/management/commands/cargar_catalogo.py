"""Carga el catálogo inicial de servicios de una empresa.

Son los mismos servicios que muestra la página de Peticiones del frontend
(frontend/src/features/requests/data.ts). Lo corre el initContainer de Helm después de
``migrate``, así una empresa nueva ya puede crear peticiones desde el primer día.

Es idempotente: solo crea los servicios que faltan. Si la empresa ya editó la descripción
de uno o lo desactivó, se queda como está.
"""

from django.core.management.base import BaseCommand

from peticiones.models import CatalogItem

# Si se agrega un servicio aquí, también va en data.ts del frontend con el mismo nombre.
CATALOGO_INICIAL = [
    ("Equipo de cómputo nuevo", "Laptop o computadora de escritorio para un colaborador."),
    ("Periféricos", "Mouse, teclado, monitor, audífonos o cámara web."),
    (
        "Instalación de programa",
        "Instalamos en tu equipo un programa autorizado por la empresa.",
    ),
    ("Licencia de software", "Licencia de un programa de pago, como Office o Adobe."),
    ("Acceso a servidor", "Permiso para entrar a un servidor de la empresa."),
    ("Acceso a carpeta compartida", "Permiso para ver o editar una carpeta de la red."),
    ("Cuenta de VPN", "Conéctate a la red de la empresa desde fuera de la oficina."),
    (
        "Línea o extensión telefónica",
        "Alta de una extensión de oficina o de una línea móvil corporativa.",
    ),
]


class Command(BaseCommand):
    help = "Crea los servicios del catálogo inicial que falten (idempotente)."

    def handle(self, *args, **options):
        creados = 0
        for nombre, descripcion in CATALOGO_INICIAL:
            _, creado = CatalogItem.objects.get_or_create(
                name=nombre,
                defaults={"description": descripcion, "is_active": True},
            )
            creados += creado

        self.stdout.write(
            self.style.SUCCESS(
                f"Catálogo listo: {creados} servicios nuevos, "
                f"{CatalogItem.objects.count()} en total."
            )
        )
