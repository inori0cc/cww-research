"""Finite type-1 word meanings and immutable visible consultation state."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product
from copy import deepcopy
from types import MappingProxyType
from .catalogue import digest, load_calendars

FIELDS = ("zones", "calendar", "timing", "eligibility")
TIMINGS = {
    "single": ((480, 500),),
    "quick_return": ((480, 495), (510, 525)),
    "edge_return": ((480, 500), (540, 560)),
    "separate_return": ((480, 500), (1080, 1100)),
    "four_separate": ((480, 500), (660, 680), (840, 860), (1080, 1100)),
    "invalid_overlap": ((480, 550), (510, 530)),
}
WORD_CODEBOOK = {
    "quick_or_edge": {"quick_return": 1.0, "edge_return": 0.5},
    "return_unspecified": {"quick_return": 0.5, "edge_return": 0.75, "separate_return": 1.0},
    "two_or_four": {"separate_return": 1.0, "four_separate": 0.5},
}


@dataclass(frozen=True)
class JourneyState:
    options: dict
    unavailable: tuple = ()
    questions: tuple = ()
    events: tuple = ()
    source_kind: str = "tariff_scenario"

    def __post_init__(self):
        if set(self.options) != set(FIELDS):
            raise ValueError("Visible state must contain exactly the four registered fields.")
        if any(not isinstance(x, (list, tuple)) or not x for x in self.options.values()):
            raise ValueError("Each field is a nonempty compatible set.")
        object.__setattr__(self, "options", MappingProxyType({k:tuple(v) for k,v in self.options.items()}))
        object.__setattr__(self, "unavailable", tuple(self.unavailable))
        object.__setattr__(self, "questions", tuple(self.questions))
        object.__setattr__(self, "events", tuple(self.events))

    @property
    def state_id(self):
        return digest(self.to_dict())[:20]

    def to_dict(self):
        return {"options": {k:list(v) for k,v in self.options.items()}, "unavailable": list(self.unavailable),
                "questions": list(self.questions), "events": list(self.events), "source_kind": self.source_kind}

    def reveal(self, field, value):
        if field not in FIELDS:
            raise ValueError("Unregistered question")
        options = {k:list(v) for k,v in self.options.items()}
        if value is None:
            return JourneyState(options, self.unavailable + (field,), self.questions + (field,), self.events)
        if value not in options[field]:
            raise ValueError("Answer is not compatible; an explicit correction is required.")
        options[field] = [value]
        return JourneyState(options, self.unavailable, self.questions + (field,), self.events)

    def correct(self, field, value):
        options = {k:list(v) for k,v in self.options.items()}
        old = options[field]
        options[field] = [value]
        return JourneyState(options, tuple(x for x in self.unavailable if x != field), self.questions,
                            self.events + ({"type": "user_correction", "field": field, "old": old, "value": value},))

    def completions(self, limit=16):
        size = 1
        for values in self.options.values():
            size *= len(values)
        if size > limit:
            return None
        return [dict(zip(FIELDS, row)) for row in product(*(self.options[f] for f in FIELDS))]


def make_journey(declared, calendars=None):
    """Expand only declared public symbols. This function cannot read an answer store."""
    calendars = calendars if calendars is not None else load_calendars()
    errors = []
    if declared.get("eligibility") != "adult30_resident_first":
        errors.append("tariff_source_missing" if declared.get("eligibility") == "tariff_unavailable" else "outside_registered_eligibility")
    zones = declared.get("zones")
    if zones not in ("10", "10+11"):
        errors.append("outside_or_unconfirmed_zones")
    cal = declared.get("calendar")
    if cal not in calendars:
        errors.append("calendar_unavailable")
    timing = declared.get("timing")
    if timing not in TIMINGS:
        errors.append("timing_unavailable")
    if errors:
        return {"declared": deepcopy(declared), "errors": errors}
    intervals = TIMINGS[timing]
    if any(b > c for (_, b), (c, _) in zip(intervals, intervals[1:])):
        errors.append("overlapping_journeys")
    dates = calendars[cal]["dates"]
    if any(d < "2026-06-01" or d > "2026-12-12" for d in dates):
        errors.append("outside_tariff_window")
    return {"declared": deepcopy(declared), "zone_set": zones.split("+"), "dates": list(dates),
            "daily_intervals": [list(x) for x in intervals], "errors": errors}


def encode_text(text):
    """Strict registered three-form grammar. No unregistered NLP claims."""
    import re
    patterns = {
        "zones": r"(?:Zones|Zone alternatives|Confirmed area):\s*([^;\n.]+)",
        "calendar": r"(?:Calendar|Travel-date alternatives|Registered dates):\s*([^;\n.]+)",
        "timing": r"(?:Timing|Daily timing alternatives|Journey timing):\s*([^;\n.]+)",
        "eligibility": r"(?:Eligibility|Traveller category|Declared category):\s*([^;\n.]+)",
    }
    options = {}
    for f, pattern in patterns.items():
        m = re.search(pattern, text)
        if not m:
            raise ValueError(f"Unsupported text: missing {f}")
        value = m.group(1).strip()
        if f == "timing" and value in WORD_CODEBOOK:
            options[f] = sorted(k for k, degree in WORD_CODEBOOK[value].items() if degree >= 0.5)
        else:
            options[f] = sorted(x.strip() for x in value.split(" | "))
    return JourneyState(options)


def render_input(state, variant):
    labels = (("Zones", "Calendar", "Timing", "Eligibility"),
              ("Zone alternatives", "Travel-date alternatives", "Daily timing alternatives", "Traveller category"),
              ("Confirmed area", "Registered dates", "Journey timing", "Declared category"))[variant]
    clauses = [f"{label}: {' | '.join(sorted(state.options[f]))}" for label, f in zip(labels, FIELDS)]
    return ("; ".join(clauses) + ". Compare ordinary tariffs under the common task conditions.")
