"""
build_places_db.py — builds the local world atlas, data/places.sqlite.

Source: GeoNames (https://www.geonames.org), licensed CC BY 4.0.
  cities500.zip         every populated place with 500+ inhabitants (~240,000)
  admin1CodesASCII.txt  region names (states, provinces, Länder...)
  countryInfo.txt       country names

Run once (downloads ~14 MB, takes about a minute):

    .venv\\Scripts\\python tools\\build_places_db.py

or, if you already have the three files in a folder:

    .venv\\Scripts\\python tools\\build_places_db.py --source path\\to\\folder

The database stores each place once, plus a search table of every Latin-
script name it's known by (Lisboa, Muenchen, Sao Paulo...), lower-cased and
with accents removed, so typing the start of any of them finds it.
"""

import argparse
import sqlite3
import sys
import tempfile
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATABASE = ROOT / "data" / "places.sqlite"
BASE_URL = "https://download.geonames.org/export/dump/"
FILES = ["cities500.zip", "admin1CodesASCII.txt", "countryInfo.txt"]
MAX_NAMES_PER_PLACE = 25
# Big cities are the ones people type in other languages (München, Lisboa,
# Nueva York), and they have hundreds of names, so they keep all of them.
BIG_CITY = 100_000


def fold(text):
    """'São Paulo' -> 'sao paulo'. Must match places.fold()."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().replace("ß", "ss").split())


def is_latin(text):
    return all(ord(c) < 0x250 or c in " -'’.()" for c in text)


def download(folder):
    for name in FILES:
        target = folder / name
        if target.exists():
            continue
        print(f"Downloading {name}…")
        request = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "BirthChartExplorer/0.1"})
        with urllib.request.urlopen(request, timeout=120) as response:
            target.write_bytes(response.read())


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip() and not line.startswith("#"):
                yield line.rstrip("\n").split("\t")


def build(folder):
    countries = {cols[0]: cols[4] for cols in read_lines(folder / "countryInfo.txt")}
    regions = {cols[0]: cols[1] for cols in read_lines(folder / "admin1CodesASCII.txt")}

    with zipfile.ZipFile(folder / "cities500.zip") as archive:
        archive.extract("cities500.txt", folder)

    DATABASE.parent.mkdir(exist_ok=True)
    temporary = DATABASE.with_suffix(".building")
    temporary.unlink(missing_ok=True)
    db = sqlite3.connect(temporary)
    db.executescript("""
        CREATE TABLE places (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            region TEXT,
            country TEXT,
            country_code TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            population INTEGER,
            timezone TEXT
        );
        CREATE TABLE names (
            key TEXT NOT NULL,
            place_id INTEGER NOT NULL,
            is_primary INTEGER NOT NULL
        );
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
    """)

    places, names = [], []
    for cols in read_lines(folder / "cities500.txt"):
        (geoname_id, name, ascii_name, alternates, lat, lon, _fclass, _fcode, cc,
         _cc2, admin1, *_rest) = cols[:12]
        population = int(cols[14] or 0)
        timezone = cols[17]
        places.append((int(geoname_id), name, regions.get(f"{cc}.{admin1}", ""),
                       countries.get(cc, cc), cc, float(lat), float(lon), population, timezone))

        keys = {fold(name): 1}
        for candidate in [ascii_name] + alternates.split(","):
            candidate = candidate.strip()
            if candidate and len(candidate) <= 60 and is_latin(candidate):
                key = fold(candidate)
                if key and key not in keys and (population >= BIG_CITY or len(keys) < MAX_NAMES_PER_PLACE):
                    keys[key] = 0
        names.extend((key, int(geoname_id), primary) for key, primary in keys.items())

    db.executemany("INSERT INTO places VALUES (?,?,?,?,?,?,?,?,?)", places)
    db.executemany("INSERT INTO names VALUES (?,?,?)", names)
    db.execute("CREATE INDEX names_key ON names(key)")
    db.execute("INSERT INTO meta VALUES ('source', 'GeoNames cities500 (CC BY 4.0)')")
    db.execute("INSERT INTO meta VALUES ('places', ?)", (str(len(places)),))
    db.commit()
    db.execute("VACUUM")
    db.close()
    DATABASE.unlink(missing_ok=True)
    temporary.rename(DATABASE)
    (folder / "cities500.txt").unlink(missing_ok=True)
    size = DATABASE.stat().st_size / 1e6
    print(f"Built {DATABASE} with {len(places):,} places and {len(names):,} names ({size:.0f} MB).")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, help="folder that already contains the GeoNames files")
    arguments = parser.parse_args()
    if arguments.source:
        build(arguments.source)
    else:
        with tempfile.TemporaryDirectory() as folder:
            download(Path(folder))
            build(Path(folder))


if __name__ == "__main__":
    sys.exit(main())
