"""Reasoning model configuration (R-044; srd.md section 9; OD-26).

The model id is configuration, never a code constant: a model swap is an
environment change and no step edits a model name in source. A profile id
(when present) takes precedence over the plain model id. The fallback model
field is blank in P0 (OD-26).
"""

import os
from dataclasses import dataclass


class ModelConfigError(Exception):
    """Raised on an unset model id: the harness cannot start unconfigured."""


@dataclass(frozen=True)
class ModelConfig:
    model_id: str
    profile_id: str | None
    fallback_model_id: str = ""  # blank in P0 (OD-26)

    @property
    def invocation_id(self) -> str:
        """A profile id and a model id are not interchangeable; the profile wins."""
        return self.profile_id or self.model_id


def load_model_config(env: dict | None = None) -> ModelConfig:
    env = dict(os.environ) if env is None else env
    model_id = (env.get("REASONING_MODEL_ID") or "").strip()
    if not model_id:
        raise ModelConfigError("REASONING_MODEL_ID is not set; refusing to start unconfigured")
    profile_id = (env.get("REASONING_MODEL_PROFILE_ID") or "").strip() or None
    return ModelConfig(model_id=model_id, profile_id=profile_id)
