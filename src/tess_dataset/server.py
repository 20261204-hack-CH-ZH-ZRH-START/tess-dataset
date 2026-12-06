"""Read-only HTTP dataset & integrity check service for Tess (default port 8085)."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from typing import Any
from urllib.parse import parse_qs, urlparse

from tess_dataset.config import Config
from tess_dataset.loader import DatasetBundle, load_dataset_bundle
from tess_dataset.validator import ValidationReport, validate_bundle

LOGGER = logging.getLogger("tess_dataset.server")


def _filter_canton_payload(bundle: DatasetBundle, query: dict[str, list[str]]) -> dict[str, Any]:
    canton_filter = query.get("canton", [""])[0].strip().upper()
    vaccine_filter = query.get("vaccine", [""])[0].strip().lower()
    rules = bundle.cantonal_rules["rules"]
    cantons = bundle.cantonal_rules["cantons"]
    if canton_filter:
        rules = [r for r in rules if r["canton"] == canton_filter]
        cantons = [c for c in cantons if c["canton"] == canton_filter]
    if vaccine_filter:
        rules = [r for r in rules if r["vaccine_id"] == vaccine_filter]
    return {
        "clocks": bundle.cantonal_rules["clocks"],
        "count_rules": len(rules),
        "count_cantons": len(cantons),
        "cantons": cantons,
        "rules": rules,
        "national_2027": bundle.cantonal_rules["national_2027"],
    }


def _filter_booklets_payload(bundle: DatasetBundle, query: dict[str, list[str]]) -> dict[str, Any]:
    booklet_id = query.get("id", [""])[0].strip().upper()
    booklets = bundle.booklets_ground_truth["booklets"]
    if booklet_id:
        booklets = [b for b in booklets if b["booklet_id"] == booklet_id]
    return {
        "clocks": bundle.booklets_ground_truth["clocks"],
        "status_taxonomy": bundle.booklets_ground_truth["status_taxonomy"],
        "count": len(booklets),
        "booklets": booklets,
    }


def _filter_sources_payload(bundle: DatasetBundle, query: dict[str, list[str]]) -> dict[str, Any]:
    source_id = query.get("id", [""])[0].strip().upper()
    sources = bundle.sources_catalog["sources"]
    passages = bundle.sources_catalog["passages"]
    if source_id:
        sources = [s for s in sources if s["id"].upper() == source_id]
        passages = [p for p in passages if p["source_id"].upper() == source_id]
    return {
        "clocks": bundle.sources_catalog["clocks"],
        "supported_languages": bundle.sources_catalog["supported_languages"],
        "count_sources": len(sources),
        "count_passages": len(passages),
        "sources": sources,
        "passages": passages,
    }


def resolve_route(
    path: str, query: dict[str, list[str]], app: DatasetHTTPServer
) -> tuple[HTTPStatus, dict[str, Any]]:
    """Route read-only GET/HEAD requests to deterministic JSON payloads."""
    if path == "/healthz":
        status = HTTPStatus.OK if app.report.valid else HTTPStatus.SERVICE_UNAVAILABLE
        return status, {
            "status": "ok" if app.report.valid else "degraded",
            "service": app.config.service_name,
            "dataset_valid": app.report.valid,
            "counts": app.report.summary["counts"],
        }
    if path == "/v1/dataset/summary":
        return HTTPStatus.OK, app.report.summary
    if path == "/v1/dataset/cantons":
        return HTTPStatus.OK, _filter_canton_payload(app.bundle, query)
    if path == "/v1/dataset/booklets":
        return HTTPStatus.OK, _filter_booklets_payload(app.bundle, query)
    if path == "/v1/dataset/sources":
        return HTTPStatus.OK, _filter_sources_payload(app.bundle, query)
    if path == "/v1/dataset/clinical-rules":
        return HTTPStatus.OK, app.bundle.vaccine_clinical_rules
    if path == "/v1/dataset/eval-cases":
        return HTTPStatus.OK, app.bundle.eval_golden_cases
    return HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path}


class DatasetHTTPServer(ThreadingHTTPServer):
    """Threaded stdlib HTTP server holding pre-validated dataset state."""

    def __init__(self, config: Config, bundle: DatasetBundle, report: ValidationReport) -> None:
        super().__init__((config.host, config.port), DatasetRequestHandler)
        self.config = config
        self.bundle = bundle
        self.report = report


class DatasetRequestHandler(BaseHTTPRequestHandler):
    """Hardened read-only JSON request handler."""

    server: DatasetHTTPServer

    def _write_json(self, status: HTTPStatus, payload: dict[str, Any], include_body: bool) -> None:
        body = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        if self.server.config.cors_allowed_origins:
            self.send_header("Access-Control-Allow-Origin", self.server.config.cors_allowed_origins)
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        status, payload = resolve_route(parsed.path, parse_qs(parsed.query), self.server)
        self._write_json(status, payload, include_body=True)

    def do_HEAD(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        status, payload = resolve_route(parsed.path, parse_qs(parsed.query), self.server)
        self._write_json(status, payload, include_body=False)

    def do_POST(self) -> None:  # noqa: N802
        self._write_json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method_not_allowed"}, True)

    def log_message(self, fmt: str, *args: Any) -> None:
        LOGGER.info("%s - %s", self.address_string(), fmt % args)


def create_server(config: Config) -> DatasetHTTPServer:
    """Load and validate datasets, then return a bound DatasetHTTPServer."""
    bundle = load_dataset_bundle(config.data_dir)
    report = validate_bundle(bundle)
    if not report.valid:
        raise RuntimeError(f"Dataset integrity validation failed: {report.errors}")
    return DatasetHTTPServer(config=config, bundle=bundle, report=report)


def main() -> None:
    """Start the HTTP server using environment-driven configuration."""
    config = Config.from_env()
    logging.basicConfig(level=getattr(logging, config.log_level, logging.INFO))
    httpd = create_server(config)
    LOGGER.info("Serving %s on http://%s:%d", config.service_name, config.host, httpd.server_port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
