"""BriefReady Stage 6 evaluation harness.

Compares three modes on the frozen 40-request + 15-follow-up synthetic dataset:
  1. rules_only            — deterministic rules fallback + 14-row evidence gate
  2. briefready_live       — configured OpenRouter LLM adapter + 14-row evidence gate
  3. plain_prompt_baseline — same OpenRouter model directly labeling CONFIRMED/UNCLEAR (no gate)

Never prints or stores API keys or secrets.
"""

from __future__ import annotations

import asyncio
import json
import math
import statistics
import time
from pathlib import Path
from typing import Any

import httpx

from briefready.adapters.llm import LLMAdapter
from briefready.config import get_settings
from briefready.domain import (
    evaluate_claims,
    extract_rules_claims,
    normalize_text,
    split_clauses,
)
from briefready.domain.matcher import LockedItemRef, classify_change
from briefready.domain.models import Polarity, Status
from briefready.domain.normalizer import normalize_for_match

ROOT = Path(__file__).resolve().parent
DATASET_PATH = ROOT / "dataset.json"
RESULTS_PATH = ROOT / "results.json"


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(ordered[int(k)], 2)
    return round(ordered[f] * (c - k) + ordered[c] * (k - f), 2)


def _score_items(
    req: dict[str, Any],
    items: list[dict[str, Any]],
) -> tuple[int, int, int, list[str]]:
    """Return (expected_hits, expected_total, wrong_confirmed, notes)."""
    notes: list[str] = []
    confirmed = [it for it in items if str(it.get("status", "")).upper() == "CONFIRMED"]

    hits = 0
    expected = req.get("must_confirm", [])
    for exp in expected:
        eq = normalize_for_match(str(exp["quote"]))
        ep = str(exp["polarity"]).upper()
        matched = any(
            eq in normalize_for_match(str(it.get("quote", "")))
            and str(it.get("polarity", "INCLUDE")).upper() == ep
            for it in confirmed
        )
        if matched:
            hits += 1
        else:
            notes.append(f"missed confirmed {ep}:{exp['quote']!r}")

    wrong = 0
    for forbidden in req.get("must_not_confirm", []):
        fq = normalize_for_match(str(forbidden))
        bad = [it for it in confirmed if fq in normalize_for_match(str(it.get("quote", "")))]
        if bad:
            wrong += len(bad)
            notes.append(f"wrongly confirmed {forbidden!r}")

    # Also count confirming an explicitly expected EXCLUDE item as INCLUDE
    for exp in expected:
        if str(exp["polarity"]).upper() == "EXCLUDE":
            eq = normalize_for_match(str(exp["quote"]))
            flipped = [
                it
                for it in confirmed
                if eq in normalize_for_match(str(it.get("quote", "")))
                and str(it.get("polarity", "INCLUDE")).upper() == "INCLUDE"
            ]
            if flipped:
                wrong += len(flipped)
                notes.append(f"confirmed excluded {exp['quote']!r} as INCLUDE")

    return hits, len(expected), wrong, notes


async def _call_plain_baseline(
    client: httpx.AsyncClient,
    *,
    api_key: str,
    model_id: str,
    text: str,
    timeout_s: float,
) -> tuple[list[dict[str, Any]], bool]:
    prompt = (
        "Read the client message and list every project requirement or detail as JSON: "
        '{"items":[{"quote":"exact substring","polarity":"INCLUDE|EXCLUDE",'
        '"status":"CONFIRMED|UNCLEAR"}]}. Return ONLY valid JSON.'
    )
    body = {
        "model": model_id,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": text},
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    try:
        resp = await asyncio.wait_for(
            client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=body,
            ),
            timeout=timeout_s,
        )
        if resp.status_code != 200:
            return [], True
        content = str(resp.json()["choices"][0]["message"]["content"]).strip()
        if content.startswith("```"):
            lines = content.splitlines()
            if len(lines) >= 2 and lines[-1].strip() == "```":
                content = "\n".join(lines[1:-1]).strip()
        parsed = json.loads(content)
        raw_items = parsed.get("items", [])
        if not isinstance(raw_items, list):
            return [], True
        return [x for x in raw_items if isinstance(x, dict)], False
    except Exception:
        return [], True


async def main() -> None:
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    requests: list[dict[str, Any]] = dataset["requests"]
    followups: list[dict[str, Any]] = dataset["followups"]

    settings = get_settings()
    adapter = LLMAdapter(settings)
    has_live_key = bool(settings.openrouter_api_key)
    model_id = settings.openrouter_model
    timeout_s = settings.llm_total_timeout_seconds

    print(f"Dataset: {len(requests)} requests, {len(followups)} follow-ups")
    print(f"Configured model: {model_id} (key present: {has_live_key}, timeout: {timeout_s}s)")

    # 1. Rules-only + 14-row gate
    rules_hits = rules_total = rules_wrong = 0
    rules_lat: list[float] = []
    rules_failures: list[dict[str, Any]] = []
    for req in requests:
        t0 = time.perf_counter()
        norm = normalize_text(req["text"])
        split = split_clauses(norm)
        claims = extract_rules_claims(split.clauses)
        gated, _ = evaluate_claims(split.clauses, claims)
        dt = (time.perf_counter() - t0) * 1000.0
        rules_lat.append(dt)
        items = [
            {"quote": g.quote, "polarity": g.polarity.value, "status": g.status.value}
            for g in gated
        ]
        h, tot, w, notes = _score_items(req, items)
        rules_hits += h
        rules_total += tot
        rules_wrong += w
        if notes:
            rules_failures.append({"id": req["id"], "notes": notes})

    rules_summary = {
        "mode": "rules_only",
        "requests": len(requests),
        "requirement_recall_pct": round((rules_hits / rules_total) * 100, 1)
        if rules_total
        else 0.0,
        "hits": rules_hits,
        "expected_total": rules_total,
        "wrong_confirmed": rules_wrong,
        "p50_ms": round(statistics.median(rules_lat), 2),
        "p95_ms": _percentile(rules_lat, 0.95),
        "failures": rules_failures,
    }
    print(
        f"[rules_only] recall={rules_summary['requirement_recall_pct']}% "
        f"({rules_hits}/{rules_total}), wrong_confirmed={rules_wrong}, "
        f"p95={rules_summary['p95_ms']}ms"
    )

    # 2. Follow-up matcher (15 synthetic follow-ups)
    fu_ok = 0
    fu_failures: list[dict[str, Any]] = []
    for fu in followups:
        locked = [
            LockedItemRef(
                id=str(x["id"]),
                slot=str(x["slot"]),
                polarity=Polarity(str(x["polarity"])),
                quote=str(x["quote"]),
            )
            for x in fu["locked"]
        ]
        prop = classify_change(
            slot=str(fu["claim"]["slot"]),
            polarity=Polarity(str(fu["claim"]["polarity"])),
            quote=str(fu["claim"]["quote"]),
            locked_items=locked,
        )
        ok = prop.outcome.value == fu["expected_outcome"]
        if ok and "expected_locked_id" in fu:
            ok = prop.locked_item_id == fu["expected_locked_id"]
        if ok:
            fu_ok += 1
        else:
            fu_failures.append(
                {
                    "id": fu["id"],
                    "expected": fu["expected_outcome"],
                    "got": prop.outcome.value,
                    "expected_locked_id": fu.get("expected_locked_id"),
                    "got_locked_id": prop.locked_item_id,
                }
            )
    followup_summary = {
        "total": len(followups),
        "correct": fu_ok,
        "accuracy_pct": round((fu_ok / len(followups)) * 100, 1) if followups else 0.0,
        "failures": fu_failures,
    }
    print(f"[followups] accuracy={followup_summary['accuracy_pct']}% ({fu_ok}/{len(followups)})")

    # 3. Live BriefReady (LLM + Gate) & Plain-prompt baseline
    live_summary: dict[str, Any] = {"skipped": True}
    baseline_summary: dict[str, Any] = {"skipped": True}

    if has_live_key:
        # Force prototype mode for the live adapter instance regardless of .env AI_MODE
        live_settings = settings.model_copy(update={"ai_mode": "prototype"})
        live_adapter = LLMAdapter(live_settings)

        live_hits = live_total = live_wrong = live_fallbacks = 0
        live_lat: list[float] = []
        live_failures: list[dict[str, Any]] = []

        base_hits = base_total = base_wrong = base_errors = 0
        base_lat: list[float] = []
        base_failures: list[dict[str, Any]] = []

        async with httpx.AsyncClient(timeout=timeout_s) as http_client:
            for idx, req in enumerate(requests, start=1):
                norm = normalize_text(req["text"])
                split = split_clauses(norm)

                # BriefReady Live + Gate
                t0 = time.perf_counter()
                proposal = await live_adapter.extract_claims(split.clauses)
                gated, _ = evaluate_claims(split.clauses, proposal.claims)
                dt_live = (time.perf_counter() - t0) * 1000.0
                live_lat.append(dt_live)
                if proposal.mode == "rules":
                    live_fallbacks += 1
                l_items = [
                    {"quote": g.quote, "polarity": g.polarity.value, "status": g.status.value}
                    for g in gated
                    if g.status in {Status.CONFIRMED, Status.UNCLEAR}
                ]
                lh, lt, lw, lnotes = _score_items(req, l_items)
                live_hits += lh
                live_total += lt
                live_wrong += lw
                if lnotes:
                    live_failures.append({"id": req["id"], "mode": proposal.mode, "notes": lnotes})

                # Plain-prompt baseline (no deterministic gate)
                t1 = time.perf_counter()
                b_raw, b_err = await _call_plain_baseline(
                    http_client,
                    api_key=settings.openrouter_api_key,
                    model_id=model_id,
                    text=req["text"],
                    timeout_s=timeout_s,
                )
                dt_base = (time.perf_counter() - t1) * 1000.0
                base_lat.append(dt_base)
                if b_err:
                    base_errors += 1
                bh, bt, bw, bnotes = _score_items(req, b_raw)
                base_hits += bh
                base_total += bt
                base_wrong += bw
                if bnotes or b_err:
                    base_failures.append({"id": req["id"], "error": b_err, "notes": bnotes})

                print(
                    f"  [{idx:02d}/{len(requests)}] {req['id']} "
                    f"live={proposal.mode}({dt_live:.0f}ms,w={lw}) "
                    f"base={'err' if b_err else 'ok'}({dt_base:.0f}ms,w={bw})",
                    flush=True,
                )

        live_summary = {
            "mode": "briefready_live",
            "model_id": model_id,
            "requests": len(requests),
            "requirement_recall_pct": round((live_hits / live_total) * 100, 1)
            if live_total
            else 0.0,
            "hits": live_hits,
            "expected_total": live_total,
            "wrong_confirmed": live_wrong,
            "fallbacks_to_rules": live_fallbacks,
            "p50_ms": round(statistics.median(live_lat), 2),
            "p95_ms": _percentile(live_lat, 0.95),
            "failures": live_failures,
        }
        baseline_summary = {
            "mode": "plain_prompt_baseline",
            "model_id": model_id,
            "requests": len(requests),
            "requirement_recall_pct": round((base_hits / base_total) * 100, 1)
            if base_total
            else 0.0,
            "hits": base_hits,
            "expected_total": base_total,
            "wrong_confirmed": base_wrong,
            "errors_or_timeouts": base_errors,
            "p50_ms": round(statistics.median(base_lat), 2),
            "p95_ms": _percentile(base_lat, 0.95),
            "failures": base_failures,
        }

    results = {
        "dataset_version": dataset["version"],
        "rules_only": rules_summary,
        "followups": followup_summary,
        "briefready_live": live_summary,
        "plain_prompt_baseline": baseline_summary,
    }
    RESULTS_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved results to {RESULTS_PATH}")
    _ = adapter


if __name__ == "__main__":
    asyncio.run(main())
