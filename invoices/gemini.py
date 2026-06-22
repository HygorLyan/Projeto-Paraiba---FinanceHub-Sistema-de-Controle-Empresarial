from __future__ import annotations

import re

from django.conf import settings


SESSION_GEMINI_API_KEY = "gemini_api_key"
SESSION_GEMINI_FORCE_GATE = "gemini_force_gate"
SESSION_GEMINI_FLASH_ERROR = "gemini_flash_error"
SESSION_PORTAL_AUTHENTICATED = "portal_authenticated"
SESSION_PORTAL_USERNAME = "portal_username"
REQUEST_GEMINI_API_KEY_HEADER = "HTTP_X_GEMINI_API_KEY"


class GeminiAuthenticationError(RuntimeError):
    pass


class GeminiValidationError(RuntimeError):
    pass


def get_session_gemini_api_key(request) -> str:
    if request is None:
        return ""
    return str(request.session.get(SESSION_GEMINI_API_KEY, "") or "").strip()


def get_session_portal_username(request) -> str:
    if request is None:
        return ""
    return str(request.session.get(SESSION_PORTAL_USERNAME, "") or "").strip()


def is_portal_authenticated(request) -> bool:
    if request is None:
        return False
    return bool(request.session.get(SESSION_PORTAL_AUTHENTICATED, False))


def get_request_gemini_api_key(request) -> str:
    if request is None:
        return ""
    header_key = str(getattr(request, "META", {}).get(REQUEST_GEMINI_API_KEY_HEADER, "") or "").strip()
    if header_key:
        return header_key
    header_key = str(getattr(request, "headers", {}).get("X-Gemini-Api-Key", "") or "").strip()
    if header_key:
        return header_key
    return str(getattr(request, "POST", {}).get("gemini_api_key", "") or "").strip()


def get_effective_gemini_api_key(request=None) -> str:
    request_key = get_request_gemini_api_key(request)
    if request_key:
        return request_key

    session_key = get_session_gemini_api_key(request)
    if session_key:
        return session_key

    if request is not None and request.session.get(SESSION_GEMINI_FORCE_GATE):
        return ""

    return str(getattr(settings, "GEMINI_API_KEY", "") or "").strip()


def store_portal_session(request, username: str) -> None:
    if request is None:
        return
    request.session[SESSION_PORTAL_AUTHENTICATED] = True
    request.session[SESSION_PORTAL_USERNAME] = str(username or "").strip()
    request.session.pop(SESSION_GEMINI_FORCE_GATE, None)
    request.session.pop(SESSION_GEMINI_FLASH_ERROR, None)


def store_gemini_api_key(request, api_key: str) -> None:
    if request is None:
        return
    request.session[SESSION_GEMINI_API_KEY] = str(api_key or "").strip()
    request.session.pop(SESSION_GEMINI_FORCE_GATE, None)
    request.session.pop(SESSION_GEMINI_FLASH_ERROR, None)


def clear_gemini_api_key(request, flash_error: str | None = None) -> None:
    if request is None:
        return
    request.session.pop(SESSION_GEMINI_API_KEY, None)
    request.session.pop(SESSION_PORTAL_AUTHENTICATED, None)
    request.session.pop(SESSION_PORTAL_USERNAME, None)
    request.session[SESSION_GEMINI_FORCE_GATE] = True
    if flash_error:
        request.session[SESSION_GEMINI_FLASH_ERROR] = flash_error


def clear_portal_session(request, flash_error: str | None = None) -> None:
    clear_gemini_api_key(request, flash_error=flash_error)


def pop_gemini_flash_error(request) -> str:
    if request is None:
        return ""
    return str(request.session.pop(SESSION_GEMINI_FLASH_ERROR, "") or "").strip()


def looks_like_gemini_auth_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return bool(
        re.search(
            r"(api key|invalid.*key|unauthoriz|permission denied|permissiondenied|403|401|forbidden)",
            text,
        )
    )


def validate_portal_credentials(username: str, password: str) -> str:
    cleaned_username = str(username or "").strip()
    cleaned_password = str(password or "").strip()
    expected_username = str(getattr(settings, "PORTAL_LOGIN_USERNAME", "admin") or "admin").strip()
    expected_password = str(getattr(settings, "PORTAL_LOGIN_PASSWORD", "admin") or "admin").strip()

    if not cleaned_username or not cleaned_password:
        raise GeminiValidationError("Informe usuario e senha para continuar.")
    if cleaned_username != expected_username or cleaned_password != expected_password:
        raise GeminiValidationError("Usuario ou senha invalidos.")
    return cleaned_username


def validate_gemini_api_key(api_key: str) -> str:
    cleaned_key = str(api_key or "").strip()
    if not cleaned_key:
        raise GeminiValidationError("Informe uma chave do Gemini.")

    from google import genai

    client = genai.Client(api_key=cleaned_key)
    try:
        response = client.models.generate_content(
            model=getattr(settings, "GEMINI_RAG_MODEL", "gemini-3.1-flash-lite"),
            contents="Responda apenas com cinco tokens: ok ok ok ok ok.",
        )
    except Exception as exc:
        if looks_like_gemini_auth_error(exc):
            raise GeminiAuthenticationError("Chave do Gemini inválida ou expirada.") from exc
        raise GeminiValidationError(f"Nao foi possivel validar a chave do Gemini: {exc}") from exc

    text = str(getattr(response, "text", "") or "").strip()
    if not text:
        raise GeminiValidationError("O Gemini nao retornou resposta de validacao.")

    return cleaned_key
