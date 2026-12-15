"""Deterministic OAuth setup investigator.

One engine, two modes: a batch library over a fixed seed list and a live run on
an app nobody prepared for. Zero API keys, no model in the extraction path.
"""

from .contracts import CONSOLE_STATUS, WAIT_NOT_STATED, TerminalOutcome
from .machine import Deps, investigate

__all__ = ["CONSOLE_STATUS", "WAIT_NOT_STATED", "TerminalOutcome", "Deps", "investigate"]
__version__ = "1.0.0"
