"""Parser and analyzer for Pidgin/libpurple Jabber HTML chat logs."""

from __future__ import annotations

import html
import os
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

DEFAULT_LOG_DIR = os.environ.get("LAVENDER_LOG_DIR", "")

MSG_RE = re.compile(
    r"<span[^>]*><span[^>]*>\(([^)]+)\)</span>\s*<b>([^<]+?):?</b></span>\s*(.*?)<br\s*/?>",
    re.IGNORECASE,
)
TAG_RE = re.compile(r"<[^>]+>")
DATE_TIME_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{2})\s+(\d{2}:\d{2}:\d{2})$")
TIME_ONLY_RE = re.compile(r"^(\d{2}:\d{2}:\d{2})$")

# Target Jabber nick
TARGET_SENDERS = {"lavender", "***lavender"}

# Match patterns for "give isk" / "gimme isk"
STRICT_GIVE_ISK_RE = re.compile(r"\bgive\s+isk\b", re.IGNORECASE)
STRICT_GIMME_ISK_RE = re.compile(r"\bgimme\s+isk\b", re.IGNORECASE)
VARIANT_ISK_RE = re.compile(
    r"\b(?:give|gimme|gib|gtive)(?:\s+(?:me|the|some|dank|us)){0,2}\s+isk(?:ies?|ie\.s)?\b"
    r"|\bgiv\s+eme\s+isk(?:ies?)?\b"
    r"|\bgive\s+me\s+(?:\d+\s*(?:k|m|b|bn|t|trillion|billion|million)?\s+|your\s+)isk(?:ies?)?\b",
    re.IGNORECASE,
)

# Match patterns for target nick ("idoru") and "fine" / "fined"
IDORU_RE = re.compile(r"\bid[ou]r\w*", re.IGNORECASE)
# "_" is a word character, so a plain \b would miss nicks like "idoru_yoshikawa"
IDORU_SENDER_RE = re.compile(r"^(?:\*\*\*)?id[ou]ru(?![a-z0-9])", re.IGNORECASE)
FINE_ANY_RE = re.compile(r"\b(fined|fines|fining|fine)\b", re.IGNORECASE)
FINED_RE = re.compile(r"\bfined\b", re.IGNORECASE)

# Exclude ordinary English uses of "fine" (e.g., "it's fine", "will be fine", "fine with")
NOT_PENALTY_FINE_RE = re.compile(
    r"\b(?:it'?s|its|that'?s|be|are|were|was|is|seem|seems|looks?|feel|feels|mean\s*\.+\s*)\s+fine\b(?!\s*(?:money|increase|is\b|for\s+the\b|you\b|amount))"
    r"|\bfine\s+(?:with|to\s+have|and\s+all)\b",
    re.IGNORECASE,
)

# Keep strong penalty phrases from being accidentally excluded
PENALTY_OVERRIDE_RE = re.compile(
    r"\b(?:your|his|the|that|a|my|more|huge|massive|large|poor|pay|owe|reduce|raise|raising|increase|increasing|halve|half|quadruple|interest|collect|debt|fined|fines)\s+fine|\bfine\s+(?:is|went|got|won'?t|will\s+be\s+lower|money|increase|amount|by|for\s+each|0\.\d)",
    re.IGNORECASE,
)

# Match patterns for raiding the corp wallet
# Strict: explicit raid/radi/rob/steal/pillage/pilfer/pilger/ransack/drain/yoink targeting the corp wallet
STRICT_WALLET_RAID_VERB_RE = re.compile(r"\bradi?\b|\braid(?:ing|ed|s)?\b", re.IGNORECASE)
STRICT_WALLET_RAID_RE = re.compile(
    r"\b(?:raid(?:ing|ed|s)?|radi|rob(?:bing|bed)?|steal(?:ing)?|stole|pillag(?:e|ing|ed)|pil[fg]er(?:ing|ed)?|plunder(?:ing|ed)?|ransack(?:ing|ed)?|drain(?:ing|ed)?|loot(?:ing|ed)?|heist)\b[^.!?\n]{0,60}\bcorp\s+wallet\b"
    r"|\bcorp\b[^.!?\n]{0,30}\b(?:steal(?:ing)?|stole|rob(?:bing|bed)?|raid(?:ing|ed|s)?|radi|pillag(?:e|ing|ed)|pil[fg]er(?:ing|ed)?|plunder(?:ing|ed)?|ransack(?:ing|ed)?|drain(?:ing|ed)?)\b[^.!?\n]{0,25}\bwallet\b",
    re.IGNORECASE,
)
# Inclusive variants: eyeing/emptying/RIP corp wallet, asking for/spending/skimming/borrowing corp cash/funds/isk/hangers
CORP_HELP_EXCLUDE_RE = re.compile(r"^!sendmsg\b.*\bmember\s+title\b", re.IGNORECASE)
VARIANT_WALLET_RAID_RE = re.compile(
    r"\blooks?\s+at[r]?\s+corp\s+wallet\b"
    r"|\bempty\s+the\s+wallet\b"
    r"|:rip:\s+(?:the\s+)?corp\s+wallet\b"
    r"|\bto\s+the\s+corp\s+wallet\b"
    r"|\bfrom\s+the\s+corp\s+wallet\b"
    r"|\b(?:skim|borrow|raccoon(?:ed)?|pil[fg]er(?:ing|ed)?|pillag(?:e|ing|ed)|rob(?:bing|bed)?|ransack(?:ing|ed)?|spend(?:ing)?)\b[^.!?\n]{0,40}\b(?:from\s+the|from\s+teh|the)?\s*corp(?:\s+(?:blind|isk|cash|funds?|hang[ea]rs?))?\b"
    r"|\b(?:use|spend(?:ing)?|have|need)\b[^.!?\n]{0,30}\bcorp(?:'?s)?\s+(?:isk|cash|funds?)\b"
    r"|\bcorp\s+should\s+fund\b",
    re.IGNORECASE,
)

# Ships idoru asks for. Each key gets its own counts, tags, and event flags.
REQUESTED_SHIPS = ("ymir", "vargur")

# Words allowed between the verb and the ship: articles, possessives, "already", and quantities
_SHIP_FILLER = (
    r"(?:(?:me|us|my|an?|another|more|some|already|appear|\d+|one|two|three|four|five|six|seven|eight|nine|ten"
    r"|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen"
    r"|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s]\w+)?|hundred|thousand|million|billion)\s+)"
)


def _ship_patterns(ship: str) -> dict[str, re.Pattern[str]]:
    """Build the request patterns for one ship name (singular or plural)."""
    name = rf"\b{ship}s?\b"
    return {
        "mention": re.compile(name, re.IGNORECASE),
        # Strict: "gib/gimme/give (me) ... <ship>" as a direct request
        "give": re.compile(
            r"\b(?:gib|gimme)\b[^.!?\n]{0,30}" + name
            + r"|(?<!to )(?<!must )(?<!should )\bgive\s+" + _SHIP_FILLER + r"{0,4}" + name,
            re.IGNORECASE,
        ),
        # Strict: "where is/are my ... <ship>(s)", including lists like "my two Ymirs and three vargurs"
        "where": re.compile(
            r"\bwhere(?:\s+(?:is|are)|'?s|'re)\s+(?:my\b[^.!?\n]{0,60}|" + _SHIP_FILLER + r"{0,4})" + name,
            re.IGNORECASE,
        ),
        # Inclusive: make/build/need/owe me a <ship>, "should give idoru ... <ship>", "and <ship>" follow-ups
        "variant": re.compile(
            r"\bgiv(?:e|es|ing)\b[^.!?\n]{0,60}" + name
            + r"|\b(?:mak(?:e|es|ing)|build(?:ing)?|built|contract(?:ing)?|get|need|want|owes?|first)\s+"
            + _SHIP_FILLER + r"{0,5}" + name
            + r"|\bcheer\s+me\s+up\s+with\s+" + _SHIP_FILLER + r"{0,3}" + name
            + r"|" + name + r"[^.!?\n]{0,20}\bpromised\b"
            + r"|^\W*(?:and|or|also|the|my)\s+" + _SHIP_FILLER + r"{0,4}" + name + r"\W*$",
            re.IGNORECASE,
        ),
    }


SHIP_PATTERNS = {ship: _ship_patterns(ship) for ship in REQUESTED_SHIPS}


def _strip_tags(fragment: str) -> str:
    return html.unescape(TAG_RE.sub("", fragment)).strip()


def _parse_file_start(filename: str) -> datetime | None:
    try:
        return datetime.strptime(os.path.basename(filename)[:17], "%Y-%m-%d.%H%M%S")
    except ValueError:
        return None


HEADER_DATE_RE = re.compile(
    r"\bat\s+(?:[A-Z][a-z]{2}\s+([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{2}:\d{2}:\d{2})\s+(\d{4}))",
)


def _parse_content_start(filename: str, content: str) -> datetime:
    """Infer a starting datetime for a single/uploaded log file when the filename lacks one."""
    file_dt = _parse_file_start(filename)
    if file_dt is not None:
        return file_dt
    hm = HEADER_DATE_RE.search(content[:1024])
    if hm:
        mon, day, t_str, year = hm.groups()
        try:
            return datetime.strptime(f"{year}-{mon}-{day} {t_str}", "%Y-%b-%d %H:%M:%S")
        except ValueError:
            pass
    for m in MSG_RE.finditer(content):
        dm = DATE_TIME_RE.match(m.group(1).strip())
        if dm:
            mm, dd, yy, t_str = dm.groups()
            return datetime.strptime(f"20{yy}-{mm}-{dd} {t_str}", "%Y-%m-%d %H:%M:%S")
    return datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)


def _is_non_penalty_fine(text: str) -> bool:
    if IDORU_RE.search(text):
        return False
    if PENALTY_OVERRIDE_RE.search(text):
        # Catch phrases like "will be fine for my wife" or "bazzite will be fine"
        if re.search(r"\bwill\s+be\s+fine\s+for\b", text, re.IGNORECASE):
            return True
        return False
    if NOT_PENALTY_FINE_RE.search(text):
        return True
    return False


def classify_message(body: str) -> dict[str, Any]:
    """Return classification flags for a single Lavender message."""
    strict_give = bool(STRICT_GIVE_ISK_RE.search(body))
    strict_gimme = bool(STRICT_GIMME_ISK_RE.search(body))
    variant_isk = (not strict_give and not strict_gimme) and bool(VARIANT_ISK_RE.search(body))

    has_fine_word = bool(FINE_ANY_RE.search(body))
    has_fined = bool(FINED_RE.search(body))
    mentions_idoru = bool(IDORU_RE.search(body))

    explicit_idoru_fine = has_fine_word and mentions_idoru
    contextual_fine = has_fine_word and not mentions_idoru and not _is_non_penalty_fine(body)
    ordinary_fine = has_fine_word and not mentions_idoru and _is_non_penalty_fine(body)

    is_corp_help = bool(CORP_HELP_EXCLUDE_RE.search(body))
    strict_wallet = (not is_corp_help) and bool(STRICT_WALLET_RAID_RE.search(body))
    wallet_uses_raid_word = strict_wallet and bool(STRICT_WALLET_RAID_VERB_RE.search(body))
    variant_wallet = (
        (not is_corp_help)
        and (not strict_wallet)
        and bool(VARIANT_WALLET_RAID_RE.search(body))
    )

    categories: list[str] = []
    if strict_give:
        categories.append("give_isk")
    if strict_gimme:
        categories.append("gimme_isk")
    if variant_isk:
        categories.append("isk_variant")
    if explicit_idoru_fine:
        categories.append("idoru_fine_explicit")
    if contextual_fine:
        categories.append("idoru_fine_context")
    if has_fined and (explicit_idoru_fine or contextual_fine):
        categories.append("fined")
    if strict_wallet:
        categories.append("wallet_raid")
    if variant_wallet:
        categories.append("wallet_variant")

    # Count individual phrase occurrences inside the message as well
    give_occurrences = len(STRICT_GIVE_ISK_RE.findall(body))
    gimme_occurrences = len(STRICT_GIMME_ISK_RE.findall(body))

    return {
        "strict_give": strict_give,
        "strict_gimme": strict_gimme,
        "variant_isk": variant_isk,
        "explicit_idoru_fine": explicit_idoru_fine,
        "contextual_fine": contextual_fine,
        "ordinary_fine": ordinary_fine,
        "has_fined": has_fined,
        "mentions_idoru": mentions_idoru,
        "strict_wallet": strict_wallet,
        "wallet_uses_raid_word": wallet_uses_raid_word,
        "variant_wallet": variant_wallet,
        "categories": categories,
        "give_occurrences": give_occurrences,
        "gimme_occurrences": gimme_occurrences,
    }


def classify_ship_request(body: str, ship: str) -> dict[str, Any]:
    """Return request flags for one ship in a single idoru message."""
    patterns = SHIP_PATTERNS[ship]
    mentions = bool(patterns["mention"].search(body))
    give = mentions and bool(patterns["give"].search(body))
    where = mentions and not give and bool(patterns["where"].search(body))
    variant = mentions and not give and not where and bool(patterns["variant"].search(body))

    categories: list[str] = []
    if give or where:
        categories.append(f"{ship}_request")
    if variant:
        categories.append(f"{ship}_variant")
    return {
        "mentions": mentions,
        "give": give,
        "where": where,
        "strict": give or where,
        "variant": variant,
        "categories": categories,
    }


def _ship_summary(counts: Counter[str], idoru_count: int) -> dict[str, Any]:
    """Summarize one ship's request counts as totals and shares of idoru's messages."""
    strict = counts["give"] + counts["where"]
    inclusive = strict + counts["variant"]
    return {
        "strict_total_msgs": strict,
        "give_msgs": counts["give"],
        "where_msgs": counts["where"],
        "variant_msgs": counts["variant"],
        "inclusive_total_msgs": inclusive,
        "other_mentions": counts["other"],
        "pct_of_idoru_strict": round((strict / idoru_count * 100) if idoru_count else 0, 2),
        "pct_of_idoru_inclusive": round((inclusive / idoru_count * 100) if idoru_count else 0, 2),
    }


def _context_window(messages: list[dict[str, Any]], idx: int) -> list[dict[str, Any]]:
    """Return the message at idx with up to two messages on either side."""
    return [
        {
            "ts": messages[j]["ts"],
            "sender": messages[j]["sender"],
            "body": messages[j]["body"],
            "is_target": j == idx,
        }
        for j in range(max(0, idx - 2), min(len(messages), idx + 3))
    ]


def _dedupe_insert(
    seen: dict[tuple[str, str], list[datetime]],
    sender: str,
    body: str,
    dt: datetime,
    jitter_seconds: int = 5,
) -> bool:
    """Return True if message is unique, False if duplicate of an earlier one."""
    key = (sender, body)
    timestamps = seen.get(key)
    if timestamps:
        for prev in timestamps:
            if abs((dt - prev).total_seconds()) <= jitter_seconds:
                return False
        timestamps.append(dt)
    else:
        seen[key] = [dt]
    return True


def analyze_logs(log_dir: str = DEFAULT_LOG_DIR) -> dict[str, Any]:
    """Read, deduplicate, and analyze HTML Jabber chat log(s) from a folder or single file."""
    if not log_dir:
        raise ValueError("No log path configured. Pass --log-dir, set LAVENDER_LOG_DIR, or click Choose Log.")
    target = os.path.expanduser(log_dir)
    if os.path.isfile(target):
        with open(target, "r", encoding="utf-8", errors="replace") as fh:
            content = fh.read()
        return _analyze_entries(
            [(os.path.basename(target), content)],
            source_label=target,
            source_type="file",
            allow_fallback_date=True,
        )
    if not os.path.isdir(target):
        raise FileNotFoundError(f"Log path not found: {target}")

    files = sorted(f for f in os.listdir(target) if f.lower().endswith((".html", ".htm")))
    entries: list[tuple[str, str]] = []
    for fname in files:
        if _parse_file_start(fname) is None:
            continue
        fpath = os.path.join(target, fname)
        with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
            entries.append((fname, fh.read()))

    return _analyze_entries(
        entries,
        source_label=target,
        source_type="directory",
        allow_fallback_date=False,
    )


def analyze_log_contents(
    files: list[tuple[str, str]],
    source_label: str = "Uploaded logs",
) -> dict[str, Any]:
    """Deduplicate and analyze in-memory (filename, html_content) log pairs."""
    sorted_entries = sorted(
        ((name, content) for name, content in files if name.lower().endswith((".html", ".htm"))),
        key=lambda item: item[0],
    )
    if not sorted_entries:
        raise ValueError("No .html or .htm log files were provided.")
    return _analyze_entries(
        sorted_entries,
        source_label=source_label,
        source_type="upload",
        allow_fallback_date=True,
    )


def _analyze_entries(
    entries: list[tuple[str, str]],
    source_label: str,
    source_type: str = "directory",
    allow_fallback_date: bool = False,
) -> dict[str, Any]:
    """Core analyzer over (filename, html_content) entries."""
    seen: dict[tuple[str, str], list[datetime]] = {}
    messages: list[dict[str, Any]] = []
    raw_count = 0

    for fname, content in entries:
        file_dt = _parse_content_start(fname, content) if allow_fallback_date else _parse_file_start(fname)
        if file_dt is None:
            continue

        cur_date = file_dt.date()
        last_time: str | None = None

        for m in MSG_RE.finditer(content):
            ts_raw = m.group(1).strip()
            sender = html.unescape(m.group(2)).strip()
            body = _strip_tags(m.group(3))
            raw_count += 1

            dm = DATE_TIME_RE.match(ts_raw)
            if dm:
                mm, dd, yy, t_str = dm.groups()
                cur_date = datetime.strptime(f"20{yy}-{mm}-{dd}", "%Y-%m-%d").date()
                dt = datetime.strptime(f"{cur_date.isoformat()} {t_str}", "%Y-%m-%d %H:%M:%S")
                last_time = t_str
            elif TIME_ONLY_RE.match(ts_raw):
                t_str = ts_raw
                if last_time and t_str < last_time:
                    h1, m1, _ = map(int, last_time.split(":"))
                    h2, m2, _ = map(int, t_str.split(":"))
                    if (h1 * 60 + m1) - (h2 * 60 + m2) > 60:
                        cur_date = cur_date + timedelta(days=1)
                elif not last_time:
                    cur_date = file_dt.date()
                dt = datetime.strptime(f"{cur_date.isoformat()} {t_str}", "%Y-%m-%d %H:%M:%S")
                last_time = t_str
            else:
                continue

            if not _dedupe_insert(seen, sender, body, dt):
                continue

            messages.append(
                {
                    "dt": dt,
                    "ts": dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "month": dt.strftime("%Y-%m"),
                    "hour": dt.hour,
                    "sender": sender,
                    "body": body,
                    "file": fname,
                    "is_action": sender.startswith("***"),
                }
            )

    messages.sort(key=lambda x: x["dt"])

    # Stats accumulators
    lavender_count = 0
    idoru_count = 0
    senders_counter: Counter[str] = Counter()

    strict_give_msgs = 0
    strict_gimme_msgs = 0
    strict_give_occ = 0
    strict_gimme_occ = 0
    variant_isk_msgs = 0

    explicit_fine_msgs = 0
    contextual_fine_msgs = 0
    ordinary_fine_msgs = 0
    explicit_fined_msgs = 0
    contextual_fined_msgs = 0

    strict_wallet_msgs = 0
    wallet_raid_word_msgs = 0
    variant_wallet_msgs = 0

    ship_counts: dict[str, Counter[str]] = {ship: Counter() for ship in REQUESTED_SHIPS}

    # Monthly series across full log range
    all_months: list[str] = []
    if messages:
        y, mo = messages[0]["dt"].year, messages[0]["dt"].month
        end_y, end_mo = messages[-1]["dt"].year, messages[-1]["dt"].month
        while (y, mo) <= (end_y, end_mo):
            all_months.append(f"{y:04d}-{mo:02d}")
            mo += 1
            if mo > 12:
                mo = 1
                y += 1

    monthly: dict[str, dict[str, int]] = {
        m: {
            "give_isk": 0,
            "gimme_isk": 0,
            "isk_variant": 0,
            "idoru_fine_explicit": 0,
            "idoru_fine_context": 0,
            "wallet_raid_strict": 0,
            "wallet_raid_variant": 0,
            **{f"{ship}_{kind}": 0 for ship in REQUESTED_SHIPS for kind in ("strict", "variant")},
            "lavender_total": 0,
        }
        for m in all_months
    }
    hourly_isk_strict = [0] * 24
    hourly_fine_all = [0] * 24
    hourly_wallet_strict = [0] * 24
    hourly_ship_strict = {ship: [0] * 24 for ship in REQUESTED_SHIPS}
    matched_events: list[dict[str, Any]] = []
    ordinary_fine_examples: list[dict[str, str]] = []

    for idx, msg in enumerate(messages):
        sender_low = msg["sender"].lower()
        senders_counter[msg["sender"]] += 1
        if IDORU_SENDER_RE.match(sender_low):
            idoru_count += 1
            requests = {ship: classify_ship_request(msg["body"], ship) for ship in REQUESTED_SHIPS}
            for ship, req in requests.items():
                if req["strict"]:
                    ship_counts[ship]["give" if req["give"] else "where"] += 1
                    monthly[msg["month"]][f"{ship}_strict"] += 1
                    hourly_ship_strict[ship][msg["hour"]] += 1
                elif req["variant"]:
                    ship_counts[ship]["variant"] += 1
                    monthly[msg["month"]][f"{ship}_variant"] += 1
                elif req["mentions"]:
                    ship_counts[ship]["other"] += 1
            # One event per message, even when it asks for several ships
            ship_categories = [cat for req in requests.values() for cat in req["categories"]]
            if ship_categories:
                matched_events.append(
                    {
                        "id": idx,
                        "ts": msg["ts"],
                        "month": msg["month"],
                        "hour": msg["hour"],
                        "sender": msg["sender"],
                        "body": msg["body"],
                        "file": msg["file"],
                        "categories": ship_categories,
                        "strict_isk": False,
                        "inclusive_isk": False,
                        "strict_fine": False,
                        "inclusive_fine": False,
                        "strict_wallet": False,
                        "inclusive_wallet": False,
                        **{f"strict_{ship}": req["strict"] for ship, req in requests.items()},
                        **{
                            f"inclusive_{ship}": req["strict"] or req["variant"]
                            for ship, req in requests.items()
                        },
                        "context": _context_window(messages, idx),
                    }
                )
        if sender_low not in TARGET_SENDERS:
            continue

        lavender_count += 1
        monthly[msg["month"]]["lavender_total"] += 1

        cls = classify_message(msg["body"])
        if cls["strict_give"]:
            strict_give_msgs += 1
            strict_give_occ += cls["give_occurrences"]
            monthly[msg["month"]]["give_isk"] += 1
            hourly_isk_strict[msg["hour"]] += 1
        if cls["strict_gimme"]:
            strict_gimme_msgs += 1
            strict_gimme_occ += cls["gimme_occurrences"]
            monthly[msg["month"]]["gimme_isk"] += 1
            if not cls["strict_give"]:
                hourly_isk_strict[msg["hour"]] += 1
        if cls["variant_isk"]:
            variant_isk_msgs += 1
            monthly[msg["month"]]["isk_variant"] += 1

        if cls["explicit_idoru_fine"]:
            explicit_fine_msgs += 1
            monthly[msg["month"]]["idoru_fine_explicit"] += 1
            hourly_fine_all[msg["hour"]] += 1
            if cls["has_fined"]:
                explicit_fined_msgs += 1
        elif cls["contextual_fine"]:
            contextual_fine_msgs += 1
            monthly[msg["month"]]["idoru_fine_context"] += 1
            hourly_fine_all[msg["hour"]] += 1
            if cls["has_fined"]:
                contextual_fined_msgs += 1
        elif cls["ordinary_fine"]:
            ordinary_fine_msgs += 1
            ordinary_fine_examples.append(
                {"ts": msg["ts"], "body": msg["body"], "file": msg["file"]}
            )

        if cls["strict_wallet"]:
            strict_wallet_msgs += 1
            monthly[msg["month"]]["wallet_raid_strict"] += 1
            hourly_wallet_strict[msg["hour"]] += 1
            if cls["wallet_uses_raid_word"]:
                wallet_raid_word_msgs += 1
        elif cls["variant_wallet"]:
            variant_wallet_msgs += 1
            monthly[msg["month"]]["wallet_raid_variant"] += 1

        if cls["categories"]:
            matched_events.append(
                {
                    "id": idx,
                    "ts": msg["ts"],
                    "month": msg["month"],
                    "hour": msg["hour"],
                    "sender": msg["sender"],
                    "body": msg["body"],
                    "file": msg["file"],
                    "categories": cls["categories"],
                    "strict_isk": cls["strict_give"] or cls["strict_gimme"],
                    "inclusive_isk": cls["strict_give"] or cls["strict_gimme"] or cls["variant_isk"],
                    "strict_fine": cls["explicit_idoru_fine"],
                    "inclusive_fine": cls["explicit_idoru_fine"] or cls["contextual_fine"],
                    "strict_wallet": cls["strict_wallet"],
                    "inclusive_wallet": cls["strict_wallet"] or cls["variant_wallet"],
                    **{f"{mode}_{ship}": False for mode in ("strict", "inclusive") for ship in REQUESTED_SHIPS},
                    "context": _context_window(messages, idx),
                }
            )

    date_start = messages[0]["ts"] if messages else None
    date_end = messages[-1]["ts"] if messages else None
    span_days = 0
    if messages:
        span_days = max(1, (messages[-1]["dt"] - messages[0]["dt"]).days + 1)
    span_weeks = round(span_days / 7.0, 1)

    strict_isk_total_msgs = sum(1 for e in matched_events if e["strict_isk"])
    inclusive_isk_total_msgs = sum(1 for e in matched_events if e["inclusive_isk"])
    both_isk_and_fine = sum(
        1 for e in matched_events if e["inclusive_isk"] and e["inclusive_fine"]
    )

    return {
        "meta": {
            "log_dir": source_label,
            "source_label": source_label,
            "source_type": source_type,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "file_count": len(entries),
            "raw_messages": raw_count,
            "unique_messages": len(messages),
            "duplicates_removed": max(0, raw_count - len(messages)),
            "lavender_messages": lavender_count,
            "idoru_messages": idoru_count,
            "date_start": date_start,
            "date_end": date_end,
            "span_days": span_days,
            "span_weeks": span_weeks,
            "top_senders": [
                {"sender": s, "count": c} for s, c in senders_counter.most_common(6)
            ],
            "note": (
                "Matched Jabber nick 'Lavender', mentions of 'idoru', and Ymir/Vargur requests from idoru."
            ),
        },
        "summary": {
            "isk": {
                "strict_total_msgs": strict_isk_total_msgs,
                "give_isk_msgs": strict_give_msgs,
                "gimme_isk_msgs": strict_gimme_msgs,
                "give_isk_occurrences": strict_give_occ,
                "gimme_isk_occurrences": strict_gimme_occ,
                "variant_isk_msgs": variant_isk_msgs,
                "inclusive_total_msgs": inclusive_isk_total_msgs,
                "pct_of_lavender_strict": round(
                    (strict_isk_total_msgs / lavender_count * 100) if lavender_count else 0, 2
                ),
                "pct_of_lavender_inclusive": round(
                    (inclusive_isk_total_msgs / lavender_count * 100) if lavender_count else 0, 2
                ),
            },
            "fine": {
                "explicit_msgs": explicit_fine_msgs,
                "contextual_msgs": contextual_fine_msgs,
                "inclusive_total_msgs": explicit_fine_msgs + contextual_fine_msgs,
                "explicit_fined_msgs": explicit_fined_msgs,
                "contextual_fined_msgs": contextual_fined_msgs,
                "ordinary_fine_excluded": ordinary_fine_msgs,
                "pct_of_lavender_explicit": round(
                    (explicit_fine_msgs / lavender_count * 100) if lavender_count else 0, 2
                ),
                "pct_of_lavender_inclusive": round(
                    ((explicit_fine_msgs + contextual_fine_msgs) / lavender_count * 100)
                    if lavender_count
                    else 0,
                    2,
                ),
            },
            "wallet": {
                "strict_total_msgs": strict_wallet_msgs,
                "raid_word_msgs": wallet_raid_word_msgs,
                "other_strict_msgs": strict_wallet_msgs - wallet_raid_word_msgs,
                "variant_msgs": variant_wallet_msgs,
                "inclusive_total_msgs": strict_wallet_msgs + variant_wallet_msgs,
                "pct_of_lavender_strict": round(
                    (strict_wallet_msgs / lavender_count * 100) if lavender_count else 0, 2
                ),
                "pct_of_lavender_inclusive": round(
                    ((strict_wallet_msgs + variant_wallet_msgs) / lavender_count * 100)
                    if lavender_count
                    else 0,
                    2,
                ),
            },
            **{ship: _ship_summary(ship_counts[ship], idoru_count) for ship in REQUESTED_SHIPS},
            "both_isk_and_fine_msgs": both_isk_and_fine,
        },
        "monthly": [
            {"month": m, **monthly[m]} for m in all_months
        ],
        "hourly": {
            "isk_strict": hourly_isk_strict,
            "fine_all": hourly_fine_all,
            "wallet_strict": hourly_wallet_strict,
            **{f"{ship}_strict": hourly_ship_strict[ship] for ship in REQUESTED_SHIPS},
        },
        "events": list(reversed(matched_events)),  # newest first by default
        "ordinary_fine_excluded": ordinary_fine_examples,
    }


if __name__ == "__main__":
    import json

    result = analyze_logs()
    print(json.dumps({k: result[k] for k in ("meta", "summary")}, indent=2))
