"""Quién hace la petición: el `sub` del JWT validado de Accesos.

La identidad sale solo del token; ninguna cabecera de la petición puede reemplazarla.
"""

from .authentication import AccessTokenUser


def get_actor_ref(request) -> str:
    """`sub` del JWT de Accesos, o cadena vacía si la petición es anónima."""
    user = getattr(request, "user", None)
    return user.id if isinstance(user, AccessTokenUser) else ""
