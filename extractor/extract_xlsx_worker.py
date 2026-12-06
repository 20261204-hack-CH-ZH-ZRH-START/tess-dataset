"""Ubuntu 24.04 LTS Azure sandbox worker to parse frozen GSK XLSX tables into JSON."""

import io
import json
import os
import tarfile
import urllib.request
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import urlencode

import openpyxl


def acquire_storage_token(endpoint: str, header: str, client_id: str) -> str:
    """Acquire an Azure Storage OAuth token from the Container Apps IMDS endpoint."""
    query = urlencode(
        {
            "resource": "https://storage.azure.com/",
            "api-version": "2019-08-01",
            "client_id": client_id,
        }
    )
    req = urllib.request.Request(f"{endpoint}?{query}", headers={"X-IDENTITY-HEADER": header})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    return str(payload["access_token"])


def blob_request(account: str, container: str, blob: str, token: str, data: bytes | None = None) -> bytes:
    """Download or upload a blob in Azure Storage using Managed Identity."""
    headers = {
        "Authorization": f"Bearer {token}",
        "x-ms-version": "2023-11-03",
        "x-ms-date": format_datetime(datetime.now(timezone.utc), usegmt=True),
    }
    if data is not None:
        headers["x-ms-blob-type"] = "BlockBlob"
        headers["Content-Type"] = "application/json; charset=utf-8"
    url = f"https://{account}.blob.core.windows.net/{container}/{blob}"
    req = urllib.request.Request(url, data=data, headers=headers, method="GET" if data is None else "PUT")
    with urllib.request.urlopen(req, timeout=90) as resp:
        return bytes(resp.read())


def normalize_cell(value: object) -> object:
    """Serialize openpyxl cell values cleanly to JSON-compatible primitives."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (bool, int, float)):
        return value
    return str(value).strip()


def parse_workbook(raw_bytes: bytes) -> dict[str, object]:
    """Convert every sheet of an XLSX workbook into headers and row objects."""
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
    sheets: dict[str, object] = {}
    for name in wb.sheetnames:
        ws = wb[name]
        rows = [[normalize_cell(cell) for cell in row] for row in ws.iter_rows(values_only=True)]
        non_empty = [r for r in rows if any(c is not None and c != "" for c in r)]
        sheets[name] = rows_to_structured(non_empty)
    return {"sheet_names": wb.sheetnames, "sheets": sheets}


def rows_to_structured(rows: list[list[object]]) -> dict[str, object]:
    """Represent a sheet both as raw rows and header-keyed records when tabular."""
    if not rows:
        return {"headers": [], "records": [], "raw_rows": []}
    header_idx = next((i for i, r in enumerate(rows[:5]) if sum(1 for c in r if isinstance(c, str) and c) >= 3), 0)
    headers = [str(h) if h is not None and str(h).strip() else f"col_{idx}" for idx, h in enumerate(rows[header_idx])]
    records = [
        {headers[idx]: (row[idx] if idx < len(row) else None) for idx in range(len(headers))}
        for row in rows[header_idx + 1 :]
        if any(c is not None and c != "" for c in row)
    ]
    return {"header_row_index": header_idx, "headers": headers, "records": records, "raw_rows": rows}


def verify_ubuntu_2404() -> dict[str, str]:
    """Confirm execution inside Ubuntu 24.04 LTS."""
    entries: dict[str, str] = {}
    for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            entries[k.strip()] = v.strip().strip('"')
    if entries.get("ID") != "ubuntu" or entries.get("VERSION_ID") != "24.04":
        raise RuntimeError(f"Unexpected OS: {entries}")
    return {"id": entries["ID"], "version_id": entries["VERSION_ID"], "pretty_name": entries.get("PRETTY_NAME", "")}


def run() -> None:
    """Download frozen XLSX archive from Azure Blob, parse sheets, and upload JSON."""
    os_info = verify_ubuntu_2404()
    account = os.environ["AZURE_STORAGE_ACCOUNT"]
    container = os.environ["AZURE_STORAGE_CONTAINER"]
    token = acquire_storage_token(
        os.environ["IDENTITY_ENDPOINT"],
        os.environ["IDENTITY_HEADER"],
        os.environ["AZURE_CLIENT_ID"],
    )
    archive_bytes = blob_request(account, container, "gsk-dataset/input-xlsx.tar.gz", token)
    work = Path("/tmp/gsk-xlsx")
    work.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
        tf.extractall(path=work, filter="data")
    output = {
        "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
        "sandbox_os": os_info,
        "cantonal_table": parse_workbook((work / "02_Cantonal_table.xlsx").read_bytes()),
        "sources_metadata": parse_workbook((work / "04_Sources_metadata.xlsx").read_bytes()),
    }
    encoded = json.dumps(output, ensure_ascii=False, indent=2).encode("utf-8")
    blob_request(account, container, "gsk-dataset/extracted-pack.json", token, encoded)


if __name__ == "__main__":
    run()
