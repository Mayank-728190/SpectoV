"""One conservative reservation ledger per run, shared by parallel nodes and replans."""

from dataclasses import dataclass, field
from decimal import Decimal
from time import perf_counter

from neuroroute.contracts import InferenceRequest
from neuroroute.planning import PolicyError


@dataclass
class RunBudget:
    ceiling_usd: float
    deadline: float
    _reserved: Decimal = field(default=Decimal("0"), init=False)

    @property
    def reserved_usd(self) -> float:
        return float(self._reserved)

    @property
    def remaining_ms(self) -> float:
        return max(0.0, (self.deadline - perf_counter()) * 1000)

    @property
    def remaining_usd(self) -> float:
        return float(Decimal(str(self.ceiling_usd)) - self._reserved)

    def reserve(self, cost: float | None) -> None:
        # No await: on the run's event loop, test + reserve is atomic. Do not reuse
        # a ledger across threads. Reservations survive timeouts and failed attempts.
        if self.remaining_ms <= 0:
            raise PolicyError("Deadline exhausted")
        price = Decimal(str(cost)) if cost is not None else None
        if (
            price is None
            or not price.is_finite()
            or price < 0
            or self._reserved + price > Decimal(str(self.ceiling_usd))
        ):
            raise PolicyError("Budget exhausted or cost unknown")
        self._reserved += price

    def constraints(self, request: InferenceRequest) -> InferenceRequest:
        milliseconds = int(self.remaining_ms)
        if milliseconds < 1:
            raise PolicyError("Deadline exhausted")
        return request.model_copy(
            update={
                "budget_usd": self.remaining_usd,
                "deadline_ms": min(milliseconds, request.deadline_ms),
            }
        )
