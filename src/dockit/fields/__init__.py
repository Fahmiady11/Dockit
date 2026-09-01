"""Resolve a schema against a docpack, deterministically where possible."""

from ..errors import DockitError
from ..tokens import est_tokens
from . import coerce, slices, strategies
from .schema import validate

DEFAULT_THRESHOLD = 0.6


def resolve(pack, schema: dict, *, threshold: float = DEFAULT_THRESHOLD) -> dict:
    validate(schema)
    ctx = strategies.Context(pack)
    resolved, unresolved = {}, []

    for name, spec in schema["fields"].items():
        hit = None
        for strategy in spec["strategies"]:
            outcome = strategies.apply(strategy, ctx)
            if outcome is None:
                continue
            raw, confidence, page = outcome
            if confidence < threshold:
                continue
            try:
                value = coerce.to_type(raw, spec["type"])
            except DockitError:
                continue
            kind = next(k for k in strategy if k in strategies.KINDS)
            hit = {"value": value, "confidence": round(confidence, 3),
                   "source": {"page": page, "strategy": kind,
                              "bbox": strategy.get("bbox")}}
            break
        if hit:
            resolved[name] = hit
        else:
            unresolved.append(name)

    written = slices.write_slices(pack, schema, unresolved, ctx)
    cost = sum(est_tokens((pack.root / "slices" / f"{name}.md").read_text(
        encoding="utf-8")) for name in unresolved)
    return {"resolved": resolved, "unresolved": unresolved, "slices": written,
            "stats": {"resolved": len(resolved), "unresolved": len(unresolved),
                      "est_tokens_to_finish": cost}}
