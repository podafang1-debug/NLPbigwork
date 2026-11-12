#!/usr/bin/env python3
"""Build a reproducible article-level candidate pool and blinded annotation batches."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SEED_DEFAULT = 20261023
STRATUM_WEIGHTS = {
    "pre_signal": 0.30,
    "measure_report": 0.40,
    "relief_or_context": 0.15,
    "cameo_noise": 0.15,
}
TRACKING_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src"}
TRACKING_PREFIXES = ("utm_",)

LEXICONS = {
    "measure": re.compile(
        r"\b(?:sanction\w*|embargo\w*|boycott\w*|export control\w*|entity list\w*|"
        r"trade restriction\w*|asset freeze\w*|tariff\w*|import restriction\w*|"
        r"investment restriction\w*|financial restriction\w*|trade ban\w*)\b|"
        r"出口管制|制裁|禁运|抵制|关税|实体清单|资产冻结|贸易限制",
        re.IGNORECASE,
    ),
    "threat": re.compile(
        r"\b(?:threaten\w*|threat\w*|warn\w*|warning\w*|vow\w*|pledge\w*|"
        r"retaliat\w*|countermeasure\w*)\b|威胁|反制", re.IGNORECASE
    ),
    "proposal": re.compile(
        r"\b(?:consider\w*|weigh\w*|propos\w*|draft\w*|plan\w*|bill|legislation|"
        r"review\w*|investigat\w*|probe\w*|consultation|lawmakers?\s+(?:will|to))\b|"
        r"考虑|提议|草案|审议|调查|法案", re.IGNORECASE
    ),
    "implementation": re.compile(
        r"\b(?:impos\w*|enact\w*|implement\w*|announc\w*|designat\w*|restrict\w*|"
        r"prohibit\w*|proceed\w*|take effect|entered? into force|added? to (?:the )?list)\b|"
        r"实施|宣布|生效|列入名单|限制", re.IGNORECASE
    ),
    "relief": re.compile(
        r"\b(?:lift\w*|eas\w*|waiv\w*|exempt\w*|suspend\w*|revok\w*|rescind\w*|"
        r"withdraw\w*|delay\w*|postpon\w*)\b|豁免|解除|暂停|撤销|延期", re.IGNORECASE
    ),
    "investigation": re.compile(
        r"\b(?:investigat\w*|probe\w*|inquiry|inquiries|anti-dumping|antidumping|"
        r"countervailing|safeguard\w*)\b|调查|反倾销|反补贴", re.IGNORECASE
    ),
    "denial_or_conditional": re.compile(
        r"\b(?:not|never|no plan|den(?:y|ies|ied)|would not|will not|unless|if (?:the|a))\b|"
        r"否认|不会|如果|除非", re.IGNORECASE
    ),
}

GENERIC_TITLE = re.compile(
    r"^(?:home|latest news|breaking news|news|international|world news|"
    r"outlook india.*|daily herald|bnn bloomberg.*|the latest.*)$", re.IGNORECASE
)


def read_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc


def canonical_url(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw if "://" in raw else "https://" + raw)
        host = (parts.hostname or "").lower()
        if not host:
            return raw.lower()
        if host.startswith("www."):
            host = host[4:]
        port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
        path = re.sub(r"/{2,}", "/", parts.path or "/").rstrip("/") or "/"
        kept = []
        for key, val in parse_qsl(parts.query, keep_blank_values=True):
            lower = key.lower()
            if lower in TRACKING_KEYS or any(lower.startswith(prefix) for prefix in TRACKING_PREFIXES):
                continue
            kept.append((key, val))
        query = urlencode(sorted(kept))
        return urlunsplit(("https", host + port, path, query, ""))
    except ValueError:
        return raw.lower()


def normalized_body(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def stable_tie(seed: int, *values: str) -> str:
    return sha256(str(seed) + "|" + "|".join(values))


def parse_iso_day(value):
    if not value:
        return None
    value = str(value).strip()
    if len(value) >= 8 and value[:8].isdigit() and (len(value) == 8 or value[8] in "T "):
        try:
            return datetime.strptime(value[:8], "%Y%m%d").date()
        except ValueError:
            pass
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def merge_event_record(dst: dict, e: dict):
    code = str((e.get("cameo") or {}).get("code") or "")
    base = str((e.get("cameo") or {}).get("base_code") or code[:3])
    directed = str((e.get("dyad") or {}).get("directed") or "")
    dst["event_ids"].add(str(e.get("event_id") or ""))
    if code:
        dst["cameo_codes"].add(code)
    if base:
        dst["cameo_base_codes"].add(base)
    if directed:
        dst["directed_pairs"].add(directed)
    if e.get("dyad", {}).get("pair"):
        dst["country_pairs"].add(str(e["dyad"]["pair"]))
    if e.get("dyad", {}).get("is_self_dyad") is True:
        dst["has_self_dyad"] = True
    if e.get("dyad", {}).get("is_self_dyad") is False:
        dst["has_nonself_dyad"] = True
    if e.get("event_date"):
        dst["event_dates"].add(str(e["event_date"]))
    first_seen = str((e.get("provenance") or {}).get("source_file_ts") or "")
    if first_seen:
        dst["first_seen_timestamps"].add(first_seen)
    for side in ("actor1", "actor2"):
        actor = e.get(side) or {}
        iso3 = actor.get("iso3")
        if iso3:
            dst["actor_countries"].add(str(iso3))
    if e.get("salience", {}).get("num_articles") is not None:
        try:
            dst["num_articles_max"] = max(dst.get("num_articles_max", 0), int(e["salience"]["num_articles"]))
        except (TypeError, ValueError):
            pass


def event_bucket():
    return {
        "event_ids": set(), "cameo_codes": set(), "cameo_base_codes": set(),
        "directed_pairs": set(), "country_pairs": set(), "event_dates": set(),
        "first_seen_timestamps": set(), "actor_countries": set(),
        "has_self_dyad": False, "has_nonself_dyad": False,
    }


def score_and_flag(doc: dict):
    title = doc["title"] or ""
    text = doc["text"] or ""
    combined = title + "\n" + text
    flags = {name: bool(pattern.search(combined)) for name, pattern in LEXICONS.items()}
    codes = set(doc["cameo_base_codes"])
    explicit_measure = flags["measure"]
    preparatory = bool(flags["threat"] or flags["proposal"] or flags["investigation"])
    relief = flags["relief"]
    if preparatory and (explicit_measure or codes.intersection({"161", "162", "163"})):
        stratum = "pre_signal"
    elif relief:
        stratum = "relief_or_context"
    elif explicit_measure:
        stratum = "measure_report"
    else:
        stratum = "cameo_noise"

    score = 0
    score += 5 if explicit_measure else 0
    score += 3 if preparatory else 0
    score += 2 if flags["implementation"] else 0
    score += 2 if relief else 0
    score += min(3, int(doc.get("kw_hits") or 0))
    score += 2 if doc.get("relevance") == "high" else 1 if doc.get("relevance") == "medium" else 0
    score += 2 if doc.get("has_nonself_dyad") else 0
    score += 1 if doc.get("has_163") else 0
    if not title or GENERIC_TITLE.fullmatch(title.strip()):
        score -= 2
        doc["quality_flags"].append("generic_or_missing_title")
    if doc.get("has_self_dyad") and not doc.get("has_nonself_dyad"):
        doc["quality_flags"].append("upstream_self_dyad_only_review_direction")
    pub = parse_iso_day(doc.get("article_date"))
    observed = parse_iso_day(doc.get("first_seen_at"))
    if pub and observed and (pub - observed).days > 2:
        doc["quality_flags"].append("article_date_later_than_first_seen_review_version")
    if pub and observed and (observed - pub).days > 60:
        doc["quality_flags"].append("article_date_far_before_first_seen_review_context")
    if len(text) > 0 and re.search(r"(?i)(sign up here|subscribe now|related stories|latest news)", text[:1200]):
        doc["quality_flags"].append("possible_boilerplate_review")
    doc["lexical_flags"] = flags
    doc["candidate_stratum"] = stratum
    doc["priority_score"] = score


def allocate_quotas(total: int, capacities: dict[str, int], weights: dict[str, float]) -> dict[str, int]:
    """Proportional largest-remainder allocation with capacity redistribution."""
    if total < 0 or total > sum(capacities.values()):
        raise ValueError("Requested sample exceeds available records")
    allocation = {key: 0 for key in capacities}
    remaining = total
    active = {k for k, cap in capacities.items() if cap > 0 and weights.get(k, 0) > 0}
    while remaining and active:
        weight_sum = sum(weights[k] for k in active)
        ideals = {k: remaining * weights[k] / weight_sum for k in active}
        base = {k: min(capacities[k] - allocation[k], math.floor(ideals[k])) for k in active}
        placed = sum(base.values())
        for k, n in base.items():
            allocation[k] += n
        remaining -= placed
        active = {k for k in active if allocation[k] < capacities[k]}
        if not remaining or not active:
            break
        # Give leftover units to the largest fractional remainders; repeat if a
        # small stratum has saturated and its quota must be redistributed.
        ranked = sorted(active, key=lambda k: (-(ideals.get(k, 0) % 1), k))
        if placed == 0:
            for k in ranked:
                if not remaining:
                    break
                allocation[k] += 1
                remaining -= 1
            active = {k for k in active if allocation[k] < capacities[k]}
    if remaining:
        raise ValueError(f"Could not allocate {remaining} sample slots")
    return allocation


def stratified_select(records: list[dict], count: int, group_key, seed: int) -> tuple[list[dict], dict]:
    groups = defaultdict(list)
    for record in records:
        groups[group_key(record)].append(record)
    capacities = {str(k): len(v) for k, v in groups.items()}
    allocation = allocate_quotas(count, capacities, {k: float(v) for k, v in capacities.items()})
    chosen = []
    for key, group in groups.items():
        ranked = sorted(group, key=lambda x: stable_tie(seed, x["doc_id"]))
        chosen.extend(ranked[:allocation[str(key)]])
    chosen.sort(key=lambda x: stable_tie(seed, "order", x["doc_id"]))
    return chosen, allocation


def source_event_map(event_path: Path):
    events_by_key = defaultdict(event_bucket)
    event_urls = defaultdict(event_bucket)
    for event in read_jsonl(event_path):
        article = event.get("article") or {}
        url_key = str(article.get("url_key") or "")
        normalized = canonical_url(article.get("url") or "")
        if url_key:
            merge_event_record(events_by_key[url_key], event)
        if normalized:
            merge_event_record(event_urls[normalized], event)
    return events_by_key, event_urls


def merge_metadata(rows: list[dict], events_by_key, events_by_url, *, allow_partial=False):
    rows = sorted(rows, key=lambda a: (
        a.get("text_quality") != "full", -(len(a.get("text") or "")),
        -(int(a.get("kw_hits") or 0)), not bool((a.get("title") or "").strip()),
        str(a.get("url") or ""),
    ))
    best = rows[0]
    body = best.get("text") or ""
    if (best.get("text_quality") != "full" and not allow_partial) or not body.strip():
        return None
    merged_event = event_bucket()
    aliases, url_keys, titles = set(), set(), set()
    for row in rows:
        key = str(row.get("url_key") or "")
        normalized = canonical_url(row.get("url") or "")
        if key:
            url_keys.add(key)
            if key in events_by_key:
                for eid in events_by_key[key]["event_ids"]:
                    merged_event["event_ids"].add(eid)
                for field in ("cameo_codes", "cameo_base_codes", "directed_pairs", "country_pairs", "event_dates", "first_seen_timestamps", "actor_countries"):
                    merged_event[field].update(events_by_key[key][field])
                merged_event["has_self_dyad"] |= events_by_key[key]["has_self_dyad"]
                merged_event["has_nonself_dyad"] |= events_by_key[key]["has_nonself_dyad"]
        if normalized:
            aliases.add(normalized)
            if normalized in events_by_url:
                for field in ("event_ids", "cameo_codes", "cameo_base_codes", "directed_pairs", "country_pairs", "event_dates", "first_seen_timestamps", "actor_countries"):
                    merged_event[field].update(events_by_url[normalized][field])
                merged_event["has_self_dyad"] |= events_by_url[normalized]["has_self_dyad"]
                merged_event["has_nonself_dyad"] |= events_by_url[normalized]["has_nonself_dyad"]
        if row.get("title"):
            titles.add(str(row["title"]))
    first_seen = min(merged_event["first_seen_timestamps"]) if merged_event["first_seen_timestamps"] else ""
    date_key = str(best.get("date") or "")[:10]
    article_day = parse_iso_day(date_key)
    first_seen_day_parsed = parse_iso_day(first_seen)
    split_day = article_day or first_seen_day_parsed
    first_seen_day = first_seen[:8]
    if first_seen_day and len(first_seen_day) == 8:
        try:
            first_seen = datetime.strptime(first_seen_day, "%Y%m%d").strftime("%Y-%m-%d") + "T" + first_seen[8:]
        except ValueError:
            pass
    doc_id = sha256(min(aliases) if aliases else normalized_body(body))
    normalized_text = normalized_body(body)
    doc = {
        "doc_id": doc_id,
        "url": str(best.get("url") or ""),
        "canonical_url": min(aliases) if aliases else "",
        "url_aliases": sorted(aliases),
        "source_url_keys": sorted(url_keys),
        "title": str(best.get("title") or ""),
        "article_date": article_day.isoformat() if article_day else (date_key or None),
        "article_year": str(split_day.year) if split_day else "unknown",
        "time_basis": "article_publication_date" if article_day else ("first_seen_fallback" if first_seen_day_parsed else "unknown"),
        "first_seen_at": first_seen or None,
        "first_seen_year": (first_seen or "")[:4] or None,
        "language": str(best.get("lang") or "unknown"),
        "text_quality": str(best.get("text_quality") or ""),
        "char_count": len(body),
        "keyword_hits": max((int(r.get("kw_hits") or 0) for r in rows), default=0),
        "keyword_matches": sorted({token.strip() for r in rows for token in str(r.get("kw_matched") or "").split("|") if token.strip()}),
        "upstream_relevance": max((str(r.get("relevance") or "low") for r in rows), key=lambda v: {"high": 2, "medium": 1, "low": 0}.get(v, -1)),
        "event_ids": sorted(x for x in merged_event["event_ids"] if x),
        "cameo_codes": sorted(merged_event["cameo_codes"]),
        "cameo_base_codes": sorted(merged_event["cameo_base_codes"]),
        "directed_pairs": sorted(merged_event["directed_pairs"]),
        "country_pairs": sorted(merged_event["country_pairs"]),
        "event_dates": sorted(merged_event["event_dates"]),
        "actor_countries": sorted(merged_event["actor_countries"]),
        "has_self_dyad": merged_event["has_self_dyad"],
        "has_nonself_dyad": merged_event["has_nonself_dyad"],
        "has_163": "163" in merged_event["cameo_base_codes"],
        "source_titles": sorted(titles),
        "text_sha256": sha256(normalized_text),
        "quality_flags": [],
        "text": body,
    }
    return doc


def load_documents(data_dir: Path):
    articles_path = data_dir / "sanction_articles.jsonl"
    events_path = data_dir / "sanction_event_article.jsonl"
    if not articles_path.is_file() or not events_path.is_file():
        raise FileNotFoundError(f"Expected sanction_articles.jsonl and sanction_event_article.jsonl in {data_dir}")
    events_by_key, events_by_url = source_event_map(events_path)
    rows_by_url = defaultdict(list)
    total_rows = 0
    quality_counts = Counter()
    quality_rows = []
    for row in read_jsonl(articles_path):
        total_rows += 1
        quality_counts[str(row.get("text_quality") or "missing")] += 1
        normalized = canonical_url(row.get("url") or "")
        event_keys = [str(row.get("url_key") or ""), normalized]
        linked = event_bucket()
        for event_key in event_keys:
            if not event_key:
                continue
            mapping = events_by_key if event_key in events_by_key else events_by_url
            if event_key in mapping:
                for field in ("event_ids", "cameo_codes", "cameo_base_codes", "directed_pairs", "country_pairs", "event_dates", "first_seen_timestamps"):
                    linked[field].update(mapping[event_key][field])
        first_seen = min(linked["first_seen_timestamps"]) if linked["first_seen_timestamps"] else ""
        publication = parse_iso_day(row.get("date"))
        observed = parse_iso_day(first_seen)
        review_flags = []
        if row.get("text_quality") != "full":
            review_flags.append("not_full_text_quality")
        if not normalized:
            review_flags.append("missing_url")
        if publication and observed and (publication - observed).days > 2:
            review_flags.append("article_date_later_than_first_seen_review_version")
        title = str(row.get("title") or "")
        if not title or GENERIC_TITLE.fullmatch(title.strip()):
            review_flags.append("generic_or_missing_title")
        if row.get("text") and re.search(r"(?i)(sign up here|subscribe now|related stories|latest news)", str(row.get("text"))[:1200]):
            review_flags.append("possible_boilerplate_review")
        quality_rows.append({
            "url": str(row.get("url") or ""),
            "url_key": str(row.get("url_key") or ""),
            "title": title,
            "article_date": str(row.get("date") or ""),
            "first_seen_at": first_seen,
            "domain": str(row.get("domain") or ""),
            "language": str(row.get("lang") or "unknown"),
            "text_quality": str(row.get("text_quality") or "missing"),
            "fetch_status": str(row.get("fetch_status") or ""),
            "char_count": int(row.get("char_count") or 0),
            "keyword_hits": int(row.get("kw_hits") or 0),
            "upstream_relevance": str(row.get("relevance") or "low"),
            "linked_event_count": len(linked["event_ids"]),
            "linked_cameo_codes": "|".join(sorted(linked["cameo_codes"])),
            "linked_directions": "|".join(sorted(linked["directed_pairs"])),
            "review_flags": "|".join(review_flags),
        })
        key = canonical_url(row.get("url") or "")
        if not key:
            # Do not collapse distinct empty URLs into one document.
            key = "missing-url:" + sha256(str(row.get("title") or "") + "|" + str(row.get("url_key") or ""))
        rows_by_url[key].append(row)
    url_documents = []
    for rows in rows_by_url.values():
        doc = merge_metadata(rows, events_by_key, events_by_url)
        if doc:
            url_documents.append(doc)

    # Collapse exactly repeated full text while preserving every URL and GDELT
    # association as aliases/metadata on the representative article.
    by_text = defaultdict(list)
    for doc in url_documents:
        by_text[doc["text_sha256"]].append(doc)
    documents = []
    exact_groups = 0
    for digest, group in by_text.items():
        if len(group) > 1:
            exact_groups += 1
        group.sort(key=lambda d: (
            -d["keyword_hits"], d["upstream_relevance"] != "high",
            not bool(d["title"]), d["doc_id"],
        ))
        rep = group[0]
        if len(group) > 1:
            rep = dict(rep)
            rep["exact_duplicate_count"] = len(group) - 1
            rep["url_aliases"] = sorted({u for item in group for u in item["url_aliases"]})
            rep["source_url_keys"] = sorted({u for item in group for u in item["source_url_keys"]})
            for field in ("event_ids", "cameo_codes", "cameo_base_codes", "directed_pairs", "country_pairs", "event_dates", "actor_countries", "source_titles"):
                rep[field] = sorted({x for item in group for x in item[field]})
            rep["has_self_dyad"] = any(x["has_self_dyad"] for x in group)
            rep["has_nonself_dyad"] = any(x["has_nonself_dyad"] for x in group)
            rep["has_163"] = any(x["has_163"] for x in group)
            seen = sorted(x["first_seen_at"] for x in group if x.get("first_seen_at"))
            if seen:
                rep["first_seen_at"] = seen[0]
                rep["first_seen_year"] = seen[0][:4]
            rep["keyword_hits"] = max(x["keyword_hits"] for x in group)
        else:
            rep["exact_duplicate_count"] = 0
        rep["quality_flags"] = list(rep.get("quality_flags") or [])
        score_and_flag(rep)
        documents.append(rep)
    documents.sort(key=lambda d: d["doc_id"])
    return documents, quality_rows, {"article_rows": total_rows, "article_quality": dict(quality_counts), "unique_url_documents_full": len(url_documents), "exact_text_groups_collapsed": exact_groups, "unique_full_text_documents": len(documents)}


def write_jsonl(path: Path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for item in records:
            stream.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")


def safe_for_annotator(doc: dict, stage: str):
    return {
        "assignment_id": f"{stage}-{doc['doc_id'][:16]}",
        "doc_id": doc["doc_id"],
        "source_url": doc["url"],
        "title": doc["title"],
        "article_date": doc["article_date"],
        "body": doc["text"],
        "annotation": None,
    }


def split_year(year):
    if year.isdigit() and 2015 <= int(year) <= 2022:
        return "train"
    if year == "2023":
        return "validation"
    if year in {"2024", "2025"}:
        return "historical_test"
    if year == "2026":
        return "latest_period_diagnostic_not_prospective"
    return "outside_existing_plan"


def build(args):
    documents, quality_rows, summary = load_documents(args.data_dir)
    primary_docs = [
        doc for doc in documents
        if doc["text_quality"] == "full" and set(doc["cameo_base_codes"]).intersection({"161", "162", "163"})
    ]
    eligible_docs = [doc for doc in primary_docs if str(doc.get("article_year") or "unknown").isdigit() and int(doc["article_year"]) >= 2015]
    if args.candidate_count > len(eligible_docs):
        raise ValueError(f"Requested {args.candidate_count} candidates but only {len(eligible_docs)} full primary-CAMEO text clusters dated 2015 or later exist")
    if args.pilot_count + args.gold_count > args.candidate_count:
        raise ValueError("pilot_count + gold_count must be no larger than candidate_count")

    by_year = defaultdict(list)
    for doc in eligible_docs:
        year = str(doc.get("article_year") or "unknown")
        doc["model_time_split"] = split_year(year)
        by_year[year].append(doc)
    year_weights = {str(year): len(items) for year, items in by_year.items()}
    year_quotas = allocate_quotas(args.candidate_count, year_weights, {k: float(v) for k, v in year_weights.items()})

    selected = []
    strata_quota_rows = []
    for year in sorted(by_year):
        year_items = by_year[year]
        year_n = year_quotas.get(year, 0)
        by_stratum = defaultdict(list)
        for doc in year_items:
            by_stratum[doc["candidate_stratum"]].append(doc)
        capacities = {k: len(v) for k, v in by_stratum.items()}
        stratum_quotas = allocate_quotas(year_n, capacities, STRATUM_WEIGHTS)
        for stratum in sorted(by_stratum):
            group = by_stratum[stratum]
            ranked = sorted(group, key=lambda d: (-d["priority_score"], stable_tie(args.seed, year, stratum, d["doc_id"])))
            take = stratum_quotas.get(stratum, 0)
            selected.extend(ranked[:take])
            strata_quota_rows.append({"article_year": year, "candidate_stratum": stratum, "eligible_documents": len(group), "selected": take, "within_stratum_fraction": round(take / len(group), 8) if group else 0.0})

    if len(selected) != args.candidate_count:
        raise AssertionError(f"Expected {args.candidate_count} candidates; got {len(selected)}")
    selected_ids = {d["doc_id"] for d in selected}
    selected.sort(key=lambda d: (-d["priority_score"], stable_tie(args.seed, "pool", d["doc_id"])))
    for rank, doc in enumerate(selected, 1):
        doc["candidate_rank"] = rank
    pilot, pilot_alloc = stratified_select(selected, args.pilot_count, lambda d: f"{d['article_year']}|{d['candidate_stratum']}", args.seed + 101)
    pilot_ids = {d["doc_id"] for d in pilot}
    remaining = [d for d in selected if d["doc_id"] not in pilot_ids]
    rare_early_gold = [d for d in remaining if str(d.get("article_year") or "").isdigit() and 2015 <= int(d["article_year"]) <= 2019]
    if len(rare_early_gold) > args.gold_count:
        raise ValueError("gold_count is too small to retain the 2015-2019 candidate records outside the pilot")
    rare_early_ids = {x["doc_id"] for x in rare_early_gold}
    gold_rest, gold_alloc = stratified_select(
        [d for d in remaining if d["doc_id"] not in rare_early_ids],
        args.gold_count - len(rare_early_gold),
        lambda d: f"{d['article_year']}|{d['candidate_stratum']}",
        args.seed + 202,
    )
    gold = rare_early_gold + gold_rest
    for doc in rare_early_gold:
        key = f"{doc['article_year']}|{doc['candidate_stratum']}"
        gold_alloc[key] = gold_alloc.get(key, 0) + 1
    if pilot_ids.intersection(d["doc_id"] for d in gold):
        raise AssertionError("Pilot and gold samples overlap")

    out = args.output_dir
    annot_dir = out / "annotation"
    out.mkdir(parents=True, exist_ok=True)
    annot_dir.mkdir(parents=True, exist_ok=True)
    quality_fields = list(quality_rows[0]) if quality_rows else []
    with (out / "quality_review.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=quality_fields)
        writer.writeheader()
        writer.writerows(quality_rows)
    index_fields = [
        "doc_id", "url", "canonical_url", "url_aliases", "title", "article_date", "article_year", "time_basis", "first_seen_at", "first_seen_year",
        "language", "text_quality", "char_count", "keyword_hits", "keyword_matches", "upstream_relevance", "event_ids",
        "cameo_codes", "cameo_base_codes", "directed_pairs", "country_pairs", "event_dates", "actor_countries",
        "has_self_dyad", "has_nonself_dyad", "has_163", "exact_duplicate_count", "quality_flags", "text_sha256", "text",
    ]
    index = [{key: doc.get(key) for key in index_fields} for doc in documents]
    write_jsonl(out / "articles_index.jsonl", index)
    write_jsonl(out / "candidates_1800.jsonl", selected)

    group_pairs = {0: ("A", "B"), 1: ("A", "C"), 2: ("B", "C")}
    task_rows = {stage: defaultdict(list) for stage in ("pilot", "main")}
    for stage, sample in (("pilot", pilot), ("main", gold)):
        ordered = sorted(sample, key=lambda d: stable_tie(args.seed, stage, d["doc_id"]))
        for i, doc in enumerate(ordered):
            pair = group_pairs[i % 3]
            assignment = safe_for_annotator(doc, stage)
            assignment["model_time_split"] = doc["model_time_split"]
            for annotator in pair:
                task_rows[stage][annotator].append(assignment)
    for stage, per_annotator in task_rows.items():
        for annotator, rows in per_annotator.items():
            rows.sort(key=lambda item: item["assignment_id"])
            write_jsonl(annot_dir / f"annotator_{annotator}_{stage}.jsonl", rows)

    manifest_path = annot_dir / "sampling_manifest.csv"
    with manifest_path.open("w", encoding="utf-8-sig", newline="") as stream:
        fields = ["article_year", "first_seen_year_mode", "time_basis_mode", "candidate_stratum", "eligible_documents", "candidate_pool_selected", "candidate_pool_fraction", "pilot_selected", "main_gold_selected", "model_time_split"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in strata_quota_rows:
            key = f"{row['article_year']}|{row['candidate_stratum']}"
            members = [d for d in eligible_docs if d["article_year"] == row["article_year"] and d["candidate_stratum"] == row["candidate_stratum"]]
            time_basis = Counter(d["time_basis"] for d in members).most_common(1)[0][0] if members else "unknown"
            first_seen_year = Counter(str(d.get("first_seen_year") or "unknown") for d in members).most_common(1)[0][0] if members else "unknown"
            writer.writerow({
                "article_year": row["article_year"],
                "first_seen_year_mode": first_seen_year,
                "time_basis_mode": time_basis,
                "candidate_stratum": row["candidate_stratum"],
                "eligible_documents": row["eligible_documents"],
                "candidate_pool_selected": row["selected"],
                "candidate_pool_fraction": row["within_stratum_fraction"],
                "pilot_selected": pilot_alloc.get(key, 0),
                "main_gold_selected": gold_alloc.get(key, 0),
                "model_time_split": split_year(row["article_year"]),
            })

    category_counts = Counter(d["candidate_stratum"] for d in selected)
    quality_flag_counts = Counter(flag for doc in selected for flag in doc["quality_flags"])
    year_counts = Counter(str(d.get("article_year") or "unknown") for d in selected)
    split_counts = Counter(d["model_time_split"] for d in selected)
    summary.update({
        "primary_cameo_full_text_clusters": len(primary_docs),
        "eligible_primary_clusters_2015_or_later": len(eligible_docs),
        "excluded_pre_2015_or_unknown_date_clusters": len(primary_docs) - len(eligible_docs),
        "candidate_count_requested": args.candidate_count,
        "candidate_count_written": len(selected),
        "candidate_strata": dict(category_counts),
        "candidate_article_years": dict(sorted(year_counts.items())),
        "candidate_model_time_splits": dict(split_counts),
        "pilot_count": len(pilot),
        "gold_count": len(gold),
        "gold_rare_early_years_included": len(rare_early_gold),
        "gold_assignment_counts": {a: len(task_rows["main"].get(a, [])) for a in ("A", "B", "C")},
        "pilot_assignment_counts": {a: len(task_rows["pilot"].get(a, [])) for a in ("A", "B", "C")},
        "candidate_quality_flags": dict(quality_flag_counts),
        "seed": args.seed,
        "selection_note": "Purposive stratified pool within existing CAMEO 161/162/163 full-text delivery; not a probability sample of all international news or all dyad-weeks.",
        "gold_sampling_note": "All 2015-2019 candidates not used in the pilot are retained in the main gold set because this period is sparsely represented; do not treat its few examples as a standalone performance estimate.",
        "model_time_note": "Time splits use publication date when present, with GDELT first-seen date only as a flagged fallback. 2026 rows are a latest-period diagnostic, not prospective evaluation; with data ending 2026-09-30, complete 30-day outcomes are available only through 2026-08-31.",
        "candidates_sha256": sha256((out / "candidates_1800.jsonl").read_text(encoding="utf-8")),
    })
    (annot_dir / "pool_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True, help="Directory containing sanction_articles.jsonl and sanction_event_article.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--candidate-count", type=int, default=1800)
    parser.add_argument("--pilot-count", type=int, default=100)
    parser.add_argument("--gold-count", type=int, default=800)
    parser.add_argument("--seed", type=int, default=SEED_DEFAULT)
    return parser.parse_args()


if __name__ == "__main__":
    build(parse_args())
