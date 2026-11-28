"""Loss taggers: decide OWNER and REASON for each loss component.

Rupee values come from rules (app/components.py). A tagger never sees a rupee
value and never edits one: TagInput carries the component kind, buyer code,
quantities, dates and redacted remark text only.

Three taggers, run in order by app/tagging.py:
  StructuredTagger  source codes and component kinds -> owner/reason (offline)
  KeywordTagger     regex rules over remark text, incl. Hinglish (offline)
  LLMTagger         provider-agnostic model adapter. DISABLED by default.

The taxonomy (owners, reasons, codes, keyword rules) is in config/taxonomy.yaml
and is a PROPOSAL pending SuperYou's confirmation.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Callable, Protocol

from . import config

UNKNOWN = "unknown"


def _tax() -> dict:
    return config.taxonomy()


def owners() -> list[str]:
    return list(_tax()["owners"])


def reasons() -> list[str]:
    return list(_tax()["reasons"])


@dataclass
class TagInput:
    """What a tagger may see. Deliberately has no rupee field."""
    component_id: str
    kind: str                       # not_supplied | refused | cancelled_expired | residual
    source_code: str | None         # buyer rejection code(s), or close reason for cancelled/expired
    sku: str
    qty_ordered: int
    qty_dispatched: int | None
    qty_rejected: int
    qty_component: int | None
    remark_texts: list[str]         # already redacted
    dates: dict[str, str | None] = field(default_factory=dict)   # batch_expiry, delivery_date, close_date
    buyer_min_shelf_days: int = 60


@dataclass
class TagOutput:
    owner: str
    reason: str
    confidence: float
    evidence: str
    needs_review: bool
    tagger: str = ""
    model_name: str | None = None
    prompt_version: str | None = None


class LossTagger(Protocol):
    name: str

    def tag(self, item: TagInput) -> TagOutput: ...


# ------------------------------------------------------------ structured

class StructuredTagger:
    name = "structured"

    def __init__(self, taxonomy: dict | None = None):
        self.t = taxonomy or _tax()

    def _short_dated(self, item: TagInput) -> bool:
        e, d = item.dates.get("batch_expiry"), item.dates.get("delivery_date")
        if not e or not d:
            return False
        return (date.fromisoformat(e[:10]) - date.fromisoformat(d[:10])).days < item.buyer_min_shelf_days

    def tag(self, item: TagInput) -> TagOutput:
        kd = self.t["kind_defaults"]
        if item.kind == "refused":
            codes = [c for c in (item.source_code or "").split("+") if c]
            hits = [(c, self.t["codes"][c]) for c in codes if c in self.t["codes"]]
            if not hits:
                d = kd["refused_no_code"]
                return TagOutput(d["owner"], d["reason"], d["confidence"], f"rejection code: {item.source_code or 'none'}", True, self.name)
            code, m = hits[0]
            owner = m["owner"]
            evidence = f"rejection code {code}"
            if m.get("short_dated_owner") and self._short_dated(item):
                owner = m["short_dated_owner"]
                evidence += (f"; batch expiry {item.dates['batch_expiry'][:10]} left fewer than "
                             f"{item.buyer_min_shelf_days} days at delivery {item.dates['delivery_date'][:10]}")
            conf = m["confidence"] if len({(x[1]["owner"], x[1]["reason"]) for x in hits}) == 1 else self.t.get("conflict_confidence", 0.6)
            return TagOutput(owner, m["reason"], conf, evidence, False, self.name)
        if item.kind == "cancelled_expired":
            d = kd["cancelled" if item.source_code == "cancelled" else "expired"]
            return TagOutput(d["owner"], d["reason"], d["confidence"], f"line closed as {item.source_code} before dispatch", False, self.name)
        if item.kind == "not_supplied":
            d = kd["not_supplied"]
            return TagOutput(d["owner"], d["reason"], d["confidence"],
                             f"dispatched {item.qty_dispatched} of {item.qty_ordered} ordered", False, self.name)
        d = kd["residual"]
        return TagOutput(d["owner"], d["reason"], d["confidence"], "unexplained residual", True, self.name)


# ------------------------------------------------------------ keyword

class KeywordTagger:
    name = "keyword"

    def __init__(self, taxonomy: dict | None = None):
        t = taxonomy or _tax()
        self.rules = [{**r, "rx": re.compile(r["pattern"], re.I)} for r in t["keywords"]]
        self.neg = re.compile(t["negation"], re.I)
        self.unc = re.compile(t["uncertainty"], re.I)
        self.unc_factor = float(t.get("uncertainty_factor", 0.6))
        self.conflict = float(t.get("conflict_confidence", 0.6))

    def _negated(self, text: str, start: int) -> bool:
        before = re.findall(r"[\w']+", text[:start])[-3:]
        return any(self.neg.fullmatch(w) for w in before)

    def tag(self, item: TagInput) -> TagOutput:
        hits = []
        for text in item.remark_texts:
            for r in self.rules:
                if r.get("kinds") and item.kind not in r["kinds"]:
                    continue
                m = next((m for m in r["rx"].finditer(text) if not self._negated(text, m.start())), None)
                if m:
                    conf = float(r["confidence"]) * (self.unc_factor if self.unc.search(text) else 1.0)
                    hits.append((conf, r, text))
        if not hits:
            return TagOutput(UNKNOWN, UNKNOWN, 0.1, "", True, self.name)
        hits.sort(key=lambda h: -h[0])
        conf, best, text = hits[0]
        causes = {(h[1]["owner"], h[1]["reason"]) for h in hits}
        if len(causes) > 1:
            conf = min(conf, self.conflict)  # remarks name more than one cause
        return TagOutput(best["owner"], best["reason"], round(conf, 3), text, conf < config.tagging()["confidence_threshold"], self.name)


# ------------------------------------------------------------ LLM (disabled)

class LLMDisabledError(RuntimeError):
    pass


class LLMOutputError(ValueError):
    pass


PROMPT = """You tag why value was lost on a B2B purchase-order line for an Indian snacks brand.
You get one loss component: its kind, quantities, dates and delivery remarks (redacted).
Choose exactly one owner and one reason from the allowed lists. "unknown" is allowed.
Quote the evidence VERBATIM from one remark (an exact substring); use "" if no remark supports a tag.
Return only JSON: {"owner": ..., "reason": ..., "confidence": 0..1, "evidence": ...}."""


def output_schema() -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": ["owner", "reason", "confidence", "evidence"],
            "properties": {"owner": {"type": "string", "enum": owners()},
                           "reason": {"type": "string", "enum": reasons()},
                           "confidence": {"type": "number"},
                           "evidence": {"type": "string"}}}


def build_payload(item: TagInput) -> dict:
    """Exactly what would leave the machine: no rupee values, no names."""
    return {"component_kind": item.kind, "buyer_code": item.source_code, "sku": item.sku,
            "quantities": {"ordered": item.qty_ordered, "dispatched": item.qty_dispatched,
                           "rejected": item.qty_rejected, "in_this_component": item.qty_component},
            "dates": item.dates, "buyer_min_shelf_days": item.buyer_min_shelf_days,
            "remarks": item.remark_texts, "allowed_owners": owners(), "allowed_reasons": reasons()}


def parse_and_validate(raw: str, item: TagInput) -> TagOutput:
    """Strict JSON check against the schema; evidence must be a verbatim
    substring of a remark that was sent, otherwise the tag goes to review."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise LLMOutputError(f"not JSON: {e}") from e
    if not isinstance(data, dict) or set(data) != {"owner", "reason", "confidence", "evidence"}:
        raise LLMOutputError(f"wrong keys: {sorted(data) if isinstance(data, dict) else type(data).__name__}")
    if data["owner"] not in owners() or data["reason"] not in reasons():
        raise LLMOutputError(f"owner/reason outside taxonomy: {data['owner']!r} / {data['reason']!r}")
    conf = data["confidence"]
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1:
        raise LLMOutputError(f"confidence must be a number from 0 to 1, got {conf!r}")
    ev = data["evidence"]
    if not isinstance(ev, str):
        raise LLMOutputError("evidence must be a string")
    verbatim = bool(ev) and any(ev in t for t in item.remark_texts)
    tagged = data["owner"] != UNKNOWN or data["reason"] != UNKNOWN
    needs_review = (tagged and not verbatim) or float(conf) < config.tagging()["confidence_threshold"]
    return TagOutput(data["owner"], data["reason"], float(conf), ev, needs_review, "llm")


class LLMClient(Protocol):
    model: str

    def complete(self, system: str, user: str, schema: dict) -> str: ...


class AnthropicClient:
    """Shipped provider. Uses the official `anthropic` SDK, imported only when
    the LLM tagger is actually enabled (pip install anthropic)."""

    def __init__(self, model: str, api_key: str):
        import anthropic  # noqa: PLC0415  (optional dependency, imported lazily)
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key)

    def complete(self, system: str, user: str, schema: dict) -> str:
        resp = self._client.beta.messages.create(
            model=self.model, max_tokens=1024, system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise LLMOutputError("model declined the request")
        return "".join(b.text for b in resp.content if b.type == "text")


class MockLLMClient:
    """Offline stand-in used to build and test the LLM path without an API key.
    It is NOT a model: it quotes the first remark and answers "unknown" with
    low confidence, so its tags always go to review. Its accuracy means nothing."""

    def __init__(self, model: str = "mock", api_key: str | None = None):
        self.model = "mock (not a model)"
        self.calls: list[dict] = []

    def complete(self, system: str, user: str, schema: dict) -> str:
        payload = json.loads(user)
        self.calls.append(payload)
        remarks = payload.get("remarks") or []
        return json.dumps({"owner": UNKNOWN, "reason": UNKNOWN, "confidence": 0.3, "evidence": remarks[0] if remarks else ""})


PROVIDERS: dict[str, Callable[[str, str], LLMClient]] = {"anthropic": AnthropicClient, "mock": MockLLMClient}
KEYLESS_PROVIDERS = {"mock"}   # never leave the machine
ENV_FLAG = "SUPERYOU_LLM_TAGGER"            # "1" turns the LLM tagger on (alternative to settings.yaml)
NDA_ENV = "SUPERYOU_NDA_CLEARED_FOR_LLM"    # must be "yes" before REAL remarks may be sent


def env_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "").strip().lower() in ("1", "true", "yes")


class LLMTagger:
    name = "llm"

    def __init__(self, allow_external: bool = False, dry_run: bool = False, client: LLMClient | None = None,
                 out: Callable[[str], None] = print, settings: dict | None = None, dataset_kind: str = "synthetic"):
        s = settings or config.tagging()
        self.dry_run, self.out = dry_run, out
        self.model = s["llm_model"]
        self.prompt_version = s["prompt_version"]
        self.client = client
        if dry_run:
            return  # prints payloads only; never connects (allowed on real data so SuperYou can inspect it)
        provider_name = s.get("llm_provider", "anthropic")
        problems = []
        if not (s.get("llm_enabled") or env_enabled()):
            problems.append(f"neither settings.yaml tagging.llm_enabled nor the {ENV_FLAG}=1 environment flag is set")
        key = os.environ.get(s["llm_api_key_env"])
        if not key and provider_name not in KEYLESS_PROVIDERS and client is None:
            problems.append(f"environment variable {s['llm_api_key_env']} is not set")
        if not allow_external:
            problems.append("--allow-external was not given")
        if dataset_kind != "synthetic" and os.environ.get(NDA_ENV, "").strip().lower() != "yes":
            problems.append(f"the loaded data is REAL and {NDA_ENV}=yes is not set (confirm NDA clearance first)")
        if problems:
            raise LLMDisabledError("LLM tagger is disabled: " + "; ".join(problems)
                                   + ". No data was sent. Confirm what the NDA allows before enabling.")
        if self.client is None:
            provider = PROVIDERS.get(s["llm_provider"])
            if provider is None:
                raise LLMDisabledError(f"unknown llm_provider {s['llm_provider']!r}; known: {sorted(PROVIDERS)}")
            self.client = provider(self.model, key)
        self.model = getattr(self.client, "model", self.model)

    def tag(self, item: TagInput) -> TagOutput:
        payload = build_payload(item)
        user = json.dumps(payload, ensure_ascii=False, indent=2)
        if self.dry_run:
            self.out(f"--- WOULD SEND for {item.component_id} (model {self.model}, prompt {self.prompt_version}) ---\n{user}")
            return TagOutput(UNKNOWN, UNKNOWN, 0.0, "", True, "llm-dry-run", self.model, self.prompt_version)
        out = parse_and_validate(self.client.complete(PROMPT, user, output_schema()), item)
        out.model_name, out.prompt_version = self.model, self.prompt_version
        return out


def as_dict(t: TagOutput) -> dict:
    return asdict(t)
