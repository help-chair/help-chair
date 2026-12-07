from django.core.exceptions import RequestDataTooBig
from django.urls import path

from config.errors import bad_request, page_not_found, server_error


def raise_unexpected_error(request):
    raise RuntimeError("sensitive internal exception")


def raise_request_too_large(request):
    raise RequestDataTooBig


urlpatterns = [
    path("api/v1/test-error", raise_unexpected_error),
    path("api/v1/test-too-large", raise_request_too_large),
]
handler400 = bad_request
handler404 = page_not_found
handler500 = server_error
