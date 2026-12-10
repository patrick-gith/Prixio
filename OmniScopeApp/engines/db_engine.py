"""Connecteur DB (SQL via SQLAlchemy, MongoDB, Redis)."""
import json
import time

from .base import BaseEngine, CrawlResult


class DBEngine(BaseEngine):
    name = "db"

    def run(self, target, params=None):
        start = time.time()
        params = params or {}
        if params.get("encrypted"):
            try:
                from ..crypto import decrypt
                target = decrypt(target)
            except Exception:
                pass
        scheme = target.split(":", 1)[0].lower() if ":" in target else ""

        if scheme in ("mongodb", "mongodb+srv"):
            return self._mongo(target, params, start)
        if scheme == "redis":
            return self._redis(target, params, start)
        return self._sqlalchemy(target, params, start)

    def _sqlalchemy(self, url, params, start):
        sql = params.get("sql")
        if not sql:
            return CrawlResult(
                url=url, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error="Aucune requête SQL fournie",
            )
        try:
            from sqlalchemy import create_engine, text
            engine = create_engine(url, pool_pre_ping=True)
            with engine.connect() as conn:
                result = conn.execute(text(sql))
                rows = [dict(r._mapping) for r in result.fetchall()]
            return CrawlResult(
                url=url, content=json.dumps(rows, ensure_ascii=False, default=str),
                format="json", engine=self.name,
                cost_ms=self._timeit(start), status="success",
                metadata={"row_count": len(rows)},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )

    def _mongo(self, url, params, start):
        try:
            from pymongo import MongoClient
            client = MongoClient(url, serverSelectionTimeoutMS=5000)
            db = params.get("database") or client.get_default_database()
            collection = params.get("collection")
            if not collection:
                return CrawlResult(
                    url=url, engine=self.name, cost_ms=self._timeit(start),
                    status="failed", error="Champ 'collection' requis",
                )
            flt = params.get("filter", {})
            limit = int(params.get("limit", 100))
            docs = list(db[collection].find(flt).limit(limit))
            for d in docs:
                d.pop("_id", None)
            return CrawlResult(
                url=url, content=json.dumps(docs, ensure_ascii=False, default=str),
                format="json", engine=self.name, cost_ms=self._timeit(start),
                status="success", metadata={"row_count": len(docs)},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )

    def _redis(self, url, params, start):
        try:
            import redis
            r = redis.from_url(url, decode_responses=True)
            pattern = params.get("pattern", "*")
            limit = int(params.get("limit", 100))
            keys = list(r.scan_iter(match=pattern, count=limit))[:limit]
            data = {k: r.get(k) for k in keys}
            return CrawlResult(
                url=url, content=json.dumps(data, ensure_ascii=False),
                format="json", engine=self.name, cost_ms=self._timeit(start),
                status="success", metadata={"row_count": len(data)},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name, cost_ms=self._timeit(start),
                status="failed", error=str(e),
            )
