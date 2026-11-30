"""Διαχείριση στόλου μέσω HTTP και SQLite, με τη βιβλιοθήκη της Python."""
import argparse
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
TYPES = (
    ("CombustionCar", "Συμβατικό"),
    ("ElectricVehicle", "Ηλεκτρικό"),
    ("HeavyTruck", "Βαρύ φορτηγό"),
)
FIELDS = ("code", "brand", "model", "year", "daily_cost", "type_id")


@contextmanager
def database(path):
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(path):
    with database(path) as db:
        db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        db.execute("BEGIN IMMEDIATE")
        db.executemany("INSERT OR IGNORE INTO vehicle_types VALUES (?, ?)", TYPES)
        samples = json.loads((ROOT / "sample.json").read_text(encoding="utf-8"))
        db.executemany(
            "INSERT OR IGNORE INTO vehicles VALUES (?, ?, ?, ?, ?, ?)",
            [
                (v["vehicle_id"], v["brand"], v["model"], v["year"],
                 int(Decimal(str(v["daily_cost"])) * 100), v["type"])
                for v in samples["vehicles"]
            ],
        )


def validate(form):
    code, brand, model, year, cost, kind = (form.get(key, "").strip() for key in FIELDS)
    if not all(0 < len(value) <= limit for value, limit in
               [(code, 24), (brand, 60), (model, 60)]):
        raise ValueError("Συμπλήρωσε κωδικό, μάρκα και μοντέλο εντός των ορίων.")
    try:
        year = int(year)
    except ValueError:
        raise ValueError("Το έτος πρέπει να είναι ακέραιος αριθμός.") from None
    if not 1950 <= year <= 2100:
        raise ValueError("Το έτος πρέπει να είναι μεταξύ 1950 και 2100.")
    try:
        cost = Decimal(cost.replace(",", "."))
        if not cost.is_finite() or not 0 <= cost <= 100000 or cost.as_tuple().exponent < -2:
            raise ValueError
        cents = int(cost * 100)
    except (InvalidOperation, ValueError):
        raise ValueError("Δώσε κόστος από 0 έως 100.000 € με έως δύο δεκαδικά.") from None
    if kind not in dict(TYPES):
        raise ValueError("Επίλεξε έγκυρο τύπο οχήματος.")
    return code, brand, model, year, cents, kind


class FleetHandler(BaseHTTPRequestHandler):
    def respond(self, status, content, mime="text/html; charset=utf-8"):
        payload = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def home(self, status=200, notice="", form=None):
        with database(self.server.db_path) as db:
            vehicles = db.execute("""
                SELECT code, brand, model, label, year, daily_cents
                FROM vehicles JOIN vehicle_types ON type_id = vehicle_types.id
                ORDER BY code
            """).fetchall()
            types = db.execute("SELECT id, label FROM vehicle_types ORDER BY label").fetchall()
        rows = []
        for code, brand, model, label, year, cents in vehicles:
            cells = (code, brand, model, label, year, f"{cents // 100},{cents % 100:02d} €")
            rows.append("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in cells) + "</tr>")
        form = form or {}
        options = []
        for key, label in types:
            selected = " selected" if form.get("type_id") == key else ""
            options.append(f'<option value="{escape(key)}"{selected}>{escape(label)}</option>')
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        from string import Template
        fields = {key: escape(form.get(key, ""), quote=True) for key in FIELDS}
        self.respond(status, Template(page).substitute(
            **fields,
            rows="".join(rows),
            options="".join(options),
            count=len(vehicles),
            notice=f'<p class="notice" role="status">{escape(notice)}</p>' if notice else "",
        ))

    def do_GET(self):
        if self.path == "/style.css":
            self.respond(200, (ROOT / "style.css").read_text(encoding="utf-8"), "text/css; charset=utf-8")
        elif self.path in ("/", "/?saved=1"):
            self.home(notice="Το όχημα καταχωρίστηκε." if self.path.endswith("saved=1") else "")
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/vehicles":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self.send_error(415)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                self.send_error(400)
                return
            values = parse_qs(self.rfile.read(length).decode("utf-8"), max_num_fields=20)
        except ValueError:
            self.send_error(400)
            return
        form = {key: value[0] for key, value in values.items()}
        try:
            vehicle = validate(form)
        except ValueError as error:
            self.home(422, str(error), form)
            return
        with database(self.server.db_path) as db:
            result = db.execute(
                "INSERT INTO vehicles VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(code) DO NOTHING",
                vehicle,
            )
        if result.rowcount == 0:
            self.home(409, "Υπάρχει ήδη όχημα με αυτόν τον κωδικό.", form)
            return
        self.send_response(303)
        self.send_header("Location", "/?saved=1")
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "fleet.sqlite3")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    initialize(args.db)
    with ThreadingHTTPServer(("127.0.0.1", args.port), FleetHandler) as server:
        server.db_path = args.db
        print(f"Fleet Manager: http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
