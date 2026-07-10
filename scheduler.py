"""Daily scheduler: runs the analysis at 08:45 IST (pre-market) Mon-Fri,
skipping NSE holidays. Run as a daemon: python scheduler.py"""

from datetime import datetime

import pytz
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

import config
import main as bot
from utils.logger import get_logger

log = get_logger("scheduler")
IST = pytz.timezone(config.TIMEZONE)


def is_nse_holiday() -> bool:
    """Best-effort NSE trading holiday check via nsepython; assumes open on failure."""
    try:
        from nsepython import nse_holidays

        holidays = nse_holidays()
        today = datetime.now(IST).strftime("%d-%b-%Y")
        for h in holidays.get("CM", []):  # capital market segment
            if h.get("tradingDate") == today:
                log.info(f"NSE holiday today: {h.get('description')}")
                return True
    except Exception as exc:
        log.warning(f"holiday check failed ({exc}) — assuming market open")
    return False


def daily_job():
    if datetime.now(IST).weekday() >= 5 or is_nse_holiday():
        log.info("market closed today — skipping run")
        return
    log.info("starting scheduled pre-market analysis")
    try:
        bot.run()
    except Exception:
        log.error("scheduled run failed", exc_info=True)


def start():
    scheduler = BlockingScheduler(timezone=IST)
    scheduler.add_job(
        daily_job,
        CronTrigger(hour=config.ANALYSIS_HOUR, minute=config.ANALYSIS_MINUTE,
                    day_of_week="mon-fri", timezone=IST),
        id="daily_analysis",
        misfire_grace_time=600,
        max_instances=1,
    )
    log.info(f"scheduler armed — daily at {config.ANALYSIS_HOUR:02d}:{config.ANALYSIS_MINUTE:02d} IST (Mon-Fri)")
    scheduler.start()


if __name__ == "__main__":
    start()
