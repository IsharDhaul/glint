"""Why a model's answer was replaced by the plain view.

Its own module so `glint.llm.client` (one answer) and `glint.llm.chat` (one round of a
conversation) share it; `glint.llm.client.PlainReason` is still the name callers import.
"""

from enum import StrEnum


class PlainReason(StrEnum):
    """Why an answer was replaced by the plain view. Callers show it ("the model is off: …")."""

    NO_API_KEY = "no_api_key"
    MONTHLY_BUDGET = "monthly_budget"
    RUN_BUDGET = "run_budget"
    UNPRICED = "unpriced"  # no price in config/llm.yaml for this model or prompt size
    REFUSAL = "refusal"
    MODEL_ERROR = "model_error"
    GROUNDING_FAILED = "grounding_failed"
    SPEND_LADDER = "spend_ladder"  # optional work held back near the monthly cap (WT-68)
