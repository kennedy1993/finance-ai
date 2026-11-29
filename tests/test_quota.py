"""Limite diário de perguntas (core/quota.py)."""

from datetime import date

import pytest

from core.quota import DailyQuota


class Clock:
    def __init__(self, day: date) -> None:
        self.day = day

    def __call__(self) -> date:
        return self.day


def test_zero_means_unlimited():
    quota = DailyQuota(0)
    assert all(quota.try_consume() for _ in range(1000))
    assert quota.remaining() is None


def test_blocks_after_limit():
    quota = DailyQuota(2)
    assert quota.try_consume() and quota.try_consume()
    assert not quota.try_consume()
    assert quota.remaining() == 0


def test_release_returns_a_failed_question():
    quota = DailyQuota(1)
    assert quota.try_consume()
    quota.release()
    assert quota.remaining() == 1
    quota.release()  # nunca passa do limite
    assert quota.remaining() == 1


def test_resets_on_next_day():
    clock = Clock(date(2026, 11, 29))
    quota = DailyQuota(1, today=clock)
    assert quota.try_consume() and not quota.try_consume()
    clock.day = date(2026, 11, 30)
    assert quota.remaining() == 1 and quota.try_consume()


def test_negative_limit_rejected():
    with pytest.raises(ValueError):
        DailyQuota(-1)
