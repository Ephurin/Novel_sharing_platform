from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
import logging
import uuid
from dataclasses import asdict, replace
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, or_, select, update, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger(__name__)
VERIFIED_MENTION_VERSION = 'author-verified-v1'

from domain.entity_profile import EntityProfilePatch, PROFILE_FIELDS, approved_profile
from domain.projection import DuplicateEventError, ProjectionError, validate_payload, project, resolve_entity, transition_from_payload, resolve_effective_facts
from domain.errors import BootstrapConflictError, BaselineReviewRequiredError, ActiveRunConflictError, IdempotencyConflictError, OptimisticLockError, WritingContextAuthorityError
from domain.models import (
    EntityReviewCompletion,
    AnalysisRun,
    BootstrapJob,
    BootstrapRevision,
    NarrativeAlias,
    NarrativeEntity,
    NarrativeEvent,
    NarrativeMention,
    NarrativeProposal,
    NarrativeRelation,
    ProposalStatus,
    StoryBrain,
    StoryPlan,
    StoryPlanObjective,
    AutonomousRun,
    ValidationResult,
    WritingContextPackage,
    WritingGenerationJob,
    WritingPatch,
)
from domain.projection import project_relations, author_relationship, _has_global_world_rule_shape
from infrastructure.database import session_scope
from infrastructure.orm_models import (
    EntityProfileAuditRecord,
    CurrentEntityStateRecord,
    BootstrapJobRecord,
    EventParticipantRecord,
    StateTransitionRecord,
    StoryPlanObjectiveRecord,
    StoryPlanRecord,
    AutonomousRunRecord,
    WritingGenerationRecord,
    AnalysisRunRecord,
    EntityAliasRecord,
    EntityMentionRecord,
    EntityRecord,
    EventRecord,
    FactRecord,
    ProposalDecisionRecord,
    ProposalRecord,
    RelationshipRecord,
    RevisionProvenanceRecord,
    StoryBrainRecord,
)


class PostgresNarrativeRepository:
    supports_bootstrap_lifecycle = True
    supports_setup_v1 = True
    supports_plan_edit_v1 = True
    def complete_entity_review(self, story_id, run_id, audit, proposals):
        """CAS and proposals commit together, including a valid empty extraction."""
        from copy import deepcopy
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update())
            record = session.scalar(select(AnalysisRunRecord).where(
                AnalysisRunRecord.id == uuid.UUID(run_id),
                *self._scope(AnalysisRunRecord, novel_id)).with_for_update())
            if brain is None or record is None:
                raise KeyError(run_id)
            current = record.entity_candidate_audit or {}
            if brain.brain_version != audit['brain_version'] or (brain.entity_guidance or {}).get('version', 0) != audit['guidance_version']:
                raise OptimisticLockError('Canon or guidance changed during extraction')
            if current.get('status') == 'completed' and current.get('review_version') == audit['review_version']:
                rows = session.scalars(select(ProposalRecord).where(
                    *self._scope(ProposalRecord, novel_id), ProposalRecord.analysis_run_id == record.id)
                    .order_by(ProposalRecord.materialization_order)).all()
                return EntityReviewCompletion(tuple(self._to_proposal(row) for row in rows), True)
            if current != audit or current.get('status') != 'entities_reviewed':
                raise OptimisticLockError('Entity checkpoint changed during extraction')
            self.record_revision_provenance(story_id, audit['chapter_id'], audit['revision_id'],
                audit['chapter_number'], _session=session)
            self.save_proposals(story_id, proposals, _session=session)
            record.entity_candidate_audit = {**deepcopy(audit), 'status': 'completed'}
            return EntityReviewCompletion(tuple(proposals), False)

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        tenant_id: str | uuid.UUID,
        actor_id: str | uuid.UUID,
    ) -> None:
        self._session_factory = session_factory
        self.engine = session_factory.kw.get("bind")
        self._tenant_id = uuid.UUID(str(tenant_id))
        self._actor_id = uuid.UUID(str(actor_id))

    def get_story_brain(self, story_id: str, *, read_only: bool = False) -> StoryBrain:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = (session.scalar(select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id)).with_for_update(read=True))
                     if read_only else self._get_or_create_brain(session, novel_id))
            if brain is None:
                raise KeyError(story_id)
            entities = session.scalars(

                select(EntityRecord).where(*self._scope(EntityRecord, novel_id))
            ).all()
            aliases = session.scalars(
                select(EntityAliasRecord)
                .join(EntityRecord, EntityRecord.id == EntityAliasRecord.entity_id)
                .where(*self._scope(EntityRecord, novel_id))
            ).all()
            mentions = session.scalars(
                select(EntityMentionRecord).where(
                    EntityMentionRecord.tenant_id == self._tenant_id,
                    EntityMentionRecord.novel_id == novel_id,
                )
            ).all()
            relations = session.scalars(
                select(RelationshipRecord).where(*self._scope(RelationshipRecord, novel_id))
            ).all()
            events = session.scalars(
                select(EventRecord)
                .where(*self._scope(EventRecord, novel_id))
                .order_by(EventRecord.narrative_order)
            ).all()
            facts = session.scalars(
                select(FactRecord)
                .where(*self._scope(FactRecord, novel_id))
                .order_by(FactRecord.created_at.asc(), FactRecord.id.asc())
            ).all()
            proposals = session.scalars(
                select(ProposalRecord).where(*self._scope(ProposalRecord, novel_id))
            ).all()
            if read_only:
                entities = [e for e in entities if e.confirmation_status == 'confirmed']
                entity_ids = {e.id for e in entities}
                entity_names = {e.canonical_name for e in entities}
                aliases = [a for a in aliases if a.confirmation_status == 'confirmed' and a.entity_id in entity_ids]
                mentions = [m for m in mentions if m.entity_id in entity_ids]
                events = [e for e in events if e.confirmation_status == 'confirmed']
                facts = [f for f in facts if f.confirmation_status == 'confirmed' or f.supersedes_id is not None]
                relations = [r for r in relations if r.subject_name in entity_names and r.object_name in entity_names]
            return StoryBrain(
                story_id=story_id,
                entities=tuple(self._to_entity(item) for item in entities),
                aliases=tuple(
                    NarrativeAlias(
                        alias_id=str(item.id),
                        entity_id=str(item.entity_id),
                        alias=item.alias,
                        normalized_alias=item.normalized_alias,
                    )
                    for item in aliases
                ),
                mentions=tuple(
                    NarrativeMention(
                        mention_id=str(item.id),
                        entity_id=str(item.entity_id),
                        chapter_id=str(item.chapter_id),
                        revision_id=str(item.revision_id),
                        surface_text=item.surface_text,
                        source_start=item.source_start,
                        source_end=item.source_end,
                        source_text_hash=item.source_text_hash,
                        extractor_version=item.extractor_version,
                    )
                    for item in mentions
                ),
                facts=tuple(self._fact_record_to_dict(item) for item in facts),
                relations=tuple(
                    NarrativeRelation(
                        subject=item.subject_name,
                        relation=item.relation_type,
                        object=item.object_name,
                        metadata=dict(item.relation_metadata),
                        source=item.source_type,
                        locked=item.is_locked,
                    )
                    for item in relations
                ),
                events=tuple(self._to_event(item) for item in events),
                proposals=tuple(self._to_proposal(item) for item in proposals),
                transitions=tuple(self._load_transitions(session, novel_id)),
                current_state=self._read_projection(session, novel_id),
                metadata={
                    "brain_id": str(brain.id),
                    "brain_version": str(brain.brain_version),
                    "status": brain.status,
                    "baseline_revision_id": (
                        str(brain.baseline_revision_id) if brain.baseline_revision_id else None
                    ),
                    "verified_amendment_edges": list(self._load_verified_amendment_edges(session, novel_id)),
                },
            )

    def _load_verified_amendment_edges(self, session: Session, novel_id: uuid.UUID | str) -> set[tuple[str, str]]:
        """Load verified (parent_id, successor_id) pairs from author-accepted amendment receipts.

        Strictly validates (F-01, F-05):
        1. ProposalRecord status is 'accepted' and type is 'world_rule_amendment'.
        2. ProposalDecisionRecord decision is 'accept'.
        3. Decision actor matches novel author and payload actor_id.
        4. Edited payload receipt binds proposal_id, actor_id, tenant_id, novel_id, story_brain_id.
        5. Edited payload binds setup_snapshot_id and setup_hash to the active M0 baseline.
        6. Edited payload binds expected_brain_version and resulting_brain_version (expected + 1).
        7. AnalysisRunRecord binds operation ('setup_amendment'), pipeline_version ('setup-rule-amendment-v1'),
           tenant_id, novel_id, and story_brain_id.
        8. Successor and parent FactRecords exist, confirmed, world_rule, matching locks/keys/values/brain_id,
           with successor strictly having global world rule shape.
        9. Root fact of the lineage belongs to the active M0 baseline canonical artifacts.
        """
        n_id = self._novel_id(novel_id)
        stmt = (
            select(ProposalDecisionRecord, ProposalRecord, AnalysisRunRecord)
            .join(ProposalRecord, ProposalRecord.id == ProposalDecisionRecord.proposal_id)
            .join(AnalysisRunRecord, AnalysisRunRecord.id == ProposalRecord.analysis_run_id)
            .where(
                ProposalRecord.novel_id == n_id,
                ProposalRecord.tenant_id == self._tenant_id,
                ProposalRecord.proposal_type == "world_rule_amendment",
                ProposalRecord.status == "accepted",
                ProposalDecisionRecord.decision == "accept",
            )
        )
        candidates = session.execute(stmt).all()
        if not candidates:
            return set()

        # Load active M0 baseline to verify root provenance
        m0_job = session.scalar(
            select(BootstrapJobRecord).where(
                *self._scope(BootstrapJobRecord, n_id),
                BootstrapJobRecord.status == "completed",
                BootstrapJobRecord.stage == "m0_active",
            ).order_by(BootstrapJobRecord.created_at.desc()).limit(1)
        )
        if m0_job is None:
            return set()
        m0_res = m0_job.result or {}
        m0_activation = m0_res.get("setup_activation") or {}
        if (
            m0_res.get("contract_version") != "setup-v1"
            or m0_activation.get("contract_version") != "setup-m0-v1"
            or m0_activation.get("response", {}).get("baseline_kind") != "M0"
        ):
            return set()
        m0_artifacts = set((m0_res.get("setup_review") or {}).get("response", {}).get("canonical_artifact_ids") or [])
        if not m0_artifacts:
            return set()
        m0_snapshot_id_str = str(m0_job.id)
        m0_setup_hash_str = m0_res.get("setup_hash")

        novel_author_row = session.execute(
            text("SELECT author_id FROM novels WHERE novel_id = :n"),
            {"n": n_id},
        ).first()
        novel_author = str(novel_author_row[0]) if novel_author_row else None
        if not novel_author:
            return set()

        brain = session.scalar(
            select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, n_id))
        )
        if brain is None:
            return set()
        brain_id_str = str(brain.id)

        all_facts_list = session.scalars(
            select(FactRecord).where(*self._scope(FactRecord, n_id))
        ).all()
        facts_by_id = {f.id: f for f in all_facts_list}

        verified_edges: set[tuple[str, str]] = set()
        for dec_rec, prop_rec, run_rec in candidates:
            # 1. Validate AnalysisRunRecord scope and operation
            if (
                run_rec.operation != "setup_amendment"
                or run_rec.pipeline_version != "setup-rule-amendment-v1"
                or run_rec.tenant_id != self._tenant_id
                or run_rec.novel_id != n_id
                or run_rec.story_brain_id != brain.id
            ):
                continue

            # 2. Validate ProposalRecord scope
            if (
                prop_rec.tenant_id != self._tenant_id
                or prop_rec.novel_id != n_id
                or prop_rec.story_brain_id != brain.id
                or prop_rec.proposal_type != "world_rule_amendment"
                or prop_rec.status != "accepted"
            ):
                continue

            # 3. Validate Decision Record
            if (
                dec_rec.decision != "accept"
                or str(dec_rec.actor_id) != novel_author
            ):
                continue

            # 4. Validate Edited Payload (Decision Receipt) bindings
            payload = dec_rec.edited_payload or {}
            p_payload = prop_rec.payload or {}
            if not isinstance(payload, dict) or not isinstance(p_payload, dict):
                continue
            if (
                payload.get("contract_version") != "setup-rule-amendment-v1"
                or payload.get("decision_type") != "amendment_decision"
                or payload.get("decision") != "accept"
            ):
                continue
            if payload.get("proposal_id") != str(prop_rec.id):
                continue
            if (
                payload.get("actor_id") != novel_author
                or payload.get("tenant_id") != str(self._tenant_id)
                or payload.get("novel_id") != str(n_id)
                or payload.get("story_brain_id") != brain_id_str
            ):
                continue
            if (
                payload.get("setup_snapshot_id") != m0_snapshot_id_str
                or not m0_setup_hash_str
                or payload.get("setup_hash") != m0_setup_hash_str
            ):
                continue
            if (
                prop_rec.expected_brain_version is None
                or payload.get("expected_brain_version") != prop_rec.expected_brain_version
                or payload.get("resulting_brain_version") != prop_rec.expected_brain_version + 1
            ):
                continue

            parent_id_str = str(payload.get("parent_fact_id") or "").strip()
            successor_id_str = str(payload.get("successor_fact_id") or "").strip()
            artifacts = payload.get("artifact_ids") or []
            if not parent_id_str or not successor_id_str or successor_id_str not in artifacts:
                continue
            if parent_id_str != str(p_payload.get("parent_fact_id") or "").strip():
                continue

            try:
                p_uuid = uuid.UUID(parent_id_str)
                s_uuid = uuid.UUID(successor_id_str)
            except Exception:
                continue

            # 5. Validate Parent and Successor FactRecords
            parent = facts_by_id.get(p_uuid)
            successor = facts_by_id.get(s_uuid)
            if parent is None or successor is None:
                continue
            if parent.story_brain_id != brain.id or successor.story_brain_id != brain.id:
                continue
            if parent.fact_type != "world_rule" or successor.fact_type != "world_rule":
                continue
            if parent.confirmation_status != "confirmed":
                continue
            if successor.confirmation_status != "confirmed" or successor.is_retired:
                continue
            if successor.supersedes_id != parent.id:
                continue
            if successor.source_type != "author_setup":
                continue
            if str(successor.created_by) != novel_author:
                continue
            if not _has_global_world_rule_shape(self._fact_record_to_dict(successor)):
                continue

            # F-05: Verify fact_key, fact_value, and is_locked bindings across
            # parent FactRecord, successor FactRecord, ProposalRecord payload, and DecisionRecord edited_payload (receipt)
            receipt_key = payload.get("fact_key")
            if (
                receipt_key != parent.fact_key
                or receipt_key != successor.fact_key
                or receipt_key != p_payload.get("fact_key")
                or successor.fact_key != parent.fact_key
                or successor.fact_key != p_payload.get("fact_key")
            ):
                continue

            receipt_value = payload.get("fact_value")
            if (
                receipt_value != successor.fact_value
                or receipt_value != p_payload.get("replacement_text")
                or successor.fact_value != p_payload.get("replacement_text")
            ):
                continue

            receipt_lock = payload.get("is_locked")
            if (
                type(receipt_lock) is not bool
                or receipt_lock != parent.is_locked
                or receipt_lock != successor.is_locked
                or receipt_lock != p_payload.get("is_locked")
                or successor.is_locked != parent.is_locked
                or successor.is_locked != p_payload.get("is_locked")
            ):
                continue

            # 6. Verify root fact belongs to M0 canonical artifacts and binds to payload
            curr = parent
            visited_ancestors = {curr.id}
            has_cycle = False
            while curr.supersedes_id is not None:
                parent_ancestor = facts_by_id.get(curr.supersedes_id)
                if parent_ancestor is None or parent_ancestor.id in visited_ancestors:
                    has_cycle = True
                    break
                visited_ancestors.add(parent_ancestor.id)
                curr = parent_ancestor
            if has_cycle:
                continue
            root_id_str = str(curr.id)
            if root_id_str not in m0_artifacts:
                continue
            if payload.get("root_fact_id") != root_id_str or p_payload.get("root_fact_id") != root_id_str:
                continue

            verified_edges.add((parent_id_str, successor_id_str))

        return verified_edges

    @staticmethod
    def _fact_record_to_dict(item: FactRecord) -> dict[str, Any]:
        return {
            "fact_id": str(item.id),
            "story_brain_id": str(item.story_brain_id) if item.story_brain_id else None,
            "tenant_id": str(item.tenant_id) if item.tenant_id else None,
            "novel_id": str(item.novel_id) if item.novel_id else None,
            "subject_entity_id": str(item.subject_entity_id) if item.subject_entity_id else None,
            "fact_type": item.fact_type,
            "fact_key": item.fact_key,
            "fact_value": item.fact_value,
            "source_type": item.source_type,
            "is_locked": item.is_locked,
            "source_revision_id": str(item.source_revision_id) if item.source_revision_id else None,
            "chapter_number": item.chapter_number,
            "source_start": item.source_start,
            "source_end": item.source_end,
            "created_by": str(item.created_by) if item.created_by else None,
            "supersedes_id": str(item.supersedes_id) if item.supersedes_id else None,
            "is_retired": item.is_retired,
            "confirmation_status": item.confirmation_status,
        }

    def _load_transitions(self, session: Session, novel_id: uuid.UUID) -> list[dict[str, Any]]:
        return [
            {
                "transition_id": str(t.id),
                "entity_id": str(t.entity_id),
                "event_id": str(t.event_id) if t.event_id else None,
                "fact_id": str(t.fact_id) if t.fact_id else None,
                "attribute_key": t.attribute_key,
                "new_value": t.new_value,
            }
            for t in session.scalars(
                select(StateTransitionRecord)
                .where(*self._scope(StateTransitionRecord, novel_id))
                .order_by(StateTransitionRecord.sequence)
            ).all()
        ]

    @staticmethod
    def _profile_dto(entity, brain):
        profile = entity.author_profile or {}
        return {
            "entity_id": str(entity.id), "novel_id": str(entity.novel_id),
            "version": entity.profile_version, "brain_version": brain.brain_version,
            "profile": {key: profile.get(key, entity.description or "" if key == "description" else "") for key in PROFILE_FIELDS},
            "effective_from_chapter": profile.get("effective_from_chapter"),
            "author_notes": entity.private_author_notes,
        }

    def get_entity_profile(self, story_id: str, entity_id: str):
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id)).with_for_update(read=True))
            entity = session.scalar(select(EntityRecord).where(*self._scope(EntityRecord, novel_id),
                EntityRecord.id == uuid.UUID(entity_id), EntityRecord.confirmation_status == "confirmed"))
            if brain is None or entity is None:
                raise KeyError(entity_id)
            return self._profile_dto(entity, brain)

    def update_entity_profile(self, story_id: str, entity_id: str, patch: EntityProfilePatch,
                              *, actor_id: str, request_key: str):
        # Revalidate at repository boundary, including callers other than HTTP.
        patch = EntityProfilePatch.model_validate(patch.model_dump(exclude_unset=True))
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_key):
            raise ValueError("Invalid idempotency key")
        actor = uuid.UUID(actor_id)
        novel_id = self._novel_id(story_id)
        entity_uuid = uuid.UUID(entity_id)
        digest = hashlib.sha256(json.dumps([str(entity_uuid), patch.model_dump(exclude_unset=True)],
            sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with session_scope(self._session_factory) as session:
            # Same Brain lock and lock order as Canon acceptance; serializes retries too.
            brain = session.scalar(select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id)).with_for_update())
            entity = session.scalar(select(EntityRecord).where(*self._scope(EntityRecord, novel_id),
                EntityRecord.id == entity_uuid, EntityRecord.confirmation_status == "confirmed").with_for_update())
            if brain is None or entity is None:
                raise KeyError(entity_id)
            prior = session.scalar(select(EntityProfileAuditRecord).where(
                *self._scope(EntityProfileAuditRecord, novel_id), EntityProfileAuditRecord.actor_id == actor,
                EntityProfileAuditRecord.request_key == request_key))
            if prior:
                if prior.input_hash != digest or prior.entity_id != entity_uuid:
                    raise IdempotencyConflictError("Request key was already used")
                return dict(prior.after)
            if brain.brain_version != patch.expected_brain_version or entity.profile_version != patch.expected_version:
                raise OptimisticLockError("Profile or Canon changed; reload before saving")
            before = self._profile_dto(entity, brain)
            profile = dict(entity.author_profile or {})
            canonical_fields = patch.model_fields_set & set(PROFILE_FIELDS)
            if canonical_fields:
                # Full resulting snapshot has one explicit applicability cutoff.
                for key in PROFILE_FIELDS:
                    profile.setdefault(key, before['profile'][key])
                for key in canonical_fields:
                    profile[key] = getattr(patch, key)
                profile['effective_from_chapter'] = patch.effective_from_chapter
                entity.author_profile = profile
                entity.description = profile['description']
                brain.brain_version += 1
            if 'author_notes' in patch.model_fields_set:
                entity.private_author_notes = patch.author_notes
            entity.profile_version += 1
            after = self._profile_dto(entity, brain)
            session.add(EntityProfileAuditRecord(tenant_id=self._tenant_id, novel_id=novel_id,
                entity_id=entity_uuid, actor_id=actor, request_key=request_key, input_hash=digest,
                before=before, after=after))
            return after

    def list_entities(self, story_id: str) -> list[NarrativeEntity]:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            self._get_or_create_brain(session, novel_id)
            records = session.scalars(
                select(EntityRecord).where(*self._scope(EntityRecord, novel_id))
            ).all()
            return [self._to_entity(item) for item in records]

    def upsert_entity(self, story_id: str, entity_data: dict[str, Any]) -> dict[str, Any]:
        name = str(
            entity_data.get("word")
            or entity_data.get("Entity")
            or entity_data.get("name")
            or entity_data.get("normalized_name")
            or entity_data.get("raw_name")
            or ""
        ).strip()
        entity_type = str(
            entity_data.get("type")
            or entity_data.get("entity")
            or entity_data.get("Label")
            or "UNKNOWN"
        ).strip()
        if not name:
            return {"status": "skipped", "reason": "empty_entity_name"}

        novel_id = self._novel_id(story_id)
        normalized = name.casefold()
        with session_scope(self._session_factory) as session:
            brain = self._get_or_create_brain(session, novel_id)
            record = session.scalar(
                select(EntityRecord).where(
                    *self._scope(EntityRecord, novel_id),
                    EntityRecord.normalized_name == normalized,
                )
            )
            if record is None:
                record = EntityRecord(
                    story_brain_id=brain.id,
                    tenant_id=self._tenant_id,
                    novel_id=novel_id,
                    entity_type=entity_type,
                    canonical_name=name,
                    normalized_name=normalized,
                    static_attributes={"mentions": 1, "status": "Alive", "location": "Unknown"},
                    source_type="legacy",
                    confirmation_status="confirmed",
                    confidence=self._decimal(entity_data.get("score")),
                )
                session.add(record)
            else:
                attributes = dict(record.static_attributes)
                attributes["mentions"] = int(attributes.get("mentions", 1)) + 1
                record.static_attributes = attributes
                if record.entity_type == "UNKNOWN" and entity_type != "UNKNOWN":
                    record.entity_type = entity_type
        return {"entity": name, "label": entity_type, "story_id": story_id, "status": "updated"}

    def add_entity_alias(self, story_id: str, entity_id: str, alias: str) -> str:
        novel_id = self._novel_id(story_id)
        entity_uuid = uuid.UUID(entity_id)
        normalized = alias.casefold()
        with session_scope(self._session_factory) as session:
            entity = session.scalar(
                select(EntityRecord).where(
                    EntityRecord.id == entity_uuid,
                    *self._scope(EntityRecord, novel_id),
                )
            )
            if entity is None:
                raise KeyError(f"Entity not found: {entity_id}")
            existing = session.scalar(
                select(EntityAliasRecord).where(
                    EntityAliasRecord.entity_id == entity_uuid,
                    EntityAliasRecord.normalized_alias == normalized,
                )
            )
            if existing is not None:
                return str(existing.id)
            record = EntityAliasRecord(
                entity_id=entity_uuid,
                alias=alias,
                normalized_alias=normalized,
                source_type="author",
                confirmation_status="confirmed",
            )
            session.add(record)
            session.flush()
            return str(record.id)

    def add_entity_mention(
        self,
        story_id: str,
        entity_id: str,
        *,
        chapter_id: str,
        revision_id: str,
        surface_text: str,
        source_start: int,
        source_end: int,
        source_text_hash: str,
        extractor_version: str | None = None,
    ) -> str:
        if source_start < 0 or source_end <= source_start:
            raise ValueError("Invalid evidence span")
        novel_id = self._novel_id(story_id)
        entity_uuid = uuid.UUID(entity_id)
        chapter_uuid = self._stable_uuid("chapter", chapter_id)
        revision_uuid = self._stable_uuid("revision", revision_id)
        with session_scope(self._session_factory) as session:
            entity = session.scalar(
                select(EntityRecord).where(
                    EntityRecord.id == entity_uuid,
                    *self._scope(EntityRecord, novel_id),
                )
            )
            if entity is None:
                raise KeyError(f"Entity not found: {entity_id}")
            existing = session.scalar(
                select(EntityMentionRecord).where(
                    EntityMentionRecord.revision_id == revision_uuid,
                    EntityMentionRecord.entity_id == entity_uuid,
                    EntityMentionRecord.source_start == source_start,
                    EntityMentionRecord.source_end == source_end,
                    EntityMentionRecord.extractor_version == extractor_version,
                    EntityMentionRecord.tenant_id == self._tenant_id,
                    EntityMentionRecord.novel_id == novel_id,
                )
            )
            if existing is not None:
                return str(existing.id)
            record = EntityMentionRecord(
                story_brain_id=entity.story_brain_id,
                entity_id=entity_uuid,
                tenant_id=self._tenant_id,
                novel_id=novel_id,
                chapter_id=chapter_uuid,
                revision_id=revision_uuid,
                surface_text=surface_text,
                source_start=source_start,
                source_end=source_end,
                source_text_hash=source_text_hash,
                extractor_version=extractor_version,
            )
            session.add(record)
            session.flush()
            return str(record.id)

    def append_event(self, story_id: str, event: NarrativeEvent) -> None:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = self._get_or_create_brain(session, novel_id)
            current_order = session.scalar(
                select(func.max(EventRecord.narrative_order)).where(
                    *self._scope(EventRecord, novel_id)
                )
            )
            session.add(
                EventRecord(
                    id=self._stable_uuid("event", event.event_id),
                    story_brain_id=brain.id,
                    tenant_id=self._tenant_id,
                    novel_id=novel_id,
                    narrative_order=(current_order or 0) + 1024,
                    event_type=event.event_type,
                    summary=event.summary,
                    participants=list(event.participants),
                    event_metadata=event.metadata,
                    chapter_number=event.chapter,
                )
            )

    def save_proposals(
        self, story_id: str, proposals: list[NarrativeProposal], *, _session=None
    ) -> list[NarrativeProposal]:
        if not proposals:
            return []
        novel_id = self._novel_id(story_id)
        digest = hashlib.sha256(
            json.dumps(
                [(item.proposal_id, item.payload) for item in proposals],
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        key = f"{self._tenant_id}:proposal-batch:{digest}"
        with (nullcontext(_session) if _session is not None else session_scope(self._session_factory)) as session:
            brain = self._get_or_create_brain(session, novel_id)
            run = None
            if proposals[0].analysis_run_id:
                run = session.scalar(
                    select(AnalysisRunRecord).where(
                        AnalysisRunRecord.id
                        == self._stable_uuid("analysis", proposals[0].analysis_run_id),
                        *self._scope(AnalysisRunRecord, novel_id),
                    )
                )
            if run is None:
                run = self._get_or_create_analysis_run_record(
                    session,
                    brain,
                    novel_id,
                    idempotency_key=key,
                    input_hash=digest,
                    operation="proposal_batch",
                    pipeline_version="legacy-v1",
                )
            for index, proposal in enumerate(proposals):
                proposal_id = self._stable_uuid("proposal", proposal.proposal_id)
                existing = session.scalar(
                    select(ProposalRecord).where(
                        ProposalRecord.id == proposal_id,
                        *self._scope(ProposalRecord, novel_id),
                    )
                )
                if existing is None:
                    session.add(
                        ProposalRecord(
                            id=proposal_id,
                            analysis_run_id=run.id,
                            story_brain_id=brain.id,
                            tenant_id=self._tenant_id,
                            novel_id=novel_id,
                            dependency_group_id=(
                                self._stable_uuid("proposal-group", proposal.dependency_group_id)
                                if proposal.dependency_group_id
                                else run.id
                            ),
                            materialization_order=proposal.materialization_order or index,
                            proposal_type=proposal.proposal_type,
                            payload=proposal.payload,
                            evidence=list(proposal.evidence),
                            confidence=self._decimal(proposal.confidence),
                            status=proposal.status.value,
                            expected_brain_version=proposal.expected_brain_version,
                            decision_reason=proposal.decision_reason,
                        )
                    )
        return proposals

    def list_proposals(
        self,
        story_id: str,
        *,
        status: str | None = None,
        proposal_type: str | None = None,
        analysis_run_id: str | None = None,
    ) -> list[NarrativeProposal]:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            statement = select(ProposalRecord).where(
                *self._scope(ProposalRecord, novel_id)
            )
            if status:
                statement = statement.where(ProposalRecord.status == status)
            if proposal_type:
                statement = statement.where(ProposalRecord.proposal_type == proposal_type)
            if analysis_run_id:
                statement = statement.where(
                    ProposalRecord.analysis_run_id
                    == self._stable_uuid("analysis", analysis_run_id)
                )
            records = session.scalars(
                statement.order_by(ProposalRecord.materialization_order, ProposalRecord.created_at)
            ).all()
            return [self._to_proposal(item) for item in records]

    def locate_proposal(self, proposal_id: str) -> tuple[str, NarrativeProposal]:
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(ProposalRecord).where(
                    ProposalRecord.id == self._stable_uuid("proposal", proposal_id),
                    ProposalRecord.tenant_id == self._tenant_id,
                )
            )
            if record is None:
                raise KeyError(f"Proposal not found: {proposal_id}")
            return str(record.novel_id), self._to_proposal(record)

    def locate_proposal_group(self, group_id: str) -> tuple[str, list[NarrativeProposal]]:
        group_uuid = self._stable_uuid("proposal-group", group_id)
        with session_scope(self._session_factory) as session:
            records = session.scalars(
                select(ProposalRecord)
                .where(
                    ProposalRecord.dependency_group_id == group_uuid,
                    ProposalRecord.tenant_id == self._tenant_id,
                )
                .order_by(ProposalRecord.materialization_order, ProposalRecord.created_at)
            ).all()
            if not records or len({r.novel_id for r in records}) != 1:
                raise KeyError(f"Proposal group not found: {group_id}")
            return str(records[0].novel_id), [self._to_proposal(item) for item in records]


    def accept_proposal_group(
        self,
        story_id: str,
        proposal_ids: list[str],
        expected_brain_version: int,
        *,
        edited_payloads: dict[str, dict[str, Any]] | None = None,
        reason: str | None = None,
    ) -> dict[str, Any]:
        from domain.errors import ProposalAlreadyDecidedError

        novel_id = self._novel_id(story_id)
        proposal_uuids = [self._stable_uuid("proposal", item) for item in proposal_ids]
        if not proposal_uuids or len(proposal_uuids) != len(set(proposal_uuids)):
            raise ProjectionError('Submit the complete dependency group exactly once')
        edited_payloads = edited_payloads or {}
        if not set(edited_payloads) <= set(proposal_ids):
            raise ProjectionError('Edited proposal IDs must belong to the submitted group')
        with session_scope(self._session_factory) as session:
            brain = session.scalar(
                select(StoryBrainRecord)
                .where(*self._scope(StoryBrainRecord, novel_id))
                .with_for_update()
            )
            if brain is None:
                raise KeyError(f"Story Brain not found: {story_id}")
            if brain.brain_version != expected_brain_version:
                raise OptimisticLockError(story_id)
            proposals = session.scalars(
                select(ProposalRecord)
                .where(
                    ProposalRecord.id.in_(proposal_uuids),
                    *self._scope(ProposalRecord, novel_id),
                )
                .order_by(ProposalRecord.materialization_order)
                .with_for_update()
            ).all()
            if len(proposals) != len(set(proposal_uuids)):
                raise KeyError("Proposal group is incomplete")
            self._guard_setup_review(session, proposals, novel_id)
            if any(item.status != ProposalStatus.PENDING.value for item in proposals):
                raise ProposalAlreadyDecidedError("Proposal group contains a decided proposal")
            groups = {item.dependency_group_id for item in proposals}
            if len(groups) != 1:
                raise ProjectionError('Submit one complete dependency group')
            # Authoritative membership, including decided members, under the same
            # Brain/row locks as Canon materialization and its single version increment.
            members = session.scalars(select(ProposalRecord).where(
                *self._scope(ProposalRecord, novel_id),
                ProposalRecord.dependency_group_id == next(iter(groups)))
                .order_by(ProposalRecord.materialization_order, ProposalRecord.id)
                .with_for_update()).all()
            if {p.id for p in members} != set(proposal_uuids):
                raise ProjectionError('Submit the complete dependency group exactly once')
            from domain.event_duplicates import can_rebase, duplicate_event, duplicate_message
            if any(item.expected_brain_version != expected_brain_version for item in proposals) \
                    and not can_rebase(item.proposal_type for item in proposals):
                raise OptimisticLockError(story_id)
            event_proposals = [p for p in proposals if p.proposal_type == "event"]
            if event_proposals:
                existing = [NarrativeEvent(event_id=str(e.id), event_type=e.event_type, summary=e.summary,
                                           chapter=e.chapter_number, metadata=e.event_metadata or {})
                            for e in session.scalars(select(EventRecord).where(
                                *self._scope(EventRecord, novel_id),
                                EventRecord.confirmation_status == "confirmed")).all()]
                for proposal in event_proposals:
                    external = next(p for p in proposal_ids if self._stable_uuid('proposal', p) == proposal.id)
                    repeated = duplicate_event(edited_payloads.get(external, proposal.payload),
                                               proposal.evidence or [], existing)
                    if repeated is not None:
                        raise DuplicateEventError(duplicate_message(repeated))

            if edited_payloads:
                from domain.projection import validate_author_edit
                entity_ids = {str(e) for e in session.scalars(select(EntityRecord.id).where(
                    *self._scope(EntityRecord, novel_id), EntityRecord.confirmation_status == 'confirmed')).all()}
                entity_ids.update(p.payload['entity_id'] for p in proposals
                    if p.proposal_type == 'entity' and p.payload.get('entity_id'))
                for proposal in proposals:
                    external = next(p for p in proposal_ids if self._stable_uuid('proposal', p) == proposal.id)
                    if external in edited_payloads:
                        allowed_ids = entity_ids
                        if proposal.analysis_run_id:
                            run = session.scalar(select(AnalysisRunRecord).where(
                                AnalysisRunRecord.id == proposal.analysis_run_id,
                                *self._scope(AnalysisRunRecord, novel_id)))
                            audit = (run.entity_candidate_audit or {}) if run else {}
                            if audit.get('status') in ('entities_reviewed', 'completed'):
                                allowed_ids = {e['entity_id'] for e in audit.get('entities', [])}
                        validate_author_edit(proposal.proposal_type, proposal.payload,
                            edited_payloads[external], allowed_ids)

            artifact_ids: list[str] = []
            for proposal in proposals:
                external_id = next(
                    item for item in proposal_ids if self._stable_uuid("proposal", item) == proposal.id
                )
                payload = edited_payloads.get(external_id, proposal.payload)
                reserved = proposal.payload.get('entity_id') if proposal.proposal_type == 'entity' else None
                if reserved:
                    if payload.get('entity_id', reserved) != reserved:
                        raise ProjectionError('Reviewed entity identity ID is immutable')
                    payload = {**payload, 'entity_id': reserved}
                validate_payload(proposal.proposal_type, payload)
                if proposal.proposal_type == "entity":
                    normalized = str(payload["normalized_name"]).casefold()
                    assigned_id = uuid.UUID(payload['entity_id']) if payload.get('entity_id') else None
                    if assigned_id:
                        if session.get(EntityRecord, assigned_id) is not None:
                            raise ProjectionError('New reviewed identity ID is already in use')
                        entity = None
                    else:
                        entity = session.scalar(select(EntityRecord).where(
                            *self._scope(EntityRecord, novel_id), EntityRecord.normalized_name == normalized))
                    if entity and entity.is_locked and entity.entity_type != payload["entity_type"]:
                        raise OptimisticLockError("Author-locked entity conflicts with proposal")
                    if entity is None:
                        entity = EntityRecord(
                            **({"id": assigned_id} if assigned_id else {}),
                            story_brain_id=brain.id,
                            tenant_id=self._tenant_id,
                            novel_id=novel_id,
                            entity_type=str(payload["entity_type"]),
                            canonical_name=str(payload["canonical_name"]),
                            normalized_name=normalized,
                            static_attributes={"mentions": 0 if payload.get("source_type") == "author_declaration" else 1, "status": payload.get("initial_status", "Alive"), "location": "Unknown", "source_type": payload.get("source_type", "AI")},
                            source_type="AI",
                            confirmation_status="confirmed",
                            confidence=proposal.confidence,
                        )
                        session.add(entity)
                        session.flush()
                    artifact_ids.append(str(entity.id))
                    if assigned_id and proposal.analysis_run_id:
                        run = session.scalar(select(AnalysisRunRecord).where(
                            AnalysisRunRecord.id == proposal.analysis_run_id,
                            *self._scope(AnalysisRunRecord, novel_id)))
                        audit = (run.entity_candidate_audit or {}) if run else {}
                        if audit.get('identity_inventory_version') == 2:
                            frozen = next((item for item in audit['entities']
                                           if item['entity_id'] == str(entity.id)
                                           and not item['canonical_entity_id']), None)
                            if audit['status'] != 'completed' or frozen is None:
                                raise ProjectionError('Missing completed identity evidence')
                            evidence = proposal.evidence[0] if proposal.evidence else {}
                            if (evidence.get('revision_id'), evidence.get('chapter_id'), evidence.get('text_hash')) != (
                                    audit['revision_id'], audit['chapter_id'], audit['source_hash']):
                                raise ProjectionError('Identity proposal source differs from frozen review')
                            self._persist_reviewed_mentions(session, brain, audit, frozen)
                elif proposal.proposal_type == "event":
                    event_uuid = self._stable_uuid("event", str(payload.get("event_id") or external_id))
                    if session.scalar(select(EventRecord.id).where(EventRecord.id == event_uuid, *self._scope(EventRecord, novel_id))):
                        raise ProjectionError("Historical event IDs are immutable and unique")
                    current_order = session.scalar(
                        select(func.max(EventRecord.narrative_order)).where(
                            *self._scope(EventRecord, novel_id)
                        )
                    )
                    evidence = proposal.evidence[0] if proposal.evidence else {}
                    rev_uuid = (
                        self._stable_uuid("revision", str(evidence["revision_id"]))
                        if evidence.get("revision_id")
                        else None
                    )
                    event_ch = None
                    if rev_uuid:
                        prov = session.scalar(
                            select(RevisionProvenanceRecord).where(
                                RevisionProvenanceRecord.revision_id == rev_uuid,
                                *self._scope(RevisionProvenanceRecord, novel_id),
                            )
                        )
                        if prov:
                            event_ch = prov.chapter_number
                    if event_ch is None:
                        event_ch = evidence.get("chapter_number")
                    if event_ch is None:
                        event_ch = payload.get("chapter_number") or payload.get("chapter")
                    if event_ch is None:
                        raise ValueError(f"Event proposal {external_id} lacks canonical chapter provenance")

                    event = EventRecord(
                        id=self._stable_uuid("event", str(payload.get("event_id") or external_id)),
                        story_brain_id=brain.id,
                        tenant_id=self._tenant_id,
                        novel_id=novel_id,
                        narrative_order=(current_order or 0) + 1024,
                        event_type=str(payload["event_type"]),
                        summary=str(payload["summary"]),
                        participants=list(payload.get("participants", [])),
                        event_metadata={**payload, "evidence": list(proposal.evidence)},
                        chapter_number=int(event_ch),
                        source_type="AI",
                        confirmation_status="confirmed",
                    )
                    session.add(event)
                    session.flush()
                    entities = [self._to_entity(e) for e in session.scalars(
                        select(EntityRecord).where(*self._scope(EntityRecord, novel_id))).all()]
                    for entity_id in {resolve_entity(p, entities) for p in event.participants}:
                        session.add(EventParticipantRecord(event_id=event.id, entity_id=uuid.UUID(entity_id)))
                    artifact_ids.append(str(event.id))
                elif proposal.proposal_type == "state_transition":
                    entities, facts, events, transitions = self._projection_inputs(session, novel_id)
                    transition = transition_from_payload(str(proposal.id), payload, entities, events, facts)
                    session.add(StateTransitionRecord(
                        id=proposal.id, story_brain_id=brain.id, tenant_id=self._tenant_id, novel_id=novel_id,
                        entity_id=uuid.UUID(transition["entity_id"]),
                        event_id=uuid.UUID(transition["event_id"]) if transition["event_id"] else None,
                        fact_id=uuid.UUID(transition["fact_id"]) if transition["fact_id"] else None,
                        attribute_key=transition["attribute_key"], new_value=transition["new_value"],
                        sequence=len(transitions) + 1))
                    session.flush()
                    artifact_ids.append(str(proposal.id))
                elif proposal.proposal_type == "alias":
                    alias_entity_id = payload.get('entity_id')
                    if not payload.get('entity_id'):
                        entities = [self._to_entity(e) for e in session.scalars(select(EntityRecord).where(*self._scope(EntityRecord, novel_id))).all()]
                        alias_entity_id = resolve_entity(payload.get('entity_name', ''), entities)
                    # Sequential import links later chapters to known entities, so an alias the
                    # author already approved can be proposed again: accepting it is a no-op.
                    alias = session.scalar(select(EntityAliasRecord).where(
                        EntityAliasRecord.entity_id == uuid.UUID(str(alias_entity_id)),
                        EntityAliasRecord.normalized_alias == str(payload["alias"]).casefold()))
                    if alias is None:
                        alias = EntityAliasRecord(
                            entity_id=uuid.UUID(str(alias_entity_id)),
                            alias=str(payload["alias"]),
                            normalized_alias=str(payload["alias"]).casefold(),
                            source_type="AI",
                            confirmation_status="confirmed",
                            confidence=proposal.confidence,
                        )
                        session.add(alias)
                        session.flush()
                    artifact_ids.append(str(alias.id))
                elif proposal.proposal_type == "fact":
                    fact_subject_id = payload.get('subject_entity_id')
                    if payload.get('subject_entity_name'):
                        entities = [self._to_entity(e) for e in session.scalars(select(EntityRecord).where(*self._scope(EntityRecord, novel_id))).all()]
                        resolved = resolve_entity(payload['subject_entity_name'], entities)
                        if fact_subject_id and fact_subject_id != resolved:
                            raise ProjectionError('Fact subject ID conflicts with its legacy name')
                        fact_subject_id = resolved
                    evidence = proposal.evidence[0] if proposal.evidence else {}
                    fact_ch = payload.get("chapter_number")
                    rev_uuid = (
                        self._stable_uuid("revision", str(evidence["revision_id"]))
                        if evidence.get("revision_id")
                        else None
                    )
                    if fact_ch is None and rev_uuid:
                        prov = session.scalar(
                            select(RevisionProvenanceRecord).where(
                                RevisionProvenanceRecord.revision_id == rev_uuid,
                                *self._scope(RevisionProvenanceRecord, novel_id),
                            )
                        )
                        if prov:
                            fact_ch = prov.chapter_number
                    fact = FactRecord(
                        story_brain_id=brain.id,
                        tenant_id=self._tenant_id,
                        novel_id=novel_id,
                        subject_entity_id=(
                            uuid.UUID(str(fact_subject_id))
                            if fact_subject_id
                            else None
                        ),
                        fact_type=str(payload.get("fact_type", "world_rule")),
                        fact_key=str(payload["fact_key"]),
                        fact_value=payload["fact_value"],
                        chapter_number=fact_ch,
                        source_type="AI",
                        confirmation_status="confirmed",
                        confidence=proposal.confidence,
                        priority=int(payload.get("priority", 0)),
                        source_revision_id=rev_uuid,
                        source_start=evidence.get("start"),
                        source_end=evidence.get("end"),
                        created_by=self._actor_id,
                    )
                    session.add(fact)
                    session.flush()
                    artifact_ids.append(str(fact.id))
                    if fact.subject_entity_id:
                        entities, facts, events, transitions = self._projection_inputs(session, novel_id)
                        transition = transition_from_payload(
                            str(uuid.uuid5(uuid.NAMESPACE_URL, f"initial:{fact.id}")),
                            {"entity_id": str(fact.subject_entity_id), "fact_id": str(fact.id),
                             "attribute_key": fact.fact_key, "new_value": fact.fact_value},
                            entities, events, facts)
                        session.add(StateTransitionRecord(
                            id=uuid.UUID(transition["transition_id"]), story_brain_id=brain.id,
                            tenant_id=self._tenant_id, novel_id=novel_id, entity_id=fact.subject_entity_id,
                            fact_id=fact.id, attribute_key=fact.fact_key, new_value=fact.fact_value,
                            sequence=len(transitions) + 1))
                        session.flush()
                else:
                    raise ValueError(f"Unsupported proposal type: {proposal.proposal_type}")

                proposal.payload = payload
                proposal.status = ProposalStatus.ACCEPTED.value
                proposal.decision_reason = reason
                session.add(
                    ProposalDecisionRecord(
                        proposal_id=proposal.id,
                        actor_id=self._actor_id,
                        decision="edit_accept" if external_id in edited_payloads else "accept",
                        edited_payload=payload if external_id in edited_payloads else None,
                        reason=reason,
                    )
                )
            self._persist_projection(session, brain, novel_id)
            brain.brain_version += 1
            session.flush()
            return {
                "proposal_ids": proposal_ids,
                "canonical_artifact_ids": artifact_ids,
                "brain_version": brain.brain_version,
                "status": "accepted",
            }

    def decide_proposal(
        self, story_id: str, proposal_id: str, accepted: bool, reason: str | None = None
    ) -> NarrativeProposal:
        novel_id = self._novel_id(story_id)
        if accepted:
            # Legacy internal callers must use the same Canon transaction, never a
            # status-only approval/version update. The transaction rechecks everything.
            with session_scope(self._session_factory) as session:
                proposal = session.scalar(select(ProposalRecord).where(
                    ProposalRecord.id == self._stable_uuid('proposal', proposal_id),
                    *self._scope(ProposalRecord, novel_id)))
                if proposal is None:
                    raise KeyError(proposal_id)
                expected = proposal.expected_brain_version
            self.accept_proposal_group(story_id, [proposal_id], expected, reason=reason)
            return self.locate_proposal(proposal_id)[1]
        self._reject_pending_group(story_id, single_proposal_id=proposal_id, reason=reason)
        return self.locate_proposal(proposal_id)[1]

    def reject_proposal_group(
        self, story_id: str, group_id: str, expected_brain_version: int,
        *, reason: str | None = None, actor_id: str | None = None,
    ) -> dict[str, Any]:
        return self._reject_pending_group(story_id, group_id=group_id,
            expected_brain_version=expected_brain_version, reason=reason, actor_id=actor_id)

    def _reject_pending_group(
        self, story_id: str, *, group_id: str | None = None,
        single_proposal_id: str | None = None, expected_brain_version: int | None = None,
        reason: str | None = None, actor_id: str | None = None,
    ) -> dict[str, Any]:
        """One rejection invariant, serialized against Canon by Brain-before-group locks."""
        from domain.errors import ProposalAlreadyDecidedError

        novel_id = self._novel_id(story_id)
        actor = uuid.UUID(actor_id) if actor_id is not None else self._actor_id
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update())
            if brain is None:
                raise KeyError(story_id)
            if expected_brain_version is not None and brain.brain_version != expected_brain_version:
                raise OptimisticLockError(story_id)
            if single_proposal_id is not None:
                selected = session.scalar(select(ProposalRecord).where(
                    *self._scope(ProposalRecord, novel_id),
                    ProposalRecord.id == self._stable_uuid('proposal', single_proposal_id)))
                if selected is None:
                    raise KeyError(single_proposal_id)
                group_uuid = selected.dependency_group_id
            else:
                group_uuid = self._stable_uuid('proposal-group', group_id)
            members = session.scalars(select(ProposalRecord).where(
                *self._scope(ProposalRecord, novel_id), ProposalRecord.dependency_group_id == group_uuid)
                .order_by(ProposalRecord.materialization_order, ProposalRecord.id)
                .with_for_update()).all()
            if not members:
                raise KeyError(group_id)
            if single_proposal_id is not None and len(members) != 1:
                from domain.proposal_dependencies import rejection_set
                by_id = {self._to_proposal(p).proposal_id: p for p in members}
                chosen = rejection_set(self._to_proposal(selected), [self._to_proposal(p) for p in members])
                if chosen is None:
                    raise ProjectionError('Reject the complete dependency group using the group rejection endpoint')
                # Detach only the rejected proposals (an event takes its state changes). The remaining
                # pending group can still be approved in full without a decided member.
                if any(p.status != ProposalStatus.PENDING.value for p in members):
                    raise ProposalAlreadyDecidedError('Proposal group contains a decided proposal')
                detached = self._stable_uuid('proposal-group', f'rejected:{selected.id}')
                members = [by_id[p.proposal_id] for p in chosen]
                for record in members:
                    record.dependency_group_id = detached
            self._guard_setup_review(session, members, novel_id)
            if any(p.status != ProposalStatus.PENDING.value for p in members):
                raise ProposalAlreadyDecidedError('Proposal group contains a decided proposal')
            for proposal in members:
                proposal.status = ProposalStatus.REJECTED.value
                proposal.decision_reason = reason
                session.add(ProposalDecisionRecord(proposal_id=proposal.id,
                    actor_id=actor, decision='reject', reason=reason))
            session.flush()
            # Rejection is a decision only. Canon and its version remain untouched.
            return {'group_id': str(group_uuid), 'proposal_ids': [str(p.id) for p in members],
                'status': 'rejected', 'brain_version': brain.brain_version}

    def get_current_state(self, story_id: str) -> dict[str, Any]:
        with session_scope(self._session_factory) as session:
            return self._read_projection(session, self._novel_id(story_id))

    def rebuild_projection(self, story_id: str, expected_brain_version: int) -> dict[str, Any]:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update())
            if brain is None:
                raise KeyError(story_id)
            if brain.brain_version != expected_brain_version:
                raise OptimisticLockError(story_id)
            return self._persist_projection(session, brain, novel_id)

    def _projection_inputs(self, session, novel_id):
        brain = session.scalar(
            select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id))
        )
        entities = [self._to_entity(e) for e in session.scalars(
            select(EntityRecord).where(*self._scope(EntityRecord, novel_id))).all()]
        raw_fact_records = session.scalars(
            select(FactRecord)
            .where(*self._scope(FactRecord, novel_id))
            .order_by(FactRecord.created_at.asc(), FactRecord.id.asc())
        ).all()
        effective_fact_dicts = resolve_effective_facts(
            [self._fact_record_to_dict(f) for f in raw_fact_records],
            tenant_id=str(self._tenant_id),
            novel_id=str(novel_id),
            story_brain_id=str(brain.id) if brain else None,
            verified_amendment_edges=self._load_verified_amendment_edges(session, novel_id),
        )
        effective_fact_ids = {f["fact_id"] for f in effective_fact_dicts}
        facts = [
            {
                "fact_id": f["fact_id"],
                "subject_entity_id": f.get("subject_entity_id"),
                "fact_key": f.get("fact_key"),
                "fact_value": f.get("fact_value"),
                "is_locked": bool(f.get("is_locked", False)),
            }
            for f in effective_fact_dicts
        ]
        events = [self._to_event(e) for e in session.scalars(select(EventRecord).where(
            *self._scope(EventRecord, novel_id)).order_by(EventRecord.narrative_order)).all()]
        transitions = [
            t
            for t in self._load_transitions(session, novel_id)
            if t.get("event_id") is not None or t.get("fact_id") in effective_fact_ids
        ]
        return entities, facts, events, transitions

    def _persist_projection(self, session, brain, novel_id):
        inputs = self._projection_inputs(session, novel_id)
        state = project(*inputs)
        records = session.scalars(select(RelationshipRecord).where(*self._scope(RelationshipRecord, novel_id))).all()
        originals = [NarrativeRelation(subject=r.subject_name, object=r.object_name, relation=r.relation_type,
            metadata=r.relation_metadata or {}, source=r.source_type, locked=r.is_locked) for r in records]
        projected = project_relations(inputs[0], originals, state)  # Validate before any projection mutation.
        session.execute(delete(CurrentEntityStateRecord).where(*self._scope(CurrentEntityStateRecord, novel_id)))
        for entity_id, attributes in state['entities'].items():
            session.add(CurrentEntityStateRecord(story_brain_id=brain.id, entity_id=uuid.UUID(entity_id),
                tenant_id=self._tenant_id, novel_id=novel_id, state=attributes,
                provenance=state['provenance'][entity_id]))
        retained = [r for r in records if r.source_type != 'projection' or r.is_locked]
        for row, relation in zip(retained, projected[:len(retained)]):
            row.relation_metadata = relation.metadata
        session.execute(delete(RelationshipRecord).where(*self._scope(RelationshipRecord, novel_id),
            RelationshipRecord.source_type == 'projection', RelationshipRecord.is_locked.is_(False)))
        for r in projected[len(retained):]:
            session.add(RelationshipRecord(story_brain_id=brain.id, tenant_id=self._tenant_id, novel_id=novel_id,
                subject_name=r.subject, object_name=r.object, relation_type=r.relation,
                source_type='projection', relation_metadata=r.metadata))
        session.flush()
        return state

    def _read_projection(self, session, novel_id):
        records = session.scalars(select(CurrentEntityStateRecord).where(
            *self._scope(CurrentEntityStateRecord, novel_id))).all()
        entities = [self._to_entity(e) for e in session.scalars(select(EntityRecord).where(
            *self._scope(EntityRecord, novel_id))).all()]
        relationships = []
        for record in records:
            for target, relation in record.state.get("active_relationships", {}).items():
                relationships.append({"subject_entity_id": str(record.entity_id),
                    "object_entity_id": resolve_entity(target, entities), "relation": relation,
                    **record.provenance["active_relationships"]})
        relationships.sort(key=lambda r: (r["subject_entity_id"], r["object_entity_id"], r["relation"]))
        return {"entities": {str(r.entity_id): r.state for r in records},
                "provenance": {str(r.entity_id): r.provenance for r in records},
                "relationships": relationships, "projection_version": 1}

    def get_or_create_analysis_run(
        self,
        story_id: str,
        *,
        idempotency_key: str,
        input_hash: str,
        operation: str,
        pipeline_version: str,
    ) -> AnalysisRun:
        if not idempotency_key.startswith(f"{self._tenant_id}:"):
            raise ValueError("idempotency_key must start with the scoped tenant_id")
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = self._get_or_create_brain(session, novel_id)
            record = self._get_or_create_analysis_run_record(
                session,
                brain,
                novel_id,
                idempotency_key=idempotency_key,
                input_hash=input_hash,
                operation=operation,
                pipeline_version=pipeline_version,
            )
            return self._to_analysis_run(record)

    def get_related_entities(
        self, story_id: str, entity_name: str, limit: int = 10
    ) -> list[dict[str, str]]:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            records = session.scalars(
                select(RelationshipRecord)
                .where(
                    *self._scope(RelationshipRecord, novel_id),
                    (
                        (func.lower(RelationshipRecord.subject_name) == entity_name.casefold())
                        | (func.lower(RelationshipRecord.object_name) == entity_name.casefold())
                    ),
                )
                .limit(limit)
            ).all()
            return [
                {
                    "name": (
                        item.object_name
                        if item.subject_name.casefold() == entity_name.casefold()
                        else item.subject_name
                    ),
                    "relation": item.relation_type,
                }
                for item in records
            ]

    def get_story_context(self, story_id: str, character_name: str, limit: int = 50) -> str:
        related = self.get_related_entities(story_id, character_name, limit)
        if not related:
            return f"Character '{character_name.strip()}' has no relationship context in graph."
        lines = [f"Center character: {character_name.strip()}", "One-hop relationships:"]
        lines.extend(
            f"- {character_name.strip()} -[{item['relation']}]- {item['name']}"
            for item in related
        )
        return "\n".join(lines)

    def get_consistency_data(
        self, story_id: str, character_name: str
    ) -> list[dict[str, str]]:
        entity = next(
            (
                item
                for item in self.list_entities(story_id)
                if item.name.casefold() == character_name.casefold()
            ),
            None,
        )
        if entity is None:
            return []
        return [{"name": entity.name, "status": entity.status, "location": entity.location}]

    def get_known_locations(self, story_id: str) -> set[str]:
        return {
            item.name
            for item in self.list_entities(story_id)
            if item.entity_type.casefold() in {"location", "loc"}
        }

    def override_relation(
        self, story_id: str, subject: str, relation_type: str, object_name: str,
        *, expected_brain_version: int | None = None,
    ) -> dict[str, Any]:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            if expected_brain_version is None:
                brain = self._get_or_create_brain(session, novel_id)
            else:
                brain = session.scalar(select(StoryBrainRecord).where(
                    *self._scope(StoryBrainRecord, novel_id)).with_for_update())
                if brain is None:
                    raise KeyError(story_id)
            # Serialize corrections against Canon acceptance/rebuild on this brain.
            session.refresh(brain, with_for_update=True)
            if expected_brain_version is not None and brain.brain_version != expected_brain_version:
                raise OptimisticLockError('Brain version changed')
            entities = [self._to_entity(e) for e in session.scalars(select(EntityRecord).where(
                *self._scope(EntityRecord, novel_id),
                EntityRecord.confirmation_status == 'confirmed' if expected_brain_version is not None else True)).all()]
            rows = session.scalars(select(RelationshipRecord).where(*self._scope(RelationshipRecord, novel_id))).all()
            if expected_brain_version is not None:
                ids = {e.entity_id for e in entities}
                if subject not in ids or object_name not in ids:
                    raise ProjectionError('Relationship endpoints must be approved canonical IDs in this novel')
            relations = [NarrativeRelation(subject=r.subject_name, object=r.object_name, relation=r.relation_type,
                metadata=r.relation_metadata or {}, source=r.source_type, locked=r.is_locked) for r in rows]
            updated = author_relationship(entities, relations, subject, relation_type, object_name)
            retained_ids = {id(r) for r in updated[:-1]}
            for row, relation in zip(rows, relations):
                if id(relation) not in retained_ids:
                    session.delete(row)
            r = updated[-1]
            session.add(RelationshipRecord(story_brain_id=brain.id, tenant_id=self._tenant_id, novel_id=novel_id,
                subject_name=r.subject, relation_type=r.relation, object_name=r.object,
                source_type='author', is_locked=True, relation_metadata=r.metadata))
            if expected_brain_version is not None:
                brain.brain_version += 1
                result_version = brain.brain_version
        if expected_brain_version is not None:
            return {'status': 'success', 'relation': relation_type, 'locked': True,
                'brain_version': result_version, 'subject_entity_id': subject, 'object_entity_id': object_name}
        return {"status": "success", "relation": relation_type, "locked": True}

    def lock_relationship(self, story_id, subject_entity_id, object_entity_id, relation_type, expected_brain_version):
        return self.override_relation(story_id, subject_entity_id, relation_type, object_entity_id,
            expected_brain_version=expected_brain_version)

    def export_snapshot(self, story_id: str) -> dict[str, Any]:
        brain = self.get_story_brain(story_id)
        return {
            "story_id": story_id,
            "metadata": brain.metadata,
            "entities": {
                item.name.casefold(): {
                    "name": item.name,
                    "entity_type": item.entity_type,
                    "status": item.status,
                    "location": item.location,
                    "mentions": item.mentions,
                }
                for item in brain.entities
            },
            "relations": [
                {
                    "subject": item.subject,
                    "relation": item.relation,
                    "object": item.object,
                    "metadata": item.metadata,
                    "source": item.source,
                    "locked": item.locked,
                }
                for item in brain.relations
            ],
            "events": [],
            "enhanced_events": [
                {
                    "event_id": item.event_id,
                    "event_type": item.event_type,
                    "participants": list(item.participants),
                    "summary": item.summary,
                    "chapter": item.chapter,
                    **item.metadata,
                }
                for item in brain.events
            ],
            "proposals": [
                {
                    "proposal_id": item.proposal_id,
                    "proposal_type": item.proposal_type,
                    "payload": item.payload,
                    "status": item.status.value,
                    "decision_reason": item.decision_reason,
                }
                for item in brain.proposals
            ],
            "relation_history": [],
            "entity_states": {},
            "event_history": [],
            "current_world_state": {"characters": {}},
            "narrative_projection": brain.current_state,
            "state_transitions": list(brain.transitions),
        }

    def _bootstrap_brain(self, session, novel_id):
        # Serialize first insertion as well as existing-row transitions. Lock order:
        # scoped advisory admission, Brain, then bootstrap rows. Network work is outside.
        key = int.from_bytes(hashlib.sha256(f'{self._tenant_id}:{novel_id}:bootstrap'.encode()).digest()[:8], 'big', signed=True)
        session.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': key})
        brain = self._get_or_create_brain(session, novel_id)
        session.refresh(brain, with_for_update=True)
        return brain

    @staticmethod
    def _assert_setup_source_unchanged(record, job):
        if (record.result or {}).get('contract_version') == 'setup-v1':
            frozen = ('setup_source', 'author_id', 'contract_version', 'setup_hash', 'text_hash',
                      'setup_version', 'bootstrap_input_hash', 'mode', 'expected_setup_version')
            if any(record.result.get(key) != (job.result or {}).get(key) for key in frozen):
                raise BootstrapConflictError('SETUP_SOURCE_IMMUTABLE')

    def _guard_setup_review(self, session, proposals, novel_id):
        ids = {p.analysis_run_id for p in proposals if p.analysis_run_id}
        if ids and session.scalar(select(AnalysisRunRecord.id).where(
                *self._scope(AnalysisRunRecord, novel_id), AnalysisRunRecord.id.in_(ids),
                AnalysisRunRecord.operation == 'bootstrap_setup').limit(1)):
            raise BootstrapConflictError('SETUP_REVIEW_NOT_AVAILABLE')

    def review_setup(self, story_id, snapshot_id, request, *, actor_id):
        from infrastructure.setup_review import review_setup
        try:
            return review_setup(self, story_id, snapshot_id, request, actor_id=actor_id)
        except IntegrityError:
            raise BootstrapConflictError('SETUP_REVIEW_COLLISION') from None

    def get_setup_job(self, job_id, *, actor_id, novel_id=None):
        """Author-scoped access; worker get_bootstrap_job is not an HTTP authority."""
        author = str(uuid.UUID(actor_id))
        with session_scope(self._session_factory) as session:
            query = select(BootstrapJobRecord).where(
                BootstrapJobRecord.tenant_id == self._tenant_id,
                BootstrapJobRecord.id == self._stable_uuid('bootstrap-job', job_id),
                BootstrapJobRecord.result['contract_version'].as_string() == 'setup-v1',
                BootstrapJobRecord.result['author_id'].as_string() == author)
            if novel_id is not None:
                query = query.where(BootstrapJobRecord.novel_id == self._novel_id(novel_id))
            record = session.scalar(query)
            if record is None:
                raise KeyError('SETUP_NOT_FOUND')
            return self._to_bootstrap_job(record)

    def get_setup_snapshot(self, story_id, *, actor_id, snapshot_id=None):
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update(read=True))
            if brain is None:
                raise KeyError(story_id)
            query = select(BootstrapJobRecord).where(*self._scope(BootstrapJobRecord, novel_id),
                BootstrapJobRecord.result['author_id'].as_string() == str(uuid.UUID(actor_id)))
            if snapshot_id is not None:
                query = query.where(BootstrapJobRecord.id == uuid.UUID(snapshot_id))
            jobs = [j for j in session.scalars(query).all()
                    if (j.result or {}).get('contract_version') == 'setup-v1']
            if not jobs:
                raise KeyError(snapshot_id or story_id)
            job = max(jobs, key=lambda j:j.result['setup_version'])
            from copy import deepcopy
            result, source = job.result, job.result['setup_source']
            review = (result.get('setup_review') or {}).get('response')
            cards = deepcopy(result.get('setup_cards', []))
            decisions = {d['proposal_id']: d for d in review['decisions']} if review else {}
            for card in cards:
                if card['proposal_id'] in decisions:
                    decision = decisions[card['proposal_id']]
                    card.update(status='accepted' if decision['decision'] == 'accept' else 'rejected',
                                reviewed_payload=decision['edited_payload'], decision_audit=decision)
                if card['card_type'] == 'initial_condition':
                    card['unresolved'] = True
            from application.entity_review_service import TYPE_MAP
            approved = [dict(entity_id=str(e.id), canonical_name=e.canonical_name,
                entity_type={'PER':'character', 'LOC':'location'}.get(TYPE_MAP.get(e.entity_type.lower(), e.entity_type.upper()), e.entity_type))
                for e in session.scalars(select(EntityRecord).where(*self._scope(EntityRecord, novel_id),
                    EntityRecord.confirmation_status == 'confirmed').order_by(EntityRecord.id)).all()]
            return dict(contract_version='setup-v1', novel_id=str(novel_id), job_id=str(job.id),
                snapshot_id=str(job.id), setup_version=result['setup_version'], brain_version=brain.brain_version,
                review_version=result['review_version'], setup_hash=result['setup_hash'],
                text_hash=result['text_hash'], mode=result['mode'], job_status=job.status,
                snapshot=source['setup'], hints=source['hints'], outline=source['outline'],
                preferences=source['preferences'], proposals=cards, review=review, approved_identities=approved)

    def create_bootstrap_job(self, job: BootstrapJob) -> BootstrapJob:
        novel_id = self._novel_id(job.novel_id)
        job_id = self._stable_uuid("bootstrap-job", job.job_id)
        if str(job.tenant_id) != str(self._tenant_id):
            raise PermissionError('TENANT_SCOPE_MISMATCH')
        with session_scope(self._session_factory) as session:
            brain = self._bootstrap_brain(session, novel_id)
            existing = session.scalar(select(BootstrapJobRecord).where(
                BootstrapJobRecord.id == job_id, *self._scope(BootstrapJobRecord, novel_id)))
            if existing is not None:
                if (existing.result or {}).get('contract_version') == 'setup-v1' and (
                        (job.result or {}).get('contract_version') != 'setup-v1' or
                        existing.result.get('author_id') != (job.result or {}).get('author_id')):
                    raise KeyError('SETUP_NOT_FOUND')
                stored = (existing.result or {}).get('bootstrap_input_hash')
                if stored is not None and stored != (job.result or {}).get('bootstrap_input_hash'):
                    raise IdempotencyConflictError(job.job_id)
                return self._to_bootstrap_job(existing)
            if (job.result or {}).get('contract_version') == 'setup-v1':
                owners = session.scalars(select(BootstrapJobRecord.result['author_id'].as_string()).where(
                    *self._scope(BootstrapJobRecord, novel_id),
                    BootstrapJobRecord.result['contract_version'].as_string() == 'setup-v1')).all()
                if any(owner != job.result.get('author_id') for owner in owners):
                    raise KeyError('SETUP_NOT_FOUND')
            if brain.status == 'active':
                raise BootstrapConflictError('ALREADY_ACTIVE')
            if (job.result or {}).get('contract_version') == 'setup-v1':
                versions = session.scalars(select(BootstrapJobRecord.result).where(
                    *self._scope(BootstrapJobRecord, novel_id))).all()
                latest = max((r.get('setup_version', 0) for r in versions
                    if r and r.get('contract_version') == 'setup-v1'), default=0)
                if job.result.get('expected_setup_version') != latest:
                    raise BootstrapConflictError('SETUP_VERSION_CONFLICT')
                job = replace(job, result={**job.result, 'setup_version':latest+1,
                                          'brain_version':brain.brain_version})
            competing = session.scalar(select(BootstrapJobRecord.id).where(
                *self._scope(BootstrapJobRecord, novel_id),
                BootstrapJobRecord.status.in_(['queued', 'running', 'waiting_entity_review'])))
            if competing:
                raise BootstrapConflictError('BOOTSTRAP_IN_PROGRESS')
            brain.status = 'importing'
            record = BootstrapJobRecord(
                id=job_id,
                story_brain_id=brain.id,
                tenant_id=self._tenant_id,
                novel_id=novel_id,
                status=job.status,
                stage=job.stage,
                locale=job.locale,
                options=job.options,
                revisions=[asdict(item) for item in job.revisions],
                progress_current=job.progress_current,
                progress_total=len(job.revisions),
                result=job.result,
                error=job.error,
            )
            session.add(record)
            for idx, rev in enumerate(job.revisions):
                r_id_str = getattr(rev, "revision_id", None)
                if r_id_str:
                    c_id_str = getattr(rev, "chapter_id", None) or ""
                    ch_val = getattr(rev, "chapter_number", None)
                    ch_num = ch_val if ch_val is not None else (idx + 1)
                    r_uuid = self._stable_uuid("revision", r_id_str)
                    c_uuid = self._stable_uuid("chapter", c_id_str)
                    existing_prov = session.scalar(
                        select(RevisionProvenanceRecord).where(
                            RevisionProvenanceRecord.revision_id == r_uuid,
                            *self._scope(RevisionProvenanceRecord, novel_id),
                        )
                    )
                    if existing_prov is None:
                        session.add(
                            RevisionProvenanceRecord(
                                id=uuid.uuid4(),
                                story_brain_id=brain.id,
                                tenant_id=self._tenant_id,
                                novel_id=novel_id,
                                chapter_id=c_uuid,
                                revision_id=r_uuid,
                                chapter_number=ch_num,
                            )
                        )
            session.flush()
            return self._to_bootstrap_job(record)

    def start_bootstrap_processing(self, job_id):
        job = self.get_bootstrap_job(job_id)
        novel_id = self._novel_id(job.novel_id)
        with session_scope(self._session_factory) as session:
            brain = self._bootstrap_brain(session, novel_id)
            record = session.scalar(select(BootstrapJobRecord).where(
                BootstrapJobRecord.id == self._stable_uuid('bootstrap-job', job_id),
                *self._scope(BootstrapJobRecord, novel_id)).with_for_update())
            if record.status in ('waiting_review','completed','cancelled'):
                return self._to_bootstrap_job(record)
            if brain.status == 'active':
                raise BootstrapConflictError('ALREADY_ACTIVE')
            if record.status == 'running':
                raise BootstrapConflictError('BOOTSTRAP_IN_PROGRESS')
            record.status, record.stage = 'running', 'chapter_analysis'
            session.flush()
            return self._to_bootstrap_job(record)

    def fail_bootstrap_job(self, job):
        with session_scope(self._session_factory) as session:
            self._bootstrap_brain(session, self._novel_id(job.novel_id))
            record = session.scalar(select(BootstrapJobRecord).where(
                BootstrapJobRecord.id == self._stable_uuid('bootstrap-job', job.job_id),
                *self._scope(BootstrapJobRecord, self._novel_id(job.novel_id))).with_for_update())
            if record and record.status == 'running' and (record.result or {}).get('reservation_token') == (job.result or {}).get('reservation_token'):
                record.status, record.stage, record.error = 'failed', 'failed', job.error or {'code': 'BOOTSTRAP_FAILED'}

    def finalize_idea_bootstrap(self, job, proposals, run):
        novel_id = self._novel_id(job.novel_id)
        with session_scope(self._session_factory) as session:
            brain = self._bootstrap_brain(session, novel_id)
            record = session.scalar(select(BootstrapJobRecord).where(
                BootstrapJobRecord.id == self._stable_uuid('bootstrap-job', job.job_id),
                *self._scope(BootstrapJobRecord, novel_id)).with_for_update())
            if record is None:
                raise KeyError(job.job_id)
            self._assert_setup_source_unchanged(record, job)
            if brain.status == 'active':
                raise BootstrapConflictError('ALREADY_ACTIVE')
            if record.status != 'running' or (record.result or {}).get('reservation_token') != (job.result or {}).get('reservation_token'):
                raise BootstrapConflictError('BOOTSTRAP_RESERVATION_CONFLICT')
            if any(p.expected_brain_version != brain.brain_version for p in proposals):
                raise OptimisticLockError(job.novel_id)
            session.add(AnalysisRunRecord(id=uuid.UUID(run.run_id), story_brain_id=brain.id,
                tenant_id=self._tenant_id, novel_id=novel_id, operation=run.operation,
                status=run.status, idempotency_key=run.idempotency_key,
                input_hash=run.input_hash, pipeline_version=run.pipeline_version))
            session.flush()
            self.save_proposals(job.novel_id, proposals, _session=session)
            record.status, record.stage, record.result = job.status, job.stage, job.result
            session.flush()
            return self._to_bootstrap_job(record)

    def get_bootstrap_job(self, job_id: str) -> BootstrapJob:
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(BootstrapJobRecord).where(
                    BootstrapJobRecord.id == self._stable_uuid("bootstrap-job", job_id),
                    BootstrapJobRecord.tenant_id == self._tenant_id,
                )
            )
            if record is None:
                raise KeyError(f"Bootstrap job not found: {job_id}")
            return self._to_bootstrap_job(record)

    def save_bootstrap_job(self, job: BootstrapJob) -> BootstrapJob:
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(BootstrapJobRecord)
                .where(
                    BootstrapJobRecord.id == self._stable_uuid("bootstrap-job", job.job_id),
                    BootstrapJobRecord.tenant_id == self._tenant_id,
                )
                .with_for_update()
            )
            if record is None:
                raise KeyError(f"Bootstrap job not found: {job.job_id}")
            self._assert_setup_source_unchanged(record, job)
            record.status = job.status
            record.stage = job.stage
            record.revisions = [asdict(item) for item in job.revisions]
            record.progress_current = job.progress_current
            record.result = job.result
            record.error = job.error
            session.flush()
            return self._to_bootstrap_job(record)

    def activate_baseline(
        self, story_id: str, job_id: str, baseline_revision_id: str
    ) -> dict[str, Any]:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = self._bootstrap_brain(session, novel_id)
            job = session.scalar(select(BootstrapJobRecord).where(
                BootstrapJobRecord.id == self._stable_uuid('bootstrap-job', job_id),
                *self._scope(BootstrapJobRecord, novel_id)).with_for_update())
            if job is None:
                raise KeyError(job_id)
            if (job.result or {}).get('contract_version') == 'setup-v1':
                raise BootstrapConflictError('SETUP_ACTIVATION_NOT_AVAILABLE')
            if brain.status == 'active':
                if job.status == 'completed':
                    return {'story_brain_id': str(brain.id), 'status': brain.status,
                        'baseline_revision_id': str(brain.baseline_revision_id) if brain.baseline_revision_id else None,
                        'brain_version': brain.brain_version}
                raise BootstrapConflictError('ALREADY_ACTIVE')
            if job.status != 'waiting_review':
                raise BootstrapConflictError('BOOTSTRAP_NOT_REVIEWABLE')
            other = session.scalar(select(BootstrapJobRecord.id).where(
                *self._scope(BootstrapJobRecord, novel_id), BootstrapJobRecord.id != job.id,
                BootstrapJobRecord.status.in_(['queued','running','waiting_entity_review'])))
            if other:
                raise BootstrapConflictError('BOOTSTRAP_IN_PROGRESS')
            required = {self._stable_uuid('proposal', p) for p in (job.result or {}).get('required_proposal_ids', [])}
            members = session.scalars(select(ProposalRecord).where(
                *self._scope(ProposalRecord, novel_id), ProposalRecord.id.in_(required)).with_for_update()).all() if required else []
            if {p.id for p in members} != required or any(p.status not in ('accepted','rejected') for p in members):
                raise BaselineReviewRequiredError([str(p) for p in required])
            job.status, job.stage = 'completed', 'completed'
            brain.status = "active"
            brain.baseline_revision_id = (
                self._stable_uuid("revision", baseline_revision_id)
                if baseline_revision_id
                else None
            )
            return {
                "story_brain_id": str(brain.id),
                "status": brain.status,
                "baseline_revision_id": baseline_revision_id,
                "brain_version": brain.brain_version,
            }

    def record_revision_provenance(
        self,
        story_id: str,
        chapter_id: str,
        revision_id: str,
        chapter_number: int,
        *, _session=None,
    ) -> None:
        novel_id = self._novel_id(story_id)
        rev_uuid = self._stable_uuid("revision", revision_id)
        chap_uuid = self._stable_uuid("chapter", chapter_id)
        with (nullcontext(_session) if _session is not None else session_scope(self._session_factory)) as session:
            brain = self._get_or_create_brain(session, novel_id)
            existing = session.scalar(
                select(RevisionProvenanceRecord).where(
                    RevisionProvenanceRecord.revision_id == rev_uuid,
                    *self._scope(RevisionProvenanceRecord, novel_id),
                )
            )
            if existing is None:
                record = RevisionProvenanceRecord(
                    id=uuid.uuid4(),
                    story_brain_id=brain.id,
                    tenant_id=self._tenant_id,
                    novel_id=novel_id,
                    chapter_id=chap_uuid,
                    revision_id=rev_uuid,
                    chapter_number=chapter_number,
                )
                session.add(record)
            else:
                existing.chapter_number = chapter_number
                existing.chapter_id = chap_uuid
            session.flush()

    def get_revision_provenance(
        self,
        story_id: str,
        revision_id: str,
    ) -> dict[str, Any] | None:
        novel_id = self._novel_id(story_id)
        rev_uuid = self._stable_uuid("revision", revision_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(RevisionProvenanceRecord).where(
                    RevisionProvenanceRecord.revision_id == rev_uuid,
                    *self._scope(RevisionProvenanceRecord, novel_id),
                )
            )
            if record is None:
                return None
            return {
                "id": str(record.id),
                "story_brain_id": str(record.story_brain_id),
                "tenant_id": str(record.tenant_id),
                "novel_id": str(record.novel_id),
                "chapter_id": str(record.chapter_id),
                "revision_id": str(record.revision_id),
                "chapter_number": record.chapter_number,
                "created_at": record.created_at,
            }

    def merge_entities(
        self,
        story_id: str,
        source_entity_id: str,
        target_entity_id: str,
        expected_brain_version: int,
    ) -> dict[str, Any]:
        if source_entity_id == target_entity_id:
            raise ValueError("Source and target entity must differ")
        novel_id = self._novel_id(story_id)
        source_id = self._stable_uuid("entity", source_entity_id)
        target_id = self._stable_uuid("entity", target_entity_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(
                select(StoryBrainRecord)
                .where(*self._scope(StoryBrainRecord, novel_id))
                .with_for_update()
            )
            if brain is None:
                raise KeyError(story_id)
            if brain.brain_version != expected_brain_version:
                raise OptimisticLockError(story_id)
            source = session.scalar(select(EntityRecord).where(EntityRecord.id == source_id, *self._scope(EntityRecord, novel_id)))
            target = session.scalar(select(EntityRecord).where(EntityRecord.id == target_id, *self._scope(EntityRecord, novel_id)))
            if source is None or target is None:
                raise KeyError("Entity not found")
            # Live retest 4 (Q2): setup creates "character"/"location", extraction "PER"/"LOC"; the same kind
            # of entity must still merge.
            from application.entity_review_service import TYPE_MAP
            kind = lambda t: TYPE_MAP.get(str(t).lower(), str(t).upper())
            if kind(source.entity_type) != kind(target.entity_type):
                raise ValueError("Only entities of the same type can be merged")

            aliases = session.scalars(select(EntityAliasRecord).where(EntityAliasRecord.entity_id == source_id)).all()
            source_names = {source.canonical_name.casefold(), *[a.normalized_alias.casefold() for a in aliases]}
            alias_values = [(source.canonical_name, source.normalized_name), *[(a.alias, a.normalized_alias) for a in aliases]]
            for alias, normalized in alias_values:
                exists = session.scalar(select(EntityAliasRecord).where(
                    EntityAliasRecord.entity_id == target_id,
                    EntityAliasRecord.normalized_alias == normalized,
                ))
                if exists is None:
                    session.add(EntityAliasRecord(
                        entity_id=target_id, alias=alias, normalized_alias=normalized,
                        source_type="author", confirmation_status="confirmed",
                    ))

            for mention in session.scalars(select(EntityMentionRecord).where(EntityMentionRecord.entity_id == source_id)).all():
                duplicate = session.scalar(select(EntityMentionRecord).where(
                    EntityMentionRecord.entity_id == target_id,
                    EntityMentionRecord.revision_id == mention.revision_id,
                    EntityMentionRecord.source_start == mention.source_start,
                    EntityMentionRecord.source_end == mention.source_end,
                    EntityMentionRecord.extractor_version == mention.extractor_version,
                ))
                if duplicate:
                    session.delete(mention)
                else:
                    mention.entity_id = target_id
            for participant in session.scalars(select(EventParticipantRecord).where(EventParticipantRecord.entity_id == source_id)).all():
                duplicate = session.get(EventParticipantRecord, (participant.event_id, target_id, participant.participant_role))
                if duplicate:
                    session.delete(participant)
                else:
                    participant.entity_id = target_id
            session.execute(update(StateTransitionRecord).where(StateTransitionRecord.entity_id == source_id).values(entity_id=target_id))
            session.execute(update(FactRecord).where(FactRecord.subject_entity_id == source_id).values(subject_entity_id=target_id))
            session.execute(delete(CurrentEntityStateRecord).where(CurrentEntityStateRecord.entity_id == source_id))
            from domain.entity_identity import remap_identity
            for event in session.scalars(select(EventRecord).where(*self._scope(EventRecord, novel_id))).all():
                event.participants = list(dict.fromkeys(
                    target.canonical_name if name.casefold() in source_names else name
                    for name in event.participants))
                event.event_metadata = remap_identity(event.event_metadata, str(source_id), str(target_id))
            for relation in session.scalars(select(RelationshipRecord).where(*self._scope(RelationshipRecord, novel_id))).all():
                if relation.subject_name.casefold() == source.canonical_name.casefold():
                    relation.subject_name = target.canonical_name
                if relation.object_name.casefold() == source.canonical_name.casefold():
                    relation.object_name = target.canonical_name
                relation.relation_metadata = remap_identity(relation.relation_metadata, str(source_id), str(target_id))
            for transition in session.scalars(select(StateTransitionRecord).where(
                *self._scope(StateTransitionRecord, novel_id))).all():
                transition.new_value = remap_identity(transition.new_value, str(source_id), str(target_id))
            session.delete(source)
            session.flush()
            brain.brain_version += 1
            self._persist_projection(session, brain, novel_id)
            return {
                "source_entity_id": source_entity_id,
                "target_entity_id": target_entity_id,
                "brain_version": brain.brain_version,
                "status": "merged",
            }

    def retire_entity(self, story_id: str, entity_id: str, expected_brain_version: int,
                      reason: str | None = None) -> dict[str, Any]:
        """Author removes a wrong entity from memory (demo walkthrough 2026-11-18).

        The record, its history and every event that names it are kept; the entity is only flagged
        ``is_retired`` so lists, pickers, entity review and the writing context skip it, while events
        that still reference it are shown with a warning for the author to fix."""
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update())
            if brain is None:
                raise KeyError(story_id)
            if brain.brain_version != expected_brain_version:
                raise OptimisticLockError(story_id)
            entity = session.scalar(select(EntityRecord).where(
                EntityRecord.id == self._stable_uuid("entity", entity_id), *self._scope(EntityRecord, novel_id)))
            if entity is None:
                raise KeyError(entity_id)
            attributes = dict(entity.static_attributes or {})
            if attributes.get("is_retired"):
                raise ValueError("Entity is already removed from memory")
            if entity.is_locked:
                raise ValueError("Unlock the entity before removing it")
            attributes.update(is_retired=True, retired_reason=(reason or "").strip()[:500] or None,
                              retired_by=str(self._actor_id) if self._actor_id else None,
                              retired_at=datetime.now(timezone.utc).isoformat())
            entity.static_attributes = attributes
            session.flush()
            brain.brain_version += 1
            self._persist_projection(session, brain, novel_id)
            return {"entity_id": entity_id, "brain_version": brain.brain_version, "status": "retired"}

    def correct_fact(self, story_id: str, fact_id: str, expected_brain_version: int, *,
                     fact_value: Any = None, retire: bool = False, reason: str | None = None) -> dict[str, Any]:
        """Author replaces or removes an approved fact (demo walkthrough 2026-11-18).

        A new fact supersedes the old one (``supersedes_id``), so history is kept and the projection
        hides the old fact and its state change. ``retire`` marks the successor ``is_retired`` so the
        fact disappears altogether."""
        novel_id = self._novel_id(story_id)
        if not retire and (fact_value is None or (isinstance(fact_value, str) and not fact_value.strip())):
            raise ValueError("Provide the corrected value or remove the fact")
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update())
            if brain is None:
                raise KeyError(story_id)
            if brain.brain_version != expected_brain_version:
                raise OptimisticLockError(story_id)
            original = session.scalar(select(FactRecord).where(
                FactRecord.id == self._stable_uuid("fact", fact_id), *self._scope(FactRecord, novel_id)))
            if original is None:
                raise KeyError(fact_id)
            if original.fact_type == "world_rule" and original.subject_entity_id is None:
                raise ValueError("Change a world rule through the world-rule amendment screen")
            if original.is_retired or session.scalar(select(FactRecord.id).where(
                    FactRecord.supersedes_id == original.id, *self._scope(FactRecord, novel_id))):
                raise ValueError("This fact has already been replaced")
            if original.is_locked:
                raise ValueError("Unlock the fact before changing it")
            value = original.fact_value if retire else (
                fact_value.strip() if isinstance(fact_value, str) else fact_value)
            successor = FactRecord(
                story_brain_id=brain.id, tenant_id=self._tenant_id, novel_id=novel_id,
                subject_entity_id=original.subject_entity_id, fact_type=original.fact_type,
                fact_key=original.fact_key, fact_value=value, chapter_number=original.chapter_number,
                source_type="author", confirmation_status="confirmed", confidence=1,
                priority=original.priority, source_revision_id=original.source_revision_id,
                source_start=original.source_start, source_end=original.source_end,
                created_by=self._actor_id, supersedes_id=original.id, is_retired=bool(retire))
            session.add(successor)
            session.flush()
            if not retire and successor.subject_entity_id:
                transitions = self._load_transitions(session, novel_id)
                session.add(StateTransitionRecord(
                    id=uuid.uuid5(uuid.NAMESPACE_URL, f"initial:{successor.id}"), story_brain_id=brain.id,
                    tenant_id=self._tenant_id, novel_id=novel_id, entity_id=successor.subject_entity_id,
                    fact_id=successor.id, attribute_key=successor.fact_key, new_value=successor.fact_value,
                    sequence=len(transitions) + 1))
                session.flush()
            brain.brain_version += 1
            self._persist_projection(session, brain, novel_id)
            return {"fact_id": str(successor.id), "supersedes_id": fact_id, "is_retired": bool(retire),
                    "brain_version": brain.brain_version, "status": "removed" if retire else "corrected"}

    def _get_or_create_brain(
        self, session: Session, novel_id: uuid.UUID
    ) -> StoryBrainRecord:
        brain = session.scalar(
            select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id))
        )
        if brain is None:
            try:
                with session.begin_nested():
                    brain = StoryBrainRecord(
                        tenant_id=self._tenant_id,
                        novel_id=novel_id,
                        status="draft",
                    )
                    session.add(brain)
                    session.flush()
            except IntegrityError:
                brain = session.scalar(
                    select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id))
                )
        return brain

    def _get_or_create_analysis_run_record(
        self,
        session: Session,
        brain: StoryBrainRecord,
        novel_id: uuid.UUID,
        *,
        idempotency_key: str,
        input_hash: str,
        operation: str,
        pipeline_version: str,
    ) -> AnalysisRunRecord:
        record = session.scalar(
            select(AnalysisRunRecord).where(
                AnalysisRunRecord.idempotency_key == idempotency_key,
                *self._scope(AnalysisRunRecord, novel_id),
            )
        )
        if record is not None:
            if record.input_hash != input_hash:
                raise IdempotencyConflictError(idempotency_key)
            return record
        record = AnalysisRunRecord(
            story_brain_id=brain.id,
            tenant_id=self._tenant_id,
            novel_id=novel_id,
            operation=operation,
            status="pending",
            idempotency_key=idempotency_key,
            input_hash=input_hash,
            pipeline_version=pipeline_version,
        )
        session.add(record)
        session.flush()
        return record

    def _scope(self, model: type, novel_id: uuid.UUID) -> tuple[Any, Any]:
        return model.tenant_id == self._tenant_id, model.novel_id == novel_id

    @staticmethod
    def _novel_id(story_id: str | uuid.UUID) -> uuid.UUID:
        if isinstance(story_id, uuid.UUID):
            return story_id
        try:
            return uuid.UUID(str(story_id))
        except ValueError:
            return uuid.uuid5(uuid.NAMESPACE_URL, f"novel:{story_id}")

    @staticmethod
    def _stable_uuid(kind: str, value: str) -> uuid.UUID:
        try:
            return uuid.UUID(value)
        except ValueError:
            return uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}:{value}")

    @staticmethod
    def _decimal(value: Any) -> Decimal | None:
        try:
            return Decimal(str(value)) if value is not None else None
        except Exception:
            return None

    @staticmethod
    def _to_entity(record: EntityRecord) -> NarrativeEntity:
        attributes = record.static_attributes or {}
        return NarrativeEntity(
            name=record.canonical_name,
            entity_id=str(record.id),
            entity_type=record.entity_type,
            status=str(attributes.get("status", "Alive")),
            location=str(attributes.get("location", "Unknown")),
            mentions=int(attributes.get("mentions", 1)),
            is_locked=record.is_locked,
            is_retired=bool(attributes.get("is_retired", False)),
            approved_profile={k: v for k, v in (record.author_profile or {}).items() if k in ("description", "appearance", "personality", "background", "effective_from_chapter")},
        )

    @staticmethod
    def _to_event(record: EventRecord) -> NarrativeEvent:
        return NarrativeEvent(
            event_id=str(record.id),
            event_type=record.event_type,
            participants=tuple(record.participants),
            summary=record.summary,
            chapter=record.chapter_number,
            metadata=dict(record.event_metadata),
        )

    @staticmethod
    def _to_proposal(record: ProposalRecord) -> NarrativeProposal:
        return NarrativeProposal(
            proposal_id=str(record.id),
            proposal_type=record.proposal_type,
            payload=dict(record.payload),
            analysis_run_id=str(record.analysis_run_id),
            dependency_group_id=str(record.dependency_group_id),
            materialization_order=record.materialization_order,
            evidence=tuple(record.evidence),
            confidence=float(record.confidence) if record.confidence is not None else None,
            expected_brain_version=record.expected_brain_version,
            status=ProposalStatus(record.status),
            decision_reason=record.decision_reason,
        )

    @staticmethod
    def _to_analysis_run(record: AnalysisRunRecord) -> AnalysisRun:
        return AnalysisRun(
            run_id=str(record.id),
            idempotency_key=record.idempotency_key,
            input_hash=record.input_hash,
            operation=record.operation,
            status=record.status,
            pipeline_version=record.pipeline_version,
        )

    @staticmethod
    def _to_bootstrap_job(record: BootstrapJobRecord) -> BootstrapJob:
        return BootstrapJob(
            job_id=str(record.id),
            novel_id=str(record.novel_id),
            tenant_id=str(record.tenant_id),
            revisions=tuple(BootstrapRevision(**item) for item in record.revisions),
            locale=record.locale,
            options=dict(record.options),
            status=record.status,
            progress_current=record.progress_current,
            stage=record.stage,
            result=dict(record.result) if record.result is not None else None,
            error=dict(record.error) if record.error is not None else None,
        )

    @staticmethod
    def _to_writing_job(record: WritingGenerationRecord) -> WritingGenerationJob:
        patch = None
        if record.patch:
            patch = WritingPatch(
                start=record.patch.get("start", 0),
                end=record.patch.get("end", 0),
                replacement=record.patch.get("replacement", ""),
            )
        validations = tuple(
            ValidationResult(
                validator=v.get("validator", ""),
                passed=bool(v.get("passed", False)),
                code=v.get("code", ""),
                message=v.get("message", ""),
            )
            for v in (record.validations or [])
        )
        ctx_summary = dict(record.context_summary or {})
        # The original table has range columns but no cursor column. Keep the
        # cursor in persisted metadata and hide that metadata from API context.
        cursor = ctx_summary.pop("_selection_cursor", record.selection_end)
        brain_version_used = ctx_summary.get("brain_version_used", record.brain_version)
        context_hash = ctx_summary.get("context_hash", "")
        chapter_number = ctx_summary.get("chapter_number")
        return WritingGenerationJob(
            job_id=str(record.job_id),
            novel_id=str(record.novel_id),
            chapter_id=str(record.chapter_id),
            revision_id=str(record.revision_id),
            content_hash=record.base_content_hash,
            tenant_id=str(record.tenant_id),
            operation=record.operation,
            selection={"start": record.selection_start, "end": record.selection_end, "cursor": cursor},
            instruction=record.instruction,
            constraints=tuple(record.constraints or []),
            style=dict(record.style or {}),
            expected_brain_version=record.brain_version,
            actor_id=str(record.actor_id) if record.actor_id else None,
            idempotency_key=record.idempotency_key,
            input_hash=record.input_hash,
            status=record.status,
            stage=record.stage,
            draft=record.draft,
            patch=patch,
            validation_status=record.validation_status,
            validations=validations,
            context_summary=ctx_summary,
            model_info={"name": record.model_name or "", "prompt_version": record.prompt_version or ""},
            error=dict(record.error) if record.error else None,
            brain_version_used=brain_version_used,
            context_hash=context_hash,
            chapter_number=chapter_number,
        )


    def create_writing_job(self, job: WritingGenerationJob) -> WritingGenerationJob:
        novel_id = self._novel_id(job.novel_id)
        job_uuid = self._stable_uuid("writing_job", job.job_id)
        with session_scope(self._session_factory) as session:
            brain = self._get_or_create_brain(session, novel_id)
            if job.idempotency_key:
                existing = session.scalar(
                    select(WritingGenerationRecord).where(
                        WritingGenerationRecord.idempotency_key == job.idempotency_key,
                        *self._scope(WritingGenerationRecord, novel_id),
                    )
                )
                if existing is not None:
                    if existing.input_hash != job.input_hash:
                        raise IdempotencyConflictError(
                            f"Idempotency key {job.idempotency_key} reused with different input"
                        )
                    return self._to_writing_job(existing)

            ctx_summary = dict(job.context_summary or {})
            ctx_summary["_selection_cursor"] = job.selection.get("cursor", job.selection.get("end", 0))
            if job.brain_version_used is not None:
                ctx_summary["brain_version_used"] = job.brain_version_used
            if job.context_hash:
                ctx_summary["context_hash"] = job.context_hash
            if job.chapter_number is not None:
                ctx_summary["chapter_number"] = job.chapter_number

            record = WritingGenerationRecord(
                id=uuid.uuid4(),
                job_id=job_uuid,
                tenant_id=self._tenant_id,
                novel_id=novel_id,
                chapter_id=self._stable_uuid("chapter", job.chapter_id),
                revision_id=self._stable_uuid("revision", job.revision_id),
                base_content_hash=job.content_hash,
                brain_version=job.brain_version_used or job.expected_brain_version,
                operation=job.operation,
                selection_start=job.selection.get("start", job.selection.get("cursor", 0)),
                selection_end=job.selection.get("end", job.selection.get("cursor", 0)),
                instruction=job.instruction,
                constraints=list(job.constraints),
                style=dict(job.style),
                actor_id=self._stable_uuid("actor", job.actor_id) if job.actor_id else None,
                idempotency_key=job.idempotency_key,
                input_hash=job.input_hash,
                status=job.status,
                stage=job.stage,
                draft=job.draft,
                patch=asdict(job.patch) if job.patch else None,
                validation_status=job.validation_status,
                validations=[asdict(v) for v in job.validations],
                context_summary=ctx_summary,
                model_name=job.model_info.get("name"),
                prompt_version=job.model_info.get("prompt_version"),
                error=job.error,
            )
            session.add(record)
            session.flush()
            return self._to_writing_job(record)

    def get_writing_job(self, job_id: str) -> WritingGenerationJob:
        job_uuid = self._stable_uuid("writing_job", job_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(WritingGenerationRecord).where(
                    WritingGenerationRecord.job_id == job_uuid,
                    WritingGenerationRecord.tenant_id == self._tenant_id,
                )
            )
            if record is None:
                raise KeyError(f"Writing generation job not found: {job_id}")
            return self._to_writing_job(record)

    def save_writing_job(self, job: WritingGenerationJob) -> WritingGenerationJob:
        job_uuid = self._stable_uuid("writing_job", job.job_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(WritingGenerationRecord).where(
                    WritingGenerationRecord.job_id == job_uuid,
                    WritingGenerationRecord.tenant_id == self._tenant_id,
                )
            )
            if record is None:
                raise KeyError(f"Writing generation job not found: {job.job_id}")
            record.status = job.status
            record.stage = job.stage
            record.draft = job.draft
            record.patch = asdict(job.patch) if job.patch else None
            record.validation_status = job.validation_status
            record.validations = [asdict(v) for v in job.validations]
            ctx_summary = dict(job.context_summary or {})
            ctx_summary["_selection_cursor"] = job.selection.get("cursor", job.selection.get("end", 0))
            if job.brain_version_used is not None:
                ctx_summary["brain_version_used"] = job.brain_version_used
                record.brain_version = job.brain_version_used
            if job.context_hash:
                ctx_summary["context_hash"] = job.context_hash
            if job.chapter_number is not None:
                ctx_summary["chapter_number"] = job.chapter_number
            record.context_summary = ctx_summary
            record.error = job.error
            session.flush()
            return self._to_writing_job(record)

    def resolve_profile_query_ids(self, story_id: str, *, query_text: str, chapter_number: int) -> tuple[str, ...]:
        # Same canonical identity resolver as semantic ranking; no embedding call,
        # new store, index or separate name-matching policy for the fallback path.
        from infrastructure.postgres_semantic_memory_repository import PostgresSemanticMemoryRepository
        return PostgresSemanticMemoryRepository(
            self._session_factory, tenant_id=self._tenant_id,
        ).get_hybrid_ranking_signals(
            story_id, query_text=query_text, chapter_number=chapter_number,
        ).query_entity_ids

    def writing_authority_snapshot(self, job: WritingGenerationJob) -> tuple[StoryPlan, ...]:
        """Current Platform ownership + canonical revision + source provenance.

        These are reads of the existing authoritative Platform tables, not a
        replicated owner store. A repeatable-read snapshot freezes the selected
        plan/objectives; the worker rechecks it immediately before dispatch.
        No connection/lock escapes this method or spans a provider request.
        """
        try:
            actor = uuid.UUID(job.actor_id or '')
            tenant = uuid.UUID(job.tenant_id)
            novel = uuid.UUID(job.novel_id)
            chapter = uuid.UUID(job.chapter_id)
            revision = uuid.UUID(job.revision_id)
        except (ValueError, TypeError, AttributeError):
            raise WritingContextAuthorityError() from None
        if tenant != self._tenant_id:
            raise WritingContextAuthorityError()
        with session_scope(self._session_factory) as session:
            session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            persisted = session.scalar(select(WritingGenerationRecord).where(
                WritingGenerationRecord.job_id==uuid.UUID(job.job_id),
                *self._scope(WritingGenerationRecord,novel)))
            if (persisted is None or persisted.actor_id != actor
                    or persisted.chapter_id != chapter or persisted.revision_id != revision
                    or persisted.base_content_hash != job.content_hash
                    or (persisted.context_summary or {}).get('chapter_number') != job.chapter_number):
                raise WritingContextAuthorityError()
            row = session.execute(text('''
                SELECT r.content, r.content_hash, c.chapter_number
                FROM novels n JOIN chapters c ON c.novel_id=n.novel_id
                JOIN chapter_revisions r ON r.chapter_id=c.chapter_id AND r.novel_id=n.novel_id
                WHERE n.novel_id=:n AND n.author_id=:a AND c.chapter_id=:c
                  AND r.revision_id=:r
            '''),dict(n=novel,a=actor,c=chapter,r=revision)).mappings().first()
            if (row is None or row['chapter_number'] != job.chapter_number
                    or row['content_hash'] != job.content_hash
                    or hashlib.sha256(row['content'].encode('utf-8')).hexdigest() != job.content_hash):
                raise WritingContextAuthorityError()
            plans = session.scalars(select(StoryPlanRecord).where(
                *self._scope(StoryPlanRecord,novel),StoryPlanRecord.status=='active')).all()
            if len(plans)>1 or any(p.created_by != actor for p in plans):
                raise WritingContextAuthorityError()
            brain = session.scalar(select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel)))
            raw_facts = session.scalars(
                select(FactRecord)
                .where(*self._scope(FactRecord, novel))
                .order_by(FactRecord.created_at.asc(), FactRecord.id.asc())
            ).all()
            try:
                resolve_effective_facts(
                    [self._fact_record_to_dict(f) for f in raw_facts],
                    tenant_id=str(self._tenant_id),
                    novel_id=str(novel),
                    story_brain_id=str(brain.id) if brain else None,
                    expected_setup_actor=str(actor),
                    verified_amendment_edges=self._load_verified_amendment_edges(session, novel),
                )
            except ProjectionError:
                raise WritingContextAuthorityError() from None
            return tuple(self._to_story_plan(p,session.scalars(select(StoryPlanObjectiveRecord).where(
                *self._scope(StoryPlanObjectiveRecord,novel),StoryPlanObjectiveRecord.plan_id==p.id)).all()) for p in plans)

    def writing_rule_authority_snapshot(self, job: WritingGenerationJob) -> tuple[Any, ...]:
        """Repeatable-read snapshot of effective World Setup rule heads for dispatch fencing."""
        try:
            actor = uuid.UUID(job.actor_id or '')
            tenant = uuid.UUID(job.tenant_id)
            novel = uuid.UUID(job.novel_id)
        except (ValueError, TypeError, AttributeError):
            raise WritingContextAuthorityError() from None
        if tenant != self._tenant_id:
            raise WritingContextAuthorityError()
        with session_scope(self._session_factory) as session:
            session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
            brain = session.scalar(select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel)))
            raw_facts = session.scalars(
                select(FactRecord)
                .where(*self._scope(FactRecord, novel))
                .order_by(FactRecord.created_at.asc(), FactRecord.id.asc())
            ).all()
            try:
                effective = resolve_effective_facts(
                    [self._fact_record_to_dict(f) for f in raw_facts],
                    tenant_id=str(self._tenant_id),
                    novel_id=str(novel),
                    story_brain_id=str(brain.id) if brain else None,
                    expected_setup_actor=str(actor),
                    verified_amendment_edges=self._load_verified_amendment_edges(session, novel),
                )
            except ProjectionError:
                raise WritingContextAuthorityError() from None
            return (
                brain.brain_version if brain else 1,
                tuple(
                    (
                        f["fact_id"],
                        f.get("fact_type"),
                        f.get("fact_key"),
                        json.dumps(f.get("fact_value"), sort_keys=True, ensure_ascii=False, default=str),
                        bool(f.get("is_locked", False)),
                        f.get("supersedes_id"),
                    )
                    for f in effective
                ),
            )

    def get_structured_context(
        self,
        story_id: str,
        *,
        chapter_number: int | None = None,
        character_name: str | None = None,
        limit_recent_events: int = 20,
        token_budget: int | None = None,
        enforce_token_budget: bool = True,
        profile_entity_ids: tuple[str, ...] | None = None,
        author_plan_snapshot: tuple[StoryPlan, ...] | None = None,
    ) -> WritingContextPackage:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(
                select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, novel_id))
            )
            brain_version = brain.brain_version if brain else 1

            raw_entities = session.scalars(
                select(EntityRecord).where(
                    EntityRecord.confirmation_status == "confirmed",
                    *self._scope(EntityRecord, novel_id),
                )
            ).all()

            def _is_entity_allowed(e: EntityRecord) -> bool:
                if chapter_number is None:
                    return True
                if hasattr(e, "first_chapter") and e.first_chapter is not None and e.first_chapter > chapter_number:
                    return False
                if isinstance(e.static_attributes, dict):
                    e_ch = e.static_attributes.get("first_chapter")
                    if e_ch is not None:
                        try:
                            if int(e_ch) > chapter_number:
                                return False
                        except (ValueError, TypeError):
                            pass
                return True

            entities = [e for e in raw_entities if _is_entity_allowed(e)]

            # If chapter_number is specified, build map of revision_id -> chapter_number from BootstrapJobRecord
            revision_chapters: dict[uuid.UUID, int] = {}
            if chapter_number is not None:
                bootstrap_jobs = session.scalars(
                    select(BootstrapJobRecord).where(*self._scope(BootstrapJobRecord, novel_id))
                ).all()
                for b_job in bootstrap_jobs:
                    for idx, rev in enumerate(b_job.revisions or []):
                        r_id_str = rev.get("revision_id")
                        if r_id_str:
                            ch_num = rev.get("chapter_number")
                            if ch_num is None:
                                ch_num = idx + 1
                            try:
                                r_uuid = uuid.UUID(str(r_id_str))
                                revision_chapters[r_uuid] = int(ch_num)
                            except Exception:
                                pass
                provenances = session.scalars(
                    select(RevisionProvenanceRecord).where(*self._scope(RevisionProvenanceRecord, novel_id))
                ).all()
                for prov in provenances:
                    revision_chapters[prov.revision_id] = prov.chapter_number

            raw_fact_records = session.scalars(
                select(FactRecord)
                .where(*self._scope(FactRecord, novel_id))
                .order_by(FactRecord.created_at.asc(), FactRecord.id.asc())
            ).all()
            effective_fact_dicts = resolve_effective_facts(
                [self._fact_record_to_dict(f) for f in raw_fact_records],
                tenant_id=str(self._tenant_id),
                novel_id=str(novel_id),
                story_brain_id=str(brain.id) if brain else None,
                verified_amendment_edges=self._load_verified_amendment_edges(session, novel_id),
            )
            effective_fact_ids = {f["fact_id"] for f in effective_fact_dicts}
            raw_facts = [f for f in raw_fact_records if str(f.id) in effective_fact_ids]

            def _is_fact_allowed(f: FactRecord) -> bool:
                if chapter_number is None:
                    return True
                if hasattr(f, "chapter_number") and f.chapter_number is not None and f.chapter_number > chapter_number:
                    return False
                if hasattr(f, "chapter") and f.chapter is not None and f.chapter > chapter_number:
                    return False
                if isinstance(f.fact_value, dict):
                    f_ch = f.fact_value.get("chapter_number") or f.fact_value.get("chapter")
                    if f_ch is not None and int(f_ch) > chapter_number:
                        return False
                if f.source_revision_id and f.source_revision_id in revision_chapters:
                    if revision_chapters[f.source_revision_id] > chapter_number:
                        return False
                return True

            facts = [f for f in raw_facts if _is_fact_allowed(f)]

            # 1. Confirmed Events with temporal cutoff and supersede resolution
            event_stmt = select(EventRecord).where(
                EventRecord.confirmation_status == "confirmed",
                *self._scope(EventRecord, novel_id),
            )
            if chapter_number is not None:
                event_stmt = event_stmt.where(EventRecord.chapter_number <= chapter_number)
            candidate_events = session.scalars(
                event_stmt.order_by(EventRecord.narrative_order.asc(), EventRecord.id.asc())
            ).all()

            # Supersede resolution among events up to cutoff
            by_id: dict[str, EventRecord] = {}
            replacements: dict[str, str] = {}
            for ev in candidate_events:
                ev_id_str = str(ev.id)
                target = (ev.event_metadata or {}).get("supersedes_id")
                if target:
                    replacements[str(target)] = ev_id_str
                by_id[ev_id_str] = ev

            active_events = [ev for ev in candidate_events if str(ev.id) not in replacements]
            events_for_output = active_events[-limit_recent_events:]

            # Routing-only canonical identity for the newest five recent events.
            # Keep this outside prompt payload: raw EventRecord.participants may
            # contain names, while EventParticipantRecord stores canonical IDs.
            recent_scope_events = events_for_output[-5:]
            recent_scope_participant_entity_ids: list[str] = []
            if recent_scope_events:
                event_order = {
                    event.id: index for index, event in enumerate(recent_scope_events)
                }
                participant_rows = session.execute(
                    select(
                        EventParticipantRecord.event_id,
                        EventParticipantRecord.entity_id,
                    ).where(
                        EventParticipantRecord.event_id.in_(
                            [event.id for event in recent_scope_events]
                        )
                    )
                ).all()
                seen_participants: set[str] = set()
                for event_id, entity_id in sorted(
                    participant_rows,
                    key=lambda row: (
                        event_order.get(row[0], len(event_order)),
                        str(row[1]),
                    ),
                ):
                    value = str(entity_id)
                    if value not in seen_participants:
                        seen_participants.add(value)
                        recent_scope_participant_entity_ids.append(value)

            # 2. Entity state resolution (as-of chapter cutoff if chapter_number specified)
            state_by_entity: dict[str, dict[str, Any]] = {}
            if chapter_number is not None:
                candidate_event_uuids = [ev.id for ev in candidate_events]
                allowed_fact_uuids = [f.id for f in facts]
                trans_stmt = select(StateTransitionRecord).where(
                    *self._scope(StateTransitionRecord, novel_id),
                )
                conditions = []
                if candidate_event_uuids:
                    conditions.append(StateTransitionRecord.event_id.in_(candidate_event_uuids))
                if allowed_fact_uuids:
                    conditions.append(StateTransitionRecord.fact_id.in_(allowed_fact_uuids))
                if conditions:
                    trans_stmt = trans_stmt.where(or_(*conditions))
                else:
                    trans_stmt = trans_stmt.where(StateTransitionRecord.id.is_(None))
                transitions = session.scalars(
                    trans_stmt.order_by(StateTransitionRecord.sequence.asc())
                ).all()

                proj_entities = [self._to_entity(e) for e in entities]
                proj_facts = [
                    {
                        "fact_id": str(f.id),
                        "subject_entity_id": str(f.subject_entity_id) if f.subject_entity_id else None,
                        "fact_key": f.fact_key,
                        "fact_value": f.fact_value,
                        "is_locked": f.is_locked,
                    }
                    for f in facts
                ]
                # Projection validates lineage and replays successors at their root's position.
                proj_events = [self._to_event(e) for e in candidate_events]
                proj_trans = [
                    {
                        "transition_id": str(t.id),
                        "entity_id": str(t.entity_id),
                        "event_id": str(t.event_id) if t.event_id else None,
                        "fact_id": str(t.fact_id) if t.fact_id else None,
                        "attribute_key": t.attribute_key,
                        "new_value": t.new_value,
                    }
                    for t in transitions
                ]
                try:
                    projected = project(proj_entities, proj_facts, proj_events, proj_trans)
                    state_by_entity = projected.get("entities", {})
                except Exception as exc:
                    logger.warning(
                        "State projection failed for novel %s at chapter %s; failing closed with empty dynamic state: %s",
                        novel_id,
                        chapter_number,
                        exc,
                    )
                    state_by_entity = {}
            else:
                current_states = session.scalars(
                    select(CurrentEntityStateRecord).where(*self._scope(CurrentEntityStateRecord, novel_id))
                ).all()
                state_by_entity = {str(s.entity_id): s.state for s in current_states}

            # 3. Facts and World rules separation
            locked_rules = []
            other_rules = []
            for f in facts:
                f_dict = {
                    "id": str(f.id),
                    "fact_type": f.fact_type,
                    "fact_key": f.fact_key,
                    "fact_value": f.fact_value,
                    "is_locked": f.is_locked,
                }
                if f.is_locked:
                    locked_rules.append(f_dict)
                elif f.fact_type in ("world_rule", "character_trait"):
                    other_rules.append(f_dict)

            # 4. Phase 6 compatibility budget. P7-05 production disables
            # this repository-level trim and performs one final pack after
            # hybrid semantic retrieval in the application layer.
            target_maximum = token_budget if (token_budget is not None and token_budget > 0) else 12000
            base_overhead = 300
            locked_rules_cost = len(locked_rules) * 35

            # Entities the author removed from memory never reach the writing context.
            sorted_entities = sorted(
                (e for e in entities if not (e.static_attributes or {}).get("is_retired")),
                key=lambda e: (
                    0 if e.is_locked else 1,
                    0 if (
                        character_name
                        and e.canonical_name.lower() == character_name.lower()
                    )
                    else 1,
                    e.canonical_name,
                ),
            )

            # UUID signals are authoritative. A name alone must resolve uniquely
            # across the confirmed registry, not just the temporally filtered list.
            named_ids = {str(e.id) for e in raw_entities if character_name
                         and e.canonical_name.casefold() == character_name.strip().casefold()}
            explicit_ids = named_ids if len(named_ids) == 1 else set()
            selected_profile_ids = (set(profile_entity_ids) if profile_entity_ids is not None
                                    else explicit_ids if character_name else set(recent_scope_participant_entity_ids))

            from domain.last_seen import is_unknown, last_seen_locations
            # N8: events up to the cutoff tell where an entity was last seen when nothing else does.
            last_seen = last_seen_locations(
                ((str(e.id), e.canonical_name, e.entity_type) for e in sorted_entities),
                ((ev.chapter_number, ev.participants, (ev.event_metadata or {}).get("locations", ()))
                 for ev in active_events if not (ev.event_metadata or {}).get("is_retired")))

            def _all_entity_outputs() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
                entities_all: list[dict[str, Any]] = []
                states_all: list[dict[str, Any]] = []
                for entity in sorted_entities:
                    e_id = str(entity.id)
                    attrs = entity.static_attributes or {}
                    c_state = state_by_entity.get(e_id, {})
                    status = str(c_state.get("status", attrs.get("status", "Alive")))
                    location = str(c_state.get("location", attrs.get("location", "Unknown")))
                    seen = last_seen.get(e_id) if is_unknown(location) else None
                    if seen:
                        location = f"{seen['location']} (xuất hiện gần nhất, chương {seen['chapter']})"
                    entities_all.append({
                        "entity_id": e_id,
                        "name": entity.canonical_name,
                        "entity_type": entity.entity_type,
                        "status": status,
                        "location": location,
                        "is_locked": entity.is_locked,
                        "approved_profile": (approved_profile(entity.author_profile, chapter_number)
                            if e_id in selected_profile_ids else {}),
                    })
                    states_all.append({
                        "entity_id": e_id,
                        "name": entity.canonical_name,
                        "status": status,
                        "location": location,
                        "state": c_state,
                    })
                return entities_all, states_all

            def _event_outputs(selected: list[EventRecord]) -> list[dict[str, Any]]:
                return [
                    {
                        "event_id": str(event.id),
                        "narrative_order": event.narrative_order,
                        "chapter_number": event.chapter_number,
                        "event_type": event.event_type,
                        "summary": event.summary,
                        "participants": list(event.participants),
                        "metadata": dict(event.event_metadata),
                    }
                    for event in selected
                ]

            if not enforce_token_budget:
                rules_out = [*locked_rules, *other_rules]
                entities_out, states_out = _all_entity_outputs()
                events_out = _event_outputs(events_for_output)
                used_tokens = (
                    base_overhead
                    + len(rules_out) * 35
                    + len(entities_out) * 45
                    + len(events_out) * 55
                )
                budget_info = {
                    "used": used_tokens,
                    "maximum": target_maximum,
                    "budget_overflow": used_tokens > target_maximum,
                    "locked_overflow": locked_rules_cost + base_overhead > target_maximum,
                    "budget_enforced": False,
                }
            elif locked_rules_cost + base_overhead > target_maximum:
                budget_info = {
                    "used": locked_rules_cost + base_overhead,
                    "maximum": target_maximum,
                    "budget_overflow": True,
                    "locked_overflow": True,
                    "budget_enforced": True,
                }
                rules_out = locked_rules
                entities_out = []
                states_out = []
                events_out = []
            else:
                remaining = target_maximum - (locked_rules_cost + base_overhead)
                rules_out = list(locked_rules)
                for rule in other_rules:
                    if remaining >= 35:
                        rules_out.append(rule)
                        remaining -= 35

                entities_out = []
                states_out = []
                all_entities, all_states = _all_entity_outputs()
                for entity, state in zip(all_entities, all_states):
                    if remaining >= 45 or bool(entity.get("is_locked")):
                        entities_out.append(entity)
                        states_out.append(state)
                        remaining = max(0, remaining - 45)

                selected_events = []
                for event in reversed(events_for_output):
                    if remaining >= 55:
                        selected_events.append(event)
                        remaining -= 55
                    else:
                        break
                selected_events.reverse()
                events_out = _event_outputs(selected_events)

                used_tokens = (
                    base_overhead
                    + len(rules_out) * 35
                    + len(entities_out) * 45
                    + len(events_out) * 55
                )
                budget_info = {
                    "used": used_tokens,
                    "maximum": target_maximum,
                    "budget_overflow": used_tokens > target_maximum,
                    "locked_overflow": False,
                    "budget_enforced": True,
                }

            context_summary = {
                "entity_ids": [e["entity_id"] for e in entities_out],
                "event_ids": [ev["event_id"] for ev in events_out],
                "fact_ids": [r["id"] for r in rules_out],
                "cutoff_chapter": chapter_number,
                "recent_scope_participant_entity_ids": recent_scope_participant_entity_ids,
                "recent_scope_participant_identity": [
                    "normalized-event-participants-v1"
                ],
            }

            # None preserves privileged internal retrieval. Author workers pass
            # the exact authorized snapshot (empty tuple means no active plan),
            # never a fresh unscoped lookup after authorization.
            active_plan = (author_plan_snapshot[0] if author_plan_snapshot else None) if author_plan_snapshot is not None else self.get_active_story_plan(story_id)
            planning_context = None
            current_objective = None
            if active_plan:
                matching_obj = None
                if chapter_number is not None:
                    for obj in active_plan.objectives:
                        if obj.target_chapter == chapter_number:
                            matching_obj = obj
                            break
                if not matching_obj and chapter_number is None:
                    for obj in active_plan.objectives:
                        if obj.status in ("in_progress", "pending"):
                            matching_obj = obj
                            break

                planning_context = {
                    "authority_lane": "FUTURE_PLAN",
                    "plan_id": active_plan.plan_id,
                    "plan_version": active_plan.plan_version,
                    "status": active_plan.status,
                    "source_outline_hash": active_plan.source_outline_hash,
                    "total_objectives": len(active_plan.objectives),
                    "active_objective_id": matching_obj.metadata.get("logical_id", matching_obj.objective_id) if matching_obj else None,
                }
                if matching_obj:
                    current_objective = {
                        "authority_lane": "FUTURE_PLAN",
                        "planned_events": matching_obj.metadata.get("events", []),
                        "objective_id": matching_obj.metadata.get("logical_id", matching_obj.objective_id),
                        "order_index": matching_obj.order_index,
                        "target_chapter": matching_obj.target_chapter,
                        "objective_type": matching_obj.objective_type,
                        "title": matching_obj.title,
                        "description": matching_obj.description,
                        "status": matching_obj.status,
                    }
                context_summary["plan_id"] = [active_plan.plan_id]
                context_summary["plan_version"] = [str(active_plan.plan_version)]
                if matching_obj:
                    context_summary["active_objective_id"] = [matching_obj.metadata.get("logical_id", matching_obj.objective_id)]
                    context_summary["active_objective_title"] = [matching_obj.title]

            package = WritingContextPackage(
                brain_version=brain_version,
                entities=tuple(entities_out),
                current_states=tuple(states_out),
                recent_events=tuple(events_out),
                world_rules=tuple(rules_out),
                author_constraints=(),
                token_budget=budget_info,
                context_summary=context_summary,
                planning_context=planning_context,
                current_objective=current_objective,
            )
            if enforce_token_budget and any(e.get("approved_profile") for e in package.entities):
                from application.context_budget import ContextBudgetPacker
                return ContextBudgetPacker().pack(package, maximum=target_maximum)
            return package

    def _to_story_plan(
        self,
        record: StoryPlanRecord,
        obj_records: list[StoryPlanObjectiveRecord],
    ) -> StoryPlan:
        sorted_objs = sorted(obj_records, key=lambda x: x.order_index)
        objectives = tuple(
            StoryPlanObjective(
                objective_id=str(o.id),
                order_index=o.order_index,
                title=o.title,
                description=o.description,
                target_chapter=o.target_chapter,
                objective_type=o.objective_type,
                status=o.status,
                metadata=dict(o.objective_metadata or {}),
                intent_version=getattr(o, "intent_version", 0) or 0,
            )
            for o in sorted_objs
        )
        return StoryPlan(
            plan_id=str(record.id),
            novel_id=str(record.novel_id),
            tenant_id=str(record.tenant_id),
            plan_version=record.plan_version,
            status=record.status,
            objectives=objectives,
            source_outline=record.source_outline,
            source_outline_hash=record.source_outline_hash,
            idempotency_key=None if (record.edit_metadata or {}).get("contract_version")=="plan-edit-v1" else record.idempotency_key,
            input_hash="" if (record.edit_metadata or {}).get("contract_version")=="plan-edit-v1" else record.input_hash,
            created_by=str(record.created_by) if record.created_by else None,
        )

    def edit_plan(self, novel_id, actor_id, body):
        from infrastructure.plan_edit import command
        try:
            return command(self, novel_id, actor_id, body)
        except IntegrityError:
            raise BootstrapConflictError('PLAN_COLLISION') from None

    def read_plans(self, novel_id, actor_id, plan_id=None):
        from infrastructure.plan_edit import read
        return read(self, novel_id, actor_id, plan_id)

    def create_story_plan(self, plan: StoryPlan) -> StoryPlan:
        novel_id = self._novel_id(plan.novel_id)
        plan_uuid = uuid.UUID(plan.plan_id) if plan.plan_id else uuid.uuid4()
        with session_scope(self._session_factory) as session:
            from infrastructure.plan_edit import lock
            lock(self, session, novel_id)
            if session.scalar(select(StoryPlanRecord.id).where(*self._scope(StoryPlanRecord,novel_id),StoryPlanRecord.edit_metadata['contract_version'].as_string()=='plan-edit-v1').limit(1)):
                raise BootstrapConflictError('PLAN_EDIT_REQUIRES_CAS')
            if plan.idempotency_key:
                existing = session.scalar(
                    select(StoryPlanRecord).where(
                        StoryPlanRecord.tenant_id == self._tenant_id,
                        StoryPlanRecord.novel_id == novel_id,
                        StoryPlanRecord.idempotency_key == plan.idempotency_key,
                    )
                )
                if existing:
                    if existing.input_hash != plan.input_hash:
                        raise IdempotencyConflictError(
                            f"Idempotency key {plan.idempotency_key} reused with conflicting payload"
                        )
                    objs = session.scalars(
                        select(StoryPlanObjectiveRecord)
                        .where(StoryPlanObjectiveRecord.plan_id == existing.id)
                        .order_by(StoryPlanObjectiveRecord.order_index)
                    ).all()
                    return self._to_story_plan(existing, list(objs))

            max_v = session.scalar(
                select(func.max(StoryPlanRecord.plan_version)).where(
                    StoryPlanRecord.novel_id == novel_id,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                )
            )
            next_version = (max_v or 0) + 1

            record = StoryPlanRecord(
                id=plan_uuid,
                tenant_id=self._tenant_id,
                novel_id=novel_id,
                plan_version=next_version,
                status=plan.status,
                source_outline=plan.source_outline,
                source_outline_hash=plan.source_outline_hash,
                idempotency_key=plan.idempotency_key,
                input_hash=plan.input_hash,
                created_by=uuid.UUID(plan.created_by) if plan.created_by else None,
            )
            session.add(record)
            session.flush()

            saved_objs: list[StoryPlanObjectiveRecord] = []
            for obj in plan.objectives:
                obj_uuid = uuid.UUID(obj.objective_id) if obj.objective_id else uuid.uuid4()
                obj_rec = StoryPlanObjectiveRecord(
                    id=obj_uuid,
                    plan_id=record.id,
                    tenant_id=self._tenant_id,
                    novel_id=novel_id,
                    order_index=obj.order_index,
                    target_chapter=obj.target_chapter,
                    objective_type=obj.objective_type,
                    title=obj.title,
                    description=obj.description,
                    status=obj.status,
                    objective_metadata=dict(obj.metadata or {}),
                )
                session.add(obj_rec)
                saved_objs.append(obj_rec)

            session.flush()
            return self._to_story_plan(record, saved_objs)

    def get_story_plan(self, plan_id: str) -> StoryPlan | None:
        p_uuid = uuid.UUID(plan_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(StoryPlanRecord).where(
                    StoryPlanRecord.id == p_uuid,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                )
            )
            if not record:
                return None
            objs = session.scalars(
                select(StoryPlanObjectiveRecord).where(StoryPlanObjectiveRecord.plan_id == record.id)
            ).all()
            return self._to_story_plan(record, list(objs))

    def get_active_story_plan(self, novel_id: str) -> StoryPlan | None:
        n_id = self._novel_id(novel_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(StoryPlanRecord).where(
                    StoryPlanRecord.novel_id == n_id,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                    StoryPlanRecord.status == "active",
                ).order_by(StoryPlanRecord.plan_version.desc())
            )
            if not record:
                return None
            objs = session.scalars(
                select(StoryPlanObjectiveRecord).where(StoryPlanObjectiveRecord.plan_id == record.id)
            ).all()
            return self._to_story_plan(record, list(objs))

    def list_story_plans(self, novel_id: str) -> list[StoryPlan]:
        n_id = self._novel_id(novel_id)
        with session_scope(self._session_factory) as session:
            records = session.scalars(
                select(StoryPlanRecord).where(
                    StoryPlanRecord.novel_id == n_id,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                ).order_by(StoryPlanRecord.plan_version.asc())
            ).all()
            plans: list[StoryPlan] = []
            for r in records:
                objs = session.scalars(
                    select(StoryPlanObjectiveRecord).where(StoryPlanObjectiveRecord.plan_id == r.id)
                ).all()
                plans.append(self._to_story_plan(r, list(objs)))
            return plans

    def activate_story_plan(self, novel_id: str, plan_id: str) -> StoryPlan:
        n_id = self._novel_id(novel_id)
        p_uuid = uuid.UUID(plan_id)
        with session_scope(self._session_factory) as session:
            from infrastructure.plan_edit import lock
            lock(self, session, n_id)
            target = session.scalar(select(StoryPlanRecord).where(*self._scope(StoryPlanRecord,n_id), StoryPlanRecord.id==p_uuid).with_for_update())
            if target is None:raise KeyError('PLAN_NOT_FOUND')
            if session.scalar(select(StoryPlanRecord.id).where(*self._scope(StoryPlanRecord,n_id),StoryPlanRecord.edit_metadata['contract_version'].as_string()=='plan-edit-v1').limit(1)):
                raise BootstrapConflictError('PLAN_EDIT_REQUIRES_CAS')
            session.execute(
                update(StoryPlanRecord)
                .where(
                    StoryPlanRecord.novel_id == n_id,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                    StoryPlanRecord.status == "active",
                )
                .values(status="superseded")
            )
            target = session.scalar(
                select(StoryPlanRecord).where(
                    StoryPlanRecord.id == p_uuid,
                    StoryPlanRecord.novel_id == n_id,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                )
            )
            if not target:
                raise KeyError(f"StoryPlan {plan_id} not found")
            target.status = "active"
            session.flush()
            objs = session.scalars(
                select(StoryPlanObjectiveRecord).where(StoryPlanObjectiveRecord.plan_id == target.id)
            ).all()
            return self._to_story_plan(target, list(objs))

    def update_objective_status(
        self,
        novel_id: str,
        plan_id: str,
        objective_id: str,
        status: str,
    ) -> StoryPlanObjective:
        o_uuid = uuid.UUID(objective_id)
        p_uuid = uuid.UUID(plan_id)
        n_id = self._novel_id(novel_id)
        with session_scope(self._session_factory) as session:
            # Enforce that the plan exists and belongs to the specified novel & tenant
            plan = session.scalar(
                select(StoryPlanRecord).where(
                    StoryPlanRecord.id == p_uuid,
                    StoryPlanRecord.novel_id == n_id,
                    StoryPlanRecord.tenant_id == self._tenant_id,
                )
            )
            if not plan:
                raise KeyError(f"StoryPlan {plan_id} not found for novel {novel_id}")
            if (plan.edit_metadata or {}).get('contract_version')=='plan-edit-v1':
                raise BootstrapConflictError('PLAN_EDIT_REQUIRES_CAS')
            obj = session.scalar(
                select(StoryPlanObjectiveRecord).where(
                    StoryPlanObjectiveRecord.id == o_uuid,
                    StoryPlanObjectiveRecord.plan_id == p_uuid,
                    StoryPlanObjectiveRecord.novel_id == n_id,
                    StoryPlanObjectiveRecord.tenant_id == self._tenant_id,
                )
            )
            if not obj:
                raise KeyError(f"Objective {objective_id} not found in plan {plan_id}")
            obj.status = status
            session.flush()
            return StoryPlanObjective(
                objective_id=str(obj.id),
                order_index=obj.order_index,
                title=obj.title,
                description=obj.description,
                target_chapter=obj.target_chapter,
                objective_type=obj.objective_type,
                status=obj.status,
                metadata=dict(obj.objective_metadata or {}),
                intent_version=getattr(obj, "intent_version", 0) or 0,
            )

    @staticmethod
    def _to_autonomous_run(record: AutonomousRunRecord) -> AutonomousRun:
        return AutonomousRun(
            run_id=str(record.id),
            novel_id=str(record.novel_id),
            tenant_id=str(record.tenant_id),
            plan_id=str(record.plan_id),
            plan_version=record.plan_version,
            status=record.status,
            current_objective_id=str(record.current_objective_id) if record.current_objective_id else None,
            current_chapter_id=str(record.current_chapter_id) if record.current_chapter_id else None,
            current_iteration=record.current_iteration,
            max_iterations=record.max_iterations,
            current_retries=record.current_retries,
            max_retries_per_objective=record.max_retries_per_objective,
            last_generation_id=str(record.last_generation_id) if record.last_generation_id else None,
            last_accepted_revision_id=str(record.last_accepted_revision_id) if record.last_accepted_revision_id else None,
            last_brain_version=record.last_brain_version,
            stop_reason=record.stop_reason,
            idempotency_key=record.idempotency_key,
            input_hash=record.input_hash,
            created_by=str(record.created_by) if record.created_by else None,
            created_at=record.created_at.isoformat() if record.created_at else None,
            updated_at=record.updated_at.isoformat() if record.updated_at else None,
        )

    def create_autonomous_run(self, run: AutonomousRun) -> AutonomousRun:
        novel_id = self._novel_id(run.novel_id)
        plan_uuid = uuid.UUID(run.plan_id)
        run_uuid = uuid.UUID(run.run_id) if run.run_id else uuid.uuid4()
        try:
            with session_scope(self._session_factory) as session:
                if run.idempotency_key:
                    existing = session.scalar(
                        select(AutonomousRunRecord).where(
                            AutonomousRunRecord.tenant_id == self._tenant_id,
                            AutonomousRunRecord.novel_id == novel_id,
                            AutonomousRunRecord.idempotency_key == run.idempotency_key,
                        )
                    )
                    if existing:
                        if existing.input_hash and run.input_hash and existing.input_hash != run.input_hash:
                            raise IdempotencyConflictError(
                                f"Idempotency key {run.idempotency_key} reused with conflicting payload"
                            )
                        return self._to_autonomous_run(existing)

                # Enforce single-writer invariant: at most one active autonomous run may mutate a novel at a time
                active_run = session.scalar(
                    select(AutonomousRunRecord).where(
                        AutonomousRunRecord.tenant_id == self._tenant_id,
                        AutonomousRunRecord.novel_id == novel_id,
                        AutonomousRunRecord.status.in_(["queued", "running"]),
                    )
                )
                if active_run:
                    raise ActiveRunConflictError(
                        f"Active autonomous run {active_run.id} already exists for novel {run.novel_id}"
                    )

                record = AutonomousRunRecord(
                    id=run_uuid,
                    tenant_id=self._tenant_id,
                    novel_id=novel_id,
                    plan_id=plan_uuid,
                    plan_version=run.plan_version,
                    status=run.status or "queued",
                    current_objective_id=uuid.UUID(run.current_objective_id) if run.current_objective_id else None,
                    current_chapter_id=uuid.UUID(run.current_chapter_id) if run.current_chapter_id else None,
                    current_iteration=run.current_iteration,
                    max_iterations=run.max_iterations,
                    current_retries=run.current_retries,
                    max_retries_per_objective=run.max_retries_per_objective,
                    last_generation_id=uuid.UUID(run.last_generation_id) if run.last_generation_id else None,
                    last_accepted_revision_id=uuid.UUID(run.last_accepted_revision_id) if run.last_accepted_revision_id else None,
                    last_brain_version=run.last_brain_version,
                    stop_reason=run.stop_reason,
                    idempotency_key=run.idempotency_key,
                    input_hash=run.input_hash,
                    created_by=uuid.UUID(run.created_by) if run.created_by else None,
                )
                session.add(record)
                session.flush()
                return self._to_autonomous_run(record)
        except IntegrityError as exc:
            err_msg = str(exc).lower()
            if "uq_autonomous_runs_active_novel" in err_msg:
                raise ActiveRunConflictError(
                    f"Active autonomous run already exists for novel {run.novel_id}"
                ) from exc
            if "uq_autonomous_runs_idempotency" in err_msg or "idempotency_key" in err_msg:
                raise IdempotencyConflictError(
                    f"Idempotency conflict on autonomous run for novel {run.novel_id}"
                ) from exc
            raise

    def get_autonomous_run(self, run_id: str) -> AutonomousRun | None:
        r_uuid = uuid.UUID(run_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(AutonomousRunRecord).where(
                    AutonomousRunRecord.id == r_uuid,
                    AutonomousRunRecord.tenant_id == self._tenant_id,
                )
            )
            if not record:
                return None
            return self._to_autonomous_run(record)

    def get_active_autonomous_run(self, novel_id: str) -> AutonomousRun | None:
        n_id = self._novel_id(novel_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(AutonomousRunRecord).where(
                    AutonomousRunRecord.novel_id == n_id,
                    AutonomousRunRecord.tenant_id == self._tenant_id,
                    AutonomousRunRecord.status.in_(["queued", "running"]),
                ).order_by(AutonomousRunRecord.created_at.desc())
            )
            if not record:
                return None
            return self._to_autonomous_run(record)

    def update_autonomous_run(self, run: AutonomousRun) -> AutonomousRun:
        r_uuid = uuid.UUID(run.run_id)
        with session_scope(self._session_factory) as session:
            record = session.scalar(
                select(AutonomousRunRecord).where(
                    AutonomousRunRecord.id == r_uuid,
                    AutonomousRunRecord.tenant_id == self._tenant_id,
                )
            )
            if not record:
                raise KeyError(f"AutonomousRun {run.run_id} not found")
            record.status = run.status
            record.plan_version = run.plan_version
            record.current_objective_id = uuid.UUID(run.current_objective_id) if run.current_objective_id else None
            record.current_chapter_id = uuid.UUID(run.current_chapter_id) if run.current_chapter_id else None
            record.current_iteration = run.current_iteration
            record.current_retries = run.current_retries
            record.last_generation_id = uuid.UUID(run.last_generation_id) if run.last_generation_id else None
            record.last_accepted_revision_id = uuid.UUID(run.last_accepted_revision_id) if run.last_accepted_revision_id else None
            record.last_brain_version = run.last_brain_version
            record.stop_reason = run.stop_reason
            session.flush()
            return self._to_autonomous_run(record)



    def get_entity_guidance(self, story_id: str) -> dict:
        from copy import deepcopy
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(*self._scope(StoryBrainRecord, self._novel_id(story_id))))
            if brain is None:
                return {'version': 0, 'entries': []}
            return deepcopy(brain.entity_guidance or {'version': 0, 'entries': []})

    def list_entity_reviews(self, story_id: str) -> list[dict]:
        from copy import deepcopy
        with session_scope(self._session_factory) as session:
            rows = session.scalars(select(AnalysisRunRecord.entity_candidate_audit).where(
                *self._scope(AnalysisRunRecord, self._novel_id(story_id)),
                AnalysisRunRecord.entity_candidate_audit['status'].as_string().in_(
                    ['waiting_entity_review', 'entities_reviewed']))).all()
            return [deepcopy(a) for a in rows]

    def discard_chapter_analysis(self, story_id: str, chapter_id: str, reason: str,
                                 actor_id: str | None = None) -> dict:
        """Live check R4 (BB3): a deleted or archived chapter left its entity review waiting, so its
        analysis could still be continued into Canon. Open reviews of the chapter become 'discarded'
        and its pending proposals are rejected. Canon and its version are untouched."""
        from copy import deepcopy
        novel_id = self._novel_id(story_id)
        actor = uuid.UUID(actor_id) if actor_id is not None else self._actor_id
        with session_scope(self._session_factory) as session:
            runs = session.scalars(select(AnalysisRunRecord).where(
                *self._scope(AnalysisRunRecord, novel_id)).with_for_update()).all()
            mine = [r for r in runs if str((r.entity_candidate_audit or {}).get('chapter_id')
                    or ((r.entity_candidate_audit or {}).get('request') or {}).get('chapter_id') or '') == str(chapter_id)]
            discarded = []
            for record in mine:
                audit = record.entity_candidate_audit or {}
                if audit.get('status') in ('waiting_entity_review', 'entities_reviewed'):
                    record.entity_candidate_audit = {**deepcopy(audit), 'status': 'discarded', 'discard_reason': reason}
                    discarded.append(str(record.id))
            rejected = []
            run_ids = [r.id for r in mine]
            if run_ids:
                pending = session.scalars(select(ProposalRecord).where(
                    *self._scope(ProposalRecord, novel_id), ProposalRecord.analysis_run_id.in_(run_ids),
                    ProposalRecord.status == ProposalStatus.PENDING.value).with_for_update()).all()
                for proposal in pending:
                    proposal.status = ProposalStatus.REJECTED.value
                    proposal.decision_reason = reason
                    session.add(ProposalDecisionRecord(proposal_id=proposal.id, actor_id=actor,
                                                       decision='reject', reason=reason))
                    rejected.append(str(proposal.id))
            session.flush()
            return {'discarded_runs': discarded, 'rejected_proposals': rejected}

    def save_entity_guidance(self, story_id: str, guidance: dict, expected_version: int) -> dict:
        from copy import deepcopy
        with session_scope(self._session_factory) as session:
            brain = self._get_or_create_brain(session, self._novel_id(story_id))
            session.refresh(brain, with_for_update=True)
            if (brain.entity_guidance or {}).get('version', 0) != expected_version:
                raise OptimisticLockError('Reload entity guidance')
            brain.entity_guidance = {**deepcopy(guidance), 'version': expected_version + 1}
            return deepcopy(brain.entity_guidance)

    def get_entity_registry(self, story_id: str) -> dict:
        novel_id = self._novel_id(story_id)
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, novel_id)).with_for_update(read=True))
            # Entities the author removed from memory are not offered to entity review.
            entities = [e for e in session.execute(select(EntityRecord.id, EntityRecord.canonical_name,
                EntityRecord.entity_type, EntityRecord.static_attributes).where(*self._scope(EntityRecord, novel_id),
                    EntityRecord.confirmation_status == 'confirmed')).all()
                if not (e.static_attributes or {}).get('is_retired')]
            kept = {e.id for e in entities}
            aliases = session.execute(select(EntityAliasRecord.alias, EntityAliasRecord.entity_id)
                .join(EntityRecord, EntityRecord.id == EntityAliasRecord.entity_id)
                .where(*self._scope(EntityRecord, novel_id), EntityRecord.confirmation_status == 'confirmed',
                    EntityAliasRecord.confirmation_status == 'confirmed')).all()
            return {'brain_version': brain.brain_version if brain else 1,
                    'entities': [{'entity_id': str(e.id), 'name': e.canonical_name,
                                  'entity_type': e.entity_type} for e in entities],
                    'aliases': [{'alias': a.alias, 'entity_id': str(a.entity_id)} for a in aliases
                                if a.entity_id in kept]}

    def _persist_reviewed_mentions(self, session, brain, audit, frozen):
        request = audit['request']
        if (request['tenant_id'], request['novel_id'], request['revision_id'],
                request['chapter_id'], request['content_hash']) != (
                str(brain.tenant_id), str(brain.novel_id), audit['revision_id'],
                audit['chapter_id'], audit['source_hash']):
            raise ProjectionError('Occurrence source differs from the scoped revision')
        entity = session.get(EntityRecord, uuid.UUID(frozen['entity_id']))
        if (entity is None or entity.story_brain_id != brain.id or
                entity.tenant_id != brain.tenant_id or entity.novel_id != brain.novel_id or
                entity.confirmation_status != 'confirmed'):
            raise ProjectionError('Occurrence requires a scoped confirmed identity')
        candidates = {c['candidate_id']: c for c in audit['candidates']}
        occurrences = frozen['occurrences']
        if sorted(o['candidate_id'] for o in occurrences) != sorted(frozen['candidate_ids']):
            raise ProjectionError('Occurrence inventory differs from frozen candidates')
        for occurrence in occurrences:
            candidate = candidates.get(occurrence['candidate_id'])
            start, end, quote = (occurrence[k] for k in ('start', 'end', 'quote'))
            if (candidate is None or not 0 <= start < end or end - start != len(quote)
                    or (start, end, quote) != (candidate['start'], candidate['end'], candidate['surface'])
                    or occurrence['revision_id'] != audit['revision_id']
                    or occurrence['text_hash'] != audit['source_hash']):
                raise ProjectionError('Occurrence evidence differs from the verified candidate')
            # Both finalized review and group approval hold the scoped Brain row lock.
            conflict = session.scalar(select(EntityMentionRecord.id).where(
                *self._scope(EntityMentionRecord, brain.novel_id),
                EntityMentionRecord.revision_id == uuid.UUID(audit['revision_id']),
                EntityMentionRecord.source_start == start,
                EntityMentionRecord.source_end == end,
                EntityMentionRecord.extractor_version == VERIFIED_MENTION_VERSION,
                EntityMentionRecord.entity_id != entity.id,
            ).limit(1))
            if conflict is not None:
                raise OptimisticLockError('Occurrence is already verified for a different identity')
            session.execute(insert(EntityMentionRecord).values(
                story_brain_id=brain.id, tenant_id=brain.tenant_id, novel_id=brain.novel_id,
                entity_id=entity.id, chapter_id=uuid.UUID(audit['chapter_id']),
                revision_id=uuid.UUID(audit['revision_id']), surface_text=quote,
                source_start=start, source_end=end, source_text_hash=audit['source_hash'],
                extractor_version=VERIFIED_MENTION_VERSION,
            ).on_conflict_do_nothing(constraint='uq_entity_mention_evidence'))

    def save_entity_candidate_audit(self, story_id: str, run_id: str, audit: dict, *, expected_version: int | None = None) -> None:
        from copy import deepcopy
        with session_scope(self._session_factory) as session:
            brain = session.scalar(select(StoryBrainRecord).where(
                *self._scope(StoryBrainRecord, self._novel_id(story_id))).with_for_update())
            if brain is None:
                raise KeyError(story_id)
            if brain.brain_version != audit['brain_version'] or (brain.entity_guidance or {}).get('version', 0) != audit['guidance_version']:
                raise OptimisticLockError('Canon or guidance changed')
            record = session.scalar(select(AnalysisRunRecord).where(
                AnalysisRunRecord.id == uuid.UUID(run_id),
                *self._scope(AnalysisRunRecord, self._novel_id(story_id))).with_for_update())
            if record is None:
                raise KeyError(run_id)
            if expected_version is not None and (record.entity_candidate_audit or {}).get('review_version', 0) != expected_version:
                raise OptimisticLockError('Entity checkpoint changed')
            previous = record.entity_candidate_audit or {}
            history = deepcopy(previous.get('superseded_occurrence_reviews', []))
            if (previous.get('status') == 'entities_reviewed'
                    and previous.get('identity_inventory_version') == 2
                    and audit['status'] == 'waiting_entity_review'
                    and audit.get('refresh_input_version') == previous['review_version']):
                history.append({key: deepcopy(previous[key]) for key in (
                    'revision_id', 'source_hash', 'review_version', 'guidance_version',
                    'entities', 'reviewed_decisions',
                )})
                other_audits = session.scalars(select(AnalysisRunRecord.entity_candidate_audit).where(
                    *self._scope(AnalysisRunRecord, brain.novel_id),
                    AnalysisRunRecord.id != record.id,
                    AnalysisRunRecord.entity_candidate_audit['revision_id'].as_string() == previous['revision_id'],
                    AnalysisRunRecord.entity_candidate_audit['status'].as_string().in_(
                        ('entities_reviewed', 'completed')),
                )).all()
                for frozen in previous['entities']:
                    if not frozen['canonical_entity_id']:
                        continue
                    for occurrence in frozen['occurrences']:
                        if any(other['canonical_entity_id'] == frozen['canonical_entity_id']
                               and any(all(o[key] == occurrence[key] for key in ('start', 'end', 'text_hash'))
                                       for o in other.get('occurrences', []))
                               for other_audit in other_audits for other in other_audit.get('entities', [])):
                            continue
                        session.execute(delete(EntityMentionRecord).where(
                            *self._scope(EntityMentionRecord, brain.novel_id),
                            EntityMentionRecord.story_brain_id == brain.id,
                            EntityMentionRecord.chapter_id == uuid.UUID(previous['chapter_id']),
                            EntityMentionRecord.revision_id == uuid.UUID(previous['revision_id']),
                            EntityMentionRecord.entity_id == uuid.UUID(frozen['canonical_entity_id']),
                            EntityMentionRecord.source_start == occurrence['start'],
                            EntityMentionRecord.source_end == occurrence['end'],
                            EntityMentionRecord.source_text_hash == previous['source_hash'],
                            EntityMentionRecord.extractor_version == VERIFIED_MENTION_VERSION,
                        ))
            if history:
                audit['superseded_occurrence_reviews'] = history
            if audit['status'] == 'entities_reviewed' and audit.get('identity_inventory_version') == 2:
                for frozen in audit['entities']:
                    if frozen['canonical_entity_id']:
                        if frozen['canonical_entity_id'] != frozen['entity_id']:
                            raise ProjectionError('Frozen canonical identity changed')
                        self._persist_reviewed_mentions(session, brain, audit, frozen)
            record.entity_candidate_audit = deepcopy(audit)

    def get_entity_candidate_audit(self, story_id: str, run_id: str) -> dict | None:
        from copy import deepcopy
        with session_scope(self._session_factory) as session:
            record = session.scalar(select(AnalysisRunRecord).where(
                AnalysisRunRecord.id == uuid.UUID(run_id),
                *self._scope(AnalysisRunRecord, self._novel_id(story_id))))
            return deepcopy(record.entity_candidate_audit) if record else None

