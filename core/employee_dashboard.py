from dataclasses import dataclass


@dataclass(frozen=True)
class DashboardAction:
    route: str
    title: str
    preview: tuple[str, ...]
    open_label: str


CREATE_ACTIONS = (
    DashboardAction("consumer_create", "Новый потребитель", ("ФИО", "Лицевой счёт", "Адрес"), "Открыть форму"),
    DashboardAction("supply_object_create", "Новый объект", ("Потребитель", "Адрес", "Тип объекта"), "Открыть форму"),
    DashboardAction("contract_create", "Новый договор", ("Потребитель", "Объект потребления", "Номер договора"), "Открыть форму"),
    DashboardAction("meter_create", "Новый прибор учёта", ("Объект потребления", "Серийный номер", "Дата установки"), "Открыть форму"),
)

SECTION_ACTIONS = (
    DashboardAction("consumer_access_list", "Пользователи", ("Логины и лицевые счета", "Создание доступа", "Смена пароля"), "Открыть раздел"),
    DashboardAction("anomaly_list", "Аномалии", ("Сравнение расхода", "Показания и фото", "Решения по аномалиям"), "Открыть раздел"),
    DashboardAction("ocr_check", "Проверка OCR", ("Выбор прибора", "Загрузка фото", "Результат без сохранения показания"), "Открыть проверку"),
    DashboardAction("operations_dashboard", "Ремонты и подключения", ("Объекты сети", "Ремонтные работы", "Заявки на подключение"), "Открыть раздел"),
    DashboardAction("analytics_dashboard", "Аналитика и отчёты", ("Отчёт по потреблению", "Сбор платежей", "Энергобаланс"), "Открыть раздел"),
)
