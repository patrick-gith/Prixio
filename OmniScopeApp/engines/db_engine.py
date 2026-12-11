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
        if scheme in ("elasticsearch", "es"):
            return self._elasticsearch(target, params, start)
        if scheme == "cassandra":
            return self._cassandra(target, params, start)
        if scheme == "dynamodb":
            return self._dynamodb(target, params, start)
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


    def _elasticsearch(self, url, params, start):
        """Elasticsearch : url = "http://host:9200/index" ou "elasticsearch://"."""
        index = params.get("index", "omni")
        query = params.get("query", {"match_all": {}})
        try:
            from elasticsearch import Elasticsearch
            es = Elasticsearch(url.replace("elasticsearch://", "http://"))
            result = es.search(index=index, query=query, size=100)
            hits = [h.get("_source", {}) for h in result.get("hits", {}).get("hits", [])]
            return CrawlResult(
                url=url, content=json.dumps(hits, ensure_ascii=False, default=str),
                format="json", engine=self.name + "/es",
                cost_ms=self._timeit(start), status="success",
                metadata={"count": len(hits)},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name + "/es",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )

    def _cassandra(self, url, params, start):
        """Cassandra : url = "cassandra://host:9042/keyspace"."""
        try:
            from cassandra.cluster import Cluster
            # Parse host:port
            host_port = url.replace("cassandra://", "").split("/")[0]
            host, _, port = host_port.partition(":")
            port = int(port or 9042)
            cluster = Cluster([host], port=port)
            session = cluster.connect()
            cql = params.get("cql", "")
            if not cql:
                return CrawlResult(
                    url=url, engine=self.name + "/cassandra",
                    cost_ms=self._timeit(start), status="failed",
                    error="Champ 'cql' requis",
                )
            rows = list(session.execute(cql))
            data = [dict(r._asdict()) for r in rows[:100]]
            cluster.shutdown()
            return CrawlResult(
                url=url, content=json.dumps(data, ensure_ascii=False, default=str),
                format="json", engine=self.name + "/cassandra",
                cost_ms=self._timeit(start), status="success",
                metadata={"row_count": len(data)},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name + "/cassandra",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )

    def _dynamodb(self, url, params, start):
        """DynamoDB : url = "dynamodb://region/table"."""
        try:
            import boto3
            import os
            table = params.get("table") or url.replace("dynamodb://", "").split("/")[-1]
            region = os.environ.get("AWS_REGION", "us-east-1")
            client = boto3.client("dynamodb", region_name=region)
            result = client.scan(TableName=table, Limit=100)
            items = result.get("Items", [])
            # Désérialise les types DynamoDB
            from boto3.dynamodb.types import TypeDeserializer
            deserializer = TypeDeserializer()
            data = [{k: deserializer.deserialize(v) for k, v in item.items()} for item in items]
            return CrawlResult(
                url=url, content=json.dumps(data, ensure_ascii=False, default=str),
                format="json", engine=self.name + "/dynamodb",
                cost_ms=self._timeit(start), status="success",
                metadata={"row_count": len(data)},
            )
        except Exception as e:
            return CrawlResult(
                url=url, engine=self.name + "/dynamodb",
                cost_ms=self._timeit(start), status="failed", error=str(e),
            )
