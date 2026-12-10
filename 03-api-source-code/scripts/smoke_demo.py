"""Exercise a running local or public API using fictional, disposable records."""
import argparse
import json
import secrets
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url", help="Actual API origin, for example http://127.0.0.1:8000")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    token = None

    def call(method, path, body=None, expected=200):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                         headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                if response.status != expected:
                    raise RuntimeError(f"{method} {path}: expected {expected}, received {response.status}")
                raw = response.read()
                value = json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{method} {path}: HTTP {exc.code}") from exc
        print(f"PASS {method} {path}: {expected}")
        return value

    call("GET", "/health")
    user = {"username": "demo_" + secrets.token_hex(6), "password": secrets.token_urlsafe(24)}
    call("POST", "/auth/register", user, 201)
    token = call("POST", "/auth/login", user)["access_token"]
    call("GET", "/auth/me")
    category = call("POST", "/categories", {"name": "Demo"}, 201)["id"]
    common = {"category_id": category, "occurred_on": "2026-12-08", "description": "Fictional demo record"}
    income = call("POST", "/transactions", {**common, "kind": "income", "amount": "500.00"}, 201)["id"]
    expense = call("POST", "/transactions", {**common, "kind": "expense", "amount": "125.50"}, 201)["id"]
    call("GET", f"/transactions/{expense}")
    call("GET", "/transactions?start=2026-12-01&end=2026-12-31&limit=10")
    report = call("GET", "/reports/summary?start=2026-12-01&end=2026-12-31")
    if report["balance"] != "374.50":
        raise RuntimeError("Unexpected report balance")
    call("PUT", f"/transactions/{expense}", {**common, "kind": "expense", "amount": "130.00"})
    report = call("GET", "/reports/summary")
    if report["balance"] != "370.00":
        raise RuntimeError("Updated transaction was not reflected in report")
    call("DELETE", f"/transactions/{income}", expected=204)
    call("DELETE", f"/transactions/{expense}", expected=204)
    call("DELETE", f"/categories/{category}", expected=204)
    call("POST", "/auth/logout", expected=204)
    print("Demo passed. Fictional transactions/category removed; demo account remains.")


if __name__ == "__main__":
    main()
