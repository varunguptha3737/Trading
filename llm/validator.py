"""LLM validation via OpenRouter (primary) with Groq fallback.

Conservative-by-design: when no LLM is reachable, llm_confidence defaults to
50, which drags the blended confidence of a 90% technical signal to ~78% —
below the emission gate. Only near-perfect (9/9 + bonus) technical setups can
pass without LLM confirmation. An explicit REJECT always kills the signal."""

import json
import re

import httpx

import config
from llm import prompts
from utils.logger import get_logger

log = get_logger("llm.validator")


def _post_chat(url: str, api_key: str, model: str, system: str, user: str) -> str | None:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if "openrouter" in url:
        headers["HTTP-Referer"] = "https://github.com/varunguptha3737/Trading"
        headers["X-Title"] = "Indian Market Trading Bot"
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.1,
        "max_tokens": 600,
    }
    try:
        resp = httpx.post(url, headers=headers, json=payload, timeout=config.LLM_TIMEOUT)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except Exception as exc:
        log.warning(f"LLM call failed ({model}): {exc}")
        return None


def _parse_json(text: str) -> dict | None:
    """Extract the first JSON object from an LLM reply (tolerates fences/prose)."""
    if not text:
        return None
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def _cascade(system: str, user: str) -> dict | None:
    """Try OpenRouter models, then Groq models; return first parseable JSON."""
    providers = []
    if config.OPENROUTER_API_KEY:
        providers += [(config.OPENROUTER_URL, config.OPENROUTER_API_KEY, m) for m in config.OPENROUTER_MODELS]
    if config.GROQ_API_KEY:
        providers += [(config.GROQ_URL, config.GROQ_API_KEY, m) for m in config.GROQ_MODELS]
    if not providers:
        log.warning("no LLM API keys configured — running TA-only")
        return None
    for url, key, model in providers:
        raw = _post_chat(url, key, model, system, user)
        parsed = _parse_json(raw) if raw else None
        if parsed:
            log.info(f"LLM response from {model}")
            return parsed
    log.error("all LLM providers failed")
    return None


def score_news_sentiment(symbol: str, headlines: list[str]) -> dict | None:
    """Returns {"sentiment": -100..100, "summary": str, "key_catalyst": str} or None."""
    if not headlines:
        return None
    name = config.COMPANY_NAMES.get(symbol, symbol)
    result = _cascade(prompts.SENTIMENT_SYSTEM, prompts.build_sentiment_prompt(symbol, name, headlines))
    if result and isinstance(result.get("sentiment"), (int, float)):
        return result
    return None


def validate(signal, regime: str, headlines: list[str], catalysts: list[dict], event_risk: str | None):
    """Enrich the signal with LLM verdict and blended final confidence. Mutates and
    returns the signal, or None if the LLM explicitly rejects the setup."""
    result = _cascade(
        prompts.VALIDATOR_SYSTEM,
        prompts.build_validator_prompt(signal, regime, headlines, catalysts, event_risk),
    )

    if result is None:
        signal.llm_verdict = "UNAVAILABLE"
        signal.llm_confidence = config.LLM_NEUTRAL_CONFIDENCE
        signal.llm_reasoning = "LLM unreachable — technical analysis only"
    else:
        verdict = str(result.get("verdict", "UNCERTAIN")).upper()
        if verdict == "REJECT":
            log.info(f"{signal.symbol}: LLM REJECTED — {result.get('reasoning', '')}")
            return None
        signal.llm_verdict = verdict
        try:
            signal.llm_confidence = max(0.0, min(100.0, float(result.get("confidence", 50))))
        except (TypeError, ValueError):
            signal.llm_confidence = config.LLM_NEUTRAL_CONFIDENCE
        signal.llm_reasoning = str(result.get("reasoning", ""))[:500]
        risks = result.get("macro_risks", [])
        signal.macro_risks = [str(r) for r in risks[:4]] if isinstance(risks, list) else []

    blended = config.TECHNICAL_WEIGHT * signal.technical_confidence + config.LLM_WEIGHT * signal.llm_confidence

    # News catalyst adjustment: aligned strong catalyst boosts, conflicting news caps
    if signal.news_sentiment is not None:
        aligned = (signal.direction == "BUY" and signal.news_sentiment >= 40) or (
            signal.direction == "SELL" and signal.news_sentiment <= -40
        )
        conflicting = (signal.direction == "BUY" and signal.news_sentiment <= -40) or (
            signal.direction == "SELL" and signal.news_sentiment >= 40
        )
        if aligned:
            blended += config.NEWS_CATALYST_BOOST
        elif conflicting:
            log.info(f"{signal.symbol}: news conflicts with {signal.direction} signal — blocked")
            return None

    signal.final_confidence = round(min(100.0, blended), 1)
    return signal
