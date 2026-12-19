"""Opt-in per-provider mesh statistics. Never persist prompts or credentials."""
import sqlite3
from contextlib import closing


class RoutingHistory:
    def __init__(self, path):
        self.path = path
        self.stats = {}
        if path.is_file():
            with closing(sqlite3.connect(path)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='attempts'").fetchone():
                    for name, level, count, passed, elapsed in db.execute(
                        "SELECT provider, level, count(*), avg(passed), avg(seconds) "
                        "FROM attempts GROUP BY provider, level"
                    ):
                        self.stats[name, level] = dict(samples=count, pass_rate=passed, seconds=elapsed)

    def record(self, route, passed, seconds):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS attempts "
                       "(provider TEXT, level TEXT, passed INTEGER, seconds REAL)")
            db.execute("INSERT INTO attempts VALUES (?,?,?,?)",
                       (route["provider"], route["difficulty"], int(passed), seconds))

    def adjust(self, name, level, rating):
        metrics = self.stats.get((name, level))
        if not metrics:
            return rating, {}
        # Keep a prior worth four samples to limit the influence of the first run.
        weight = metrics["samples"] / (metrics["samples"] + 4)
        adjusted = dict(rating)
        for key, observed in (("quality", metrics["pass_rate"]),
                              ("latency", metrics["seconds"] / (60 + metrics["seconds"]))):
            adjusted[key] = (1 - weight) * rating.get(key, .5) + weight * observed
        return adjusted, {"observed": metrics}
