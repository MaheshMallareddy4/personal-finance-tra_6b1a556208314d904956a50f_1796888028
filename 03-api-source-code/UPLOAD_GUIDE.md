# Files to submit for the supplied deliverable rows

Run `python scripts/package_deliverables.py` in the project environment to
rebuild these files. The four files under `uploads/` use accepted extensions.

| Deliverable row | Due | Submit | Mode / target | Required |
|---|---|---|---|---|
| Core Logic Implementation | Week 1 | `uploads/01-core-logic-implementation/core-logic.zip` | File upload / Git | Yes |
| Database Documentation | Week 1 | `uploads/02-database-documentation/database-documentation.md` | File upload / S3 | Yes |
| API Source Code | Week 2 | `uploads/03-api-source-code/finance-tracker-api.zip` | File upload / Git | Yes |
| API Specification | Week 2 | `uploads/04-api-specification/openapi.json` | File upload / S3 | Yes |
| Live API URL | Week 2 | Your actual public API origin after deployment | URL input | Yes |
| Demo Video | Week 2 | Your published, viewable video link | URL input | No |

The platform's Git/S3 targets route the uploaded files; these names do not request
that you manually upload to an unrelated S3 bucket. Use each matching row in your
capstone page. Do not upload the full workspace, `.venv`, a database or a URL text
file. The database document includes the ER diagram and complete SQL schema; the
API ZIP includes the full runnable project, tests and deployment instructions.

`uploads/manifest.json` records the row IDs, required flag, filenames, sizes,
SHA-256 checksums and preparation status. It is a local checklist, not a server
submission response. File preparation does not change a platform row from pending
to submitted. No capstone upload, Git push or cloud deployment has been performed.

The criterion weights total 100 points. The file-based artifacts cover OOP (25),
algorithms (20), database design (20) and API functionality (20). Git workflow (10)
requires real history; deployment (5) requires the accessible public API. The
evaluator can still consider live behavior when assessing API functionality.
