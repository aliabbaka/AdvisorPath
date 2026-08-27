"""
load_resources_csv.py

Loads a CLEANED resources CSV (same columns extract_cs_resources.py
produces: year_tab, title, url, description, tags, type,
duplicate_of_row, verified) directly into advisorpath.db's `resources`
table.

This replaces resources_csv_to_sql.py from the old Supabase version, which
doesn't work here — it generates Postgres array syntax like
'{"tag1","tag2"}' for the tags column, but this database is SQLite, where
tags are just a plain comma-separated string (see db.py). Python's sqlite3
module takes plain values directly, so there's no SQL text to generate at
all this time — just straight inserts.

This does NOT decide what's relevant, dedupe, or verify links — that's the
review pass you already know from before. Run this only on a CSV you've
already cleaned in a spreadsheet.

Usage:
    python3 load_resources_csv.py resources_cleaned.csv
"""

import csv
import re
import sys

import db

ALLOWED_TYPES = {
    "codepath_track", "open_source_repo", "internship", "club",
    "article", "sandbox_project", "competition", "fellowship", "course",
}


def slugify(title):
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:60] or "resource"


def load(csv_path):
    db.init_db()
    conn = db.get_connection()
    existing_ids = {row["id"] for row in conn.execute("SELECT id FROM resources")}

    inserted = 0
    skipped_dupes = 0
    skipped_bad = 0

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("duplicate_of_row", "").strip():
                skipped_dupes += 1
                continue

            title = row.get("title", "").strip()
            url = row.get("url", "").strip()
            if not title or not url:
                skipped_bad += 1
                continue

            base_id = slugify(title)
            resource_id = base_id
            suffix = 2
            while resource_id in existing_ids:
                resource_id = f"{base_id}-{suffix}"
                suffix += 1
            existing_ids.add(resource_id)

            type_value = row.get("type", "").strip()
            if type_value not in ALLOWED_TYPES:
                type_value = "article"

            tags = row.get("tags", "").replace(";", ",")  # the PDF extractor used ';' as separator

            conn.execute(
                "INSERT INTO resources (id, title, type, url, description, tags) VALUES (?, ?, ?, ?, ?, ?)",
                (resource_id, title, type_value, url, row.get("description", "").strip(), tags),
            )
            inserted += 1

    conn.commit()
    conn.close()
    print(f"Inserted {inserted} resources into advisorpath.db.")
    print(f"Skipped {skipped_dupes} rows flagged as duplicates, {skipped_bad} rows missing a title or url.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 load_resources_csv.py <cleaned.csv>")
        sys.exit(1)
    load(sys.argv[1])
