"""Движок рекомендаций: одна рекомендация на пациента по приоритету правил.

Правила, пороги, стоп-факторы и тексты лежат в rules.yaml и templates/*.txt.
Движок ничего не знает о базе: на входе признаки и контекст, на выходе Recommendation или None.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from ilfa import config
from ilfa.domain.models import Recommendation
from ilfa.segmentation.rules import all_met, explain


@dataclass(frozen=True)
class Context:
    """Контекст пациента для стоп-факторов."""

    patient_id: int
    first_name: str
    consent: bool
    do_not_contact: bool
    days_since_contact: int | None   # None — контактов не было
    as_of: date


def load_template(name: str, templates_dir: Path | None = None) -> str:
    """Текст оффера из templates/*.txt."""
    return ((templates_dir or config.TEMPLATES_DIR) / name).read_text(encoding="utf-8").strip()


def render(template: str, first_name: str) -> str:
    """Подставляет {Имя}. Пустое имя — нейтральное обращение."""
    name = first_name.strip()
    name = (name[:1].upper() + name[1:]) if name else "Здравствуйте"
    return template.replace("{Имя}", name)


def pilot_group(patient_id: int, control_share: float, salt: str) -> str:
    """Стабильное случайное деление на test/control по хешу номера пациента."""
    bucket = int(hashlib.sha256(f"{salt}|{patient_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "control" if bucket < control_share else "test"


def choose(features: Mapping, ctx: Context, rules: Mapping | None = None) -> Recommendation | None:
    """Выбирает рекомендацию.

    Возвращает None, если сработал жёсткий стоп-фактор (отказ, недавний визит, недавний контакт)
    или ни одно правило не подошло. Нет согласия — рекомендация со статусом hold_no_consent.
    """
    cfg = (rules or config.load_rules())["recommendations"]
    labels = (rules or config.load_rules())["field_labels"]
    stop = cfg["stop_factors"]
    if ctx.do_not_contact:
        return None
    recency = features.get("recency_days")
    if recency is not None and recency < stop["min_days_since_visit"]:
        return None
    if ctx.days_since_contact is not None and ctx.days_since_contact < stop["min_days_between_contacts"]:
        return None

    for rule in sorted(cfg["rules"], key=lambda r: r["priority"]):
        if all_met(rule["when"], features):
            status = "new" if (ctx.consent or not stop["require_consent"]) else "hold_no_consent"
            return Recommendation(
                patient_id=ctx.patient_id, rule_code=rule["code"], priority=rule["priority"],
                due_date=ctx.as_of, message=render(load_template(rule["template"]), ctx.first_name),
                explanation=f"{rule['title']}: {explain(rule['when'], features, labels)}",
                status=status,
                pilot_group=pilot_group(ctx.patient_id, cfg["pilot"]["control_share"], cfg["pilot"]["salt"]),
            )
    return None
