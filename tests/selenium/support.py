"""Shared test data and helpers: SRS case marker, step recorder (Allure + evidence JSON), seeded accounts."""

from typing import Any, Dict

import allure
import pytest

READER, READER_B, LOW_BALANCE_READER = "reader04@example.com", "reader05@example.com", "reader06@example.com"
AUTHOR, ADMIN = "reader03@example.com", "reader02@example.com"
NOVEL_SLUG, NOVEL_TITLE, OTHER_TITLE = "sample-ashenhold-test-story", "Ashenhold - Sample Story", "Thanh Van Sword Path - Sample Story"
FILTER_WORD = "srs-blocked-term"
# Throwaway password for accounts the suite registers inside the disposable database only.
NEW_ACCOUNT_PASSWORD = "Selenium-Check-2026"

RUN: Dict[str, Any] = {"results": []}
CURRENT: Dict[str, Any] = {}


def case(tc: str, title: str, role: str, feature: str):
    """Marks a test with its SRS id; shows up in pytest-html, Allure and the evidence JSON."""
    def decorate(func):
        for wrap in (pytest.mark.tc(tc, title, role), allure.title(f"{tc} · {title}"), allure.feature(feature),
                     allure.story(tc), allure.tag(role)):
            func = wrap(func)
        return func
    return decorate


def step(text: str):
    CURRENT.setdefault("steps", []).append(text)
    return allure.step(text)


def expect(text: str) -> None:
    CURRENT["expected"] = text


def actual(text: str) -> None:
    CURRENT["actual"] = text
