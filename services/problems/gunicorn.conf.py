"""Una configuración de servidor para la imagen y los comandos de Compose."""

from config.environment import load_dotenv, positive_integer
from config.logging import logging_config

load_dotenv()

bind = f"0.0.0.0:{positive_integer('PORT', 8005, 65535)}"
workers = positive_integer("WEB_CONCURRENCY", 2)
graceful_timeout = positive_integer("GRACEFUL_TIMEOUT", 30)
# gunicorn 27 abre un socket de control en $HOME/.gunicorn; el usuario app no tiene HOME y
# cada arranque registraba un ERROR. No se usa: el cierre va por SIGTERM y los probes (#269).
control_socket_disable = True
accesslog = "-"
errorlog = "-"
# No registrar URL, query, cookies, cabeceras o cuerpos de peticiones.
access_log_format = "%(m)s %(s)s %(L)s"
logconfig_dict = logging_config()
