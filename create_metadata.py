"""Create an Audiobookshelf metadata.json for every downloaded ICE Portal audiobook.

Usage: python create_metadata.py [audiobooks-folder] [--force]

Existing metadata.json files are kept unless --force is given.
"""
import argparse
import json
import os
import re

LANGUAGES = {"de": "German", "en": "English"}

# "Benjamin Blümchen, Folge 162: Ärger mit Rudi Raffke", "The Maple Tree Lodge Hotel, Book 1: Coming Home ..."
SERIES_PREFIX = re.compile(r"^(?P<series>.+?),? (?P<kind>Folge|Band|Book|Fall|Episode) (?P<num>\d+(?:\.\d+)?): (?P<title>.+)$")
# "Das schwarze Element - Band 1"
SERIES_SUFFIX = re.compile(r"^(?P<title>.+) - (?P<kind>Folge|Band|Book|Teil) (?P<num>\d+(?:\.\d+)?)$")
# chapter paths look like ".../der-tower/20260923-101615/9783732479740_001.m4a"
ISBN_IN_PATH = re.compile(r"/(97[89]\d{10})[_-]")
CHAPTER_JSON = re.compile(r"\.\d+\.json$")


def split_names(names):
    if not names:
        return []
    parts = re.split(r",|\s+und\s+|\s+&\s+", names)
    return [p.strip() for p in parts if p.strip() and p.strip() != "u.v.m."]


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


def build_metadata(book, isbn=None, folder_name=""):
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
        "authors": split_names(book.get("author")),
        "narrators": split_names(book.get("speaker")),
        "series": series,
        "genres": [genre] if genre else [],
        "publishedYear": book.get("releaseYear") or None,
        "publishedDate": None,
        "publisher": publisher or None,
        "description": book.get("subject") or None,
        "isbn": isbn,
        "asin": None,
        "language": "English" if english else LANGUAGES.get(book.get("lang"), book.get("lang")),
        "explicit": False,
        "abridged": abridged,
    }


def write_metadata(folder, force=False):
    """Write <folder>/metadata.json. Returns True if a file was written."""
    target = os.path.join(folder, "metadata.json")
    if not os.path.isdir(folder) or (os.path.exists(target) and not force):
        return False
    book_json = find_book_json(folder)
    if not book_json:
        return False
    with open(book_json, encoding="utf-8") as f:
        book = json.load(f)
    if not book.get("files"):
        return False

    metadata = build_metadata(book, find_isbn(folder), os.path.basename(os.path.normpath(folder)))
    with open(target, "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", nargs="?", default="audiobooks", help="folder with one subfolder per audiobook")
    parser.add_argument("--force", action="store_true", help="overwrite existing metadata.json files")
    args = parser.parse_args()

    written = skipped = 0
    for name in sorted(os.listdir(args.folder)):
        folder = os.path.join(args.folder, name)
        if not os.path.isdir(folder):
            continue
        if write_metadata(folder, args.force):
            written += 1
            print("written: {}".format(name))
        else:
            skipped += 1
            exists = os.path.exists(os.path.join(folder, "metadata.json"))
            print("skipped: {} ({})".format(name, "metadata.json exists" if exists else "no ICE Portal data"))
    print("{} written, {} skipped".format(written, skipped))


if __name__ == "__main__":
    main()
