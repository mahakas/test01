"""Regression tests for fail-closed textbook grounding enforcement."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.services.capability_runtime import _grounding_gate


@pytest.mark.asyncio
async def test_strict_book_grounding_refuses_when_validation_is_unavailable():
    unavailable = {
        "checked": False,
        "ok": True,
        "issues": [],
        "deduped_citations": [],
        "error": "check_failed",
    }
    with patch(
        "app.services.grounding_guard.check_textbook_grounding",
        new=AsyncMock(return_value=unavailable),
    ):
        with pytest.raises(HTTPException) as exc:
            await _grounding_gate(
                None,
                capability_key="tutor",
                feature_key="chat",
                book_id=123,
                citations=[],
                textbook_strict=True,
            )

    assert exc.value.status_code == 503
    assert exc.value.headers["Retry-After"] == "5"


@pytest.mark.asyncio
async def test_non_strict_grounding_keeps_legacy_flag_only_behavior():
    unavailable = {
        "checked": False,
        "ok": True,
        "issues": [],
        "deduped_citations": [],
        "error": "check_failed",
    }
    with patch(
        "app.services.grounding_guard.check_textbook_grounding",
        new=AsyncMock(return_value=unavailable),
    ):
        result = await _grounding_gate(
            None,
            capability_key="tutor",
            feature_key="chat",
            book_id=123,
            citations=[],
            textbook_strict=False,
        )

    assert result == []
