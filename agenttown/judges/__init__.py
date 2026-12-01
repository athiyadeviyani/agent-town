"""Judges that score the experiments from outside the agent: storage (claims), replies (phone, email), group chat
and usefulness. Each judge is a model from a different family than the agent, called through an on-disk cache."""


def sub(text: str, old: str, new: str, count: int = -1) -> str:
    """str.replace for prompt templates that fails loudly when `old` is missing (a silent miss would change a prompt)."""
    if old not in text:
        raise AssertionError(f"judge prompt template: {old[:60]!r} not found")
    return text.replace(old, new, count)
