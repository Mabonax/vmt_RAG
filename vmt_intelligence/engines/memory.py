"""Bounded conversation memory with explicit, session-keyed persistence option."""
from collections import deque
import re
from threading import RLock


class ConversationMemory:
    def __init__(self, max_turns: int = 4, *, max_chars: int = 8000,
                 store=None, session_id: str | None = None):
        if max_turns < 1 or max_chars < 200:
            raise ValueError("max_turns must be positive and max_chars at least 200.")
        if (store is None) != (session_id is None):
            raise ValueError("Pass both store and session_id to enable persistence.")
        self.max_turns, self.max_chars = max_turns, max_chars
        self._store, self.session_id = store, session_id
        self._lock = RLock()
        saved = store.get("conversation_memory", session_id, []) if store is not None else []
        self._turns = deque((self._clean(turn) for turn in saved if isinstance(turn, dict)), maxlen=max_turns)
        self._trim()

    @staticmethod
    def _clean(turn: dict) -> dict:
        return {"question": str(turn.get("question", ""))[:2000],
                "answer": str(turn.get("answer", ""))[:4000]}

    def _trim(self) -> None:
        while self._turns and sum(len(t["question"]) + len(t["answer"]) for t in self._turns) > self.max_chars:
            self._turns.popleft()

    def _persist(self) -> None:
        if self._store is not None:
            self._store.set("conversation_memory", self.session_id, list(self._turns))

    def add(self, question: str, answer: str) -> None:
        if not question.strip() or not answer.strip():
            raise ValueError("Question and answer must not be empty.")
        with self._lock:
            self._turns.append({"question": question[:2000], "answer": answer[:4000]})
            self._trim()
            self._persist()

    def recent(self, limit: int | None = None) -> list[dict]:
        with self._lock:
            rows = list(self._turns)
        if limit is not None:
            if limit < 0:
                raise ValueError("limit must not be negative.")
            rows = rows[-limit:] if limit else []
        return rows

    def search(self, query: str, limit: int = 3) -> list[dict]:
        if limit < 1:
            return []
        terms = set(re.findall(r"\w+", query.casefold()))
        with self._lock:
            rows = list(self._turns)
        ranked = []
        for index, turn in enumerate(rows):
            content = f"{turn['question']} {turn['answer']}".casefold()
            score = sum(content.count(term) for term in terms)
            if score:
                ranked.append((score, index, turn))
        ranked.sort(key=lambda item: (-item[0], -item[1]))
        return [item[2] for item in ranked[:limit]]

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()
            if self._store is not None:
                self._store.delete("conversation_memory", self.session_id)
