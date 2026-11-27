"""Game state: single source of truth."""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

MAX_AGE_PER_TURN = 100
RELATIONSHIP_MIN = -100
RELATIONSHIP_MAX = 100
SKILL_LEVEL_MIN = 0
SKILL_LEVEL_MAX = 100

CHRONICLE_TRIGGER = 12
CHRONICLE_BATCH = 10

PROTECTED_DELTA_FIELDS = {
    "history", "chat_messages", "max_history", "turn", "alive",
    "event_due_in", "chronicle", "biography",
}


def skill_stage(level: int) -> str:
    if level >= 76:
        return "expert"
    if level >= 51:
        return "advanced"
    if level >= 26:
        return "intermediate"
    return "beginner"


def _aging_health_decay(age: int) -> float:
    if age < 30:
        return 0.0
    if age < 45:
        return 0.2
    if age < 60:
        return 0.5
    if age < 75:
        return 1.2
    if age < 85:
        return 2.5
    if age < 95:
        return 4.5
    if age < 105:
        return 8.0
    return 15.0


def _max_health_for_age(age: int) -> float:
    if age < 45:
        return 100.0
    if age < 60:
        return 95.0
    if age < 70:
        return 85.0
    if age < 80:
        return 70.0
    if age < 90:
        return 50.0
    if age < 100:
        return 30.0
    return 15.0


def _yearly_death_probability(age: int) -> float:
    A = 4.64e-7
    B = 0.1535
    p = A * math.exp(B * age)
    return min(p, 0.9)


def _health_death_multiplier(health: float) -> float:
    if health >= 80:
        return 1.0
    if health >= 50:
        return 1.5
    if health >= 20:
        return 2.5
    return 4.0


@dataclass
class GameState:
    # --- Identity ---
    name: str = "Unnamed"
    gender: str = "unknown"
    country: str = ""
    city: str = ""
    family_wealth: str = "unknown"
    family_type: str = "unknown"
    language: str = "en"
    # --- Stats ---
    age: int = 0
    health: float = 100.0
    money: float = 0.0
    job: str = "child"
    income_yearly: float = 0.0
    expenses_yearly: float = 0.0
    # --- Skills & Education ---
    skills: dict[str, dict] = field(default_factory=dict)
    education: dict[str, dict] = field(default_factory=dict)
    # --- Relationships ---
    relationships: dict[str, dict] = field(default_factory=dict)
    # --- Memory ---
    history: list[str] = field(default_factory=list)
    chronicle: list[str] = field(default_factory=list)
    chat_messages: list[dict] = field(default_factory=list)
    max_history: int = 20
    turn: int = 0
    alive: bool = True
    # --- Biography / death ---
    biography: str = ""
    # --- Events ---
    event_due_in: int = 3

    def add_event(self, summary: str) -> None:
        self.history.append(summary)
        if len(self.history) > self.max_history:
            self.history = self.history[-self.max_history:]

    def should_trigger_event(self) -> bool:
        return self.event_due_in <= 0

    def _advance_event_counter(self, event_was_forced: bool) -> None:
        if event_was_forced:
            self.event_due_in = random.randint(2, 4)
        else:
            self.event_due_in = max(0, self.event_due_in - 1)

    # --- Chronicle (long-term memory) ---

    def needs_chronicle_update(self, trigger: int = CHRONICLE_TRIGGER) -> bool:
        return len(self.history) >= trigger

    def peek_oldest(self, batch: int = CHRONICLE_BATCH) -> str:
        oldest = self.history[:batch]
        return "\n".join(f"- {h}" for h in oldest)

    def commit_chronicle(
        self, entry: str, batch: int = CHRONICLE_BATCH
    ) -> None:
        entry = entry.strip()
        if not entry:
            return
        self.chronicle.append(entry)
        self.history = self.history[batch:]

    # --- Apply deltas ---

    def _apply_skills(self, skills_delta: dict) -> None:
        for key, payload in skills_delta.items():
            if not isinstance(payload, dict):
                continue
            if payload.get("_remove"):
                self.skills.pop(key, None)
                continue
            if key in self.skills:
                existing = self.skills[key]
                if "level" in payload and isinstance(payload["level"], (int, float)):
                    existing["level"] = existing.get("level", 0) + int(payload["level"])
                    existing["level"] = max(
                        SKILL_LEVEL_MIN, min(SKILL_LEVEL_MAX, existing["level"])
                    )
                if "name" in payload:
                    existing["name"] = str(payload["name"])
                if "notes" in payload:
                    existing["notes"] = str(payload["notes"])
            else:
                level = payload.get("level", 0)
                try:
                    level = int(level)
                except (ValueError, TypeError):
                    level = 0
                level = max(SKILL_LEVEL_MIN, min(SKILL_LEVEL_MAX, level))
                self.skills[key] = {
                    "name": str(payload.get("name", key)),
                    "level": level,
                    "notes": str(payload.get("notes", "")),
                }

    def _apply_education(self, education_delta: dict) -> None:
        for key, payload in education_delta.items():
            if not isinstance(payload, dict):
                continue
            if payload.get("_remove"):
                self.education.pop(key, None)
                continue
            if key in self.education:
                existing = self.education[key]
                if "name" in payload:
                    existing["name"] = str(payload["name"])
                if "status" in payload:
                    existing["status"] = str(payload["status"])
                if "year" in payload:
                    existing["year"] = payload["year"]
            else:
                self.education[key] = {
                    "name": str(payload.get("name", key)),
                    "status": str(payload.get("status", "in progress")),
                    "year": payload.get("year", None),
                }

    def _apply_relationships(self, relationships_delta: dict) -> None:
        for key, payload in relationships_delta.items():
            if not isinstance(payload, dict):
                continue
            if key in self.relationships:
                existing = self.relationships[key]
                if "level" in payload and isinstance(payload["level"], (int, float)):
                    existing["level"] = existing.get("level", 0) + int(payload["level"])
                    existing["level"] = max(
                        RELATIONSHIP_MIN, min(RELATIONSHIP_MAX, existing["level"])
                    )
                if "name" in payload:
                    existing["name"] = str(payload["name"])
                if "type" in payload:
                    existing["type"] = str(payload["type"])
            else:
                level = payload.get("level", 0)
                try:
                    level = int(level)
                except (ValueError, TypeError):
                    level = 0
                level = max(RELATIONSHIP_MIN, min(RELATIONSHIP_MAX, level))
                self.relationships[key] = {
                    "name": str(payload.get("name", key)),
                    "level": level,
                    "type": str(payload.get("type", "acquaintance")),
                }

    def apply_delta(
        self, delta: dict[str, Any], event_was_forced: bool = False
    ) -> None:
        summary = delta.pop("summary", None)
        relationships_delta = delta.pop("relationships", None)
        skills_delta = delta.pop("skills", None)
        education_delta = delta.pop("education", None)

        age_delta = 0

        for key, value in delta.items():
            if key in PROTECTED_DELTA_FIELDS:
                continue
            if not hasattr(self, key):
                continue
            current = getattr(self, key)
            if isinstance(current, (int, float)) and isinstance(value, (int, float)):
                if key == "age":
                    age_delta = max(0, min(int(value), MAX_AGE_PER_TURN))
                else:
                    setattr(self, key, current + value)
            else:
                setattr(self, key, value)

        if age_delta > 0:
            old_age = self.age
            for i in range(1, age_delta + 1):
                year_age = old_age + i
                self.age = year_age
                self.health = max(0.0, self.health - _aging_health_decay(year_age))
                self.money += (self.income_yearly - self.expenses_yearly)
                p = _yearly_death_probability(year_age)
                p *= _health_death_multiplier(self.health)
                p = min(p, 0.95)
                if self.health <= 0 or random.random() < p:
                    self.health = 0.0
                    self.alive = False
                    break

        if isinstance(relationships_delta, dict):
            self._apply_relationships(relationships_delta)
        if isinstance(skills_delta, dict):
            self._apply_skills(skills_delta)
        if isinstance(education_delta, dict):
            self._apply_education(education_delta)

        max_h = _max_health_for_age(self.age)
        self.health = max(0.0, min(max_h, self.health))
        self.money = round(self.money)
        if self.health <= 0:
            self.alive = False

        if summary:
            self.add_event(str(summary))

        self.turn += 1
        self._advance_event_counter(event_was_forced)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GameState":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, path: str | Path) -> "GameState":
        with open(path, encoding="utf-8") as f:
            return cls.from_dict(json.load(f))