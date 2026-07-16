"""Confidence adjustment and veto behavior of the LLM validator."""

import pytest

import config
from analysis.signal_generator import Signal
from llm import validator


def _make_signal(direction="BUY", tech=75.0) -> Signal:
    return Signal(
        symbol="TEST.NS", exchange="NSE", direction=direction,
        confluence_score=6, bullish_votes=6, bearish_votes=1,
        technical_confidence=tech, final_confidence=tech,
        current_price=100.0, entry_price=100.1, target_price=106.0,
        stop_loss=97.0, risk_reward=1.9, timeframe="swing",
        holding_days="2-5 trading days", indicator_details={}, pivots={},
    )


def test_unavailable_llm_leaves_technical_untouched(monkeypatch):
    """Regression for the 85% ceiling: the old 70/30 blend with a neutral-50
    LLM capped every no-LLM run at 85, below the old 90 gate."""
    monkeypatch.setattr(validator, "_cascade", lambda *a, **k: None)
    sig = _make_signal(tech=75.0)
    out = validator.validate(sig, "NEUTRAL", [], [], None)
    assert out is not None
    assert out.final_confidence == pytest.approx(75.0)
    assert out.llm_verdict == "UNAVAILABLE"


def test_llm_reject_kills_signal(monkeypatch):
    monkeypatch.setattr(validator, "_cascade", lambda *a, **k: {"verdict": "REJECT", "reasoning": "no"})
    assert validator.validate(_make_signal(), "NEUTRAL", [], [], None) is None


def test_confident_llm_shifts_by_at_most_max_adjust(monkeypatch):
    monkeypatch.setattr(validator, "_cascade",
                        lambda *a, **k: {"verdict": "CONFIRM", "confidence": 100, "reasoning": "yes"})
    out = validator.validate(_make_signal(tech=75.0), "NEUTRAL", [], [], None)
    assert out.final_confidence == pytest.approx(75.0 + config.LLM_MAX_ADJUST)


def test_bearish_llm_subtracts(monkeypatch):
    monkeypatch.setattr(validator, "_cascade",
                        lambda *a, **k: {"verdict": "UNCERTAIN", "confidence": 0, "reasoning": "hmm"})
    out = validator.validate(_make_signal(tech=75.0), "NEUTRAL", [], [], None)
    assert out.final_confidence == pytest.approx(75.0 - config.LLM_MAX_ADJUST)


def test_conflicting_news_blocks(monkeypatch):
    monkeypatch.setattr(validator, "_cascade", lambda *a, **k: None)
    sig = _make_signal(direction="BUY")
    sig.news_sentiment = -80.0
    assert validator.validate(sig, "NEUTRAL", [], [], None) is None


def test_aligned_news_boosts(monkeypatch):
    monkeypatch.setattr(validator, "_cascade", lambda *a, **k: None)
    sig = _make_signal(direction="BUY", tech=70.0)
    sig.news_sentiment = 80.0
    out = validator.validate(sig, "NEUTRAL", [], [], None)
    assert out.final_confidence == pytest.approx(70.0 + config.NEWS_CATALYST_BOOST)


def test_parse_json_tolerates_fences():
    raw = "```json\n{\"verdict\": \"CONFIRM\", \"confidence\": 80}\n```"
    assert validator._parse_json(raw) == {"verdict": "CONFIRM", "confidence": 80}
