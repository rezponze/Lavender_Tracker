#!/usr/bin/env python3
"""Local web server for the Lavender ISK, Fine, Wallet Raid, Ymir & Vargur Tracker."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from parser import DEFAULT_LOG_DIR, REQUESTED_SHIPS, analyze_log_contents, analyze_logs

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MAX_UPLOAD_BYTES = 120 * 1024 * 1024  # 120 MB safety cap for local browser uploads


def _empty_payload(default_log_dir: str) -> dict:
    """Initial dashboard payload when no default log directory is configured."""
    return {
        "meta": {
            "log_dir": "",
            "source_label": "",
            "source_type": "none",
            "needs_source": True,
            "has_default_source": bool(default_log_dir),
            "is_default_source": False,
            "generated_at": "—",
            "file_count": 0,
            "raw_messages": 0,
            "unique_messages": 0,
            "duplicates_removed": 0,
            "lavender_messages": 0,
            "idoru_messages": 0,
            "date_start": None,
            "date_end": None,
            "span_days": 0,
            "span_weeks": 0.0,
            "top_senders": [],
            "note": "No log source loaded yet.",
        },
        "summary": {
            "isk": {
                "strict_total_msgs": 0,
                "give_isk_msgs": 0,
                "gimme_isk_msgs": 0,
                "give_isk_occurrences": 0,
                "gimme_isk_occurrences": 0,
                "variant_isk_msgs": 0,
                "inclusive_total_msgs": 0,
                "pct_of_lavender_strict": 0,
                "pct_of_lavender_inclusive": 0,
            },
            "fine": {
                "explicit_msgs": 0,
                "contextual_msgs": 0,
                "inclusive_total_msgs": 0,
                "explicit_fined_msgs": 0,
                "contextual_fined_msgs": 0,
                "ordinary_fine_excluded": 0,
                "pct_of_lavender_explicit": 0,
                "pct_of_lavender_inclusive": 0,
            },
            "wallet": {
                "strict_total_msgs": 0,
                "raid_word_msgs": 0,
                "other_strict_msgs": 0,
                "variant_msgs": 0,
                "inclusive_total_msgs": 0,
                "pct_of_lavender_strict": 0,
                "pct_of_lavender_inclusive": 0,
            },
            "ymir": {
                "strict_total_msgs": 0,
                "give_msgs": 0,
                "where_msgs": 0,
                "variant_msgs": 0,
                "inclusive_total_msgs": 0,
                "other_mentions": 0,
                "pct_of_idoru_strict": 0,
                "pct_of_idoru_inclusive": 0,
            },
            "vargur": {
                "strict_total_msgs": 0,
                "give_msgs": 0,
                "where_msgs": 0,
                "variant_msgs": 0,
                "inclusive_total_msgs": 0,
                "other_mentions": 0,
                "pct_of_idoru_strict": 0,
                "pct_of_idoru_inclusive": 0,
            },
            "both_isk_and_fine_msgs": 0,
        },
        "monthly": [],
        "hourly": {
            "isk_strict": [0] * 24,
            "fine_all": [0] * 24,
            "wallet_strict": [0] * 24,
            "ymir_strict": [0] * 24,
            "vargur_strict": [0] * 24,
        },
        "events": [],
        "ordinary_fine_excluded": [],
    }


class LogCache:
    """Thread-safe in-memory cache of parsed log analytics."""

    def __init__(self, log_dir: str) -> None:
        self.default_log_dir = log_dir
        self.source_mode = "path" if log_dir else "none"  # "path" | "upload" | "none"
        self.current_path = log_dir
        self.uploaded_files: list[tuple[str, str]] | None = None
        self.upload_label = "Uploaded logs"
        self._lock = threading.Lock()
        self._payload: bytes | None = None

    def _encode(self, data: dict) -> bytes:
        meta = data.setdefault("meta", {})
        meta["has_default_source"] = bool(self.default_log_dir)
        meta["needs_source"] = False
        meta["is_default_source"] = (
            bool(self.default_log_dir)
            and self.source_mode == "path"
            and os.path.normpath(os.path.expanduser(self.current_path))
            == os.path.normpath(os.path.expanduser(self.default_log_dir))
        )
        return json.dumps(data, ensure_ascii=False).encode("utf-8")

    def get_bytes(self, refresh: bool = False) -> bytes:
        with self._lock:
            if self._payload is None or refresh:
                if self.source_mode == "upload" and self.uploaded_files is not None:
                    data = analyze_log_contents(self.uploaded_files, self.upload_label)
                    self._payload = self._encode(data)
                elif self.source_mode == "path" and self.current_path:
                    data = analyze_logs(self.current_path)
                    self._payload = self._encode(data)
                else:
                    self._payload = json.dumps(
                        _empty_payload(self.default_log_dir), ensure_ascii=False
                    ).encode("utf-8")
            return self._payload

    def set_path(self, path: str) -> bytes:
        expanded = os.path.expanduser(path.strip())
        if not expanded:
            raise ValueError("Please enter a valid file or folder path.")
        with self._lock:
            data = analyze_logs(expanded)
            self.source_mode = "path"
            self.current_path = expanded
            self.uploaded_files = None
            self._payload = self._encode(data)
            return self._payload

    def set_upload(self, files: list[tuple[str, str]], label: str) -> bytes:
        with self._lock:
            data = analyze_log_contents(files, label)
            self.source_mode = "upload"
            self.uploaded_files = files
            self.upload_label = label
            self._payload = self._encode(data)
            return self._payload

    def reset(self) -> bytes:
        if not self.default_log_dir:
            raise ValueError("No default log directory is configured. Use --log-dir or LAVENDER_LOG_DIR.")
        with self._lock:
            data = analyze_logs(self.default_log_dir)
            self.source_mode = "path"
            self.current_path = self.default_log_dir
            self.uploaded_files = None
            self._payload = self._encode(data)
            return self._payload


def make_handler(cache: LogCache):
    class TrackerHandler(BaseHTTPRequestHandler):
        def _send_bytes(
            self, body: bytes, content_type: str, status: int = HTTPStatus.OK
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
            self._send_bytes(
                json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
                status,
            )

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/api/source":
                self._send_json({"error": "Not Found"}, HTTPStatus.NOT_FOUND)
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json({"error": "Invalid Content-Length header."}, HTTPStatus.BAD_REQUEST)
                return

            if content_length <= 0:
                self._send_json({"error": "Empty request body."}, HTTPStatus.BAD_REQUEST)
                return
            if content_length > MAX_UPLOAD_BYTES:
                self._send_json(
                    {"error": "Selected log payload exceeds the 120 MB limit."},
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                )
                return

            try:
                raw = self.rfile.read(content_length)
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json({"error": f"Invalid JSON payload: {exc}"}, HTTPStatus.BAD_REQUEST)
                return

            try:
                if body.get("action") == "reset":
                    payload = cache.reset()
                elif "path" in body:
                    payload = cache.set_path(str(body.get("path", "")))
                elif "files" in body:
                    items = body.get("files") or []
                    if not isinstance(items, list) or not items:
                        raise ValueError("No files received.")
                    parsed_files = [
                        (str(item.get("name", "")), str(item.get("content", "")))
                        for item in items
                        if isinstance(item, dict)
                    ]
                    label = str(body.get("label") or "").strip() or (
                        parsed_files[0][0]
                        if len(parsed_files) == 1
                        else f"{len(parsed_files)} selected files"
                    )
                    payload = cache.set_upload(parsed_files, label)
                else:
                    raise ValueError("Request must include 'action', 'path', or 'files'.")
                self._send_bytes(payload, "application/json; charset=utf-8")
            except FileNotFoundError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:  # pragma: no cover
                self._send_json(
                    {"error": f"Failed to parse selected logs: {exc}"},
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                )

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/data":
                qs = parse_qs(parsed.query)
                refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
                try:
                    payload = cache.get_bytes(refresh=refresh)
                    self._send_bytes(payload, "application/json; charset=utf-8")
                except FileNotFoundError as exc:
                    err = json.dumps({"error": str(exc)}).encode("utf-8")
                    self._send_bytes(err, "application/json; charset=utf-8", HTTPStatus.NOT_FOUND)
                except Exception as exc:  # pragma: no cover
                    err = json.dumps({"error": f"Failed to parse logs: {exc}"}).encode("utf-8")
                    self._send_bytes(
                        err,
                        "application/json; charset=utf-8",
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                return

            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return

            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            full_path = os.path.normpath(os.path.join(STATIC_DIR, rel))
            if not full_path.startswith(STATIC_DIR + os.sep) or not os.path.isfile(full_path):
                self._send_bytes(b"Not Found", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)
                return

            ctype, _ = mimetypes.guess_type(full_path)
            content_type = ctype or "application/octet-stream"
            if content_type.startswith("text/") or content_type in (
                "application/json",
                "application/javascript",
            ):
                content_type = f"{content_type}; charset=utf-8"
            with open(full_path, "rb") as fh:
                content = fh.read()
            self._send_bytes(content, content_type)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            pass  # keep terminal output clean

    return TrackerHandler


def print_summary(log_dir: str) -> None:
    data = analyze_logs(log_dir)
    meta = data["meta"]
    isk = data["summary"]["isk"]
    fine = data["summary"]["fine"]
    wallet = data["summary"]["wallet"]
    print(f"Logs scanned: {meta['file_count']} files ({meta['date_start']} -> {meta['date_end']})")
    print(
        f"Messages: {meta['unique_messages']:,} unique "
        f"(deduped from {meta['raw_messages']:,} raw; {meta['lavender_messages']:,} from Lavender)"
    )
    print(
        f"give isk / gimme isk (strict): {isk['strict_total_msgs']} messages "
        f"({isk['give_isk_msgs']} give isk, {isk['gimme_isk_msgs']} gimme isk)"
    )
    print(
        f"give isk / gimme isk (incl. iskies/variants): {isk['inclusive_total_msgs']} messages "
        f"(+{isk['variant_isk_msgs']} variants)"
    )
    print(
        f"idoru fined/fine (explicit mention): {fine['explicit_msgs']} messages "
        f"({fine['explicit_fined_msgs']} 'fined')"
    )
    print(
        f"idoru fined/fine (incl. contextual 'your/his fine'): {fine['inclusive_total_msgs']} messages "
        f"(+{fine['contextual_msgs']} contextual, {fine['ordinary_fine_excluded']} ordinary 'fine' excluded)"
    )
    print(
        f"corp wallet raids (strict): {wallet['strict_total_msgs']} messages "
        f"({wallet['raid_word_msgs']} 'raid/radi', {wallet['other_strict_msgs']} rob/steal/pilfer/pillage)"
    )
    print(
        f"corp wallet raids (incl. corp cash/variants): {wallet['inclusive_total_msgs']} messages "
        f"(+{wallet['variant_msgs']} variants)"
    )
    for ship in REQUESTED_SHIPS:
        req = data["summary"][ship]
        name = ship.capitalize()
        print(
            f"idoru {name} requests (strict): {req['strict_total_msgs']} messages "
            f"({req['give_msgs']} gib/give, {req['where_msgs']} 'where are my')"
        )
        print(
            f"idoru {name} requests (incl. variants): {req['inclusive_total_msgs']} messages "
            f"(+{req['variant_msgs']} variants, {req['other_mentions']} other {name} mentions not counted)"
        )


def main() -> None:
    ap = argparse.ArgumentParser(description="Lavender ISK, Fine, Wallet Raid, Ymir & Vargur Tracker")
    ap.add_argument(
        "--log-dir",
        default=DEFAULT_LOG_DIR,
        help="Path to Pidgin HTML chat log file or folder (or set LAVENDER_LOG_DIR)",
    )
    ap.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    ap.add_argument("--open", action="store_true", help="Open browser automatically")
    ap.add_argument("--summary", action="store_true", help="Print CLI summary and exit")
    args = ap.parse_args()

    if args.summary:
        print_summary(args.log_dir)
        return

    cache = LogCache(args.log_dir)
    # Warm cache immediately when a default log path is configured
    if args.log_dir:
        cache.get_bytes(refresh=True)

    server = ThreadingHTTPServer((args.host, args.port), make_handler(cache))
    url = f"http://{args.host}:{args.port}"
    print(f"Lavender ISK, Fine, Wallet Raid, Ymir & Vargur Tracker running at {url}")
    if args.log_dir:
        print(f"Reading logs from: {args.log_dir}")
    else:
        print("No default log path configured — click 'Choose Log' in the browser.")
    print("Press Ctrl+C to stop.")

    if args.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
