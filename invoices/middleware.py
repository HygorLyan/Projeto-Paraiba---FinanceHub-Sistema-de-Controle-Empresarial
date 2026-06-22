from __future__ import annotations

import os

from django.http import HttpResponse


class ApiCorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/api/") and request.method == "OPTIONS":
            response = HttpResponse(status=204)
            return self._apply_headers(response)

        response = self.get_response(request)
        if request.path.startswith("/api/"):
            response = self._apply_headers(response)
        return response

    def _apply_headers(self, response: HttpResponse) -> HttpResponse:
        allowed_origin = os.getenv("FRONTEND_ORIGIN", "").strip()
        if not allowed_origin and os.getenv("DJANGO_DEBUG", "1") == "1":
            allowed_origin = "*"

        if allowed_origin:
            response["Access-Control-Allow-Origin"] = allowed_origin
            response["Vary"] = "Origin"
            response["Access-Control-Allow-Headers"] = "Content-Type, X-Gemini-Api-Key, X-CSRFToken"
            response["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
            response["Access-Control-Allow-Credentials"] = "true"

        return response
