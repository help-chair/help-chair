from .correlation import correlation_id_context, resolve_correlation_id


class CorrelationIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        correlation_id = resolve_correlation_id(request.headers.get("X-Correlation-ID"))
        token = correlation_id_context.set(correlation_id)
        try:
            response = self.get_response(request)
            response["X-Correlation-ID"] = correlation_id
            return response
        finally:
            correlation_id_context.reset(token)
