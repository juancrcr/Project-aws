"""AWS Lambda handler for the Equipment Loans CRUD API & Web UI (Track C: Serverless)."""

from __future__ import annotations

import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ImportError:  # Allows running offline unit tests without boto3 installed locally
    boto3 = None  # type: ignore[assignment]
    BotoCoreError = Exception  # type: ignore[misc,assignment]
    ClientError = Exception  # type: ignore[misc,assignment]

DEFAULT_TABLE_NAME = "equipment-loans"
VALID_STATUSES = {"BORROWED", "RETURNED"}
REQUIRED_CREATE_FIELDS = (
    "borrower_name",
    "borrower_id",
    "equipment_name",
    "quantity",
    "due_date",
)
MAX_BODY_BYTES = 16_384
MAX_FIELD_LENGTH = 120
MAX_QUANTITY = 1_000
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x1f\x7f]")

_dynamodb_resource = None

COMMON_SECURITY_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, X-API-Key",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Equipment Loans API — Serverless Dashboard</title>
  <style>
    :root {
      --bg: #0f172a;
      --panel: #1e293b;
      --panel-border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0284c7;
      --ok: #22c55e;
      --warn: #f59e0b;
      --err: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .wrap { max-width: 1120px; margin: 0 auto; padding: 24px 16px 48px; }
    header {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 12px; padding-bottom: 18px; border-bottom: 1px solid var(--panel-border);
    }
    h1 { margin: 0; font-size: 1.45rem; }
    .sub { color: var(--muted); font-size: 0.88rem; margin-top: 2px; }
    .badges { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .badge {
      padding: 4px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
      background: var(--panel); border: 1px solid var(--panel-border);
    }
    .badge.ok { border-color: #166534; background: #052e16; color: #86efac; }
    .badge.err { border-color: #991b1b; background: #450a0a; color: #fca5a5; }
    .badge.warn { border-color: #92400e; background: #451a03; color: #fcd34d; }
    .grid-kpi {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 12px; margin-top: 18px;
    }
    .card {
      background: var(--panel); border: 1px solid var(--panel-border);
      border-radius: 10px; padding: 16px;
    }
    .kpi-label { color: var(--muted); font-size: 0.82rem; text-transform: uppercase; letter-spacing: .04em; }
    .kpi-val { font-size: 1.75rem; font-weight: 700; margin-top: 4px; }
    .main-grid {
      display: grid; grid-template-columns: 340px 1fr; gap: 16px; margin-top: 16px;
    }
    @media (max-width: 860px) { .main-grid { grid-template-columns: 1fr; } }
    h2 { margin: 0 0 12px; font-size: 1.05rem; }
    label { display: block; font-size: 0.82rem; color: var(--muted); margin: 10px 0 4px; }
    input, select {
      width: 100%; padding: 8px 10px; border-radius: 6px;
      border: 1px solid var(--panel-border); background: #0b1120; color: var(--text);
      font-size: 0.9rem;
    }
    button {
      cursor: pointer; border: none; border-radius: 6px; padding: 8px 13px;
      font-weight: 600; font-size: 0.86rem; transition: opacity .15s;
    }
    button:hover { opacity: 0.9; }
    .btn-primary { background: var(--accent); color: #082f49; width: 100%; margin-top: 14px; padding: 10px; }
    .btn-sm { padding: 5px 9px; font-size: 0.78rem; }
    .btn-return { background: #16a34a; color: #fff; }
    .btn-del { background: #dc2626; color: #fff; }
    .btn-ghost { background: #334155; color: var(--text); }
    .toolbar { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
    .tabs { display: flex; gap: 6px; }
    .tab { background: #0b1120; color: var(--muted); border: 1px solid var(--panel-border); }
    .tab.active { background: var(--accent); color: #082f49; border-color: var(--accent); }
    table { width: 100%; border-collapse: collapse; font-size: 0.86rem; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid var(--panel-border); vertical-align: top; }
    th { color: var(--muted); font-weight: 600; font-size: 0.78rem; text-transform: uppercase; }
    .status-pill {
      display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.73rem; font-weight: 700;
    }
    .st-BORROWED { background: #451a03; color: #fcd34d; border: 1px solid #92400e; }
    .st-RETURNED { background: #052e16; color: #86efac; border: 1px solid #166534; }
    .log-box {
      margin-top: 16px; background: #090d16; border: 1px solid var(--panel-border);
      border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 0.8rem;
      max-height: 210px; overflow: auto; white-space: pre-wrap; color: #cbd5e1;
    }
    .auth-bar {
      margin-top: 14px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap;
      background: #172033; border: 1px solid var(--panel-border); border-radius: 8px; padding: 10px 14px;
    }
    .auth-bar input { max-width: 320px; margin: 0; }
    .hint { font-size: 0.78rem; color: var(--muted); }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Equipment Loans Serverless Portal</h1>
        <div class="sub">Track C: Lambda Function URL + AWS Lambda (Python 3.12) + Amazon DynamoDB</div>
      </div>
      <div class="badges">
        <span id="healthBadge" class="badge">Memeriksa /health...</span>
        <span id="authBadge" class="badge warn">Auth: Memeriksa...</span>
      </div>
    </header>

    <div class="auth-bar">
      <strong style="font-size:0.85rem;">X-API-Key (Write Auth):</strong>
      <input type="password" id="apiKeyInput" placeholder="Masukkan X-API-Key untuk POST / PUT / DELETE" />
      <button class="btn-ghost btn-sm" type="button" onclick="toggleKey()">Lihat/Sembunyikan</button>
      <span class="hint">Kosongkan untuk menguji penolakan keamanan <code>HTTP 401 Unauthorized</code>.</span>
    </div>

    <div class="grid-kpi">
      <div class="card"><div class="kpi-label">Total Transaksi</div><div class="kpi-val" id="kpiTotal">0</div></div>
      <div class="card"><div class="kpi-label">Sedang Dipinjam (BORROWED)</div><div class="kpi-val" id="kpiBorrowed" style="color:#fcd34d;">0</div></div>
      <div class="card"><div class="kpi-label">Sudah Kembali (RETURNED)</div><div class="kpi-val" id="kpiReturned" style="color:#86efac;">0</div></div>
    </div>

    <div class="main-grid">
      <div class="card">
        <h2>Catat Peminjaman Baru</h2>
        <form id="createForm" onsubmit="createLoan(event)">
          <label>Nama Peminjam</label>
          <input id="fName" required maxlength="120" placeholder="Contoh: Siti Aminah" />
          <label>NIM / ID Peminjam</label>
          <input id="fNim" required maxlength="120" placeholder="Contoh: 24/544528/TK/60526" />
          <label>Nama Alat Laboratorium</label>
          <input id="fEquip" required maxlength="120" placeholder="Contoh: Oscilloscope Rigol DS1054Z" />
          <label>Jumlah Unit</label>
          <input id="fQty" type="number" min="1" max="1000" value="1" required />
          <label>Batas Pengembalian (YYYY-MM-DD)</label>
          <input id="fDue" type="date" required />
          <button class="btn-primary" type="submit">Simpan Peminjaman (POST /loans)</button>
        </form>
      </div>

      <div class="card">
        <div class="toolbar">
          <h2 style="margin:0;">Daftar Peminjaman Alat</h2>
          <div class="tabs">
            <button class="btn-sm tab active" onclick="setFilter('', this)">Semua</button>
            <button class="btn-sm tab" onclick="setFilter('BORROWED', this)">BORROWED</button>
            <button class="btn-sm tab" onclick="setFilter('RETURNED', this)">RETURNED</button>
            <button class="btn-sm btn-ghost" onclick="loadLoans()">Refresh</button>
          </div>
        </div>
        <div style="overflow-x:auto;">
          <table>
            <thead>
              <tr>
                <th>Alat & Qty</th>
                <th>Peminjam</th>
                <th>Jatuh Tempo</th>
                <th>Status</th>
                <th>Aksi</th>
              </tr>
            </thead>
            <tbody id="loansBody">
              <tr><td colspan="5" style="color:var(--muted);">Memuat data...</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="log-box" id="apiLog">// Log respons HTTP API live akan tampil di sini...</div>
  </div>

  <script>
    let currentFilter = '';
    const keyInput = document.getElementById('apiKeyInput');
    keyInput.value = sessionStorage.getItem('equipment_api_key') || '';
    keyInput.addEventListener('input', () => sessionStorage.setItem('equipment_api_key', keyInput.value.trim()));

    const tomorrow = new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);
    document.getElementById('fDue').value = tomorrow;

    function toggleKey() {
      keyInput.type = keyInput.type === 'password' ? 'text' : 'password';
    }

    function logApi(method, path, status, data) {
      const box = document.getElementById('apiLog');
      const ts = new Date().toISOString().slice(11, 19);
      box.textContent = `[${ts}] ${method} ${path} -> HTTP ${status}\\n` + JSON.stringify(data, null, 2);
    }

    function esc(s) {
      return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    }

    async function apiCall(method, path, body) {
      const headers = { 'Accept': 'application/json' };
      const k = keyInput.value.trim();
      if (k) headers['X-API-Key'] = k;
      if (body !== undefined) headers['Content-Type'] = 'application/json';
      const res = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
      let data = {};
      try { data = await res.json(); } catch (_) {}
      logApi(method, path, res.status, data);
      return { ok: res.ok, status: res.status, data };
    }

    async function checkHealth() {
      const hBadge = document.getElementById('healthBadge');
      const aBadge = document.getElementById('authBadge');
      const r = await apiCall('GET', '/health');
      if (r.ok) {
        hBadge.className = 'badge ok';
        hBadge.textContent = `DynamoDB: ${r.data.table} (${r.data.table_status})`;
        aBadge.className = r.data.auth_enabled ? 'badge ok' : 'badge warn';
        aBadge.textContent = r.data.auth_enabled ? 'X-API-Key: Aktif' : 'X-API-Key: Nonaktif';
      } else {
        hBadge.className = 'badge err';
        hBadge.textContent = `Unhealthy (HTTP ${r.status})`;
      }
    }

    function setFilter(status, btn) {
      currentFilter = status;
      document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      loadLoans();
    }

    async function loadLoans() {
      const path = currentFilter ? `/loans?status=${encodeURIComponent(currentFilter)}` : '/loans';
      const r = await apiCall('GET', path);
      const tbody = document.getElementById('loansBody');
      if (!r.ok) {
        tbody.innerHTML = `<tr><td colspan="5" style="color:#fca5a5;">Gagal memuat data (HTTP ${r.status}): ${esc(r.data.error || '')}</td></tr>`;
        return;
      }
      if (r.data.summary) {
        document.getElementById('kpiTotal').textContent = r.data.summary.total;
        document.getElementById('kpiBorrowed').textContent = r.data.summary.borrowed;
        document.getElementById('kpiReturned').textContent = r.data.summary.returned;
      }
      const items = r.data.items || [];
      if (!items.length) {
        tbody.innerHTML = '<tr><td colspan="5" style="color:var(--muted);">Belum ada data peminjaman pada filter ini.</td></tr>';
        return;
      }
      tbody.innerHTML = items.map(it => `
        <tr>
          <td><strong>${esc(it.equipment_name)}</strong><br/><span class="hint">Qty: ${esc(it.quantity)} | ID: ${esc(String(it.loan_id).slice(0,8))}...</span></td>
          <td>${esc(it.borrower_name)}<br/><span class="hint">${esc(it.borrower_id)}</span></td>
          <td>${esc(it.due_date)}</td>
          <td><span class="status-pill st-${esc(it.status)}">${esc(it.status)}</span></td>
          <td style="white-space:nowrap;">
            ${it.status === 'BORROWED' ? `<button class="btn-sm btn-return" onclick="markReturned('${esc(it.loan_id)}')">Kembalikan</button> ` : ''}
            <button class="btn-sm btn-del" onclick="deleteLoan('${esc(it.loan_id)}')">Hapus</button>
          </td>
        </tr>
      `).join('');
    }

    async function createLoan(e) {
      e.preventDefault();
      const payload = {
        borrower_name: document.getElementById('fName').value,
        borrower_id: document.getElementById('fNim').value,
        equipment_name: document.getElementById('fEquip').value,
        quantity: Number(document.getElementById('fQty').value),
        due_date: document.getElementById('fDue').value
      };
      const r = await apiCall('POST', '/loans', payload);
      if (r.ok) {
        document.getElementById('fName').value = '';
        document.getElementById('fNim').value = '';
        document.getElementById('fEquip').value = '';
        document.getElementById('fQty').value = '1';
        loadLoans();
      }
    }

    async function markReturned(id) {
      const r = await apiCall('PUT', `/loans/${encodeURIComponent(id)}`, { status: 'RETURNED' });
      if (r.ok) loadLoans();
    }

    async function deleteLoan(id) {
      const r = await apiCall('DELETE', `/loans/${encodeURIComponent(id)}`);
      if (r.ok) loadLoans();
    }

    (async () => {
      await checkHealth();
      await loadLoans();
    })();
  </script>
</body>
</html>
"""


def _get_table_name() -> str:
    """Return configured DynamoDB table name from environment."""
    return os.environ.get("TABLE_NAME", DEFAULT_TABLE_NAME).strip() or DEFAULT_TABLE_NAME


def _is_auto_create_enabled() -> bool:
    """Return True unless AUTO_CREATE_TABLE is explicitly disabled."""
    raw = os.environ.get("AUTO_CREATE_TABLE", "true").strip().lower()
    return raw not in {"false", "0", "no", "off"}


def _get_configured_api_key() -> str:
    """Return configured API key from environment (empty string if disabled)."""
    return os.environ.get("API_KEY", "").strip()


def _get_table(table_override: Any = None) -> Any:
    """Return the DynamoDB Table resource, allowing injection for local tests."""
    if table_override is not None:
        return table_override
    global _dynamodb_resource
    if boto3 is None:
        raise RuntimeError("boto3 is required when running against AWS DynamoDB")
    if _dynamodb_resource is None:
        _dynamodb_resource = boto3.resource("dynamodb")
    return _dynamodb_resource.Table(_get_table_name())


class _DecimalEncoder(json.JSONEncoder):
    """Serialize DynamoDB Decimal values as int or float."""

    def default(self, obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return int(obj) if obj % 1 == 0 else float(obj)
        return super().default(obj)


def _response(status_code: int, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build an API Gateway HTTP API (v2.0) / Function URL compatible JSON response."""
    headers = {
        **COMMON_SECURITY_HEADERS,
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
    }
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": "" if body is None else json.dumps(body, cls=_DecimalEncoder),
    }


def _html_response(status_code: int, html: str) -> dict[str, Any]:
    """Build an HTML response for the embedded Web Dashboard."""
    headers = {
        **COMMON_SECURITY_HEADERS,
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-cache",
    }
    return {
        "statusCode": status_code,
        "headers": headers,
        "body": html,
    }


def _verify_api_key(event: dict[str, Any]) -> dict[str, Any] | None:
    """Verify X-API-Key header when API_KEY environment variable is configured."""
    expected_key = _get_configured_api_key()
    if not expected_key:
        return None

    headers = event.get("headers") or {}
    provided_key = ""
    if isinstance(headers, dict):
        for key, value in headers.items():
            if isinstance(key, str) and key.lower() == "x-api-key" and isinstance(value, str):
                provided_key = value.strip()
                break

    if not provided_key or not hmac.compare_digest(provided_key, expected_key):
        return _response(
            401,
            {"error": "Unauthorized: valid X-API-Key header is required"},
        )
    return None


def _validate_text(value: Any, field_name: str, max_length: int = MAX_FIELD_LENGTH) -> tuple[str | None, str | None]:
    """Validate and sanitize non-empty single-line string fields."""
    if value is None or isinstance(value, (dict, list, bool)):
        return None, f"{field_name} must be a valid string"
    cleaned = str(value).strip()
    if not cleaned:
        return None, f"{field_name} cannot be empty"
    if len(cleaned) > max_length:
        return None, f"{field_name} must not exceed {max_length} characters"
    if CONTROL_CHAR_PATTERN.search(cleaned):
        return None, f"{field_name} contains invalid control characters"
    return cleaned, None


def _validate_quantity(value: Any) -> tuple[int | None, str | None]:
    """Validate integer quantity within allowed domain bounds (rejecting booleans)."""
    if isinstance(value, bool):
        return None, "quantity must be an integer"
    try:
        quantity = int(value)
    except (TypeError, ValueError):
        return None, "quantity must be an integer"
    if isinstance(value, float) and not value.is_integer():
        return None, "quantity must be an integer"
    if quantity < 1 or quantity > MAX_QUANTITY:
        return None, f"quantity must be between 1 and {MAX_QUANTITY}"
    return quantity, None


def _validate_due_date(value: Any) -> tuple[str | None, str | None]:
    """Validate strict YYYY-MM-DD calendar date."""
    if not isinstance(value, str):
        return None, "due_date must be a YYYY-MM-DD string"
    cleaned = value.strip()
    if not DATE_PATTERN.match(cleaned):
        return None, "due_date must follow YYYY-MM-DD format"
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError:
        return None, "due_date is not a valid calendar date"
    return cleaned, None


def _parse_body(event: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Parse JSON request body with payload size protection."""
    raw_body = event.get("body")
    if not raw_body:
        return None, _response(400, {"error": "Request body is required"})
    if isinstance(raw_body, dict):
        return raw_body, None
    if not isinstance(raw_body, str):
        return None, _response(400, {"error": "Request body must be a JSON string"})
    if len(raw_body.encode("utf-8")) > MAX_BODY_BYTES:
        return None, _response(400, {"error": f"Request body exceeds {MAX_BODY_BYTES} bytes limit"})
    try:
        parsed = json.loads(raw_body)
    except json.JSONDecodeError:
        return None, _response(400, {"error": "Invalid JSON in request body"})
    if not isinstance(parsed, dict):
        return None, _response(400, {"error": "Request body must be a JSON object"})
    return parsed, None


def _extract_route(event: dict[str, Any]) -> tuple[str, str]:
    """Extract HTTP method and normalized path from API Gateway v1/v2 or Function URL events."""
    req_ctx = event.get("requestContext", {})
    http_ctx = req_ctx.get("http", {})
    method = (http_ctx.get("method") or event.get("httpMethod") or "GET").upper()
    path = event.get("rawPath") or event.get("path") or "/"
    return method, path.rstrip("/") or "/"


def _extract_query_params(event: dict[str, Any]) -> dict[str, str]:
    """Extract single-value query parameters from v1/v2 event payloads."""
    params: dict[str, str] = {}
    qsp = event.get("queryStringParameters")
    if isinstance(qsp, dict):
        for k, v in qsp.items():
            if isinstance(k, str) and v is not None:
                params[k] = str(v)
    raw_qs = event.get("rawQueryString")
    if isinstance(raw_qs, str) and raw_qs and not params:
        for k, values in parse_qs(raw_qs).items():
            if values:
                params[k] = values[0]
    return params


def _ensure_table_exists(table: Any) -> str:
    """Return table status, auto-creating the DynamoDB table if missing and AUTO_CREATE_TABLE is true."""
    table_name = _get_table_name()
    try:
        return str(table.table_status)
    except ClientError as exc:
        err_code = exc.response.get("Error", {}).get("Code", "")
        if err_code != "ResourceNotFoundException" or boto3 is None or not _is_auto_create_enabled():
            raise
        created = boto3.resource("dynamodb").create_table(
            TableName=table_name,
            AttributeDefinitions=[{"AttributeName": "loan_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "loan_id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        created.wait_until_exists()
        return str(created.table_status)


def _handle_health(table: Any) -> dict[str, Any]:
    """Verify Lambda execution and DynamoDB table connectivity."""
    table_name = _get_table_name()
    try:
        status = _ensure_table_exists(table)
    except (BotoCoreError, ClientError) as exc:
        return _response(
            503,
            {
                "status": "unhealthy",
                "table": table_name,
                "auto_create_table": _is_auto_create_enabled(),
                "detail": str(exc),
            },
        )
    return _response(
        200,
        {
            "status": "ok",
            "service": "equipment-loans-api",
            "table": table_name,
            "table_status": status,
            "auth_enabled": bool(_get_configured_api_key()),
            "auto_create_table": _is_auto_create_enabled(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )


def _handle_create_loan(event: dict[str, Any], table: Any) -> dict[str, Any]:
    """Create a new EquipmentLoan record."""
    data, err = _parse_body(event)
    if err:
        return err

    missing = [f for f in REQUIRED_CREATE_FIELDS if data.get(f) in (None, "")]
    if missing:
        return _response(400, {"error": f"Missing required fields: {', '.join(missing)}"})

    borrower_name, text_err = _validate_text(data.get("borrower_name"), "borrower_name")
    if text_err:
        return _response(400, {"error": text_err})

    borrower_id, text_err = _validate_text(data.get("borrower_id"), "borrower_id")
    if text_err:
        return _response(400, {"error": text_err})

    equipment_name, text_err = _validate_text(data.get("equipment_name"), "equipment_name")
    if text_err:
        return _response(400, {"error": text_err})

    quantity, qty_err = _validate_quantity(data.get("quantity"))
    if qty_err:
        return _response(400, {"error": qty_err})

    due_date, date_err = _validate_due_date(data.get("due_date"))
    if date_err:
        return _response(400, {"error": date_err})

    item = {
        "loan_id": str(uuid.uuid4()),
        "borrower_name": borrower_name,
        "borrower_id": borrower_id,
        "equipment_name": equipment_name,
        "quantity": quantity,
        "status": "BORROWED",
        "borrowed_at": datetime.now(timezone.utc).isoformat(),
        "due_date": due_date,
    }
    table.put_item(Item=item)
    return _response(201, {"message": "Loan created", "item": item})


def _handle_list_loans(event: dict[str, Any], table: Any) -> dict[str, Any]:
    """Return EquipmentLoan records with optional ?status=BORROWED|RETURNED filtering and KPI summary."""
    params = _extract_query_params(event)
    status_filter = params.get("status", "").strip().upper()
    if status_filter and status_filter not in VALID_STATUSES:
        return _response(400, {"error": f"status filter must be one of {sorted(VALID_STATUSES)}"})

    result = table.scan()
    all_items = list(result.get("Items", []))
    all_items.sort(key=lambda x: str(x.get("borrowed_at", "")), reverse=True)

    borrowed_count = sum(1 for item in all_items if item.get("status") == "BORROWED")
    returned_count = sum(1 for item in all_items if item.get("status") == "RETURNED")

    filtered_items = (
        [item for item in all_items if item.get("status") == status_filter]
        if status_filter
        else all_items
    )

    return _response(
        200,
        {
            "count": len(filtered_items),
            "summary": {
                "total": len(all_items),
                "borrowed": borrowed_count,
                "returned": returned_count,
            },
            "items": filtered_items,
        },
    )


def _handle_get_loan(loan_id: str, table: Any) -> dict[str, Any]:
    """Return a single EquipmentLoan record by loan_id."""
    result = table.get_item(Key={"loan_id": loan_id})
    item = result.get("Item")
    if not item:
        return _response(404, {"error": "Loan not found", "loan_id": loan_id})
    return _response(200, {"item": item})


def _handle_update_loan(loan_id: str, event: dict[str, Any], table: Any) -> dict[str, Any]:
    """Update status, due_date, quantity, or equipment_name of an existing EquipmentLoan."""
    data, err = _parse_body(event)
    if err:
        return err

    existing = table.get_item(Key={"loan_id": loan_id}).get("Item")
    if not existing:
        return _response(404, {"error": "Loan not found", "loan_id": loan_id})

    updates: dict[str, Any] = {}
    if "status" in data:
        new_status = str(data["status"]).upper().strip()
        if new_status not in VALID_STATUSES:
            return _response(400, {"error": f"status must be one of {sorted(VALID_STATUSES)}"})
        updates["status"] = new_status
        if new_status == "RETURNED" and not existing.get("returned_at"):
            updates["returned_at"] = datetime.now(timezone.utc).isoformat()

    if "due_date" in data and data["due_date"] is not None:
        due_date, date_err = _validate_due_date(data["due_date"])
        if date_err:
            return _response(400, {"error": date_err})
        updates["due_date"] = due_date

    if "quantity" in data:
        qty, qty_err = _validate_quantity(data["quantity"])
        if qty_err:
            return _response(400, {"error": qty_err})
        updates["quantity"] = qty

    if "equipment_name" in data and data["equipment_name"] is not None:
        equip_name, text_err = _validate_text(data["equipment_name"], "equipment_name")
        if text_err:
            return _response(400, {"error": text_err})
        updates["equipment_name"] = equip_name

    if not updates:
        return _response(
            400,
            {"error": "No valid updatable fields provided (status, due_date, quantity, equipment_name)"},
        )

    updates["updated_at"] = datetime.now(timezone.utc).isoformat()

    expr_parts = [f"#{k} = :{k}" for k in updates]
    expr_names = {f"#{k}": k for k in updates}
    expr_values = {f":{k}": v for k, v in updates.items()}

    result = table.update_item(
        Key={"loan_id": loan_id},
        UpdateExpression="SET " + ", ".join(expr_parts),
        ExpressionAttributeNames=expr_names,
        ExpressionAttributeValues=expr_values,
        ReturnValues="ALL_NEW",
    )
    return _response(200, {"message": "Loan updated", "item": result.get("Attributes")})


def _unmarshal_backup_item(raw: dict[str, Any]) -> dict[str, Any]:
    """Convert DynamoDB Scan JSON AttributeValue map ({'S': ...}, {'N': ...}) or plain dict into a plain item."""
    unwrapped: dict[str, Any] = {}
    for key, val in raw.items():
        if isinstance(val, dict) and len(val) == 1:
            if "S" in val:
                unwrapped[key] = str(val["S"])
                continue
            if "N" in val:
                num_str = str(val["N"])
                unwrapped[key] = int(num_str) if num_str.lstrip("-").isdigit() else Decimal(num_str)
                continue
        unwrapped[key] = val
    return unwrapped


def _handle_restore_loans(event: dict[str, Any], table: Any) -> dict[str, Any]:
    """Restore validated EquipmentLoan records from a backup JSON payload (POST /loans/restore)."""
    data, err = _parse_body(event)
    if err:
        return err

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return _response(400, {"error": "items must be a non-empty list of backup records"})
    if len(raw_items) > 100:
        return _response(400, {"error": "Cannot restore more than 100 items per request"})

    restored_ids: list[str] = []
    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            return _response(400, {"error": f"Item at index {idx} must be an object"})
        plain = _unmarshal_backup_item(entry)

        loan_id, id_err = _validate_text(plain.get("loan_id"), "loan_id")
        if id_err:
            return _response(400, {"error": f"Item {idx}: {id_err}"})
        borrower_name, t_err = _validate_text(plain.get("borrower_name"), "borrower_name")
        if t_err:
            return _response(400, {"error": f"Item {idx}: {t_err}"})
        borrower_id, t_err = _validate_text(plain.get("borrower_id"), "borrower_id")
        if t_err:
            return _response(400, {"error": f"Item {idx}: {t_err}"})
        equipment_name, t_err = _validate_text(plain.get("equipment_name"), "equipment_name")
        if t_err:
            return _response(400, {"error": f"Item {idx}: {t_err}"})
        quantity, q_err = _validate_quantity(plain.get("quantity"))
        if q_err:
            return _response(400, {"error": f"Item {idx}: {q_err}"})
        due_date, d_err = _validate_due_date(plain.get("due_date"))
        if d_err:
            return _response(400, {"error": f"Item {idx}: {d_err}"})

        status = str(plain.get("status", "BORROWED")).upper().strip()
        if status not in VALID_STATUSES:
            return _response(400, {"error": f"Item {idx}: invalid status"})

        borrowed_at, b_err = _validate_text(
            plain.get("borrowed_at") or datetime.now(timezone.utc).isoformat(),
            "borrowed_at",
        )
        if b_err:
            return _response(400, {"error": f"Item {idx}: {b_err}"})

        item: dict[str, Any] = {
            "loan_id": loan_id,
            "borrower_name": borrower_name,
            "borrower_id": borrower_id,
            "equipment_name": equipment_name,
            "quantity": quantity,
            "status": status,
            "borrowed_at": borrowed_at,
            "due_date": due_date,
        }
        if plain.get("returned_at"):
            ret_at, r_err = _validate_text(plain["returned_at"], "returned_at")
            if not r_err and ret_at:
                item["returned_at"] = ret_at

        table.put_item(Item=item)
        restored_ids.append(loan_id)  # type: ignore[arg-type]

    return _response(
        200,
        {
            "message": "Backup restored",
            "restored_count": len(restored_ids),
            "loan_ids": restored_ids,
        },
    )


def _handle_delete_loan(loan_id: str, table: Any) -> dict[str, Any]:
    """Delete an EquipmentLoan record by loan_id."""
    existing = table.get_item(Key={"loan_id": loan_id}).get("Item")
    if not existing:
        return _response(404, {"error": "Loan not found", "loan_id": loan_id})
    table.delete_item(Key={"loan_id": loan_id})
    return _response(200, {"message": "Loan deleted", "loan_id": loan_id})


def lambda_handler(event: dict[str, Any], context: Any = None, table_override: Any = None) -> dict[str, Any]:
    """Main AWS Lambda entry point for Web UI (/), /health, and /loans CRUD routes."""
    method, path = _extract_route(event or {})

    if method == "OPTIONS":
        return _response(204, None)

    if method == "GET" and path == "/":
        return _html_response(200, DASHBOARD_HTML)

    if method in {"POST", "PUT", "DELETE"}:
        auth_err = _verify_api_key(event or {})
        if auth_err is not None:
            return auth_err

    table = _get_table(table_override)

    try:
        if method == "GET" and path == "/health":
            return _handle_health(table)

        if path == "/loans":
            if method == "POST":
                return _handle_create_loan(event, table)
            if method == "GET":
                return _handle_list_loans(event or {}, table)

        if path == "/loans/restore" and method == "POST":
            return _handle_restore_loans(event, table)

        if path.startswith("/loans/"):
            loan_id = path.split("/", 2)[2].strip()
            if not loan_id or "/" in loan_id:
                return _response(400, {"error": "Valid single-segment loan_id is required"})
            if method == "GET":
                return _handle_get_loan(loan_id, table)
            if method == "PUT":
                return _handle_update_loan(loan_id, event, table)
            if method == "DELETE":
                return _handle_delete_loan(loan_id, table)

        return _response(404, {"error": f"Route not found: {method} {path}"})
    except (BotoCoreError, ClientError) as exc:
        return _response(500, {"error": "DynamoDB operation failed", "detail": str(exc)})
