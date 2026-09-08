from __future__ import annotations

import hashlib
import json

from pydantic import BaseModel, Field

from cloud_diag.db.connection import Database
from cloud_diag.provenance.hashing import stable_id


class ExperimentDefinition(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    variants: list[str] = Field(min_length=2, max_length=10)
    salt: str = Field(min_length=16, max_length=200)


class ExperimentAssignment(BaseModel):
    experiment_id: str
    subject_id: str
    variant: str


class ExperimentService:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def create(self, definition: ExperimentDefinition) -> str:
        experiment_id = stable_id("exp", definition.name, definition.salt, length=24)
        await self.database.execute(
            """
            INSERT INTO experiments(id, name, variants_json, salt, active)
            VALUES (:id, :name, CAST(:variants AS jsonb), :salt, true)
            ON CONFLICT (id) DO UPDATE SET
                name=EXCLUDED.name, variants_json=EXCLUDED.variants_json,
                salt=EXCLUDED.salt, active=true
            """,
            {
                "id": experiment_id,
                "name": definition.name,
                "variants": json.dumps(definition.variants, ensure_ascii=False),
                "salt": definition.salt,
            },
        )
        return experiment_id

    async def assign(self, experiment_id: str, subject_id: str) -> ExperimentAssignment:
        experiment = await self.database.fetch_one(
            "SELECT variants_json, salt, active FROM experiments WHERE id=:id",
            {"id": experiment_id},
        )
        if not experiment or not bool(experiment["active"]):
            raise ValueError("Experiment is not active")
        raw_variants = experiment["variants_json"]
        variants = raw_variants if isinstance(raw_variants, list) else json.loads(str(raw_variants))
        salt = str(experiment["salt"])
        digest = hashlib.sha256(f"{salt}\x1f{subject_id}".encode()).digest()
        subject_key = hashlib.sha256(digest).hexdigest()
        existing = await self.database.fetch_one(
            (
                "SELECT variant FROM experiment_assignments "
                "WHERE experiment_id=:id AND subject_id=:subject"
            ),
            {"id": experiment_id, "subject": subject_key},
        )
        if existing:
            return ExperimentAssignment(
                experiment_id=experiment_id,
                subject_id=subject_id,
                variant=str(existing["variant"]),
            )
        variant = str(variants[int.from_bytes(digest[:8], "big") % len(variants)])
        await self.database.execute(
            """
            INSERT INTO experiment_assignments(experiment_id, subject_id, variant)
            VALUES (:id, :subject, :variant)
            ON CONFLICT (experiment_id, subject_id) DO NOTHING
            """,
            {"id": experiment_id, "subject": subject_key, "variant": variant},
        )
        return ExperimentAssignment(
            experiment_id=experiment_id, subject_id=subject_id, variant=variant
        )
