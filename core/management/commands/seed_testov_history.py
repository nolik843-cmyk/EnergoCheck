"""Populate a reproducible, presentation-ready history for Сергей Тестович."""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import User
from billing.models import Invoice, Payment
from consumers.models import (
    ConsumptionAnomaly,
    Consumer,
    Contract,
    Meter,
    MeterReading,
    ReadingCorrection,
    SupplyObject,
)
from operations.models import ConnectionApplication, NetworkObject, Repair


class Command(BaseCommand):
    help = "Создаёт демонстрационную историю Сергея Тестовича до 17.12.2026."

    def handle(self, *args, **options):
        employee = User.objects.filter(username="employee_demo").first()
        if employee is None:
            employee = User.objects.create_user(
                username="employee_demo", role=User.Role.EMPLOYEE,
            )

        consumer, _ = Consumer.objects.update_or_create(
            account_number="A-9001",
            defaults={
                "full_name": "Сергей Тестов Тестович",
                "address": "ул. Энергетиков, 15",
                "contract_number": "K-9001",
                "tariff_rate": Decimal("6.2000"),
                "is_active": True,
            },
        )
        network, _ = NetworkObject.objects.get_or_create(
            name="Линия электроснабжения — ул. Энергетиков, 15",
            defaults={
                "address": consumer.address,
                "object_type": "Распределительная линия",
                "status": NetworkObject.Status.ACTIVE,
            },
        )
        supply, _ = SupplyObject.objects.get_or_create(
            consumer=consumer,
            address=consumer.address,
            defaults={
                "object_type": "Квартира",
                "area_m2": Decimal("54.20"),
                "residents_count": 2,
                "network_object": network,
            },
        )
        if supply.network_object_id != network.pk:
            supply.network_object = network
            supply.save(update_fields=["network_object"])

        contract, _ = Contract.objects.get_or_create(
            number="K-9001",
            defaults={
                "consumer": consumer,
                "supply_object": supply,
                "start_date": date(2026, 1, 1),
                "status": Contract.Status.ACTIVE,
            },
        )

        old_meter, _ = Meter.objects.get_or_create(
            serial_number="M-9000",
            defaults={
                "supply_object": supply,
                "model_name": "EnergoMeter 2020",
                "install_date": date(2025, 1, 15),
                "status": Meter.Status.REPLACED,
                "replacement_date": date(2026, 10, 1),
            },
        )
        new_meter, _ = Meter.objects.get_or_create(
            serial_number="M-9001",
            defaults={
                "supply_object": supply,
                "model_name": "EnergoMeter Demo",
                "install_date": date(2026, 10, 1),
                "status": Meter.Status.ACTIVE,
                "commissioning_reading": Decimal("1085.000"),
            },
        )
        old_meter.replaced_by = new_meter
        old_meter.replacement_date = date(2026, 10, 1)
        old_meter.status = Meter.Status.REPLACED
        old_meter.save(update_fields=["replaced_by", "replacement_date", "status"])

        self._reading(consumer, old_meter, date(2026, 8, 1), "1000.000")
        self._reading(consumer, old_meter, date(2026, 9, 1), "1042.000")
        self._reading(consumer, new_meter, date(2026, 10, 1), "1085.000")
        self._reading(consumer, new_meter, date(2026, 11, 1), "1126.000")
        december = self._reading(
            consumer, new_meter, date(2026, 12, 1), "1390.000",
            source=MeterReading.Source.PHOTO,
            recognized_value="1390.000",
            confidence="0.8225",
            segment_quality="0.9100",
            comment="Фотография проверена сотрудником; показание подтверждено.",
        )
        self._attach_existing_photo(december, "testov-1390")

        anomaly, _ = ConsumptionAnomaly.objects.update_or_create(
            consumer=consumer,
            meter=new_meter,
            period=date(2026, 12, 1),
            defaults={
                "reading": december,
                "anomaly_score": Decimal("0.67076"),
                "anomaly_type": "CONSUMPTION",
                "description": "Расход за период 264 кВт·ч примерно в 6,29 раза выше среднего недавнего расхода 42 кВт·ч.",
                "model_version": "isolation-forest-v1",
                "status": ConsumptionAnomaly.Status.CONFIRMED,
                "review_comment": "Показание и фотография проверены сотрудником. Аномалия подтверждена для контроля.",
                "investigation_result": ConsumptionAnomaly.InvestigationResult.EXPLAINED,
            },
        )
        anomaly.detected_at = timezone.make_aware(datetime(2026, 12, 2, 19, 52))
        anomaly.save(update_fields=["detected_at"])
        ReadingCorrection.objects.get_or_create(
            anomaly=anomaly,
            previous_value=Decimal("1390.000"),
            corrected_value=Decimal("1390.000"),
            defaults={
                "employee": employee,
                "reason": "OCR подтверждён по фотографии счётчика; исправление не потребовалось.",
                "ml_rechecked": True,
            },
        )

        invoice = Invoice.objects.filter(
            consumer=consumer, billing_period="2026-12",
        ).order_by("pk").first()
        if invoice is None:
            invoice = Invoice.objects.create(
                consumer=consumer,
                contract=contract,
                billing_period="2026-12",
                previous_reading=Decimal("1126.000"),
                current_reading=Decimal("1390.000"),
                consumption_kwh=Decimal("264.000"),
                tariff_rate=Decimal("6.2000"),
                tariff_name_snapshot="Демо-тариф 2026",
                price_per_kwh_snapshot=Decimal("6.2000"),
                total_amount=Decimal("1636.80"),
                status=Invoice.Status.PARTIALLY_PAID,
                due_date=date(2026, 12, 31),
            )
        else:
            invoice.contract = contract
            invoice.previous_reading = Decimal("1126.000")
            invoice.current_reading = Decimal("1390.000")
            invoice.consumption_kwh = Decimal("264.000")
            invoice.tariff_rate = Decimal("6.2000")
            invoice.tariff_name_snapshot = "Демо-тариф 2026"
            invoice.price_per_kwh_snapshot = Decimal("6.2000")
            invoice.total_amount = Decimal("1636.80")
            invoice.due_date = date(2026, 12, 31)
            invoice.status = Invoice.Status.PARTIALLY_PAID
            invoice.save()
        if not invoice.payments.filter(reference="TESTOV-2026-12").exists():
            Payment.objects.create(
                invoice=invoice,
                amount=Decimal("500.00"),
                payment_method=Payment.Method.DEMO,
                reference="TESTOV-2026-12",
                demo_reference="TESTOV-2026-12",
                created_by=employee,
            )

        repair, _ = Repair.objects.get_or_create(
            network_object=network,
            title="Плановая проверка вводного кабеля",
            defaults={
                "description": "Проверка соединений и состояния вводного кабеля по адресу потребления.",
                "planned_start": date(2026, 11, 10),
                "planned_end": date(2026, 11, 12),
                "priority": Repair.Priority.NORMAL,
                "status": Repair.Status.COMPLETED,
                "responsible": "Иванов Илья Сергеевич",
                "completed_at": timezone.make_aware(datetime(2026, 11, 12, 16, 0)),
            },
        )
        ConnectionApplication.objects.get_or_create(
            consumer=consumer,
            applicant_name=consumer.full_name,
            address=consumer.address,
            requested_power_kw=Decimal("15.00"),
            defaults={
                "estimated_cost": Decimal("45000.00"),
                "status": ConnectionApplication.Status.APPROVED,
                "notes": "Заявка на резервное технологическое присоединение объекта.",
                "decision_comment": "Техническая возможность подтверждена.",
                "technical_conditions": "Установить вводной автомат 25 А и выполнить проверку заземления.",
            },
        )

        self.stdout.write(self.style.SUCCESS(
            "История Сергея Тестовича подготовлена: показания, приборы, аномалия, счёт, платёж, ремонт и заявка."
        ))

    @staticmethod
    def _reading(consumer, meter, reading_date, value, *, source=MeterReading.Source.MANUAL,
                 recognized_value=None, confidence=None, segment_quality=None, comment=""):
        # A previous demo run may have left a rejected/pending duplicate for
        # the same date. Reuse an already confirmed row first; otherwise
        # updating the older row to CONFIRMED would violate the conditional
        # unique constraint.
        reading_value = Decimal(value)
        reading = consumer.meter_readings.filter(
            meter=meter,
            reading_date=reading_date,
            value=reading_value,
            status=MeterReading.Status.CONFIRMED,
        ).order_by("pk").first()
        if reading is None:
            reading = consumer.meter_readings.filter(
                meter=meter, reading_date=reading_date,
            ).exclude(status=MeterReading.Status.CONFIRMED).order_by("pk").first()
        defaults = {
            "value": reading_value, "source": source, "status": MeterReading.Status.CONFIRMED,
            "recognized_value": Decimal(recognized_value) if recognized_value else None,
            "recognition_confidence": Decimal(confidence) if confidence else None,
            "recognition_segment_quality": Decimal(segment_quality) if segment_quality else None,
            "review_comment": comment,
            "confirmed_at": timezone.make_aware(datetime.combine(reading_date, time(18, 0))),
        }
        if reading is None:
            return MeterReading.objects.create(consumer=consumer, meter=meter, reading_date=reading_date, **defaults)
        for field, field_value in defaults.items():
            setattr(reading, field, field_value)
        reading.save()
        return reading

    @staticmethod
    def _attach_existing_photo(reading, stem):
        if reading.photo:
            return
        media_root = Path(settings.MEDIA_ROOT)
        candidates = [p for p in media_root.rglob("*") if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
        if not candidates:
            return
        source = candidates[0]
        with source.open("rb") as handle:
            reading.photo.save(f"{stem}{source.suffix.lower()}", File(handle), save=True)
