"""Explicit allowlist registry; it never imports or executes specialist code."""
from dataclasses import dataclass
from threading import RLock


@dataclass(frozen=True)
class Specialist:
    name: str
    capabilities: frozenset[str]
    trust_level: str = "untrusted_proposal"


class SpecialistRegistry:
    def __init__(self, allowed_capabilities: set[str]) -> None:
        if not isinstance(allowed_capabilities, (set, frozenset)) or not allowed_capabilities:
            raise ValueError("allowed_capabilities must be a non-empty set")
        if any(not isinstance(x, str) or not x.strip() for x in allowed_capabilities):
            raise ValueError("allowed_capabilities must contain non-empty strings")
        self._allowed = frozenset(allowed_capabilities)
        self._items: dict[str, Specialist] = {}
        self._lock = RLock()

    def register(self, name: str, capabilities: set[str]) -> Specialist:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("specialist name must be non-empty")
        if not isinstance(capabilities, (set, frozenset)) or not capabilities:
            raise ValueError("capabilities must be a non-empty set")
        if any(not isinstance(x, str) or not x.strip() for x in capabilities):
            raise ValueError("capabilities must contain non-empty strings")
        denied = set(capabilities) - self._allowed
        if denied:
            raise ValueError(f"capabilities not allowlisted: {sorted(denied)}")
        with self._lock:
            if name in self._items:
                raise ValueError("specialist already registered")
            item = Specialist(name, frozenset(capabilities))
            self._items[name] = item
            return item

    def get(self, name: str) -> Specialist:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("specialist name must be non-empty")
        with self._lock:
            return self._items[name]

    def list(self) -> tuple[Specialist, ...]:
        with self._lock:
            return tuple(self._items[name] for name in sorted(self._items))
