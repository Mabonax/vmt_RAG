"""Session-scoped conversational memory; deliberately non-persistent by default."""
from collections import deque


class ConversationMemory:
    def __init__(self, max_turns: int = 4):
        if max_turns < 1:
            raise ValueError("max_turns must be positive.")
        self._turns = deque(maxlen=max_turns)

    def add(self, question: str, answer: str) -> None:
        self._turns.append({"question": question[:1000], "answer": answer[:1000]})

    def recent(self) -> list[dict]:
        return list(self._turns)

    def clear(self) -> None:
        self._turns.clear()
