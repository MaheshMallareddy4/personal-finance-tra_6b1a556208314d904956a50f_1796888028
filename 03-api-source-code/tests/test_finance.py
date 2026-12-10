from dataclasses import FrozenInstanceError
from datetime import date
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

from fastapi.testclient import TestClient
from finance.api import create_app
from finance.database import Database, TransactionRepository
from finance.domain import Expense, Income, Ledger, Transaction, money, parse_money


class DomainTests(unittest.TestCase):
    def test_exact_money(self):
        self.assertEqual(parse_money("0.10") + parse_money("0.20"), 30)
        self.assertEqual(money(-105), "-1.05")
        self.assertEqual(parse_money("9999999999.99"), 999999999999)

    def test_invalid_money(self):
        for value in ("0", "-2", "1.001", "NaN", "Infinity", "x", "10000000000", "", 1.2):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_money(value)

    def test_inheritance_and_immutability(self):
        income = Income(123, 1, date(2026, 12, 8))
        expense = Expense(23, 1, date(2026, 12, 8))
        self.assertIsInstance(income, Transaction)
        self.assertEqual(income.signed_cents + expense.signed_cents, 100)
        with self.assertRaises(FrozenInstanceError):
            income.amount_cents = 10
        with self.assertRaises(TypeError):
            Transaction(1, 1, date.today())

    def test_domain_rejects_invalid_values(self):
        for args in ((0, 1, date.today()), (True, 1, date.today()), (1, 0, date.today()), (1, 1, "2026-12-08")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Expense(*args)

    def test_streaming_summary_and_empty_ledger(self):
        values = (x for x in [Income(10000, 1, date.today()), Expense(250, 2, date.today()),
                              Expense(50, 2, date.today())])
        result = Ledger().summarize(values)
        self.assertEqual((result["income"], result["expense"], result["balance"]), ("100.00", "3.00", "97.00"))
        self.assertEqual(len(result["by_category"]), 2)
        self.assertEqual(Ledger().summarize([])["balance"], "0.00")


class APITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / "test.db")
        self.app = create_app(self.path)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.password = "FictionalDemo!2026"
        self.client.post("/auth/register", json={"username": "alice", "password": self.password})
        login = self.client.post("/auth/login", json={"username": "alice", "password": self.password})
        self.token = login.json()["access_token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.category = self.client.post("/categories", json={"name": "General"}, headers=self.headers).json()["id"]

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def body(self, **overrides):
        return dict(kind="expense", amount="12.50", category_id=self.category,
                    occurred_on="2026-12-08", description="Fictional purchase", **{}) | overrides

    def add(self, **overrides):
        return self.client.post("/transactions", json=self.body(**overrides), headers=self.headers)

    def other_user(self):
        self.client.post("/auth/register", json={"username": "bob", "password": self.password})
        token = self.client.post("/auth/login", json={"username": "bob", "password": self.password}).json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    def test_health_and_documentation(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/docs").status_code, 200)
        spec = self.client.get("/openapi.json").json()
        self.assertIn("/reports/summary", spec["paths"])
        self.assertTrue(spec["paths"]["/transactions"]["post"]["security"])

    def test_registration_duplicate_and_hashing(self):
        response = self.client.post("/auth/register", json={"username": "ALICE", "password": self.password})
        self.assertEqual(response.status_code, 409)
        with self.app.state.database.connect() as connection:
            user = connection.execute("SELECT * FROM users").fetchone()
            self.assertNotIn(self.password, user["password_hash"])
            stored_token = connection.execute("SELECT token_hash FROM sessions").fetchone()[0]
            self.assertNotEqual(stored_token, self.token)
        self.assertNotIn("password", self.client.get("/auth/me", headers=self.headers).json())

    def test_bad_login_and_missing_token(self):
        self.assertEqual(self.client.post("/auth/login", json={"username": "alice", "password": "WrongPassword12"}).status_code, 401)
        self.assertEqual(self.client.get("/transactions").status_code, 401)
        self.assertEqual(self.client.get("/transactions", headers={"Authorization": "Bearer invalid"}).status_code, 401)

    def test_expiry_and_logout(self):
        self.assertEqual(self.client.post("/auth/logout", headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get("/auth/me", headers=self.headers).status_code, 401)
        token = self.client.post("/auth/login", json={"username": "alice", "password": self.password}).json()["access_token"]
        with self.app.state.database.connect() as connection:
            connection.execute("UPDATE sessions SET expires_at=?", (int(time.time()) - 1,))
        self.assertEqual(self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401)

    def test_validation_never_echoes_password(self):
        response = self.client.post("/auth/register", json={"username": "xy", "password": "super-secret-value", "extra": "bad"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("super-secret-value", response.text)
        self.assertNotIn('"input"', response.text)

    def test_complete_transaction_crud(self):
        response = self.add()
        self.assertEqual(response.status_code, 201)
        ident = response.json()["id"]
        url = f"/transactions/{ident}"
        self.assertEqual(self.client.get(url, headers=self.headers).json()["amount"], "12.50")
        updated = self.client.put(url, headers=self.headers, json=self.body(amount="19.99", kind="income"))
        self.assertEqual((updated.status_code, updated.json()["amount"]), (200, "19.99"))
        self.assertEqual(self.client.delete(url, headers=self.headers).status_code, 204)
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.delete(url, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.put(url, headers=self.headers, json=self.body()).status_code, 404)

    def test_invalid_transactions(self):
        for overrides in ({"amount": "-1"}, {"amount": "0.001"}, {"amount": "NaN"}, {"amount": 12.5},
                          {"occurred_on": "2026-02-30"}, {"occurred_on": 0}, {"kind": "refund"},
                          {"category_id": True}, {"description": "a" * 501}, {"extra": "bad"}):
            with self.subTest(overrides=overrides):
                self.assertEqual(self.add(**overrides).status_code, 422)
        self.assertEqual(self.client.get("/reports/summary", headers=self.headers).json()["count"], 0)

    def test_user_isolation_for_every_transaction_operation(self):
        ident = self.add().json()["id"]
        other = self.other_user()
        url = f"/transactions/{ident}"
        self.assertEqual(self.client.get(url, headers=other).status_code, 404)
        self.assertEqual(self.client.put(url, json=self.body(), headers=other).status_code, 404)
        self.assertEqual(self.client.delete(url, headers=other).status_code, 404)
        self.assertEqual(self.client.get("/transactions", headers=other).json()["items"], [])
        self.assertEqual(self.client.get("/reports/summary", headers=other).json()["count"], 0)
        self.assertEqual(self.client.post("/transactions", json=self.body(), headers=other).status_code, 409)
        self.assertEqual(self.client.get("/categories", headers=other).json(), [])
        self.assertEqual(self.client.delete(f"/categories/{self.category}", headers=other).status_code, 404)

    def test_categories_unique_and_reference_protection(self):
        self.assertEqual(self.client.post("/categories", json={"name": " general "}, headers=self.headers).status_code, 409)
        self.assertEqual(self.client.post("/categories", json={"name": "  "}, headers=self.headers).status_code, 422)
        self.add()
        self.assertEqual(self.client.delete(f"/categories/{self.category}", headers=self.headers).status_code, 409)
        self.assertEqual(self.add(category_id=99999).status_code, 409)
        other = self.other_user()
        result = self.client.post("/categories", json={"name": "General"}, headers=other)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(self.client.delete(f"/categories/{result.json()['id']}", headers=other).status_code, 204)

    def test_filtered_paginated_order_and_date_boundaries(self):
        self.add(amount="1.00", occurred_on="2026-11-30")
        first = self.add(amount="2.00", occurred_on="2026-12-01").json()["id"]
        second = self.add(amount="3.00", occurred_on="2026-12-01", kind="income").json()["id"]
        items = self.client.get("/transactions?limit=1", headers=self.headers).json()["items"]
        self.assertEqual(items[0]["id"], second)
        items = self.client.get("/transactions?limit=1&offset=1", headers=self.headers).json()["items"]
        self.assertEqual(items[0]["id"], first)
        items = self.client.get(f"/transactions?start=2026-12-01&end=2026-12-01&kind=income&category_id={self.category}", headers=self.headers).json()["items"]
        self.assertEqual([i["id"] for i in items], [second])

    def test_invalid_filters_and_pagination(self):
        for query in ("limit=101", "limit=0", "offset=-1", "kind=other", "category_id=0", "start=bad", "start=2026-12-02&end=2026-12-01"):
            with self.subTest(query=query):
                self.assertEqual(self.client.get("/transactions?" + query, headers=self.headers).status_code, 422)

    def test_exact_report_with_filters(self):
        self.add(kind="income", amount="100.00")
        self.add(amount="0.10")
        self.add(amount="0.20")
        self.add(amount="1.00", occurred_on="2026-11-30")
        report = self.client.get("/reports/summary?start=2026-12-01&end=2026-12-31", headers=self.headers).json()
        self.assertEqual((report["income"], report["expense"], report["balance"], report["count"]), ("100.00", "0.30", "99.70", 3))
        self.assertEqual(report["by_category"][0]["balance"], "99.70")
        self.assertEqual(report["currency"], "INR")

    def test_persistence_after_app_restart(self):
        ident = self.add().json()["id"]
        with TestClient(create_app(self.path)) as restarted:
            self.assertEqual(restarted.get(f"/transactions/{ident}", headers=self.headers).json()["amount"], "12.50")

    def test_sql_constraints_enforced_independently(self):
        for values in ((1, self.category, "expense", -1, "2026-12-08"),
                       (1, self.category, "expense", 1.5, "2026-12-08"),
                       (1, self.category, "bad", 100, "2026-12-08"),
                       (1, self.category, "expense", 100, "2026-02-30"),
                       (1, 99999, "expense", 100, "2026-12-08")):
            with self.subTest(values=values), self.assertRaises(sqlite3.IntegrityError):
                with self.app.state.database.connect() as connection:
                    connection.execute("INSERT INTO transactions(user_id,category_id,kind,amount_cents,occurred_on) VALUES(?,?,?,?,?)", values)
        self.other_user()
        with self.assertRaises(sqlite3.IntegrityError), self.app.state.database.connect() as connection:
            connection.execute("INSERT INTO transactions(user_id,category_id,kind,amount_cents,occurred_on) VALUES(2,?,'income',100,'2026-12-08')", (self.category,))

    def test_sql_injection_is_data(self):
        attack = "salary'); DROP TABLE users; --"
        category = self.client.post("/categories", headers=self.headers, json={"name": attack})
        self.assertEqual(category.status_code, 201)
        self.assertEqual(self.client.get("/auth/me", headers=self.headers).status_code, 200)

    def test_parallel_writes_are_not_lost(self):
        repository = TransactionRepository(Database(self.path))
        def write(_):
            return repository.save(1, Income(10, self.category, date(2026, 12, 8)))
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(len(list(pool.map(write, range(20)))), 20)
        result = repository.report(1)
        self.assertEqual((result["count"], result["income"]), (20, "2.00"))

    def test_date_index_available(self):
        with self.app.state.database.connect() as connection:
            plan = connection.execute("EXPLAIN QUERY PLAN SELECT * FROM transactions WHERE user_id=? AND occurred_on>=? ORDER BY occurred_on DESC,id DESC LIMIT 50", (1, "2026-12-01")).fetchall()
            self.assertIn("idx_tx_user_date", " ".join(str(tuple(row)) for row in plan))


if __name__ == "__main__":
    unittest.main()
