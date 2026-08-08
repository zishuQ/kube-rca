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

    def create(self, definition: ExperimentDefinition) -> str:
        experiment_id = stable_id("exp", definition.name, definition.salt, length=24)
        self.database.execute(
            "INSERT OR REPLACE INTO experiments(id, name, variants_json, salt, active) "
            "VALUES (?, ?, ?, ?, 1)",
            (
                experiment_id,
                definition.name,
                json.dumps(definition.variants, ensure_ascii=False),
                definition.salt,
            ),
        )
        return experiment_id

    def assign(self, experiment_id: str, subject_id: str) -> ExperimentAssignment:
        experiment = self.database.fetch_one(
            "SELECT variants_json, salt, active FROM experiments WHERE id=?", (experiment_id,)
        )
        if not experiment or not bool(experiment["active"]):
            raise ValueError("Experiment is not active")
        variants = json.loads(str(experiment["variants_json"]))
        salt = str(experiment["salt"])
        digest = hashlib.sha256(f"{salt}\x1f{subject_id}".encode()).digest()
        subject_key = hashlib.sha256(digest).hexdigest()
        existing = self.database.fetch_one(
            "SELECT variant FROM experiment_assignments WHERE experiment_id=? AND subject_id=?",
            (experiment_id, subject_key),
        )
        if existing:
            return ExperimentAssignment(
                experiment_id=experiment_id,
                subject_id=subject_id,
                variant=str(existing["variant"]),
            )
        variant = str(variants[int.from_bytes(digest[:8], "big") % len(variants)])
        self.database.execute(
            "INSERT INTO experiment_assignments(experiment_id, subject_id, variant) "
            "VALUES (?, ?, ?)",
            (experiment_id, subject_key, variant),
        )
        return ExperimentAssignment(
            experiment_id=experiment_id, subject_id=subject_id, variant=variant
        )
