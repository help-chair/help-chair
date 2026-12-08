"""Datos sintéticos para la prueba de carga de #268 (solo en una BD de ensayo).

6 categorías y 400 artículos (70 % publicados de empresa, 15 % publicados de soporte, 10 %
borradores y 5 % archivados), con semilla fija. BORRA los artículos existentes.
Uso: python manage.py shell < tests/load/datos_carga.py
"""

import random
import uuid
from datetime import timedelta

from django.utils import timezone

from articles.models import Article, Category

random.seed(268)
CATEGORIAS = {
    "red": "Red y Wi-Fi",
    "accesos": "Accesos y contraseñas",
    "correo": "Correo",
    "impresoras": "Impresoras",
    "software": "Software",
    "telefonia": "Telefonía",
}
TEMAS = {
    "red": (
        "reconectarte al Wi-Fi",
        "la red inalámbrica se desconecta",
        "olvida la red y vuelve a entrar",
    ),
    "accesos": (
        "desbloquear tu cuenta",
        "la contraseña deja de funcionar",
        "cierra sesión en el celular",
    ),
    "correo": (
        "enviar correos",
        "el correo se queda en la bandeja de salida",
        "revisa el certificado",
    ),
    "impresoras": (
        "imprimir en tu piso",
        "la impresora no recibe trabajos",
        "agrega la impresora por IP",
    ),
    "software": (
        "instalar el cliente VPN",
        "la VPN se desconecta sola",
        "activa la reconexión automática",
    ),
    "telefonia": (
        "configurar tu extensión",
        "el teléfono IP no da tono",
        "reinicia el teléfono desde el menú",
    ),
}
for code, name in CATEGORIAS.items():
    Category.objects.update_or_create(code=code, defaults={"name": name})

Article.objects.all().delete()
ahora = timezone.now()
articulos = []
for i in range(400):
    code = random.choice(list(CATEGORIAS))
    accion, sintoma, paso = TEMAS[code]
    estado, audiencia = random.choices(
        [
            ("publicado", "empresa"),
            ("publicado", "soporte"),
            ("borrador", "soporte"),
            ("archivado", "soporte"),
        ],
        weights=[70, 15, 10, 5],
    )[0]
    creado = ahora - timedelta(days=random.randint(5, 200))
    publicado = creado + timedelta(days=1) if estado in ("publicado", "archivado") else None
    articulos.append(
        Article(
            title=f"Cómo {accion} (guía {i + 1})",
            content=(
                f"Usa esta guía si {sintoma}.\n1. {paso.capitalize()}.\n"
                "2. Comprueba que el servicio responde.\n"
                "3. Si sigue fallando, registra una incidencia."
            ),
            category_id=code,
            status=estado,
            visibility=audiencia,
            author_id=uuid.UUID(int=random.getrandbits(128), version=4) if publicado else None,
            created_at=creado,
            published_at=publicado,
            archived_at=publicado + timedelta(days=1) if estado == "archivado" else None,
        )
    )
Article.objects.bulk_create(articulos)
estados = {
    s: Article.objects.filter(status=s).count() for s in ("publicado", "borrador", "archivado")
}
print(Category.objects.count(), "categorías,", Article.objects.count(), "artículos:", estados)
