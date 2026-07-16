"""End-to-end tests of the weighted confluence engine on synthetic markets."""

import config
from analysis import signal_generator


def test_uptrend_produces_buy(trending_up_df):
    sig, rejection = signal_generator.generate_ex("TEST.NS", trending_up_df, "NEUTRAL")
    assert sig is not None, f"rejected: {rejection}"
    assert sig.direction == "BUY"
    assert sig.technical_confidence >= config.MIN_CONFIDENCE_MODERATE
    assert sig.weighted_score > 0
    assert sig.position_size and sig.position_size > 0
    assert sig.risk_reward >= config.MIN_RISK_REWARD
    assert sig.timeframe in config.TIMEFRAME_HOLDING


def test_downtrend_produces_sell(trending_down_df):
    """Regression: the old non-directional ATR scorer always voted bullish,
    which structurally suppressed SELL signals."""
    sig, rejection = signal_generator.generate_ex("TEST.NS", trending_down_df, "NEUTRAL")
    assert sig is not None, f"rejected: {rejection}"
    assert sig.direction == "SELL"
    assert sig.weighted_score < 0


def test_ranging_market_produces_nothing(ranging_df):
    sig, rejection = signal_generator.generate_ex("TEST.NS", ranging_df, "NEUTRAL")
    assert sig is None
    assert rejection is not None
    assert rejection.gate in ("trend", "volatility", "confluence", "risk_reward")


def test_regime_conflict_downgrades_not_vetoes(trending_up_df):
    sig, _ = signal_generator.generate_ex("TEST.NS", trending_up_df, "BEARISH")
    assert sig is not None, "regime conflict must downgrade, not silence"
    assert sig.regime_conflict is True
    # even at maximum confidence the tier is capped below STRONG
    sig.final_confidence = 100.0
    assert signal_generator.assign_strength(sig) == "MODERATE"


def test_gold_ignores_equity_regime(trending_up_df):
    sig, _ = signal_generator.generate_ex("GC=F", trending_up_df, "BEARISH")
    assert sig is not None
    assert sig.regime_conflict is False


def test_assign_strength_tiers(trending_up_df):
    sig, _ = signal_generator.generate_ex("TEST.NS", trending_up_df, "NEUTRAL")
    sig.final_confidence = config.MIN_CONFIDENCE_STRONG + 1
    assert signal_generator.assign_strength(sig) == "STRONG"
    sig.final_confidence = config.MIN_CONFIDENCE_MODERATE + 1
    assert signal_generator.assign_strength(sig) == "MODERATE"
    sig.final_confidence = config.MIN_CONFIDENCE_MODERATE - 1
    assert signal_generator.assign_strength(sig) is None


def test_atr_is_not_a_directional_vote():
    assert "ATR" not in config.INDICATOR_WEIGHTS
