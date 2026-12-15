"""Stage gate registry (P-284).

Every deterministic gate gets one declaration: id, order, severity,
exit_class, shadow mode and owner.  ``stage10_gates.record_gate`` rejects an
unregistered id, so a new gate cannot be added anywhere else in the pipeline
without registering it here (D-284-5).

``CONTRACT_GATE_ORDER`` records the required deterministic order
(compile → entrypoint → symbol/signature → probe).  It is a declaration, not
a runtime sequencer: Stage 10 still executes the probe before the evidence
gate during the migration period, and this module deliberately does not
reorder execution (D-284-5).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

DEFAULT_SEVERITY = "critical"
DEFAULT_EXIT_CLASS = "hard_contract"
SEVERITIES = ("critical", "warn", "shadow")


@dataclass(frozen=True)
class StageGate:
    gate_id: str
    order: int
    severity: str = DEFAULT_SEVERITY
    exit_class: str = DEFAULT_EXIT_CLASS
    shadow: bool = False
    owner: str = "stage10"

    def as_dict(self) -> dict:
        return {
            "gate_id": self.gate_id,
            "order": self.order,
            "severity": self.severity,
            "exit_class": self.exit_class,
            "shadow": self.shadow,
            "owner": self.owner,
        }


STAGE_GATES: tuple[StageGate, ...] = (
    StageGate("alignment", 5, "warn", "alignment_quality"),
    StageGate("smoke", 10),
    StageGate("entry_contract", 15),
    StageGate("entrypoint", 20),
    StageGate("metric_scan", 25),
    StageGate("evidence", 30),
    # B-42 U-3: identifiability declarations vs delivery.  Sits between the
    # evidence gate (30) and the probe (40) as a declaration only — Stage 10
    # still runs the probe before the evidence gate during the migration
    # period (D-284-5).  A violation exits as ``unidentifiable`` (DATA), not
    # ``hard_contract``: the delivery may be shippable while the design is
    # still unjudgeable.  An absent declaration block is a warn, never a fail
    # (P-348: never gate on a declaration the generation side does not emit).
    StageGate("identifiability", 35, "critical", "unidentifiable"),
    StageGate("probe", 40, exit_class="probe_contract"),
    StageGate("grant", 50),
    StageGate("metric_quality", 100, exit_class="metric_invalid", owner="stage12"),
    StageGate("metric_contract", 110, exit_class="metric_invalid", owner="stage12"),
    # P-277: lineage registration is advisory unless ``lineage.policy=strict``.
    StageGate("lineage", 200, "warn", "artifact_register", owner="P-277"),
)

REGISTRY: dict[str, StageGate] = {
    gate.gate_id: gate for gate in STAGE_GATES
}

# D-284-4: the deterministic contract order.  Symbols/signature checks live in
# the evidence gate; compile lives in the smoke gate.
CONTRACT_GATE_ORDER: tuple[str, ...] = (
    "smoke", "entrypoint", "evidence", "probe",
)


def entry(gate_id: str) -> StageGate | None:
    return REGISTRY.get(str(gate_id or ""))


def require(gate_id: str) -> StageGate:
    """Return the registered gate or fail loudly (never silently skip)."""
    gate = entry(gate_id)
    if gate is None:
        raise KeyError(
            f"unregistered gate {gate_id!r}; add it to "
            "researchclaw/pipeline/gate_registry.py"
        )
    return gate


def ordered_gate_ids() -> tuple[str, ...]:
    return tuple(
        gate.gate_id for gate in sorted(STAGE_GATES, key=lambda item: item.order)
    )


def assert_order(gate_ids: Iterable[str]) -> None:
    """Require *gate_ids* to appear in registry order (duplicates allowed)."""
    last = -1
    for gate_id in gate_ids:
        gate = require(gate_id)
        if gate.order < last:
            raise AssertionError(
                f"gate order violation at {gate_id!r}: order {gate.order} "
                f"follows {last}"
            )
        last = gate.order


def contract_order() -> tuple[str, ...]:
    """Registered contract gates sorted by order (D-284-4 assertion target)."""
    wanted = set(CONTRACT_GATE_ORDER)
    return tuple(
        gate.gate_id
        for gate in sorted(STAGE_GATES, key=lambda item: item.order)
        if gate.gate_id in wanted
    )


def as_list() -> list[dict]:
    return [gate.as_dict() for gate in STAGE_GATES]
