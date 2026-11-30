from ._base import FrozenModel


class MessageLabel(FrozenModel):
    """A message-level label that does not point at a text span (e.g. policy_topic)."""

    name: str
    value: str
