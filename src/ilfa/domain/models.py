"""Модели предметной области."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class ServiceLine(BaseModel):
    """Строка услуги в карточке визита."""

    line_no: int
    service_name: str
    doctor: str
    qty: Decimal
    price: Decimal
    amount: Decimal

    @property
    def list_amount(self) -> Decimal:
        """Сумма по прайсу: количество × цена."""
        return self.qty * self.price

    @property
    def discount(self) -> Decimal:
        """Скидка по строке; отрицательная, если «Сумма» выше прайса."""
        return self.list_amount - self.amount


class Visit(BaseModel):
    """Карточка визита. Текст комментария не хранится, только признак упоминания плана."""

    visit_id: int
    patient_key: str
    last_name: str
    first_name: str
    gender: str | None = None
    visit_date: date
    plan_mentioned: bool = False
    source_file: str
    file_hash: str
    lines: list[ServiceLine] = Field(default_factory=list)

    @property
    def has_services(self) -> bool:
        return bool(self.lines)


class Patient(BaseModel):
    """Пациент. Согласие по умолчанию не дано: неизвестное не считаем согласием."""

    patient_id: int
    name_key: str
    last_name: str
    first_name: str
    gender: str | None = None
    birth_date: date | None = None
    is_young_mother: bool = False
    consent_marketing: bool = False
    do_not_contact: bool = False


class Recommendation(BaseModel):
    """Одна рекомендация пациенту: повод, текст и объяснение «почему»."""

    patient_id: int
    rule_code: str
    priority: int
    due_date: date
    message: str
    explanation: str
    status: str = "new"
    pilot_group: str = "test"
