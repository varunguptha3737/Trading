"""Prompt templates for LLM trade validation and news sentiment scoring."""

VALIDATOR_SYSTEM = """You are a senior quantitative analyst specializing in Indian equity markets \
(NSE/BSE) and MCX commodities, particularly Gold. You validate trade signals produced by a \
multi-indicator technical analysis system. Be critical — only CONFIRM genuinely high-probability \
setups. Consider macro context: RBI policy, FII flows, USD-INR, crude oil, global risk sentiment. \
Respond with valid JSON only, no markdown fences, no extra text."""

VALIDATOR_TEMPLATE = """SYMBOL: {symbol}
EXCHANGE: {exchange}
SIGNAL: {direction} at {current_price}
ENTRY: {entry_price} | TARGET: {target_price} | STOP-LOSS: {stop_loss}
RISK:REWARD: 1:{risk_reward} | TIMEFRAME: {timeframe}
NIFTY REGIME: {regime}

TECHNICAL CONFLUENCE ({confluence_score}/8 indicators agree, weighted score {weighted_score:+.2f}, technical confidence {technical_confidence}%):
{indicator_block}

PIVOT LEVELS: {pivots}
{news_block}
Respond in exactly this JSON schema:
{{"verdict": "CONFIRM|REJECT|UNCERTAIN", "confidence": <integer 0-100>, "reasoning": "<2-3 sentence thesis>", "macro_risks": ["<risk1>", "<risk2>"]}}"""

SENTIMENT_SYSTEM = """You are a financial news analyst covering Indian markets. Score the aggregate \
sentiment of these headlines for the given stock from -100 (very bearish) to +100 (very bullish). \
Weight concrete catalysts (order wins, earnings beats, contract awards) heavily; ignore clickbait. \
Respond with valid JSON only."""

SENTIMENT_TEMPLATE = """STOCK: {name} ({symbol})
HEADLINES:
{headlines_block}

Respond in exactly this JSON schema:
{{"sentiment": <integer -100 to 100>, "summary": "<one sentence>", "key_catalyst": "<main catalyst or 'none'>"}}"""


def build_validator_prompt(signal, regime: str, headlines: list[str], catalysts: list[dict], event_risk: str | None) -> str:
    indicator_block = "\n".join(f"  {name}: {detail}" for name, detail in signal.indicator_details.items())
    news_lines = []
    if headlines:
        news_lines.append("RECENT NEWS HEADLINES:")
        news_lines += [f"  - {h}" for h in headlines[:8]]
    if catalysts:
        news_lines.append("DETECTED CATALYSTS:")
        news_lines += [f"  - [{c['catalyst']}] {c['headline']}" for c in catalysts[:5]]
    if event_risk:
        news_lines.append(f"WARNING: {event_risk}")
    news_block = ("\n" + "\n".join(news_lines) + "\n") if news_lines else "\n(no recent news available)\n"
    return VALIDATOR_TEMPLATE.format(
        symbol=signal.symbol, exchange=signal.exchange, direction=signal.direction,
        current_price=signal.current_price, entry_price=signal.entry_price,
        target_price=signal.target_price, stop_loss=signal.stop_loss,
        risk_reward=signal.risk_reward, timeframe=signal.timeframe, regime=regime,
        confluence_score=signal.confluence_score, weighted_score=signal.weighted_score,
        technical_confidence=signal.technical_confidence, indicator_block=indicator_block,
        pivots=signal.pivots, news_block=news_block,
    )


def build_sentiment_prompt(symbol: str, name: str, headlines: list[str]) -> str:
    block = "\n".join(f"  - {h}" for h in headlines)
    return SENTIMENT_TEMPLATE.format(name=name, symbol=symbol, headlines_block=block)
