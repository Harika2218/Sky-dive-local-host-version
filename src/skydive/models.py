from __future__ import annotations

from dataclasses import dataclass
from google import genai


# Preference order for WebSocket Live API (verified against live models.list() at runtime)
_LIVE_PREFERENCE = (
    "gemini-4-live",
    "gemini-3.8-live",
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-latest",
    "gemini-2.5-flash-native-audio-preview",
    "gemini-2.0-flash-live-001",
    "gemini-2.0-flash-exp",
)

_LIVE_EXCLUDED_SUBSTRINGS = ("duplex", "translate", "transcribe")

_CU_PREFERENCE = (
    "gemini-3.8-flash",
    "gemini-3.5-flash",
    "gemini-2.5-computer-use-preview",
    "gemini-2.5-flash",
)


@dataclass
class DiscoveredModels:
    live_models: list[str]
    generate_models: list[str]
    recommended_live: str
    recommended_computer_use: str


def _normalize(name: str) -> str:
    return name.removeprefix("models/").strip()


def discover_models(api_key: str) -> DiscoveredModels:
    """Query the user's Gemini account to find real Live API & general models."""
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    live_models: list[str] = []
    generate_models: list[str] = []

    for m in client.models.list():
        name = _normalize(getattr(m, "name", "") or "")
        actions = [a.lower() for a in (getattr(m, "supported_actions", None) or [])]
        if not name:
            continue
        if "bidigeneratecontent" in actions or "live" in name.lower():
            if not any(bad in name.lower() for bad in _LIVE_EXCLUDED_SUBSTRINGS):
                live_models.append(name)
        if "generatecontent" in actions:
            generate_models.append(name)

    def pick(candidates: list[str], prefs: tuple[str, ...], fallback_kw: str = "") -> str:
        for pref in prefs:
            for c in candidates:
                if c == pref or c.startswith(pref):
                    return c
        if fallback_kw:
            for c in candidates:
                if fallback_kw in c.lower():
                    return c
        return candidates[0] if candidates else ""

    return DiscoveredModels(
        live_models=sorted(set(live_models)),
        generate_models=sorted(set(generate_models)),
        recommended_live=pick(live_models, _LIVE_PREFERENCE, "live"),
        recommended_computer_use=pick(generate_models, _CU_PREFERENCE, "computer-use"),
    )


def resolve_live_model(api_key: str, configured: str = "") -> str:
    if configured:
        return _normalize(configured)
    discovered = discover_models(api_key)
    if not discovered.recommended_live:
        raise RuntimeError(
            "No Gemini Live API (bidiGenerateContent) model was found on this API key. "
            "Check your Google AI Studio tier or set LIVE_MODEL explicitly in .env."
        )
    return discovered.recommended_live


def resolve_computer_use_model(api_key: str, configured: str = "") -> str:
    if configured:
        return _normalize(configured)
    discovered = discover_models(api_key)
    return discovered.recommended_computer_use
