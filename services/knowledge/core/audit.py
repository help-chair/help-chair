"""Auditoría mínima tras commit: nunca registra cuerpos ni credenciales."""

import logging

from django.db import transaction

logger = logging.getLogger(__name__)


def record_write(request, operation, identifier):
    actor = request.user.id
    transaction.on_commit(
        lambda: logger.info(
            "authorized_write actor=%s operation=%s resource=%s", actor, operation, identifier
        )
    )
