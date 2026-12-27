"""The analytics server for the German tutor: takes the apps' answer logs and shows how the kids are doing.

Standard library only (Python 3.9+). Run it with:

    GTUTOR_ANALYTICS_KEY=<a long random secret> python3 server/analytics_server.py --host 0.0.0.0 --port 8765

  POST /ingest     the app uploads a batch of events (header X-API-Key)
  GET  /health     "ok" (no key), for monitoring
  GET  /           the dashboard (open /?key=<secret> once; the page keeps it for its own requests)
  GET  /api/summary  the numbers behind the dashboard (header X-API-Key, or ?key=)

Events are stored once each (a repeated upload is ignored), together with the full original JSON, so any
question can be answered later with plain SQL on the database file.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import os
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

MAX_BODY = 8_000_000      # bytes in one upload
MAX_EVENTS = 2000         # events in one upload
SOCKET_SECONDS = 30       # a connection that sends nothing this long is dropped

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    uid        TEXT PRIMARY KEY,   -- the event's own id, or a hash of it (baselines have none)
    learner    TEXT NOT NULL,
    source     TEXT NOT NULL,      -- "attempts" or "telemetry"
    type       TEXT NOT NULL,      -- attempt, baseline, seed, nudge, session_start, session_end, ...
    at         TEXT,               -- when it happened (UTC, from the app)
    day        TEXT,               -- the learner's local date
    context    TEXT,               -- e.g. warmup.vocab
    competency TEXT,
    task       TEXT,
    item       TEXT,
    fraction   REAL,               -- score between 0 and 1; NULL when there was no machine/own grade
    seconds    REAL,               -- session events: length
    install    TEXT,
    payload    TEXT NOT NULL,      -- the whole event as sent
    received   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_learner_day ON events (learner, day);
CREATE INDEX IF NOT EXISTS events_item ON events (item);
"""


def fraction(score: dict | None) -> float | None:
    """0..1 from any of the app's score kinds (dichotomous, polytomous, estimated); None for no_response."""
    if not isinstance(score, dict):
        return None
    kind = score.get("kind")
    try:
        if kind == "dichotomous":
            return 1.0 if score.get("correct") else 0.0
        if kind in ("polytomous", "estimated"):
            top = float(score.get("max") or 0)
            raw = float(score.get("points", score.get("raw", 0)))
            return max(0.0, min(1.0, raw / top)) if top > 0 and math.isfinite(top) and math.isfinite(raw) else None
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def uid_of(event: dict) -> str:
    if isinstance(event.get("id"), str) and event["id"]:
        return event["id"]
    return "h-" + hashlib.sha256(json.dumps(event, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]


def iso_day(value) -> str | None:
    """"2026-12-27" from an event, or None: the dashboard does sums with days, so nothing else gets in."""
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return None


def row_of(event: dict, source: str, learner: str, install: str, received: str) -> tuple:
    text = lambda key: (str(event[key])[:200] if event.get(key) not in (None, "") else None)
    seconds = event.get("seconds")
    number = isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and 0 <= seconds < 10 ** 9
    payload = json.dumps(event, ensure_ascii=False, allow_nan=False)  # NaN / Infinity aren't JSON
    return (uid_of(event), learner, source, str(event.get("type", "?"))[:40], text("at"),
            iso_day(event.get("date") or event.get("day")), text("context"), text("competency"), text("task"),
            text("item"), fraction(event.get("score")), float(seconds) if number else None, install, payload, received)


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def ingest(self, body: dict) -> int:
        learner = str(body.get("learner", "")).strip()[:80]
        source = str(body.get("source", "attempts"))[:20]
        install = str(body.get("install", ""))[:64]
        events = body.get("events")
        if not learner or not isinstance(events, list) or len(events) > MAX_EVENTS:
            raise ValueError("learner and a list of events (at most %d) are needed" % MAX_EVENTS)
        if learner.endswith("_upload"):
            return 0  # a ghost profile of older apps (the upload bookmark listed as a kid): accepted, not stored
        received = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows = []
        for event in events:
            if not isinstance(event, dict):
                continue
            try:  # one event nothing can store is skipped: refusing the batch would make the app resend it for ever
                row = row_of(event, source, learner, install, received)
                for value in row:
                    if isinstance(value, str):
                        value.encode("utf-8")  # half of a surrogate pair can't be stored
            except (ValueError, TypeError, OverflowError, RecursionError):
                continue
            rows.append(row)
        with self.lock, self.db:
            # SQLite refuses very deeply nested JSON, and one such row would break every summary.
            rows = [r for r in rows if self.db.execute("SELECT json_valid(?)", (r[13],)).fetchone()[0]]
            before = self.db.total_changes
            self.db.executemany("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            return self.db.total_changes - before

    def query(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.lock:
            cur = self.db.execute(sql, args)
            names = [c[0] for c in cur.description]
            # A huge number in an upload comes back as infinity, which isn't JSON: the page couldn't read anything.
            return [{n: None if isinstance(v, float) and not math.isfinite(v) else v for n, v in zip(names, row)}
                    for row in cur.fetchall()]

    def needs_attention(self, attempts: str) -> list[dict]:
        """Learners who haven't practised for 3+ days, or whose accuracy this week is 10+ points under the week before."""
        today = date.today()  # "day" is each learner's local date: run the server in their time zone (TZ=...)
        iso = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
        rows = self.query(
            f"""SELECT learner, MAX(date(day)) AS last_day,
                   ROUND(100.0 * AVG(fraction) FILTER (WHERE day > ?), 1) AS this_week,
                   ROUND(100.0 * AVG(fraction) FILTER (WHERE day <= ? AND day > ?), 1) AS week_before
                FROM events WHERE {attempts} GROUP BY learner""", (iso(7), iso(7), iso(14)))
        out = []
        for r in rows:
            reasons = []
            gone = (today - date.fromisoformat(r["last_day"])).days if r["last_day"] else None
            if gone is not None and gone >= 3:
                reasons.append(f"no practice for {gone} days")
            if r["this_week"] is not None and r["week_before"] is not None and r["this_week"] <= r["week_before"] - 10:
                reasons.append(f"accuracy fell from {r['week_before']}% to {r['this_week']}%")
            if reasons:
                out.append({"learner": r["learner"], "why": "; ".join(reasons), "last_day": r["last_day"]})
        return out

    def summary(self, days: int = 30) -> dict:
        since = (date.today() - timedelta(days=days)).isoformat()
        # Answers nobody checked (a speaking turn without a speech checker) don't count towards accuracy.
        attempts = ("type = 'attempt' AND fraction IS NOT NULL "
                    "AND COALESCE(json_extract(payload, '$.grader'), '') != 'unchecked'")
        return {
            "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "learners": self.query(
                f"""SELECT learner,
                       COUNT(*) FILTER (WHERE type = 'attempt') AS answers,
                       ROUND(100.0 * AVG(fraction) FILTER (WHERE {attempts}), 1) AS accuracy,
                       COUNT(DISTINCT day) FILTER (WHERE type = 'attempt') AS days_practised,
                       COUNT(*) FILTER (WHERE type = 'session_start') AS sessions,
                       ROUND(SUM(seconds) FILTER (WHERE type = 'session_end') / 60.0, 1) AS minutes_in_app,
                       MAX(at) AS last_seen
                    FROM events GROUP BY learner ORDER BY learner"""),
            "daily": self.query(
                f"""SELECT learner, day, COUNT(*) AS answers, ROUND(100.0 * AVG(fraction), 1) AS accuracy
                    FROM events WHERE {attempts} AND day >= ? GROUP BY learner, day ORDER BY day""", (since,)),
            "competencies": self.query(
                f"""SELECT learner, competency, COUNT(*) AS answers, ROUND(100.0 * AVG(fraction), 1) AS accuracy
                    FROM events WHERE {attempts} AND competency IS NOT NULL
                    GROUP BY learner, competency ORDER BY learner, accuracy"""),
            "hardest_items": self.query(
                f"""SELECT learner, item, COUNT(*) AS answers, ROUND(100.0 * AVG(fraction), 1) AS accuracy
                    FROM events WHERE {attempts} AND item IS NOT NULL
                    GROUP BY learner, item HAVING COUNT(*) >= 5 ORDER BY accuracy, answers DESC LIMIT 25"""),
            # Why speaking turns weren't heard (the app logs what the checker heard and the mic loudness for those).
            "pronunciation_misses": self.query(
                """SELECT learner,
                       CASE WHEN json_extract(payload, '$.heard_as') IS NULL THEN 'before diagnostics'
                            WHEN json_extract(payload, '$.heard_as') = '' AND json_extract(payload, '$.mic_peak') < 0.05
                                 THEN 'mic too quiet'
                            WHEN json_extract(payload, '$.heard_as') = '' THEN 'nothing recognised'
                            ELSE 'heard something else' END AS why,
                       COUNT(*) AS answers
                   FROM events WHERE type = 'attempt' AND competency = 'speaking.pronunciation' AND fraction = 0
                   GROUP BY learner, why ORDER BY learner, answers DESC"""),
            # The Chinese class on its own (its answers are in the tables above too).
            "chinese": self.query(
                f"""SELECT learner, COUNT(*) AS answers, ROUND(100.0 * AVG(fraction), 1) AS accuracy,
                       COUNT(DISTINCT day) AS days_practised, MAX(day) AS last_day
                    FROM events WHERE {attempts} AND context LIKE 'zh.%' GROUP BY learner ORDER BY learner"""),
            "needs_attention": self.needs_attention(attempts),
            "sessions": self.query(
                """SELECT learner, day, ROUND(seconds / 60.0, 1) AS minutes, at
                   FROM events WHERE type = 'session_end' ORDER BY at DESC LIMIT 30"""),
            # OSN Biologi/Kimia: one osn_session event per lesson or practice exam (accuracy is in "competencies"
            # under osn-biologi / osn-kimia). Days are UTC dates of the event.
            "osn": self.query(
                """SELECT learner, json_extract(payload, '$.subject') AS subject,
                       COUNT(*) FILTER (WHERE json_extract(payload, '$.mode') = 'lesson') AS lessons,
                       COUNT(*) FILTER (WHERE json_extract(payload, '$.mode') = 'exam') AS exams,
                       ROUND(TOTAL(json_extract(payload, '$.minutes')), 1) AS minutes,
                       COUNT(DISTINCT substr(at, 1, 10)) AS days,
                       MAX(substr(at, 1, 10)) AS last_day
                   FROM events WHERE type = 'osn_session'
                   GROUP BY learner, subject ORDER BY learner, subject"""),
            "osn_exams": self.query(
                """SELECT learner, json_extract(payload, '$.subject') AS subject, substr(at, 1, 10) AS day,
                       json_extract(payload, '$.exam') AS exam, json_extract(payload, '$.score') AS score,
                       json_extract(payload, '$.max') AS max,
                       ROUND(100.0 * json_extract(payload, '$.score') / NULLIF(json_extract(payload, '$.max'), 0), 1)
                           AS percent,
                       json_extract(payload, '$.minutes') AS minutes,
                       CASE WHEN json_extract(payload, '$.time_up') THEN 'yes' ELSE '' END AS time_up
                   FROM events WHERE type = 'osn_session' AND json_extract(payload, '$.mode') = 'exam'
                   ORDER BY at DESC LIMIT 30"""),
        }


DASHBOARD = """<!doctype html><meta charset="utf-8"><title>Deutsch mit Fritz &amp; Pip: analytics</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:15px system-ui,sans-serif;margin:1.5rem auto;max-width:60rem;padding:0 1rem;color:#222}
table{border-collapse:collapse;margin:.5rem 0 1.5rem;width:100%}th,td{border-bottom:1px solid #ddd;padding:.3rem .6rem;text-align:left}
th{background:#f4f4f4}td.n{text-align:right}h2{margin-top:2rem}.bar{background:#4a8;height:.7rem;display:inline-block}</style>
<h1>Deutsch mit Fritz &amp; Pip</h1><div id=out>Loading…</div>
<script>
const key = new URLSearchParams(location.search).get('key') || '';
const esc = s => String(s ?? '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
function table(rows, cols){ if(!rows.length) return '<p>No data yet.</p>';
  return '<table><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr>'+
    rows.map(r=>'<tr>'+cols.map(c=>'<td class="'+(typeof r[c]==='number'?'n':'')+'">'+esc(r[c])+'</td>').join('')+'</tr>').join('')+'</table>'; }
fetch('/api/summary', {headers:{'X-API-Key': key}}).then(r => r.ok ? r.json() : Promise.reject(r.status)).then(d => {
  document.getElementById('out').innerHTML =
    '<h2>Needs attention</h2>'+table(d.needs_attention,['learner','why','last_day'])+
    '<h2>Learners</h2>'+table(d.learners,['learner','answers','accuracy','days_practised','sessions','minutes_in_app','last_seen'])+
    '<h2>Chinese class</h2>'+table(d.chinese||[],['learner','answers','accuracy','days_practised','last_day'])+
    '<h2>Last 30 days</h2>'+table(d.daily.slice().reverse(),['learner','day','answers','accuracy'])+
    '<h2>Skills, weakest first (accuracy %)</h2>'+table(d.competencies,['learner','competency','answers','accuracy'])+
    '<h2>Hardest items (5+ answers)</h2>'+table(d.hardest_items,['learner','item','answers','accuracy'])+
    '<h2>Why speaking turns weren\\'t heard</h2>'+table(d.pronunciation_misses,['learner','why','answers'])+
    '<h2>Recent sessions</h2>'+table(d.sessions,['learner','day','minutes','at'])+
    '<h2>OSN Biologi / Kimia</h2><p style="color:#777">Accuracy per subject is under Skills (osn-biologi, osn-kimia).</p>'+
    table(d.osn||[],['learner','subject','lessons','exams','minutes','days','last_day'])+
    '<h2>OSN practice exams (target 70%)</h2>'+
    table(d.osn_exams||[],['learner','subject','day','exam','score','max','percent','minutes','time_up'])+
    '<p style="color:#777">Updated '+esc(d.generated)+'</p>';
}).catch(e => document.getElementById('out').textContent = 'Could not load (' + e + '). Open this page as /?key=YOUR_KEY');
</script>"""


def make_handler(store: Store, api_key: str, upload_key: str = ""):
    """api_key (admin): may upload and read the numbers. upload_key (optional): may only upload; it is
    shipped inside the public app, so leaking it lets nobody read anything."""
    def authorised(handler, keys=None) -> bool:
        given = handler.headers.get("X-API-Key") or parse_qs(urlparse(handler.path).query).get("key", [""])[0]
        return any(hmac.compare_digest(given.encode(), k.encode()) for k in (keys or [api_key]) if k)

    class Handler(BaseHTTPRequestHandler):
        server_version = "gtutor-analytics"
        timeout = SOCKET_SECONDS

        def log_message(self, fmt, *args):  # quiet: no learner data in the logs
            pass

        def _send(self, code: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, value) -> None:
            self._send(code, json.dumps(value, ensure_ascii=False).encode())

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/health":
                return self._send(200, b"ok", "text/plain")
            if path == "/":
                return self._send(200, DASHBOARD.encode(), "text/html")
            if path == "/api/summary":
                if not authorised(self):
                    return self._json(401, {"error": "key"})
                try:  # ?days=N: how far back the daily table goes (default 30)
                    days = max(1, min(3650, int(parse_qs(urlparse(self.path).query).get("days", ["30"])[0])))
                except ValueError:
                    days = 30
                return self._json(200, store.summary(days))
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if urlparse(self.path).path != "/ingest":
                return self._json(404, {"error": "not found"})
            if not authorised(self, [api_key, upload_key]):
                return self._json(401, {"error": "key"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    return self._json(413, {"error": "body size"})
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("object expected")
                new = store.ingest(body)
            except (ValueError, UnicodeDecodeError, OverflowError) as e:
                return self._json(400, {"error": str(e)})
            except RecursionError:
                return self._json(400, {"error": "too deeply nested"})
            self._json(200, {"ok": True, "new": new})

    return Handler


def serve(host: str, port: int, db_path: str, api_key: str, upload_key: str = "") -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(Store(db_path), api_key, upload_key))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: this computer only)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "data" / "analytics.db"))
    args = parser.parse_args()
    key = os.environ.get("GTUTOR_ANALYTICS_KEY", "")
    if len(key) < 16:
        raise SystemExit("Set GTUTOR_ANALYTICS_KEY to a secret of at least 16 characters "
                         "(for example: python3 -c \"import secrets; print(secrets.token_urlsafe(32))\").")
    upload_key = os.environ.get("GTUTOR_ANALYTICS_UPLOAD_KEY", "")
    if upload_key and len(upload_key) < 16:
        raise SystemExit("GTUTOR_ANALYTICS_UPLOAD_KEY must be at least 16 characters (or unset).")
    httpd = serve(args.host, args.port, args.db, key, upload_key)
    print(f"Analytics server on http://{args.host}:{args.port}  (database: {args.db})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
