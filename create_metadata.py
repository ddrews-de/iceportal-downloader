"""Create an Audiobookshelf metadata.json for every downloaded ICE Portal audiobook.

Usage: python create_metadata.py [audiobooks-folder] [--force] [--asin]

Existing metadata.json files are kept unless --force is given.
With --asin, missing ASINs are looked up via the public Audible catalog API
(existing metadata.json files only have their asin field filled in unless --force is also given).
"""
import argparse
import difflib
import json
import os
import re
import unicodedata

LANGUAGES = {"de": "German", "en": "English"}
AUDIBLE_MARKETS = {
    "German": ("de",),
    "English": ("de", "co.uk", "com"),
}
AUDIBLE_RESPONSE_GROUPS = "contributors,product_attrs,product_desc,series,media"

# "Benjamin Blümchen, Folge 162: Ärger mit Rudi Raffke", "The Maple Tree Lodge Hotel, Book 1: Coming Home ..."
SERIES_PREFIX = re.compile(r"^(?P<series>.+?),? (?P<kind>Folge|Band|Book|Fall|Episode) (?P<num>\d+(?:\.\d+)?): (?P<title>.+)$")
# "Das schwarze Element - Band 1"
SERIES_SUFFIX = re.compile(r"^(?P<title>.+) - (?P<kind>Folge|Band|Book|Teil) (?P<num>\d+(?:\.\d+)?)$")
# "Folge 70: Die Dame mit dem blauen Hut"
STANDALONE_PREFIX = re.compile(r"^(?:Folge|Band|Book|Fall|Episode|Teil|X-Mas Special) \d+(?:\.\d+)?:\s*(?P<title>.+)$", re.I)
# chapter paths look like ".../der-tower/20260923-101615/9783732479740_001.m4a"
ISBN_IN_PATH = re.compile(r"/(97[89]\d{10})[_-]")
CHAPTER_JSON = re.compile(r"\.\d+\.json$")


def split_names(names, single_last_first=False):
    if not names:
        return []
    # ICE Portal sometimes formats single authors as "Last, First" (e.g. "Doyle, Arthur Conan")
    if single_last_first and names.count(",") == 1 and not re.search(r"\s+(und|&)\s+", names):
        last, first = (p.strip() for p in names.split(",", 1))
        if last and first and " " not in last:
            return ["{} {}".format(first, last)]
    parts = re.split(r",|\s+und\s+|\s+&\s+", names)
    return [p.strip() for p in parts if p.strip() and p.strip() != "u.v.m."]


def _normalize(text):
    text = (text or "").lower().replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return text.strip()


def _last_name_tokens(names):
    tokens = set()
    for name in names or []:
        # drop parenthetical roles like "Runa Schaefer (Kleiner ICE)"
        cleaned = re.sub(r"\([^)]*\)", "", name)
        parts = _normalize(cleaned).split()
        if parts:
            tokens.add(parts[-1])
    return tokens


def _title_variants(metadata, raw_title=None):
    variants = []
    seen = set()
    candidates = [metadata.get("title") or ""]
    if raw_title:
        base = raw_title.partition(" | ")[0].strip()
        candidates.append(base)
        candidates.append(raw_title.strip())
    for cand in candidates:
        if not cand:
            continue
        for v in (cand, cand.split(" - ")[0].split(" – ")[0].strip()):
            n = _normalize(v)
            if n and n not in seen:
                seen.add(n)
                variants.append(n)
        m = STANDALONE_PREFIX.match(cand)
        if m:
            n = _normalize(m.group("title"))
            if n and n not in seen:
                seen.add(n)
                variants.append(n)
    return variants


def _search_queries(metadata, raw_title=None):
    title = metadata.get("title") or ""
    short_title = title.split(" - ")[0].split(" – ")[0].strip()
    m = STANDALONE_PREFIX.match(short_title)
    stripped_title = m.group("title").strip() if m else short_title
    author = (metadata.get("authors") or [""])[0]
    subtitle = metadata.get("subtitle") or ""
    raw_base = (raw_title or "").partition(" | ")[0].strip()

    queries = []
    seen = set()

    def add(params):
        key = tuple(sorted(params.items()))
        if key not in seen:
            seen.add(key)
            queries.append(params)

    if stripped_title and author:
        add({"title": stripped_title, "author": author})
    if short_title != stripped_title and author:
        add({"title": short_title, "author": author})
    if raw_base and raw_base != stripped_title and subtitle and "," in subtitle:
        add({"title": raw_base, "author": author})
    if stripped_title:
        add({"keywords": "{} {}".format(stripped_title, author).strip()})
    if subtitle and raw_base and raw_base != stripped_title:
        add({"keywords": raw_base})
    return queries


def _score_candidate(product, metadata, title_variants, duration_min):
    cand_title = product.get("title") or ""
    cand_subtitle = product.get("subtitle") or ""
    cand_titles = [_normalize(cand_title)]
    if cand_subtitle:
        cand_titles.append(_normalize("{} {}".format(cand_title, cand_subtitle)))

    best_title_sim = 0.0
    for tv in title_variants:
        for ct in cand_titles:
            if not ct:
                continue
            sim = difflib.SequenceMatcher(None, tv, ct).ratio()
            if tv == ct:
                sim = 1.0
            elif len(tv) >= 6 and (tv in ct or ct in tv):
                sim = max(sim, 0.85)
            best_title_sim = max(best_title_sim, sim)

    cand_lang = (product.get("language") or "").lower()
    our_lang = (metadata.get("language") or "").lower()
    lang_match = not (cand_lang and our_lang) or cand_lang == our_lang

    our_authors = _last_name_tokens(metadata.get("authors"))
    cand_authors = _last_name_tokens([a.get("name", "") for a in product.get("authors") or []])
    author_overlap = len(our_authors & cand_authors)
    author_match = author_overlap > 0 if (our_authors and cand_authors) else False
    # also allow matching author name inside candidate title/narrators (e.g. comedians/podcasts/labels)
    if not author_match and our_authors:
        cand_full = _normalize(
            " ".join(
                [cand_title, cand_subtitle]
                + [n.get("name", "") for n in product.get("narrators") or []]
            )
        )
        if any(len(tok) >= 4 and tok in cand_full.split() for tok in our_authors):
            author_match = True

    our_narrators = _last_name_tokens(metadata.get("narrators"))
    cand_narrators = _last_name_tokens([n.get("name", "") for n in product.get("narrators") or []])
    narrator_match = bool(our_narrators & cand_narrators)

    cand_dur = product.get("runtime_length_min")
    dur_score = 0.0
    dur_diff = None
    dur_mismatch = False
    if cand_dur and duration_min:
        dur_diff = abs(float(cand_dur) - float(duration_min))
        rel_diff = dur_diff / max(float(duration_min), 1.0)
        if dur_diff <= 5 or rel_diff <= 0.05:
            dur_score = 0.25
        elif dur_diff <= 15 or rel_diff <= 0.15:
            dur_score = 0.12
        elif dur_diff > 30 and rel_diff > 0.35:
            dur_score = -0.25
            dur_mismatch = True

    year_score = 0.0
    our_year = str(metadata.get("publishedYear") or "")
    cand_year = str(product.get("release_date") or "")[:4]
    if our_year and cand_year and our_year == cand_year:
        year_score = 0.05

    score = best_title_sim
    if author_match:
        score += 0.35
    elif our_authors and cand_authors:
        score -= 0.30
    if narrator_match:
        score += 0.15
    if not lang_match:
        score -= 0.50
    score += dur_score + year_score

    return {
        "asin": product.get("asin"),
        "title": cand_title,
        "authors": [a.get("name", "") for a in product.get("authors") or []],
        "narrators": [n.get("name", "") for n in product.get("narrators") or []],
        "language": cand_lang,
        "runtime_min": cand_dur,
        "dur_diff": round(dur_diff, 1) if dur_diff is not None else None,
        "dur_mismatch": dur_mismatch,
        "title_sim": round(best_title_sim, 3),
        "author_match": author_match,
        "narrator_match": narrator_match,
        "lang_match": lang_match,
        "score": round(score, 3),
    }


def lookup_asin(metadata, raw_title=None, session=None, timeout=10):
    """Look up the best matching Audible ASIN for metadata.

    Returns (asin, match_info). asin is None if no confident match is found.
    """
    import requests

    http = session or requests.Session()
    markets = AUDIBLE_MARKETS.get(metadata.get("language") or "", ("de",))
    title_variants = _title_variants(metadata, raw_title)
    chapters = metadata.get("chapters") or []
    duration_min = (float(chapters[-1]["end"]) / 60.0) if chapters else None
    queries = _search_queries(metadata, raw_title)

    best = None
    seen_asins = set()

    for market in markets:
        url = "https://api.audible.{}/1.0/catalog/products".format(market)
        for query in queries:
            params = {
                "num_results": 5,
                "response_groups": AUDIBLE_RESPONSE_GROUPS,
            }
            params.update(query)
            try:
                resp = http.get(url, params=params, timeout=timeout)
                resp.raise_for_status()
                products = resp.json().get("products") or []
            except (requests.RequestException, ValueError):
                continue

            for product in products:
                asin = product.get("asin")
                if not asin or asin in seen_asins:
                    continue
                seen_asins.add(asin)
                scored = _score_candidate(product, metadata, title_variants, duration_min)
                scored["market"] = market
                if best is None or scored["score"] > best["score"]:
                    best = scored

        # Stop searching fallback markets once we have a strong match
        if best and _is_confident_match(best):
            break

    if best and _is_confident_match(best):
        return best["asin"], best
    return None, best


def _is_confident_match(match):
    return (
        match["lang_match"]
        and not match.get("dur_mismatch")
        and match["title_sim"] >= 0.72
        and (match["author_match"] or (match["narrator_match"] and match["title_sim"] >= 0.9))
        and match["score"] >= 1.35
    )


def parse_title(raw):
    """Return (title, subtitle, series) from an ICE Portal title."""
    title, _, extra = raw.partition(" | ")
    m = SERIES_PREFIX.match(title)
    if m:
        series = "{} #{}".format(m["series"], m["num"])
        return m["title"], "{}, {} {}".format(m["series"], m["kind"], m["num"]), [series]
    m = SERIES_SUFFIX.match(title)
    if m:
        return m["title"], "{} {}".format(m["kind"], m["num"]), ["{} #{}".format(m["title"], m["num"])]
    return title, extra or None, []


def build_chapters(book):
    files = book.get("files", [])
    names = [f.get("title", "").replace("\\,", ",") for f in files]
    if len(names) == 1:
        # single-file titles are often garbled ("Der kleine und der doppele ag")
        names = [book["title"]]
    # "Der Tower, Kapitel 1" -> "Kapitel 1": drop the book title all chapters start with
    common = os.path.commonprefix(names) if len(names) > 1 else ""
    cut = common.rfind(", ") + 2 if ", " in common else 0
    chapters = []
    start = 0.0
    for i, (f, name) in enumerate(zip(files, names)):
        end = start + float(f.get("duration") or 0)
        chapters.append({"start": start, "end": end, "title": name[cut:] or "Kapitel {}".format(i + 1), "id": i})
        start = end
    return chapters


def find_isbn(folder):
    for name in sorted(os.listdir(folder)):
        if not CHAPTER_JSON.search(name):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            m = ISBN_IN_PATH.search(json.load(f).get("path", ""))
        if m:
            return m.group(1)
    return None


def find_book_json(folder):
    """The book page JSON is <slug>.json; the folder may have been renamed (e.g. "deadly-games_EN")."""
    candidates = [n for n in os.listdir(folder)
                  if n.endswith(".json") and n != "metadata.json" and not CHAPTER_JSON.search(n)]
    preferred = os.path.basename(os.path.normpath(folder)) + ".json"
    if preferred in candidates:
        return os.path.join(folder, preferred)
    if len(candidates) == 1:
        return os.path.join(folder, candidates[0])
    return None


def build_metadata(book, isbn=None, folder_name="", asin=None):
    title, subtitle, series = parse_title(book["title"])
    genre = (book.get("subtitle") or "").strip()
    english = "(english)" in genre.lower() or folder_name.endswith("_EN")
    genre = re.sub(r"\s*\(english\)", "", genre, flags=re.I)
    publisher = re.sub(r"^\d{4}\s+(by\s+)?", "", book.get("publisher") or "").split(" / ")[0].strip()
    chapters = build_chapters(book)
    abridged = any(re.search(r"\bgekürzt\b", c["title"], re.I) for c in chapters)

    return {
        "tags": [],
        "chapters": chapters,
        "title": title,
        "subtitle": subtitle,
        "authors": split_names(book.get("author"), single_last_first=True),
        "narrators": split_names(book.get("speaker")),
        "series": series,
        "genres": [genre] if genre else [],
        "publishedYear": book.get("releaseYear") or None,
        "publishedDate": None,
        "publisher": publisher or None,
        "description": book.get("subject") or None,
        "isbn": isbn,
        "asin": asin,
        "language": "English" if english else LANGUAGES.get(book.get("lang"), book.get("lang")),
        "explicit": False,
        "abridged": abridged,
    }


def write_metadata(folder, force=False, lookup=False, session=None):
    """Write <folder>/metadata.json (or fill missing asin when lookup=True). Returns True if updated."""
    target = os.path.join(folder, "metadata.json")
    if not os.path.isdir(folder):
        return False

    book_json = find_book_json(folder)
    raw_title = None
    if os.path.exists(target) and not force:
        if not lookup:
            return False
        with open(target, encoding="utf-8") as f:
            metadata = json.load(f)
        if metadata.get("asin"):
            return False
        if book_json:
            with open(book_json, encoding="utf-8") as f:
                raw_title = json.load(f).get("title")
        asin, _ = lookup_asin(metadata, raw_title=raw_title, session=session)
        if not asin:
            return False
        metadata["asin"] = asin
        with open(target, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        return True

    if not book_json:
        return False
    with open(book_json, encoding="utf-8") as f:
        book = json.load(f)
    if not book.get("files"):
        return False

    metadata = build_metadata(book, find_isbn(folder), os.path.basename(os.path.normpath(folder)))
    if lookup:
        asin, _ = lookup_asin(metadata, raw_title=book.get("title"), session=session)
        if asin:
            metadata["asin"] = asin
    with open(target, "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    return True


def _format_unmatched(match):
    if not match:
        return "no results"
    return "{} ({}, score={}, sim={}, author={}, lang={}, dur_diff={}m)".format(
        match["asin"], match["title"], match["score"], match["title_sim"],
        match["author_match"], match["lang_match"], match["dur_diff"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", nargs="?", default="audiobooks", help="folder with one subfolder per audiobook")
    parser.add_argument("--force", action="store_true", help="overwrite existing metadata.json files")
    parser.add_argument("--asin", action="store_true", help="look up missing ASINs via the Audible catalog API")
    args = parser.parse_args()

    session = None
    if args.asin:
        import requests
        session = requests.Session()

    written = updated_asin = skipped = unmatched = 0
    for name in sorted(os.listdir(args.folder)):
        folder = os.path.join(args.folder, name)
        if not os.path.isdir(folder):
            continue
        target = os.path.join(folder, "metadata.json")
        existed = os.path.exists(target)

        if existed and not args.force:
            if not args.asin:
                skipped += 1
                print("skipped: {} (metadata.json exists)".format(name))
                continue
            with open(target, encoding="utf-8") as f:
                metadata = json.load(f)
            if metadata.get("asin"):
                skipped += 1
                print("skipped: {} (asin exists: {})".format(name, metadata["asin"]))
                continue
            book_json = find_book_json(folder)
            raw_title = None
            if book_json:
                with open(book_json, encoding="utf-8") as f:
                    raw_title = json.load(f).get("title")
            asin, match = lookup_asin(metadata, raw_title=raw_title, session=session)
            if asin:
                metadata["asin"] = asin
                with open(target, "w", encoding="utf-8") as f:
                    json.dump(metadata, f, ensure_ascii=False, indent=2)
                updated_asin += 1
                print("asin: {} -> {} ({}, market={}, score={}, dur_diff={}m)".format(
                    name, asin, match["title"], match["market"], match["score"], match["dur_diff"]
                ))
            else:
                unmatched += 1
                print("unmatched: {} (best: {})".format(name, _format_unmatched(match)))
            continue

        book_json = find_book_json(folder)
        if not book_json:
            skipped += 1
            print("skipped: {} (no ICE Portal data)".format(name))
            continue
        with open(book_json, encoding="utf-8") as f:
            book = json.load(f)
        if not book.get("files"):
            skipped += 1
            print("skipped: {} (no ICE Portal data)".format(name))
            continue

        metadata = build_metadata(book, find_isbn(folder), os.path.basename(os.path.normpath(folder)))
        match_note = ""
        if args.asin:
            asin, match = lookup_asin(metadata, raw_title=book.get("title"), session=session)
            if asin:
                metadata["asin"] = asin
                match_note = " [asin={} ({}, market={}, score={}, dur_diff={}m)]".format(
                    asin, match["title"], match["market"], match["score"], match["dur_diff"]
                )
            else:
                unmatched += 1
                match_note = " [asin not found; best: {}]".format(_format_unmatched(match))

        with open(target, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
        written += 1
        print("written: {}{}".format(name, match_note))

    if args.asin:
        print("{} written, {} asin updated, {} skipped, {} unmatched".format(
            written, updated_asin, skipped, unmatched
        ))
    else:
        print("{} written, {} skipped".format(written, skipped))


if __name__ == "__main__":
    main()
