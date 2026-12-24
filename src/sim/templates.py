"""Private operator input contract; contains no held-out template wording.

Tests use conspicuously public synthetic fixture text. The implementation never
authors/paraphrases text: exact human-supplied bytes are hashed and bound to sets.
Authorship/review metadata are declarations, not independently verified approvals.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
import hashlib
import json
from pathlib import Path

from src.datagen.partition import Partition

from .annotations import AssessedNote, HumanCorrection
from .config import _object, _unique_object
from .opengym import OpenGymMetadata, SetExport
from .schema import nonempty
from .workouts import SimulatedLog

TIER2_FAMILIES = frozenset(("pf_gd_09", "pf_gd_10", "pf_gd_11", "pf_gd_12"))


@dataclass(frozen=True)
class HumanTemplate:
    template_id: str
    family_id: str
    pool: str
    source_kind: str
    author: str
    authored_on: str
    text: str
    text_sha256: str
    semantics_reviewed: bool
    correction: Mapping | None = None

    def __post_init__(self) -> None:
        for value in (self.template_id, self.author, self.text):
            nonempty(value, "template identity/authorship/text")
        if self.pool != "golden" or self.family_id not in TIER2_FAMILIES:
            raise ValueError("Tier 2 templates require golden pf_gd_09 through pf_gd_12")
        if self.source_kind not in ("human/no-LLM", "public-synthetic-test-fixture"):
            raise ValueError("Tier 2 notes must be human-written; AI/paraphrased/unknown sources rejected")
        date.fromisoformat(self.authored_on)
        if type(self.semantics_reviewed) is not bool:
            raise ValueError("semantics_reviewed must be a boolean declaration")
        if hashlib.sha256(self.text.encode("utf-8")).hexdigest() != self.text_sha256:
            raise ValueError("template text SHA-256 mismatch")
        if self.correction is not None:
            data = _object(dict(self.correction), {"kind", "reviewer", "reviewed_on", "reason"})
            HumanCorrection(self.template_id, **data)
            from .schema import freeze_json
            object.__setattr__(self, "correction", freeze_json(data))


@dataclass(frozen=True)
class NoteBinding:
    family_id: str
    template_id: str
    exercise_key: str
    session_indices: tuple[int, ...]
    assessed: bool

    def __post_init__(self) -> None:
        for value in (self.family_id, self.template_id, self.exercise_key):
            nonempty(value, "note binding identity")
        if not isinstance(self.session_indices, tuple) or not self.session_indices or any(
            type(i) is not int or i < 0 for i in self.session_indices
        ) or tuple(sorted(set(self.session_indices))) != self.session_indices:
            raise ValueError("note binding requires sorted unique nonnegative session indices")
        if type(self.assessed) is not bool:
            raise ValueError("note assessment must be explicit")


@dataclass(frozen=True)
class TemplateBundle:
    templates: tuple[HumanTemplate, ...]
    bindings: tuple[NoteBinding, ...]

    def validate(self, partition: Partition, *, final: bool) -> None:
        if not self.templates or not self.bindings or len({t.template_id for t in self.templates}) != len(self.templates):
            raise ValueError("unique templates and explicit bindings required")
        ids = {t.template_id for t in self.templates}
        if {b.template_id for b in self.bindings} != ids:
            raise ValueError("every template needs a binding; unknown binding rejected")
        keys = [(b.family_id, b.template_id, b.exercise_key, i) for b in self.bindings for i in b.session_indices]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate template binding")
        partition.assert_in_pool("golden", phrasing_families=[t.family_id for t in self.templates])
        consumers = {f.id: f.consumer for f in partition.phrasing_families["golden"]}
        if any(consumers[t.family_id] != "tier2_notes" for t in self.templates):
            raise ValueError("template family is not authorized for tier2_notes")
        if final and any(t.source_kind != "human/no-LLM" or not t.semantics_reviewed for t in self.templates):
            raise ValueError("final generation requires declared human-written, semantics-reviewed templates")


def load_template_bundle(path: Path) -> TemplateBundle:
    """Human-operated only for private inputs; never called on held-out data by AI."""
    data = _object(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object), {"templates", "bindings"})
    if not isinstance(data["templates"], list) or not isinstance(data["bindings"], list):
        raise ValueError("templates and bindings must be arrays")
    templates = tuple(HumanTemplate(**_object(t, {
        "template_id", "family_id", "pool", "source_kind", "author", "authored_on", "text", "text_sha256", "semantics_reviewed",
    }, {"correction"})) for t in data["templates"])
    bindings = []
    for raw in data["bindings"]:
        item = _object(raw, {"family_id", "template_id", "exercise_key", "session_indices", "assessed"})
        if not isinstance(item["session_indices"], list):
            raise ValueError("session_indices must be an array")
        bindings.append(NoteBinding(**{**item, "session_indices": tuple(item["session_indices"])}))
    return TemplateBundle(templates, tuple(bindings))


def bind_notes(log: SimulatedLog, metadata: OpenGymMetadata, bundle: TemplateBundle, family_id: str):
    """Place exact supplied text in the first source set of the specified exercise.

    Notes are separately linked for D12 scope and assessment. No workout-level
    text is used to smuggle an excluded exercise's note into an allowed one.
    """
    if metadata.workout_note or any(s.note or s.set_note for s in metadata.sets.values()):
        raise ValueError("Tier 2 text must enter through declared human template bindings")
    if any(s.note_refs for s in log.sessions):
        raise ValueError("opaque internal note refs require explicit session bindings; no guessed resolution")
    templates = {t.template_id: t for t in bundle.templates}
    identities = {e.exercise_key: e.canonical_exercise_id for e in metadata.exercises}
    extras, notes, corrections, used = dict(metadata.sets), [], [], []
    for binding in bundle.bindings:
        if binding.family_id != family_id:
            continue
        template = templates[binding.template_id]
        for index in binding.session_indices:
            if index >= len(log.sessions) or binding.exercise_key not in identities:
                raise ValueError("note binding targets a missing session/exercise")
            session = log.sessions[index]
            exercise = next((e for e in session.exercises if e.exercise_key == binding.exercise_key), None)
            if exercise is None or not exercise.sets:
                raise ValueError("note binding requires an existing source set")
            identifier = f"{session.session_id}/{binding.exercise_key}/{binding.template_id}"
            notes.append(AssessedNote(identifier, template.text, session.at.date(), identities[binding.exercise_key], binding.assessed))
            first = exercise.sets[0].set_id
            original = extras.get(first, SetExport())
            extras[first] = replace(original, note=(original.note + "\n" if original.note else "") + template.text)
            if template.correction is not None:
                corrections.append(HumanCorrection(identifier, **template.correction))
            used.append({"note_id": identifier, "template_id": template.template_id, "family_id": template.family_id,
                         "text_sha256": template.text_sha256, "source_kind": template.source_kind,
                         "generator_model": template.source_kind, "generator_version": template.text_sha256,
                         "author_reported": template.author, "authored_on": template.authored_on,
                         "semantics_reviewed_author_reported": template.semantics_reviewed,
                         "assessed": binding.assessed, "exercise_id": identities[binding.exercise_key]})
    return replace(metadata, sets=extras), tuple(notes), tuple(corrections), tuple(used)
