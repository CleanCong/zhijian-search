"""KnowledgePackage 持久化。

存整个 JSON payload。契约由 Pydantic 保证，这里只负责存取。
"""

from __future__ import annotations

import json

from models import KnowledgePackage
from storage.database import get_conn


class PackageRepository:
    def save(self, pkg: KnowledgePackage) -> None:
        payload = json.dumps(pkg.model_dump(mode="json"), ensure_ascii=False)
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO knowledge_packages (package_id, schema_version, query, payload, created_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(package_id) DO UPDATE SET "
                "schema_version=excluded.schema_version, payload=excluded.payload",
                (pkg.package_id, pkg.schema_version, pkg.query, payload, pkg.created_at),
            )

    def get(self, package_id: str) -> KnowledgePackage | None:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT payload FROM knowledge_packages WHERE package_id = ?", (package_id,)
            )
            row = cur.fetchone()
        if not row:
            return None
        return KnowledgePackage.model_validate(json.loads(row["payload"]))

    def exists(self, package_id: str) -> bool:
        with get_conn() as conn:
            cur = conn.execute(
                "SELECT 1 FROM knowledge_packages WHERE package_id = ? LIMIT 1", (package_id,)
            )
            return cur.fetchone() is not None


package_repo = PackageRepository()
