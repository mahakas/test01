"""Fail-closed readiness reporting for generated image and video features.

This is an application-integration status, not a claim about a vendor's general
product capabilities. Provider type names, model IDs, and the existing ``vision``
(input-image understanding) capability are not enough to prove that generation
is supported. A feature stays unavailable until Darsyar implements a dedicated
provider adapter, route, capability declaration, and a real contract check.

No provider calls are made by this module.
"""

from __future__ import annotations

from typing import Any

from app.services.ai_provider_service import PROVIDER_CAPABILITIES, ROUTABLE_FEATURE_KEYS


# Register an action here only after its provider-specific generation adapter and
# request/response contract are implemented. There are intentionally no entries yet.
MEDIA_GENERATION_ADAPTERS: frozenset[str] = frozenset()

_MEDIA_ACTIONS: tuple[dict[str, str], ...] = (
    {
        "key": "image_generation",
        "label_fa": "تولید تصویر آموزشی",
        "reason_fa": (
            "آداپتر اختصاصی تولید تصویر و مسیر مدل آن هنوز پیاده‌سازی نشده است. "
            "قابلیت «بینایی» فقط برای تحلیل تصویر ورودی است و به معنی تولید تصویر نیست."
        ),
    },
    {
        "key": "video_generation",
        "label_fa": "تولید ویدئوی آموزشی",
        "reason_fa": (
            "آداپتر اختصاصی تولید ویدئو، قرارداد درخواست/پاسخ و مسیر پیگیری کار هنوز "
            "پیاده‌سازی نشده است؛ نوع provider یا نام مدل به‌تنهایی پشتیبانی را ثابت نمی‌کند."
        ),
    },
)


def media_generation_readiness() -> dict[str, Any]:
    """Return a conservative, admin-visible status; never infer support from names."""
    actions: list[dict[str, Any]] = []
    for spec in _MEDIA_ACTIONS:
        key = spec["key"]
        adapter_registered = key in MEDIA_GENERATION_ADAPTERS
        route_registered = key in ROUTABLE_FEATURE_KEYS
        capability_registered = key in PROVIDER_CAPABILITIES
        ready = adapter_registered and route_registered and capability_registered
        actions.append(
            {
                **spec,
                "enabled": ready,
                "status": "ready" if ready else "not_implemented",
                "checks": {
                    "adapter_registered": adapter_registered,
                    "route_registered": route_registered,
                    "provider_capability_registered": capability_registered,
                },
            }
        )
    return {
        "provider_calls_made": False,
        "actions": actions,
    }
