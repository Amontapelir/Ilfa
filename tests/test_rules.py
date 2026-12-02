"""Сегменты и движок рекомендаций."""
from datetime import date
from decimal import Decimal

from ilfa import config
from ilfa.recommendations.engine import Context, choose, pilot_group, render
from ilfa.segmentation.rules import condition_met, evaluate_segments

RULES = config.load_rules()
AS_OF = date(2026, 9, 30)


def ctx(**over):
    base = {"patient_id": 1, "first_name": "имя", "consent": True, "do_not_contact": False,
            "days_since_contact": None, "as_of": AS_OF}
    return Context(**(base | over))


def codes(features):
    return {h.code for h in evaluate_segments(features, RULES["segments"], RULES["field_labels"])}


def test_none_value_never_matches_comparison():
    assert not condition_met({"field": "age_years", "op": ">=", "value": 60}, {"age_years": None})
    assert condition_met({"field": "age_years", "op": "null"}, {"age_years": None})


def test_segments_from_thresholds():
    assert "one_visit_lost" in codes({"visit_days": 1, "recency_days": 181})
    assert "one_visit_lost" not in codes({"visit_days": 1, "recency_days": 180})  # порог строгий
    assert "vip_regular" in codes({"monetary_pct": Decimal("0.9"), "visit_days": 3})
    assert "vip_regular" not in codes({"monetary_pct": 0.9, "visit_days": 2})
    assert "senior" not in codes({"age_years": None}) and "senior" in codes({"age_years": 61})
    assert "young_mother" not in codes({"is_young_mother": False})


def test_hit_explains_why():
    hit = evaluate_segments({"visit_days": 1, "recency_days": 200}, RULES["segments"], RULES["field_labels"])[0]
    assert "200" in hit.reason and "180" in hit.reason


def test_threshold_change_in_rules_changes_result():
    custom = {"s": {"title": "t", "when": [{"field": "recency_days", "op": ">", "value": 300}]}}
    assert not evaluate_segments({"recency_days": 200}, custom, {})
    custom["s"]["when"][0]["value"] = 100
    assert evaluate_segments({"recency_days": 200}, custom, {})


def test_priority_unfinished_beats_lapsed():
    f = {"in_unfinished": True, "recency_days": 400}
    assert choose(f, ctx()).rule_code == "unfinished_treatment"


def test_only_one_recommendation_and_rendered_name():
    f = {"in_post_implant": True, "implant_age_days": 400, "hygiene_after_implant": False, "recency_days": 400}
    rec = choose(f, ctx())
    assert rec.rule_code == "post_implant_hygiene" and rec.message.startswith("Имя,") and "{" not in rec.message
    assert rec.explanation


def test_implant_rule_waits_for_term_and_stops_after_hygiene():
    base = {"in_post_implant": True, "recency_days": 100}
    assert choose({**base, "implant_age_days": 100, "hygiene_after_implant": False}, ctx()) is None
    assert choose({**base, "implant_age_days": 400, "hygiene_after_implant": True}, ctx()) is None


def test_stop_factors():
    f = {"in_unfinished": True, "recency_days": 300}
    assert choose(f, ctx(do_not_contact=True)) is None
    assert choose(f, ctx(days_since_contact=10)) is None
    assert choose(f, ctx(days_since_contact=61)) is not None
    assert choose({**f, "recency_days": 5}, ctx()) is None  # недавно был
    assert choose(f, ctx(consent=False)).status == "hold_no_consent"


def test_no_match_returns_none():
    assert choose({"recency_days": 100}, ctx()) is None


def test_pilot_group_is_stable_and_roughly_even():
    groups = [pilot_group(i, 0.5, "s") for i in range(1000)]
    assert groups == [pilot_group(i, 0.5, "s") for i in range(1000)]
    assert 400 < groups.count("control") < 600


def test_render_without_name():
    assert render("{Имя}, добрый день", "") == "Здравствуйте, добрый день"
