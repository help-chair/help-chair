from django.urls import path

from .public_views import (
    company_lookup_view,
    company_register_view,
    company_status_view,
    company_verify_view,
    subdomain_availability_view,
)

app_name = "public_provisioning"

urlpatterns = [
    path(
        "api/public/v1/subdomains/<str:subdomain>/availability",
        subdomain_availability_view,
        name="subdomain-availability",
    ),
    path(
        "api/public/v1/companies",
        company_register_view,
        name="company-register",
    ),
    path(
        "api/public/v1/companies/verify",
        company_verify_view,
        name="company-verify",
    ),
    path(
        "api/public/v1/companies/<uuid:registration_id>/status",
        company_status_view,
        name="company-status",
    ),
    path(
        "api/public/v1/lookup",
        company_lookup_view,
        name="company-lookup",
    ),
]
