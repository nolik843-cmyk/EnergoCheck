from __future__ import annotations

import os

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Создаёт или обновляет идемпотентный демонстрационный набор данных."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--employee-password", default=None)
        parser.add_argument("--consumer-password", default=None)

    def handle(self, *args, **options) -> None:
        employee_password = options["employee_password"] or os.getenv("DEMO_EMPLOYEE_PASSWORD")
        consumer_password = options["consumer_password"] or os.getenv("DEMO_CONSUMER_PASSWORD")
        if not employee_password or not consumer_password:
            raise CommandError(
                "Укажите DEMO_EMPLOYEE_PASSWORD и DEMO_CONSUMER_PASSWORD "
                "или передайте --employee-password и --consumer-password."
            )
        os.environ["DEMO_EMPLOYEE_PASSWORD"] = employee_password
        os.environ["DEMO_CONSUMER_PASSWORD"] = consumer_password

        from fill_data import populate_demo_data

        populate_demo_data()
        self.stdout.write(self.style.SUCCESS("Демо-данные готовы."))
