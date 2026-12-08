from dataclasses import replace
import json

import pytest

from src.sim.templates import bind_notes, load_template_bundle
from src.sim.scenarios import simulate_family


def test_public_fixture_bundle_is_not_human_golden_evidence(finalization_inputs):
    _, partition, _, bundle = finalization_inputs
    bundle.validate(partition, final=False)
    with pytest.raises(ValueError, match="human-written"):
        bundle.validate(partition, final=True)


@pytest.mark.parametrize("changes", (
    {"family_id": "pf_gd_08"}, {"family_id": "pf_dev_unit"}, {"pool": "dev"}, {"source_kind": "AI-generated"},
    {"source_kind": "LLM-paraphrase"}, {"text_sha256": "0" * 64}, {"author": ""}, {"authored_on": "yesterday"},
    {"semantics_reviewed": "yes"},
))
def test_required_metadata_and_partition_contract(finalization_inputs, changes):
    bundle = finalization_inputs[-1]
    with pytest.raises(ValueError):
        replace(bundle.templates[0], **changes)


def test_consumer_duplicates_unknown_templates_and_binding_indices(finalization_inputs):
    _, partition, _, bundle = finalization_inputs
    bad_partition = partition.model_copy(deep=True)
    bad_partition.phrasing_families["golden"][0] = bad_partition.phrasing_families["golden"][0].model_copy(update={"consumer": "messages"})
    with pytest.raises(ValueError, match="tier2_notes"):
        bundle.validate(bad_partition, final=False)
    for bad in (replace(bundle, templates=(*bundle.templates, bundle.templates[0])),
                replace(bundle, bindings=(*bundle.bindings, bundle.bindings[0])),
                replace(bundle, bindings=(replace(bundle.bindings[0], template_id="unknown"), *bundle.bindings[1:]))):
        with pytest.raises(ValueError):
            bad.validate(partition, final=False)
    for indices in ((1, 1), (-1,), (True,), ()):
        with pytest.raises(ValueError):
            replace(bundle.bindings[0], session_indices=indices)


def test_exact_text_binding_no_paraphrase_and_dated_scope(finalization_inputs):
    config, _, _, bundle = finalization_inputs
    family = next(f for f in config.families if f.family_id == "public-fatigue")
    scenario = simulate_family(family, seed=1000, scenario_id="public")
    metadata, notes, corrections, used = bind_notes(scenario.log, config.metadata, bundle, family.family_id)
    assert len(notes) == len(used) == 4 and not corrections
    assert {n.text for n in notes} == {t.text for t in bundle.templates}
    assert {s.note for s in metadata.sets.values()} == {t.text for t in bundle.templates}
    assert all(n.at == scenario.log.sessions[b.session_indices[0]].at.date() for n, b in zip(notes, bundle.bindings))
    with pytest.raises(ValueError, match="missing session"):
        bind_notes(scenario.log, config.metadata, replace(bundle, bindings=(replace(bundle.bindings[0], session_indices=(999,)),)), family.family_id)


def test_strict_json_bundle_roundtrip_and_reject_unknown_fields(tmp_path, finalization_inputs):
    bundle = finalization_inputs[-1]
    data = {"templates": [vars(t) for t in bundle.templates],
            "bindings": [{**vars(b), "session_indices": list(b.session_indices)} for b in bundle.bindings]}
    path = tmp_path / "PUBLIC-SYNTHETIC-TEMPLATES.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_template_bundle(path) == bundle
    data["templates"][0]["made_up_approval"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_template_bundle(path)
