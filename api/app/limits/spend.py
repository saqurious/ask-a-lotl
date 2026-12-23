"""The hard daily limit on model spending (design, section 9).

Checked before every model call. Calls already running are not stopped, so a day can
end a few calls over the limit.
"""
import logging
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.clients.llm import LLMError, LLMReply
from app.db.engine import Database
from app.db.models import DailySpend

LIMIT_MESSAGE = "Today's limit for new maps has been reached. Saved explorations still open."
log = logging.getLogger(__name__)


class SpendCapReached(LLMError):
    pass


def _today():
    return datetime.now(UTC).date()


class Ledger:
    def __init__(self, db: Database, cap_usd: float, input_usd_per_mtok: float,
                 output_usd_per_mtok: float):
        self.db, self.cap = db, cap_usd
        self.input_price, self.output_price = input_usd_per_mtok, output_usd_per_mtok

    async def spent_today(self) -> float:
        async with self.db.sessions() as session:
            row = await session.get(DailySpend, _today())
            return row.llm_cost_usd if row else 0.0

    async def capped(self) -> bool:
        return await self.spent_today() >= self.cap

    async def record(self, input_tokens: int, output_tokens: int) -> None:
        cost = (input_tokens * self.input_price + output_tokens * self.output_price) / 1e6
        if not cost:
            return
        day = _today()
        # The database adds to the total itself, so calls that finish together do not lose
        # each other's cost. Written without "upsert", which each database spells its own way.
        add = update(DailySpend).where(DailySpend.day == day).values(
            llm_cost_usd=DailySpend.llm_cost_usd + cost)
        async with self.db.sessions.begin() as session:
            if (await session.execute(add)).rowcount:
                return
        try:
            async with self.db.sessions.begin() as session:
                session.add(DailySpend(day=day, llm_cost_usd=cost))
        except IntegrityError:  # another call made today's row just now
            async with self.db.sessions.begin() as session:
                await session.execute(add)


class MeteredModel:
    """A model that stops at the daily limit and records what each call cost."""

    def __init__(self, inner, ledger: Ledger):
        self.inner, self.ledger, self.model = inner, ledger, inner.model

    async def complete(self, system: str, user: str, schema: dict, max_tokens: int) -> LLMReply:
        if await self.ledger.capped():
            raise SpendCapReached(LIMIT_MESSAGE)
        reply = await self.inner.complete(system, user, schema, max_tokens)
        try:
            await self.ledger.record(reply.prompt_tokens, reply.completion_tokens)
        except Exception:  # the reply is already paid for, so it is still used
            log.exception("could not record the cost of a model call")
        return reply
