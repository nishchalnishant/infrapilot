"""Shared reliability pieces: backoff, error types, per-request locks (ADRs 028-031).

Kept free of LiteLLM and FastAPI-app wiring so each piece is testable with an
injected `sleep` / `rand` and no network.
"""

import random
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from fastapi import HTTPException


class LLMUnavailableError(RuntimeError):
    """Every configured model failed. `attempts` lists (model, error summary)."""

    def __init__(self, attempts: list[tuple[str, str]]) -> None:
        self.attempts = attempts
        super().__init__("all LLM providers failed: " + "; ".join(f"{m}: {e}" for m, e in attempts))


class LLMTimeoutError(LLMUnavailableError):
    """Every model failed and the last failure was a timeout."""


def backoff_delay(attempt: int, base_s: float, cap_s: float, rand: Callable[[], float]) -> float:
    """Full jitter: uniform(0, min(cap, base * 2**attempt)). `attempt` starts at 0.

    Full jitter (not "equal" or none) spreads out clients that all failed at the same
    moment, so they don't retry in lock step against a provider that's recovering.
    """
    return rand() * min(cap_s, base_s * 2**attempt)


def retry[T](
    fn: Callable[[], T],
    *,
    is_transient: Callable[[Exception], bool],
    retries: int,
    base_s: float = 0.5,
    cap_s: float = 8.0,
    sleep: Callable[[float], None] = time.sleep,
    rand: Callable[[], float] = random.random,
) -> T:
    """Call `fn`; on a transient error wait (jittered, exponential) and try again,
    up to `retries` extra times. Non-transient errors raise immediately."""
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as e:
            if attempt == retries or not is_transient(e):
                raise
            sleep(backoff_delay(attempt, base_s, cap_s, rand))
    raise AssertionError("unreachable")  # pragma: no cover


class RequestLocks:
    """One lock per request id, so two approvals of the same request can't interleave.

    In-process only: with several API workers each has its own dict (ADR 030).
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def get(self, request_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(request_id, threading.Lock())


def map_error(e: Exception) -> HTTPException | None:
    """Domain errors -> HTTP errors with a clear, trace-free message; None if unknown."""
    from infrapilot.terraform import TerraformError, TerraformTimeoutError

    if isinstance(e, LLMTimeoutError):
        return HTTPException(504, "The language model timed out on every provider. Try again.")
    if isinstance(e, LLMUnavailableError):
        return HTTPException(503, "No language model provider is available. Try again later.")
    if isinstance(e, TerraformTimeoutError):
        return HTTPException(504, "Terraform timed out. Try again.")
    if isinstance(e, TerraformError):
        return HTTPException(502, "Terraform failed while planning this request.")
    return None


@contextmanager
def guarded(lock: "threading.Lock | None" = None) -> Iterator[None]:
    """Hold `lock` (if any) and turn known domain errors into HTTP errors.

    Details stay in the server log (the exception chain), not in the response body.
    """
    if lock is not None:
        lock.acquire()
    try:
        yield
    except HTTPException:
        raise
    except Exception as e:
        mapped = map_error(e)
        if mapped is None:
            raise
        raise mapped from e
    finally:
        if lock is not None:
            lock.release()
