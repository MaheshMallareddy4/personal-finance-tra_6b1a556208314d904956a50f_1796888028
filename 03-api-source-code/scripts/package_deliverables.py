"""Regenerate tested artifacts in the exact accepted submission formats."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from finance.api import create_app


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def archive(path: Path, files: list[Path]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as output:
        for source in sorted(files):
            output.write(source, source.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(path) as output:
        if output.testzip() is not None:
            raise RuntimeError("Archive integrity failure")


def main():
    result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                            cwd=ROOT, capture_output=True, text=True, timeout=180)
    log = result.stdout + result.stderr
    print(log)
    if result.returncode:
        raise SystemExit("Tests failed; submission packages were not rebuilt.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write(ROOT / "docs/TEST_RESULTS.md", f"""# Executed test evidence

Generated at {now} using Python {platform.python_version()} on {platform.system()}.
Command: `python -m unittest discover -s tests -v`. Exit code: {result.returncode}.

The suite covers domain inheritance/immutability, exact money, invalid inputs,
transaction CRUD, authentication and token expiry/revocation, per-user isolation,
category references, date filters/pagination, reports, persistence, SQL constraints,
injection-as-data, parallel writes and use of the date index.

```text
{log.strip()}
```

These are local automated checks. They do not establish a Git commit history,
public deployment, cloud persistence or a published demo video.
""")
    schema = (ROOT / "finance/schema.sql").read_text(encoding="utf-8")
    write(ROOT / "docs/DATABASE_DOCUMENTATION.md", """# Database documentation

## ER diagram

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : authenticates
    USERS ||--o{ CATEGORIES : owns
    USERS ||--o{ TRANSACTIONS : records
    CATEGORIES ||--o{ TRANSACTIONS : classifies
    USERS {
        integer id PK
        text username UK
        text password_hash
        text currency
    }
    SESSIONS {
        text token_hash PK
        integer user_id FK
        integer expires_at
    }
    CATEGORIES {
        integer id PK
        integer user_id FK
        text name
    }
    TRANSACTIONS {
        integer id PK
        integer user_id FK
        integer category_id FK
        text kind
        integer amount_cents
        text occurred_on
        text description
    }
```

Plain-text relationship view for renderers without Mermaid:

```text
users (1) ---- (0..many) sessions
users (1) ---- (0..many) categories
users (1) ---- (0..many) transactions
categories (1) ---- (0..many) transactions
transaction(user_id, category_id) -> category(user_id, id)
```

Every session, category and transaction belongs to exactly one user. Every
transaction belongs to exactly one category owned by that same user. Categories
and users may exist with no transactions. A session references only its owner.

## Data dictionary and integrity

| Table | Key and constraints | Purpose |
|---|---|---|
| users | integer PK; case-insensitive unique username (3-40); NOT NULL password_hash and three-character currency | account identity and a single currency label |
| sessions | token_hash PK; user FK; expiry in Unix seconds | one-hour revocable bearer sessions; raw tokens never stored |
| categories | integer PK; user FK; case-insensitive unique (user_id,name); unique (user_id,id) | per-user classification; trimmed names, 1-60 characters |
| transactions | integer PK; user FK; composite category ownership FK; positive integer amount; kind/date/description checks | financial records in exact minor units |

Users and categories are separate entities rather than names repeated in each
transaction. Category labels are not duplicated in transaction rows; user currency
is stored once per account. `user_id` on transactions is an intentional ownership
key used in both filtering and the composite foreign key. Independent tests verify
that SQL rejects another user's category even when the API is bypassed.

Transactions store only positive amounts and an income/expense kind. The app
applies the sign. Amounts support 0.01 through 9,999,999,999.99 with two decimal
places; SQL stores 1 through 999,999,999,999 minor units. Dates use YYYY-MM-DD
without timezones. The date CHECK rejects nonexistent dates. No exchange rates
or currencies with different minor-unit precision are modeled.

Foreign keys are enabled on every connection. Category deletion is restricted
while referenced; users/sessions have cascade ownership references, though no
user-delete endpoint is exposed. Passwords are salted scrypt hashes; only SHA-256
digests of random 256-bit bearer tokens are persisted. Do not store plaintext
passwords or tokens in exports, repositories or evaluation attachments.

## SQL schema (the exact file used at startup)

```sql
""" + schema + """```

## Query behavior and transaction boundaries

All values are passed through SQLite placeholders. The only dynamic SQL fragments
are internal allowlisted filter clauses. Financial record reads and writes are
scoped to the authenticated user_id.
Writes run inside explicit connection transactions, roll back on exceptions, and
close their connection. WAL plus a 10-second busy timeout supports modest local
concurrency; SQLite serializes writers. There is no shared connection across threads.

The date index supports user/date filtering and stable date+ID pagination; the
category index helps user/category/date queries. Deep OFFSET scans cost additional
work. The report streams all matching rows to a one-pass dictionary aggregation
(O(n) time, O(k) category storage). Very large datasets would benefit from dedicated
SQL aggregates or precomputed summaries; the current design demonstrates the
required Python data structures without materializing the full transaction list.

Example parameterized read:

```sql
SELECT * FROM transactions
WHERE user_id = ? AND occurred_on >= ? AND occurred_on <= ?
ORDER BY occurred_on DESC, id DESC LIMIT ? OFFSET ?;
```

Initialization is idempotent schema v1 creation, not a migration system. Use a
durable disk and one service instance for deployment; retain backups. See the
deployment guide for WAL-safe backups and future schema changes.
""")
    spec = create_app().openapi()
    write(ROOT / "docs/openapi.json", json.dumps(spec, indent=2) + "\n")
    write(ROOT / "docs/CORE_LOGIC.md", """# Core logic deliverable

`finance/domain.py` is independently runnable with Python 3.12 and no third-party
packages. It contains the abstract immutable Transaction, Income and Expense
subclasses, strict decimal-string parsing and the one-pass Ledger report.

The core ZIP is a subset of the same source in the complete API ZIP. Run
`python examples/core_demo.py` from the extracted core ZIP directory. The complete
API ZIP also includes the domain and integration tests plus actual test evidence.
Aggregation is O(n) time and O(k) space for k category buckets; money uses integer
minor units and serialized decimal strings.
""")
    write(ROOT / "examples/core_demo.py", """from datetime import date
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance.domain import Expense, Income, Ledger, parse_money

records = [Income(parse_money("500.00"), 1, date(2026, 12, 8)),
           Expense(parse_money("125.50"), 2, date(2026, 12, 8))]
print(Ledger().summarize(records))
""")

    uploads = ROOT / "uploads"
    core = uploads / "01-core-logic-implementation/core-logic.zip"
    database = uploads / "02-database-documentation/database-documentation.md"
    source = uploads / "03-api-source-code/finance-tracker-api.zip"
    specification = uploads / "04-api-specification/openapi.json"
    archive(core, [ROOT / x for x in ("finance/__init__.py", "finance/domain.py",
                                     "docs/CORE_LOGIC.md", "examples/core_demo.py")])
    write(database, (ROOT / "docs/DATABASE_DOCUMENTATION.md").read_text(encoding="utf-8"))
    write(specification, (ROOT / "docs/openapi.json").read_text(encoding="utf-8"))
    files = [ROOT / x for x in ("README.md", "UPLOAD_GUIDE.md", "requirements.txt",
                                "requirements-dev.txt", "Dockerfile", "compose.yaml", ".gitignore", ".dockerignore")]
    for folder, patterns in {"finance": ("*.py", "*.sql"), "tests": ("*.py",),
                             "scripts": ("*.py",), "examples": ("*.py",),
                             "docs": ("*.md", "*.json"), ".github/workflows": ("*.yml",)}.items():
        for pattern in patterns:
            files.extend((ROOT / folder).glob(pattern))
    archive(source, files)
    entries = []
    rows = [
        ("6b17f11cb2609e4f78867d4b", "Core Logic Implementation", core, "git", 1),
        ("6b17f11cb2609e4f78867d4c", "Database Documentation", database, "s3", 1),
        ("6b17f11cb2609e4f78867d4d", "API Source Code", source, "git", 2),
        ("6b17f11cb2609e4f78867d4e", "API Specification", specification, "s3", 2),
    ]
    for ident, title, path, target, week in rows:
        entries.append({"_id": ident, "title": title, "isRequired": True, "dueWeek": week,
                        "submissionMode": "file_upload", "uploadTarget": target,
                        "folderSlug": path.parent.name, "file": path.relative_to(uploads).as_posix(),
                        "sizeBytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "preparationStatus": "ready", "platformStatus": "not_uploaded_by_this_package"})
    for ident, title, slug, required, rule in [
        ("6b17f11cb2609e4f78867d4f", "Live API URL", "05-live-api-url", True, "public_http_url"),
        ("6b17f11cb2609e4f78867d50", "Demo Video", "06-demo-video", False, "video_platform_url"),
    ]:
        entries.append({"_id": ident, "title": title, "folderSlug": slug, "isRequired": required,
                        "dueWeek": 2, "submissionMode": "url_input", "urlValidationRule": rule,
                        "url": None, "preparationStatus": "requires_user_deployment" if required else "optional_not_recorded"})
    write(uploads / "manifest.json", json.dumps({"project": "Personal Finance Tracker API with OOP and SQL",
          "generatedAtUTC": now, "deliverables": entries, "gitHistory": "requires_real_repository_history"}, indent=2) + "\n")
    write(uploads / "START-HERE.txt", (ROOT / "UPLOAD_GUIDE.md").read_text(encoding="utf-8"))
    archive(ROOT / "dist/finance-tracker-submission-pack.zip",
            [ROOT / "UPLOAD_GUIDE.md", *[p for p in uploads.rglob("*") if p.is_file()]])
    for _, title, path, _, _ in rows:
        print(f"READY {title}: {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
