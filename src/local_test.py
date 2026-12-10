"""Local unit tests for Equipment Loans Lambda handler (CRUD, Web UI, Security, Failure Handling)."""

from __future__ import annotations

import json
import os
import unittest
from typing import Any
from unittest.mock import patch

from src.lambda_function import ClientError, lambda_handler


def _build_client_error(code: str = "ResourceNotFoundException", message: str = "Table not found") -> Exception:
    """Create a botocore-compatible ClientError (or fallback Exception if boto3 is absent)."""
    err_response = {"Error": {"Code": code, "Message": message}}
    try:
        return ClientError(err_response, "DescribeTable")  # type: ignore[arg-type]
    except TypeError:
        exc = ClientError(message)
        setattr(exc, "response", err_response)
        return exc


class _FakeDynamoTable:
    """Minimal in-memory mock of boto3 DynamoDB Table for offline verification."""

    table_status = "ACTIVE"

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    def put_item(self, Item: dict[str, Any]) -> dict[str, Any]:
        self._items[Item["loan_id"]] = dict(Item)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def scan(self) -> dict[str, Any]:
        return {"Items": [dict(v) for v in self._items.values()]}

    def get_item(self, Key: dict[str, str]) -> dict[str, Any]:
        item = self._items.get(Key["loan_id"])
        return {"Item": dict(item)} if item else {}

    def update_item(
        self,
        Key: dict[str, str],
        UpdateExpression: str,
        ExpressionAttributeNames: dict[str, str],
        ExpressionAttributeValues: dict[str, Any],
        ReturnValues: str = "ALL_NEW",
    ) -> dict[str, Any]:
        item = self._items[Key["loan_id"]]
        for placeholder, attr_name in ExpressionAttributeNames.items():
            val_key = ":" + placeholder.lstrip("#")
            item[attr_name] = ExpressionAttributeValues[val_key]
        return {"Attributes": dict(item)}

    def delete_item(self, Key: dict[str, str]) -> dict[str, Any]:
        self._items.pop(Key["loan_id"], None)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}


class _FailingDynamoTable:
    """Mock table simulating DynamoDB outage / missing table."""

    @property
    def table_status(self) -> str:
        raise _build_client_error("ResourceNotFoundException", "Simulated missing table")

    def scan(self) -> dict[str, Any]:
        raise _build_client_error("ProvisionedThroughputExceededException", "Simulated DynamoDB outage")


def _make_event(
    method: str,
    path: str,
    body: dict[str, Any] | str | None = None,
    headers: dict[str, str] | None = None,
    query: dict[str, str] | None = None,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
    }
    if headers is not None:
        event["headers"] = headers
    if query is not None:
        event["queryStringParameters"] = query
    if body is not None:
        event["body"] = body if isinstance(body, str) else json.dumps(body)
    return event


class TestEquipmentLoansAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.table = _FakeDynamoTable()

    def test_web_ui_dashboard_and_security_headers(self) -> None:
        res = lambda_handler(_make_event("GET", "/"), table_override=self.table)
        self.assertEqual(res["statusCode"], 200)
        self.assertIn("text/html", res["headers"]["Content-Type"])
        self.assertEqual(res["headers"]["X-Content-Type-Options"], "nosniff")
        self.assertEqual(res["headers"]["X-Frame-Options"], "DENY")
        self.assertIn("Equipment Loans Serverless Portal", res["body"])

    def test_cors_preflight_options(self) -> None:
        res = lambda_handler(_make_event("OPTIONS", "/loans"), table_override=self.table)
        self.assertEqual(res["statusCode"], 204)
        self.assertIn("X-API-Key", res["headers"]["Access-Control-Allow-Headers"])
        self.assertIn("DELETE", res["headers"]["Access-Control-Allow-Methods"])

    def test_health_check_ok(self) -> None:
        res = lambda_handler(_make_event("GET", "/health"), table_override=self.table)
        self.assertEqual(res["statusCode"], 200)
        body = json.loads(res["body"])
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["table_status"], "ACTIVE")

    def test_health_check_unhealthy_when_table_missing_and_autocreate_disabled(self) -> None:
        with patch.dict(os.environ, {"AUTO_CREATE_TABLE": "false"}, clear=False):
            res = lambda_handler(_make_event("GET", "/health"), table_override=_FailingDynamoTable())
        self.assertEqual(res["statusCode"], 503)
        body = json.loads(res["body"])
        self.assertEqual(body["status"], "unhealthy")

    def test_full_crud_lifecycle(self) -> None:
        # 1. CREATE
        create_res = lambda_handler(
            _make_event(
                "POST",
                "/loans",
                {
                    "borrower_name": "Budi Santoso",
                    "borrower_id": "220123456",
                    "equipment_name": "Oscilloscope Rigol DS1054Z",
                    "quantity": 1,
                    "due_date": "2026-12-20",
                },
            ),
            table_override=self.table,
        )
        self.assertEqual(create_res["statusCode"], 201)
        created = json.loads(create_res["body"])["item"]
        loan_id = created["loan_id"]
        self.assertEqual(created["status"], "BORROWED")

        # 2. READ (List & Detail)
        list_res = lambda_handler(_make_event("GET", "/loans"), table_override=self.table)
        self.assertEqual(list_res["statusCode"], 200)
        list_body = json.loads(list_res["body"])
        self.assertEqual(list_body["count"], 1)
        self.assertEqual(list_body["summary"], {"total": 1, "borrowed": 1, "returned": 0})

        get_res = lambda_handler(_make_event("GET", f"/loans/{loan_id}"), table_override=self.table)
        self.assertEqual(get_res["statusCode"], 200)
        self.assertEqual(json.loads(get_res["body"])["item"]["borrower_name"], "Budi Santoso")

        # 3. UPDATE
        update_res = lambda_handler(
            _make_event("PUT", f"/loans/{loan_id}", {"status": "RETURNED"}),
            table_override=self.table,
        )
        self.assertEqual(update_res["statusCode"], 200)
        updated = json.loads(update_res["body"])["item"]
        self.assertEqual(updated["status"], "RETURNED")
        self.assertIn("returned_at", updated)
        self.assertIn("updated_at", updated)

        # 4. DELETE
        delete_res = lambda_handler(_make_event("DELETE", f"/loans/{loan_id}"), table_override=self.table)
        self.assertEqual(delete_res["statusCode"], 200)

        after_delete = lambda_handler(_make_event("GET", f"/loans/{loan_id}"), table_override=self.table)
        self.assertEqual(after_delete["statusCode"], 404)

    def test_status_filtering(self) -> None:
        r1 = lambda_handler(
            _make_event(
                "POST",
                "/loans",
                {
                    "borrower_name": "Budi",
                    "borrower_id": "111",
                    "equipment_name": "Oscilloscope",
                    "quantity": 1,
                    "due_date": "2026-12-20",
                },
            ),
            table_override=self.table,
        )
        id1 = json.loads(r1["body"])["item"]["loan_id"]
        lambda_handler(
            _make_event(
                "POST",
                "/loans",
                {
                    "borrower_name": "Siti",
                    "borrower_id": "222",
                    "equipment_name": "Multimeter",
                    "quantity": 2,
                    "due_date": "2026-12-22",
                },
            ),
            table_override=self.table,
        )
        lambda_handler(_make_event("PUT", f"/loans/{id1}", {"status": "RETURNED"}), table_override=self.table)

        borrowed_res = lambda_handler(
            _make_event("GET", "/loans", query={"status": "BORROWED"}), table_override=self.table
        )
        self.assertEqual(borrowed_res["statusCode"], 200)
        b_body = json.loads(borrowed_res["body"])
        self.assertEqual(b_body["count"], 1)
        self.assertEqual(b_body["summary"]["total"], 2)

        bad_filter = lambda_handler(
            _make_event("GET", "/loans", query={"status": "LOST"}), table_override=self.table
        )
        self.assertEqual(bad_filter["statusCode"], 400)

    def test_api_key_authentication_rejects_missing_or_wrong_key(self) -> None:
        payload = {
            "borrower_name": "Ani",
            "borrower_id": "12345",
            "equipment_name": "Logic Analyzer",
            "quantity": 1,
            "due_date": "2026-12-25",
        }
        with patch.dict(os.environ, {"API_KEY": "secret-session-token-123"}, clear=False):
            no_key = lambda_handler(_make_event("POST", "/loans", payload), table_override=self.table)
            self.assertEqual(no_key["statusCode"], 401)

            wrong_key = lambda_handler(
                _make_event("POST", "/loans", payload, headers={"X-API-Key": "wrong-token"}),
                table_override=self.table,
            )
            self.assertEqual(wrong_key["statusCode"], 401)

            # Public read endpoints remain accessible
            public_list = lambda_handler(_make_event("GET", "/loans"), table_override=self.table)
            self.assertEqual(public_list["statusCode"], 200)

    def test_api_key_authentication_accepts_valid_key_case_insensitive(self) -> None:
        payload = {
            "borrower_name": "Ani",
            "borrower_id": "12345",
            "equipment_name": "Logic Analyzer",
            "quantity": 1,
            "due_date": "2026-12-25",
        }
        with patch.dict(os.environ, {"API_KEY": "secret-session-token-123"}, clear=False):
            ok_create = lambda_handler(
                _make_event("POST", "/loans", payload, headers={"x-api-key": "secret-session-token-123"}),
                table_override=self.table,
            )
            self.assertEqual(ok_create["statusCode"], 201)
            loan_id = json.loads(ok_create["body"])["item"]["loan_id"]

            del_no_key = lambda_handler(_make_event("DELETE", f"/loans/{loan_id}"), table_override=self.table)
            self.assertEqual(del_no_key["statusCode"], 401)

            del_with_key = lambda_handler(
                _make_event("DELETE", f"/loans/{loan_id}", headers={"X-API-Key": "secret-session-token-123"}),
                table_override=self.table,
            )
            self.assertEqual(del_with_key["statusCode"], 200)

    def test_create_validation_missing_fields(self) -> None:
        res = lambda_handler(
            _make_event("POST", "/loans", {"borrower_name": "Ani"}),
            table_override=self.table,
        )
        self.assertEqual(res["statusCode"], 400)

    def test_strict_quantity_validation(self) -> None:
        for invalid_qty in (True, False, 0, -5, 1001, "abc"):
            res = lambda_handler(
                _make_event(
                    "POST",
                    "/loans",
                    {
                        "borrower_name": "Ani",
                        "borrower_id": "123",
                        "equipment_name": "Router",
                        "quantity": invalid_qty,
                        "due_date": "2026-12-20",
                    },
                ),
                table_override=self.table,
            )
            self.assertEqual(res["statusCode"], 400, f"Expected 400 for quantity={invalid_qty!r}")

    def test_strict_due_date_validation(self) -> None:
        for bad_date in ("20-12-2026", "2026/12/20", "2026-02-30", "2026-13-01", "bukan-tanggal"):
            res = lambda_handler(
                _make_event(
                    "POST",
                    "/loans",
                    {
                        "borrower_name": "Ani",
                        "borrower_id": "123",
                        "equipment_name": "Router",
                        "quantity": 1,
                        "due_date": bad_date,
                    },
                ),
                table_override=self.table,
            )
            self.assertEqual(res["statusCode"], 400, f"Expected 400 for due_date={bad_date!r}")

    def test_malformed_json_and_oversized_payload(self) -> None:
        bad_json = lambda_handler(_make_event("POST", "/loans", "{invalid-json"), table_override=self.table)
        self.assertEqual(bad_json["statusCode"], 400)

        huge_body = json.dumps({"borrower_name": "A" * 20_000})
        too_big = lambda_handler(_make_event("POST", "/loans", huge_body), table_override=self.table)
        self.assertEqual(too_big["statusCode"], 400)

    def test_dynamodb_failure_returns_graceful_500(self) -> None:
        res = lambda_handler(_make_event("GET", "/loans"), table_override=_FailingDynamoTable())
        self.assertEqual(res["statusCode"], 500)
        body = json.loads(res["body"])
        self.assertEqual(body["error"], "DynamoDB operation failed")

    def test_restore_loans_from_dynamodb_scan_backup(self) -> None:
        scan_items = [
            {
                "loan_id": {"S": "b9b732d8-7f39-4572-b43e-56bb7f570d3b"},
                "borrower_name": {"S": "Budi Santoso"},
                "borrower_id": {"S": "220123456"},
                "equipment_name": {"S": "Oscilloscope Rigol DS1054Z"},
                "quantity": {"N": "1"},
                "status": {"S": "BORROWED"},
                "borrowed_at": {"S": "2026-11-26T05:06:34.844083+00:00"},
                "due_date": {"S": "2026-12-20"},
            }
        ]
        with patch.dict(os.environ, {"API_KEY": "restore-key-1"}, clear=False):
            unauth = lambda_handler(
                _make_event("POST", "/loans/restore", {"items": scan_items}),
                table_override=self.table,
            )
            self.assertEqual(unauth["statusCode"], 401)

            ok = lambda_handler(
                _make_event(
                    "POST",
                    "/loans/restore",
                    {"items": scan_items},
                    headers={"X-API-Key": "restore-key-1"},
                ),
                table_override=self.table,
            )
            self.assertEqual(ok["statusCode"], 200)
            self.assertEqual(json.loads(ok["body"])["restored_count"], 1)

            fetched = lambda_handler(
                _make_event("GET", "/loans/b9b732d8-7f39-4572-b43e-56bb7f570d3b"),
                table_override=self.table,
            )
            self.assertEqual(fetched["statusCode"], 200)


if __name__ == "__main__":
    unittest.main()
