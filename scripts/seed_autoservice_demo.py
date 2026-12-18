from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any, NoReturn, Self

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORE_URL = "http://127.0.0.1:8000"
SEED_KEY_PREFIX = "seed-autoservice"
DEMO_MANAGER_EMAIL = "manager@autoservice.local"
DEMO_MASTER_EMAIL = "master@autoservice.local"
DEMO_SENIOR_MASTER_EMAIL = "senior.master@autoservice.local"
PIPELINE_NAME = "Ремонт"
PIPELINE_STAGES: tuple[tuple[str, str, int], ...] = (
    ("Заявка", "open", 10),
    ("Диагностика", "open", 25),
    ("Согласование", "open", 50),
    ("В работе", "open", 70),
    ("Готово", "open", 90),
    ("Выдано", "won", 100),
    ("Отказ", "lost", 0),
)
PIPELINE_TRANSITIONS: tuple[tuple[str, str], ...] = (
    ("Заявка", "Диагностика"),
    ("Диагностика", "Согласование"),
    ("Диагностика", "Отказ"),
    ("Согласование", "В работе"),
    ("Согласование", "Отказ"),
    ("В работе", "Готово"),
    ("В работе", "Отказ"),
    ("Готово", "Выдано"),
    ("Готово", "Отказ"),
)

CLIENT_ROWS: tuple[tuple[str, str, str, str, str], ...] = (
    ("Иван Петров", "+79990010101", "ivan.petrov@example.ru", "site", "Постоянный клиент, плановое ТО"),
    ("Сергей Смирнов", "+79990010102", "sergey.smirnov@example.ru", "referral", "Рекомендация от таксопарка"),
    ("Алексей Кузнецов", "+79990010103", "alexey.kuznetsov@example.ru", "phone", "Владелец двух автомобилей"),
    ("Мария Соколова", "+79990010104", "maria.sokolova@example.ru", "site", "Просит напоминать о ТО"),
    ("Дмитрий Попов", "+79990010105", "dmitry.popov@example.ru", "drive", "Участник пробной поездки"),
    ("Анна Морозова", "+79990010106", "anna.morozova@example.ru", "referral", "Семейный автомобиль"),
    ("Павел Волков", "+79990010107", "pavel.volkov@example.ru", "taxi", "Водитель такси, частые замены масла"),
    ("Елена Лебедева", "+79990010108", "elena.lebedeva@example.ru", "site", "Корпоративный клиент"),
    ("Михаил Новиков", "+79990010109", "mikhail.novikov@example.ru", "phone", "Постоянный клиент"),
    ("Ольга Козлова", "+79990010110", "olga.kozlova@example.ru", "site", "Рекомендовала сервис коллегам"),
    ("Андрей Егоров", "+79990010111", "andrey.egorov@example.ru", "drive", "Нужен ремонт подвески"),
    ("Наталья Павлова", "+79990010112", "natalia.pavlova@example.ru", "referral", "Владелец кроссовера"),
    ("Роман Семёнов", "+79990010113", "roman.semenov@example.ru", "taxi", "Таксопарк «Восток»"),
    ("Татьяна Голубева", "+79990010114", "tatiana.golubeva@example.ru", "site", "Плановое обслуживание"),
    ("Виктор Виноградов", "+79990010115", "viktor.vinogradov@example.ru", "phone", "Ремонт двигателя"),
    ("Ирина Богданова", "+79990010116", "irina.bogdanova@example.ru", "site", "Покупка запчастей"),
    ("Максим Воробьёв", "+79990010117", "maxim.vorobiev@example.ru", "drive", "Обратился после диагностики"),
    ("Юлия Фёдорова", "+79990010118", "yulia.fedorova@example.ru", "referral", "Клиент по рекомендации"),
    ("Олег Михайлов", "+79990010119", "oleg.mikhailov@example.ru", "taxi", "Автопарк «Север»"),
    ("Светлана Белова", "+79990010120", "svetlana.belova@example.ru", "site", "Замена тормозных колодок"),
    ("Кирилл Тарасов", "+79990010121", "kirill.tarasov@example.ru", "phone", "Постоянный клиент, два авто"),
    ("Екатерина Комарова", "+79990010122", "ekaterina.komarova@example.ru", "site", "Первичный визит"),
    ("Артём Орлов", "+79990010123", "artem.orlov@example.ru", "drive", "Доставка, срочный ремонт"),
    ("Людмила Киселёва", "+79990010124", "lyudmila.kiseleva@example.ru", "referral", "Рекомендация от знакомых"),
    ("Владимир Макаров", "+79990010125", "vladimir.makarov@example.ru", "taxi", "Таксопарк «Запад»"),
)

CAR_MODELS: tuple[tuple[str, str, int], ...] = (
    ("Lada", "Vesta", 2021),
    ("Lada", "Granta", 2020),
    ("Lada", "Largus", 2019),
    ("Kia", "Rio", 2019),
    ("Kia", "Rio", 2021),
    ("Kia", "Sportage", 2022),
    ("Hyundai", "Solaris", 2020),
    ("Hyundai", "Creta", 2022),
    ("Hyundai", "Tucson", 2021),
    ("Toyota", "Camry", 2020),
    ("Toyota", "RAV4", 2021),
    ("Toyota", "Corolla", 2019),
    ("Volkswagen", "Polo", 2018),
    ("Volkswagen", "Tiguan", 2021),
    ("Skoda", "Octavia", 2020),
    ("Skoda", "Rapid", 2019),
    ("Renault", "Logan", 2017),
    ("Renault", "Duster", 2020),
    ("Nissan", "Qashqai", 2019),
    ("Nissan", "Almera", 2016),
    ("Ford", "Focus", 2018),
    ("Ford", "Kuga", 2020),
    ("Mazda", "6", 2019),
    ("Mazda", "CX-5", 2021),
    ("BMW", "3 Series", 2020),
    ("BMW", "X5", 2019),
    ("Mercedes-Benz", "E-Class", 2021),
    ("Mercedes-Benz", "Sprinter", 2020),
    ("Volkswagen", "Transporter", 2019),
    ("GAZ", "Gazelle Next", 2021),
    ("Kia", "K5", 2021),
    ("Hyundai", "Staria", 2022),
    ("Toyota", "Land Cruiser", 2018),
    ("Lada", "Niva Legend", 2022),
    ("Renault", "Kaptur", 2020),
)
VIN_PREFIXES: dict[str, str] = {
    "Lada": "XTA210990",
    "Kia": "KNADN512L",
    "Hyundai": "XW8ZZZ61Z",
    "Toyota": "JTMBFREV0",
    "Volkswagen": "WVWZZZ1KZ",
    "Skoda": "TMBJJ7NE0",
    "Renault": "X7LHSRDJN",
    "Nissan": "Z8T31D5H0",
    "Ford": "X9FDXXEEB",
    "Mazda": "JMZBL1234",
    "BMW": "WBA8E1100",
    "Mercedes-Benz": "WDD213042",
    "GAZ": "X96330200",
}
PLATE_LETTERS = "АВЕКМНОРСТУХ"
PLATE_REGIONS = ("77", "50", "99", "97", "199", "777", "177", "150")

SERVICE_ROWS: tuple[tuple[str, str, int, float], ...] = (
    ("Замена моторного масла", "to", 120000, 0.4),
    ("Замена масляного фильтра", "to", 50000, 0.2),
    ("Замена воздушного фильтра", "to", 60000, 0.2),
    ("Замена салонного фильтра", "to", 80000, 0.3),
    ("Компьютерная диагностика", "to", 150000, 1.0),
    ("Диагностика ходовой части", "chassis", 140000, 0.8),
    ("Замена тормозных колодок передних", "brakes", 180000, 1.0),
    ("Замена тормозных колодок задних", "brakes", 160000, 0.9),
    ("Замена тормозной жидкости", "brakes", 120000, 0.7),
    ("Замена ремня ГРМ", "engine", 450000, 3.5),
    ("Замена свечей зажигания", "engine", 140000, 0.9),
    ("Замена антифриза", "engine", 130000, 0.8),
    ("Замена аккумулятора", "electrics", 90000, 0.4),
    ("Ремонт генератора", "electrics", 380000, 2.5),
    ("Ремонт стартера", "electrics", 320000, 2.0),
    ("Замена сцепления", "chassis", 650000, 4.5),
    ("Замена амортизаторов передних", "chassis", 420000, 2.8),
    ("Замена глушителя", "body", 280000, 2.0),
    ("Заправка кондиционера", "climate", 190000, 1.0),
    ("Развал-схождение", "chassis", 180000, 1.2),
)

PART_ROWS: tuple[tuple[str, str, str, int, int, int], ...] = (
    ("FLT-OIL-001", "Фильтр масляный", "MANN-FILTER", 35000, 65000, 42),
    ("FLT-AIR-002", "Фильтр воздушный", "MANN-FILTER", 48000, 89000, 35),
    ("FLT-CAB-003", "Фильтр салонный", "BOSCH", 52000, 99000, 28),
    ("FLT-FUEL-004", "Фильтр топливный", "BOSCH", 61000, 115000, 18),
    ("OIL-5W30-4L", "Масло моторное 5W-30, 4 л", "SHELL", 210000, 349000, 30),
    ("OIL-5W40-4L", "Масло моторное 5W-40, 4 л", "CASTROL", 200000, 329000, 24),
    ("OIL-0W20-4L", "Масло моторное 0W-20, 4 л", "TOTAL", 230000, 379000, 16),
    ("SPARK-NGK-01", "Свеча зажигания", "NGK", 45000, 85000, 60),
    ("PAD-FR-BREMBO", "Колодки тормозные передние", "BREMBO", 280000, 449000, 14),
    ("PAD-RR-BREMBO", "Колодки тормозные задние", "BREMBO", 240000, 399000, 12),
    ("DISC-FR-TRW", "Диск тормозной передний", "TRW", 420000, 699000, 8),
    ("BELT-GATES-01", "Ремень ГРМ", "GATES", 380000, 620000, 10),
    ("PUMP-GATES-01", "Насос водяной", "GATES", 450000, 740000, 7),
    ("ANTIFREEZE-5L", "Антифриз G12, 5 л", "FELIX", 85000, 159000, 20),
    ("COOLANT-5L", "Охлаждающая жидкость, 5 л", "COOLSTREAM", 75000, 139000, 18),
    ("BATTERY-60", "Аккумулятор 60 Ач", "VARTA", 650000, 1090000, 6),
    ("BATTERY-75", "Аккумулятор 75 Ач", "BOSCH", 780000, 1290000, 5),
    ("CLUTCH-SACHS", "Сцепление в сборе", "SACHS", 1250000, 1890000, 4),
    ("SHOCK-FR-LEM", "Амортизатор передний", "LEMFORDER", 520000, 850000, 12),
    ("SHOCK-RR-LEM", "Амортизатор задний", "LEMFORDER", 470000, 790000, 10),
    ("MUFFLER-01", "Глушитель основной", "BOSAL", 690000, 1050000, 3),
    ("ALTERNATOR-01", "Генератор", "DENSO", 1450000, 2190000, 2),
    ("STARTER-01", "Стартер", "BOSCH", 1180000, 1790000, 3),
    ("TIMING-KIT-01", "Комплект ГРМ", "INA", 890000, 1390000, 6),
    ("WIPER-SET", "Щётки стеклоочистителя", "BOSCH", 110000, 199000, 22),
    ("BULB-H7", "Лампа головного света H7", "OSRAM", 25000, 55000, 50),
    ("BULB-H4", "Лампа головного света H4", "PHILIPS", 28000, 59000, 40),
    ("REFRIG-134", "Хладагент R134a, 1 кг", "HONEYWELL", 95000, 169000, 15),
    ("GASKET-KIT", "Прокладки двигателя, комплект", "ELRING", 310000, 520000, 9),
    ("PUMP-FUEL", "Насос топливный", "BOSCH", 560000, 890000, 5),
)

ORDER_REASONS = (
    "Плановое техническое обслуживание",
    "Замена масла и фильтров",
    "Диагностика двигателя",
    "Стук в передней подвеске",
    "Замена тормозных колодок",
    "Не запускается двигатель",
    "Замена ремня ГРМ",
    "Обслуживание тормозной системы",
    "Замена сцепления",
    "Подготовка к дальней поездке",
)
ORDER_MASTERS = ("Соколов И.П.", "Морозов А.В.", "Лебедев С.Н.")
ORDER_STATUSES = (
    "new",
    "diagnostics",
    "waiting_parts",
    "in_progress",
    "ready",
    "issued",
    "canceled",
)

COMPANY_ROWS: tuple[tuple[str, str, str, str, str, tuple[str, ...]], ...] = (
    (
        "ООО «Городское такси»",
        "gorodskoe-taxi.ru",
        "dispatch@gorodskoe-taxi.ru",
        "+74951010101",
        "Таксопарк из 120 автомобилей, ежедневные смены",
        ("такси", "автопарк"),
    ),
    (
        "ООО «Северный таксопарк»",
        "severny-taxi.ru",
        "info@severny-taxi.ru",
        "+74951010102",
        "Таксопарк на севере города, 60 машин",
        ("такси", "автопарк"),
    ),
    (
        "ООО «Курьер-Сервис»",
        "courier-service.ru",
        "logistics@courier-service.ru",
        "+74951010103",
        "Курьерская доставка по городу и области",
        ("доставка",),
    ),
    (
        "ООО «Экспресс Доставка»",
        "express-dostavka.ru",
        "dispatch@express-dostavka.ru",
        "+74951010104",
        "Срочная доставка документов и посылок",
        ("доставка",),
    ),
    (
        "ООО «Транслогистика»",
        "translogistika.ru",
        "office@translogistika.ru",
        "+74951010105",
        "Грузовые перевозки и аренда фургонов",
        ("логистика",),
    ),
    (
        "ООО «Автопарк Строитель»",
        "avtopark-stroitel.ru",
        "garage@avtopark-stroitel.ru",
        "+74951010106",
        "Служебный транспорт строительной компании",
        ("автопарк", "строительство"),
    ),
    (
        "ООО «Медтранс»",
        "medtrans.ru",
        "transport@medtrans.ru",
        "+74951010107",
        "Перевозка медицинского оборудования",
        ("логистика", "медицина"),
    ),
    (
        "ООО «Дальнобой-Транс»",
        "dalnoboy-trans.ru",
        "dispatch@dalnoboy-trans.ru",
        "+74951010108",
        "Магистральные грузоперевозки",
        ("логистика",),
    ),
    (
        "ООО «Служба доставки Фреш»",
        "fresh-delivery.ru",
        "info@fresh-delivery.ru",
        "+74951010109",
        "Доставка продуктов и готовых обедов",
        ("доставка",),
    ),
    (
        "ООО «Пассажиртранс»",
        "passazhirtrans.ru",
        "office@passazhirtrans.ru",
        "+74951010110",
        "Пассажирские перевозки и корпоративные смены",
        ("автобусы", "автопарк"),
    ),
)

CONTACT_ROWS: tuple[tuple[str, str, str, str, int], ...] = (
    ("Александр", "Иванов", "aleksandr.ivanov", "Директор", 0),
    ("Дмитрий", "Петров", "dmitry.petrov", "Диспетчер", 0),
    ("Сергей", "Сидоров", "sergey.sidorov", "Водитель", 0),
    ("Андрей", "Смирнов", "andrey.smirnov", "Водитель", 0),
    ("Алексей", "Кузнецов", "alexey.kuznetsov", "Директор", 1),
    ("Иван", "Попов", "ivan.popov", "Механик", 1),
    ("Максим", "Васильев", "maxim.vasiliev", "Водитель", 1),
    ("Михаил", "Соколов", "mikhail.sokolov", "Директор", 2),
    ("Николай", "Михайлов", "nikolay.mikhailov", "Логист", 2),
    ("Павел", "Новиков", "pavel.novikov", "Курьер", 2),
    ("Роман", "Фёдоров", "roman.fedorov", "Директор", 3),
    ("Виктор", "Морозов", "viktor.morozov", "Диспетчер", 3),
    ("Егор", "Волков", "egor.volkov", "Водитель", 3),
    ("Кирилл", "Алексеев", "kirill.alekseev", "Директор", 4),
    ("Артём", "Лебедев", "artem.lebedev", "Логист", 4),
    ("Олег", "Семёнов", "oleg.semenov", "Водитель", 4),
    ("Владимир", "Егоров", "vladimir.egorov", "Директор", 5),
    ("Денис", "Павлов", "denis.pavlov", "Механик", 5),
    ("Антон", "Козлов", "anton.kozlov", "Водитель", 5),
    ("Игорь", "Степанов", "igor.stepanov", "Директор", 6),
    ("Елена", "Николаева", "elena.nikolaeva", "Диспетчер", 6),
    ("Ольга", "Орлова", "olga.orlova", "Директор", 7),
    ("Мария", "Андреева", "maria.andreeva", "Логист", 7),
    ("Наталья", "Макарова", "natalia.makarova", "Директор", 8),
    ("Татьяна", "Никитина", "tatiana.nikitina", "Диспетчер", 8),
    ("Ирина", "Захарова", "irina.zakharova", "Директор", 9),
    ("Анна", "Белова", "anna.belova", "Бухгалтер", 9),
)

DEAL_ROWS: tuple[tuple[str, int, str, int, str | None], ...] = (
    ("Плановое ТО автопарка «Городское такси»", 0, "Заявка", 1250000, None),
    ("Замена масла в двух Kia Rio", 4, "Заявка", 480000, None),
    ("Диагностика кондиционера в курьерском авто", 7, "Заявка", 300000, None),
    ("Ремонт подвески Hyundai Solaris", 2, "Диагностика", 850000, None),
    ("Стук в двигателе Lada Vesta", 13, "Диагностика", 4200000, None),
    ("Проверка тормозной системы Sprinter", 16, "Диагностика", 1500000, None),
    ("Замена сцепления на Kia Sportage", 5, "Согласование", 6800000, None),
    ("Капитальный ремонт двигателя Toyota Camry", 17, "Согласование", 17800000, None),
    ("Замена ремня ГРМ Skoda Octavia", 8, "В работе", 3900000, None),
    ("Ремонт генератора GAZ Gazelle Next", 19, "В работе", 2450000, None),
    ("Замена амортизаторов Nissan Qashqai", 23, "В работе", 5100000, None),
    ("Замена тормозных колодок Kia Rio", 4, "Готово", 780000, None),
    ("Плановое ТО Mazda CX-5", 24, "Готово", 1320000, None),
    ("Ремонт стартера Ford Focus", 10, "Выдано", 2300000, None),
    ("Замена масла и фильтров таксопарка", 0, "Выдано", 6400000, None),
    ("Замена аккумулятора Hyundai Creta", 26, "Выдано", 950000, None),
    ("Ремонт кузова после ДТП", 7, "Отказ", 14500000, "Клиент выбрал другой сервис"),
    ("Замена двигателя Toyota RAV4", 25, "Отказ", 18000000, "Клиент отказался от ремонта"),
)

TASK_ROWS: tuple[tuple[str, str, int, str, str, str], ...] = (
    (
        "Согласовать замену сцепления с клиентом",
        "Уточнить сроки поставки комплекта сцепления и подтвердить смету.",
        6,
        DEMO_MANAGER_EMAIL,
        "high",
        "overdue_2d",
    ),
    (
        "Заказать запчасти для капитального ремонта",
        "Сформировать заказ на прокладки, поршневую группу и расходники.",
        7,
        DEMO_MASTER_EMAIL,
        "high",
        "overdue_1d",
    ),
    (
        "Проверить поступление тормозных колодок",
        "Сверить накладную с заказом и отметить нехватку.",
        11,
        DEMO_SENIOR_MASTER_EMAIL,
        "normal",
        "overdue_6h",
    ),
    (
        "Позвонить клиенту после диагностики",
        "Рассказать о результатах диагностики подвески и предложить ремонт.",
        3,
        DEMO_MANAGER_EMAIL,
        "normal",
        "today",
    ),
    (
        "Подготовить смету по ремонту двигателя",
        "Проверить нормо-часы и стоимость запчастей перед согласованием.",
        4,
        DEMO_MANAGER_EMAIL,
        "high",
        "today",
    ),
    (
        "Проверить готовность автомобиля к выдаче",
        "Провести контрольный заезд и проверить отсутствие ошибок.",
        11,
        DEMO_MASTER_EMAIL,
        "normal",
        "today",
    ),
    (
        "Напомнить клиенту о плановом ТО",
        "Связаться с диспетчером таксопарка и согласовать дату.",
        1,
        DEMO_MANAGER_EMAIL,
        "low",
        "tomorrow",
    ),
    (
        "Принять запчасти по заказу",
        "Проверить комплектность и оприходовать поставку на склад.",
        9,
        DEMO_SENIOR_MASTER_EMAIL,
        "normal",
        "tomorrow",
    ),
    (
        "Отправить клиенту закрывающие документы",
        "Подготовить акт выполненных работ и счёт для автопарка.",
        14,
        DEMO_MANAGER_EMAIL,
        "normal",
        "tomorrow",
    ),
)

ACTIVITY_ROWS: tuple[tuple[int, str, str, str, str, int], ...] = (
    (
        0,
        "call",
        "Звонок диспетчеру таксопарка",
        "Согласовали список машин и время заезда на плановое ТО.",
        "Менеджер сервиса",
        3,
    ),
    (
        3,
        "note",
        "Заметка по диагностике",
        "Обнаружен люфт передних амортизаторов, клиент просил уточнить стоимость.",
        "Мастер смены",
        2,
    ),
    (
        6,
        "meeting",
        "Встреча с клиентом",
        "Обсудили замену сцепления и сроки поставки комплекта.",
        "Менеджер сервиса",
        4,
    ),
    (
        8,
        "call",
        "Согласование работ по ГРМ",
        "Клиент подтвердил замену ремня и роликов по согласованной смете.",
        "Менеджер сервиса",
        2,
    ),
    (
        13,
        "email",
        "Отправка закрывающих документов",
        "Направили акт выполненных работ и счёт на почту автопарка.",
        "Менеджер сервиса",
        1,
    ),
    (
        16,
        "call",
        "Обсуждение сметы после ДТП",
        "Клиент сообщил, что ремонт будет делать у официального дилера.",
        "Менеджер сервиса",
        5,
    ),
)
COMMENT_ROWS: tuple[tuple[int, str, str, int], ...] = (
    (0, "Клиент подтвердил список машин, ждём согласования графика.", "Менеджер сервиса", 3),
    (0, "Диспетчер просил начать с двух Kia Rio.", "Менеджер сервиса", 2),
    (3, "Уточнить наличие амортизаторов на складе.", "Мастер смены", 2),
    (6, "Смета согласована, комплект сцепления в пути.", "Менеджер сервиса", 3),
    (8, "Заказ запчастей подтверждён поставщиком.", "Мастер смены", 2),
    (13, "Автомобиль выдан, замечаний нет.", "Менеджер сервиса", 1),
    (14, "Счёт оплачен автопарком.", "Менеджер сервиса", 1),
    (16, "Клиент выбрал другой сервис из-за сроков ремонта.", "Менеджер сервиса", 4),
)


class ApiError(RuntimeError):
    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class Api:
    def __init__(self, base_url: str) -> None:
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=60.0)
        self.token: str | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        expected: tuple[int, ...] = (200,),
        json_body: Any = None,
        params: Any = None,
        idempotency_key: str | None = None,
    ) -> Any:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        response = self.client.request(method, path, json=json_body, params=params, headers=headers)
        if response.status_code not in expected:
            code = "HTTP_ERROR"
            message = response.text[:500]
            details: Any = None
            try:
                payload = response.json()
            except ValueError:
                payload = None
            error = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(error, dict):
                code = str(error.get("code", code))
                message = str(error.get("message", message))
                details = error.get("details")
            raise ApiError(
                f"{method} {path}: HTTP {response.status_code} {code}: {message}; "
                f"details={json.dumps(details, ensure_ascii=False)}",
                status_code=response.status_code,
            )
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def get(self, path: str, *, params: Any = None, expected: tuple[int, ...] = (200,)) -> Any:
        return self.request("GET", path, expected=expected, params=params)

    def post(
        self,
        path: str,
        *,
        json_body: Any = None,
        expected: tuple[int, ...] = (201,),
        idempotency_key: str | None = None,
    ) -> Any:
        return self.request(
            "POST",
            path,
            expected=expected,
            json_body=json_body,
            idempotency_key=idempotency_key,
        )

    def patch(self, path: str, *, json_body: Any = None, expected: tuple[int, ...] = (200,)) -> Any:
        return self.request("PATCH", path, expected=expected, json_body=json_body)

    def put(self, path: str, *, json_body: Any = None, expected: tuple[int, ...] = (200,)) -> Any:
        return self.request("PUT", path, expected=expected, json_body=json_body)


def fail(message: str) -> NoReturn:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def load_env() -> dict[str, str]:
    values = {key: value for key, value in os.environ.items()}
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        cleaned_key = key.strip()
        cleaned_value = value.strip().strip('"').strip("'")
        values.setdefault(cleaned_key, cleaned_value)
    return values


def login(api: Api, email: str, password: str) -> None:
    response = api.post("/api/auth/login", json_body={"email": email, "password": password}, expected=(200,))
    token = response.get("access_token")
    if not isinstance(token, str) or not token:
        fail("В ответе входа нет access_token")
    api.token = token


def try_login(api: Api, email: str, password: str | None) -> bool:
    if not password:
        return False
    try:
        login(api, email, password)
    except ApiError:
        return False
    return True


def password_matches(base_url: str, email: str, password: str) -> bool:
    with Api(base_url) as api:
        return try_login(api, email, password)


def reset_user_password(api: Api, user_id: int, password: str) -> None:
    payload = api.post(f"/api/users/{user_id}/reset-password", expected=(200,))
    token = payload.get("token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        fail(f"Не выдан токен сброса пароля пользователю {user_id}")
    api.post(
        "/api/auth/password/reset",
        json_body={"token": token, "new_password": password},
        expected=(200,),
    )


def fetch_all(api: Api, path: str, *, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        query = dict(params or {})
        query["limit"] = 200
        if cursor:
            query["cursor"] = cursor
        page = api.get(path, params=query)
        items.extend(page.get("items") or [])
        cursor = page.get("next_cursor")
        if not cursor:
            return items


def field_spec(
    key: str,
    label: str,
    field_type: str,
    *,
    required: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    spec: dict[str, Any] = {"key": key, "label": label, "type": field_type}
    if required:
        spec["required"] = True
    if config:
        spec["config"] = config
    return spec


def status_config(options: tuple[tuple[str, str, str], ...]) -> dict[str, Any]:
    return {
        "options": [
            {"value": value, "label": label, "color": color}
            for value, label, color in options
        ],
    }


def clients_fields() -> list[dict[str, Any]]:
    return [
        field_spec("name", "ФИО", "text", required=True, config={"max_length": 200}),
        field_spec("phone", "Телефон", "phone", required=True, config={"unique": True}),
        field_spec("email", "Email", "text", config={"max_length": 200}),
        field_spec(
            "source",
            "Источник",
            "status",
            config=status_config(
                (
                    ("site", "Сайт", "blue"),
                    ("referral", "Рекомендация", "green"),
                    ("phone", "Звонок", "purple"),
                    ("drive", "Пробная поездка", "amber"),
                    ("taxi", "Таксопарк", "lime"),
                ),
            ),
        ),
        field_spec("note", "Примечание", "text", config={"multiline": True, "max_length": 1000}),
    ]


def client_rollup_fields() -> list[dict[str, Any]]:
    return [
        field_spec(
            "cars_count",
            "Автомобилей",
            "rollup",
            config={"function": "count", "reverse": "client", "target": "cars"},
        ),
        field_spec(
            "orders_count",
            "Заказ-нарядов",
            "rollup",
            config={"function": "count", "reverse": "client", "target": "work-orders"},
        ),
        field_spec(
            "orders_total",
            "Сумма заказ-нарядов, коп.",
            "rollup",
            config={
                "function": "sum",
                "field": "total",
                "reverse": "client",
                "target": "work-orders",
            },
        ),
    ]


def cars_fields() -> list[dict[str, Any]]:
    return [
        field_spec(
            "client",
            "Клиент",
            "ref",
            required=True,
            config={"target": "clients", "on_delete": "restrict"},
        ),
        field_spec("brand", "Марка", "text", required=True, config={"max_length": 100}),
        field_spec("model", "Модель", "text", required=True, config={"max_length": 100}),
        field_spec("year", "Год выпуска", "number", config={"integer": True, "min": 1990, "max": 2030}),
        field_spec("plate", "Госномер", "text", config={"unique": True, "max_length": 20}),
        field_spec("vin", "VIN", "text", required=True, config={"unique": True, "max_length": 17}),
        field_spec("mileage", "Пробег, км", "number", config={"integer": True, "min": 0}),
        field_spec("owner_name", "Владелец", "lookup", config={"ref": "client", "field": "name"}),
    ]


def services_fields() -> list[dict[str, Any]]:
    return [
        field_spec("name", "Название", "text", required=True, config={"unique": True, "max_length": 200}),
        field_spec(
            "category",
            "Категория",
            "status",
            required=True,
            config=status_config(
                (
                    ("to", "ТО", "blue"),
                    ("engine", "Двигатель", "red"),
                    ("chassis", "Ходовая", "purple"),
                    ("brakes", "Тормоза", "amber"),
                    ("electrics", "Электрика", "lime"),
                    ("body", "Кузов", "gray"),
                    ("climate", "Климат", "green"),
                ),
            ),
        ),
        field_spec("price", "Цена, коп.", "number", required=True, config={"integer": True, "min": 0}),
        field_spec("norm_hours", "Норма-часов", "number", config={"min": 0}),
    ]


def parts_fields() -> list[dict[str, Any]]:
    return [
        field_spec("article", "Артикул", "text", required=True, config={"unique": True, "max_length": 64}),
        field_spec("name", "Название", "text", required=True, config={"max_length": 200}),
        field_spec("manufacturer", "Производитель", "text", config={"max_length": 120}),
        field_spec("purchase_price", "Цена закупки, коп.", "number", config={"integer": True, "min": 0}),
        field_spec("sale_price", "Цена продажи, коп.", "number", config={"integer": True, "min": 0}),
        field_spec("stock", "Остаток, шт.", "number", config={"integer": True, "min": 0}),
    ]


def work_orders_fields() -> list[dict[str, Any]]:
    return [
        field_spec("number", "Номер", "text", required=True, config={"unique": True, "max_length": 64}),
        field_spec(
            "client",
            "Клиент",
            "ref",
            required=True,
            config={"target": "clients", "on_delete": "restrict"},
        ),
        field_spec(
            "car",
            "Автомобиль",
            "ref",
            required=True,
            config={"target": "cars", "on_delete": "restrict"},
        ),
        field_spec("owner_name", "Владелец", "lookup", config={"ref": "client", "field": "name"}),
        field_spec("owner_phone", "Телефон владельца", "lookup", config={"ref": "client", "field": "phone"}),
        field_spec(
            "status",
            "Статус",
            "status",
            required=True,
            config=status_config(
                (
                    ("new", "Новый", "gray"),
                    ("diagnostics", "Диагностика", "blue"),
                    ("waiting_parts", "Ожидает запчасти", "amber"),
                    ("in_progress", "В работе", "purple"),
                    ("ready", "Готов", "lime"),
                    ("issued", "Выдан", "green"),
                    ("canceled", "Отменён", "red"),
                ),
            ),
        ),
        field_spec("received_date", "Дата приёма", "text", config={"max_length": 10}),
        field_spec("planned_issue_date", "Плановая дата выдачи", "text", config={"max_length": 10}),
        field_spec("labor_amount", "Сумма работ, коп.", "number", config={"integer": True, "min": 0}),
        field_spec("parts_amount", "Сумма запчастей, коп.", "number", config={"integer": True, "min": 0}),
        field_spec(
            "total",
            "Итого, коп.",
            "number",
            config={"integer": True, "computed": "labor_amount + parts_amount"},
        ),
        field_spec("reason", "Причина обращения", "text", config={"multiline": True, "max_length": 1000}),
        field_spec("master", "Мастер", "text", config={"max_length": 120}),
    ]


def collection_specs() -> list[dict[str, Any]]:
    return [
        {
            "slug": "clients",
            "name": "Клиенты",
            "description": "Клиенты автосервиса и владельцы автомобилей",
            "icon": "users",
            "order": 0,
            "fields": clients_fields(),
        },
        {
            "slug": "cars",
            "name": "Автомобили",
            "description": "Автомобили клиентов с VIN и госномером",
            "icon": "collection",
            "order": 1,
            "fields": cars_fields(),
        },
        {
            "slug": "work-orders",
            "name": "Заказ-наряды",
            "description": "Заказ-наряды на ремонт и обслуживание",
            "icon": "collection",
            "order": 2,
            "fields": work_orders_fields(),
        },
        {
            "slug": "services",
            "name": "Услуги",
            "description": "Прайс-лист работ автосервиса",
            "icon": "collection",
            "order": 3,
            "fields": services_fields(),
        },
        {
            "slug": "parts",
            "name": "Запчасти",
            "description": "Склад запчастей и расходных материалов",
            "icon": "collection",
            "order": 4,
            "fields": parts_fields(),
        },
    ]


def apply_draft(api: Api, operations: list[dict[str, Any]], key: str, note: str) -> None:
    draft = api.post(
        "/api/drafts",
        json_body={"operations": operations, "idempotency_key": key, "note": note},
        expected=(201,),
    )
    if draft.get("status") == "applied":
        return
    if draft.get("status") == "invalid":
        fail(f"Черновик {key} невалиден: {draft.get('errors')}")
    draft_id = int(draft["id"])
    preview = api.get(f"/api/drafts/{draft_id}/preview")
    errors = preview.get("preview", {}).get("errors") or []
    if errors:
        fail(f"Черновик {key} содержит ошибки: {json.dumps(errors, ensure_ascii=False)}")
    classification = preview.get("preview", {}).get("classification")
    if classification != "additive":
        fail(f"Черновик {key} не аддитивный: {classification}")
    applied = api.post(
        f"/api/drafts/{draft_id}/apply",
        json_body={"confirm_destructive": False},
        expected=(200,),
    )
    if applied.get("draft", {}).get("status") != "applied":
        fail(f"Черновик {key} не применён: {applied}")


def get_collection(api: Api, slug: str) -> dict[str, Any] | None:
    try:
        return api.get(f"/api/collections/{slug}")
    except ApiError as exc:
        if exc.status_code == 404:
            return None
        raise


def flatten_menu(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for node in nodes:
        result.append(node)
        result.extend(flatten_menu(node.get("children") or []))
    return result


def ensure_menu(
    api: Api,
    *,
    label: str,
    slug: str,
    order: int,
    icon: str,
    created: Counter[str],
) -> None:
    navigation = api.get("/api/navigation")
    menu = flatten_menu(navigation.get("menu") or [])
    existing = next((node for node in menu if node.get("label") == label), None)
    if existing is not None and existing.get("collection_slug") == slug:
        return
    operation = {
        "op": "upsert_menu_item",
        "label": label,
        "icon": icon,
        "order": order,
        "collection": slug,
    }
    apply_draft(api, [operation], f"{SEED_KEY_PREFIX}-menu-{slug}-v1", f"Пункт меню «{label}»")
    created["menu_items"] += 1


def ensure_collections(api: Api, created: Counter[str]) -> None:
    specs = collection_specs()
    for spec in specs:
        slug = spec["slug"]
        existing = get_collection(api, slug)
        if existing is None:
            operations = [
                {
                    "op": "create_collection",
                    "slug": slug,
                    "name": spec["name"],
                    "description": spec["description"],
                    "icon": spec["icon"],
                    "fields": spec["fields"],
                },
                {
                    "op": "upsert_menu_item",
                    "label": spec["name"],
                    "icon": spec["icon"],
                    "order": spec["order"],
                    "collection": slug,
                },
            ]
            apply_draft(
                api,
                operations,
                f"{SEED_KEY_PREFIX}-collection-{slug}-v1",
                f"Коллекция «{spec['name']}»",
            )
            created["collections"] += 1
            created["fields"] += len(spec["fields"])
            created["menu_items"] += 1
        ensure_menu(
            api,
            label=spec["name"],
            slug=slug,
            order=spec["order"],
            icon=spec["icon"],
            created=created,
        )


def ensure_rollups(api: Api, created: Counter[str]) -> None:
    collection = get_collection(api, "clients")
    if collection is None:
        fail("Коллекция clients не создана")
    existing_keys = {field["key"] for field in collection.get("fields") or []}
    operations: list[dict[str, Any]] = []
    for field in client_rollup_fields():
        if field["key"] in existing_keys:
            continue
        operation = {"op": "add_field", "slug": "clients", **field}
        operations.append(operation)
    if not operations:
        return
    apply_draft(
        api,
        operations,
        f"{SEED_KEY_PREFIX}-clients-rollups-v1",
        "Агрегаты клиентов по автомобилям и заказ-нарядам",
    )
    created["fields"] += len(operations)


def view_specs() -> list[dict[str, Any]]:
    return [
        {
            "slug": "clients",
            "name": "Все клиенты",
            "kind": "table",
            "config": {
                "columns": [
                    "name",
                    "phone",
                    "email",
                    "source",
                    "cars_count",
                    "orders_count",
                    "orders_total",
                ],
                "sort": "name",
            },
            "shared": True,
            "is_default": True,
        },
        {
            "slug": "cars",
            "name": "Все",
            "kind": "table",
            "config": {
                "columns": ["plate", "brand", "model", "year", "vin", "client", "mileage"],
                "sort": "-id",
            },
            "shared": True,
            "is_default": True,
        },
        {
            "slug": "work-orders",
            "name": "Канбан по статусам",
            "kind": "kanban",
            "config": {
                "group_by": "status",
                "card_fields": ["number", "owner_name", "car", "total", "planned_issue_date"],
                "sort": "-id",
            },
            "shared": True,
            "is_default": True,
        },
        {
            "slug": "work-orders",
            "name": "Таблица: в работе",
            "kind": "table",
            "config": {
                "filters": ["status:eq:in_progress"],
                "sort": "-received_date",
                "columns": [
                    "number",
                    "client",
                    "car",
                    "status",
                    "received_date",
                    "planned_issue_date",
                    "labor_amount",
                    "parts_amount",
                    "total",
                    "master",
                ],
            },
            "shared": True,
            "is_default": False,
        },
        {
            "slug": "work-orders",
            "name": "Карточки",
            "kind": "cards",
            "config": {
                "card_fields": [
                    "number",
                    "client",
                    "owner_name",
                    "owner_phone",
                    "status",
                    "planned_issue_date",
                    "total",
                ],
                "sort": "-id",
            },
            "shared": True,
            "is_default": False,
        },
    ]


def ensure_views(api: Api, created: Counter[str]) -> None:
    for spec in view_specs():
        slug = spec["slug"]
        views = api.get(f"/api/collections/{slug}/views").get("items") or []
        existing = next((view for view in views if view.get("name") == spec["name"]), None)
        if existing is None:
            api.post(
                f"/api/collections/{slug}/views",
                json_body={
                    "name": spec["name"],
                    "kind": spec["kind"],
                    "config": spec["config"],
                    "shared": spec["shared"],
                    "is_default": spec["is_default"],
                },
                expected=(201,),
            )
            created["views"] += 1
            continue
        desired = {
            "name": spec["name"],
            "kind": spec["kind"],
            "config": spec["config"],
            "shared": spec["shared"],
            "is_default": spec["is_default"],
        }
        current = {
            "name": existing.get("name"),
            "kind": existing.get("kind"),
            "config": existing.get("config"),
            "shared": existing.get("shared"),
            "is_default": existing.get("is_default"),
        }
        if current != desired:
            api.patch(
                f"/api/collections/{slug}/views/{int(existing['id'])}",
                json_body=desired,
                expected=(200,),
            )
            created["views_updated"] += 1


def role_specs() -> list[dict[str, Any]]:
    return [
        {
            "name": "Менеджер сервиса",
            "description": "Полный доступ к коллекциям демо-CRM автосервиса",
            "permissions": [{"collection": "*", "can_read": True, "can_write": True}],
        },
        {
            "name": "Мастер",
            "description": "Заказ-наряды на чтение и запись, запчасти без цены закупки",
            "permissions": [
                {"collection": "work-orders", "can_read": True, "can_write": True},
                {
                    "collection": "parts",
                    "can_read": True,
                    "can_write": False,
                    "field_read_deny": ["purchase_price"],
                    "field_write_deny": ["purchase_price"],
                },
            ],
        },
    ]


def ensure_roles(api: Api, created: Counter[str]) -> dict[str, int]:
    roles = {role["name"]: role for role in api.get("/api/roles").get("items") or []}
    result: dict[str, int] = {}
    for spec in role_specs():
        existing = roles.get(spec["name"])
        if existing is None:
            role = api.post("/api/roles", json_body=spec, expected=(201,))
            created["roles"] += 1
        else:
            role = existing
            current = {
                "name": role.get("name"),
                "description": role.get("description"),
                "permissions": role.get("permissions"),
            }
            if current != spec:
                role = api.put(f"/api/roles/{int(role['id'])}", json_body=spec, expected=(200,))
        result[spec["name"]] = int(role["id"])
    return result


def demo_user_specs() -> list[dict[str, str]]:
    return [
        {
            "email": DEMO_MANAGER_EMAIL,
            "display_name": "Менеджер сервиса",
            "role": "Менеджер сервиса",
        },
        {
            "email": DEMO_MASTER_EMAIL,
            "display_name": "Мастер смены",
            "role": "Мастер",
        },
        {
            "email": DEMO_SENIOR_MASTER_EMAIL,
            "display_name": "Старший мастер",
            "role": "Мастер",
        },
    ]


def ensure_users(
    api: Api,
    base_url: str,
    env: dict[str, str],
    role_ids: dict[str, int],
    created: Counter[str],
) -> tuple[dict[str, int], str | None, bool]:
    existing_users = {
        str(user["email"]).lower(): user
        for user in api.get("/api/users").get("items") or []
    }
    specs = demo_user_specs()
    configured_password = env.get("CRM_DEMO_PASSWORD")
    missing_user = any(spec["email"].lower() not in existing_users for spec in specs)
    generated = False
    password: str | None = configured_password
    if not password and missing_user:
        password = secrets.token_urlsafe(12)
        generated = True
        print(f"Сгенерированный пароль демо-пользователей: {password}")
    user_ids: dict[str, int] = {}
    for spec in specs:
        email = spec["email"].lower()
        user = existing_users.get(email)
        if user is None:
            if password is None:
                fail(f"Не задан пароль для создания пользователя {email}")
            payload = {
                "email": email,
                "password": password,
                "display_name": spec["display_name"],
                "locale": "ru",
            }
            user = api.post("/api/users", json_body=payload, expected=(201,))
            created["users"] += 1
        elif configured_password and not password_matches(base_url, email, configured_password):
            reset_user_password(api, int(user["id"]), configured_password)
            created["passwords_reset"] += 1
        user_id = int(user["id"])
        user_ids[email] = user_id
        api.put(
            f"/api/users/{user_id}/roles",
            json_body={"role_ids": [role_ids[spec["role"]]]},
            expected=(200,),
        )
    return user_ids, password, generated


def clients_data() -> list[dict[str, Any]]:
    return [
        {"name": name, "phone": phone, "email": email, "source": source, "note": note}
        for name, phone, email, source, note in CLIENT_ROWS
    ]


def cars_data(client_ids: dict[str, int]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, (brand, model, year) in enumerate(CAR_MODELS):
        client_phone = CLIENT_ROWS[index % len(CLIENT_ROWS)][1]
        first = PLATE_LETTERS[index % len(PLATE_LETTERS)]
        second = PLATE_LETTERS[(index * 3 + 1) % len(PLATE_LETTERS)]
        third = PLATE_LETTERS[(index * 5 + 2) % len(PLATE_LETTERS)]
        plate = f"{first}{100 + index:03d}{second}{third} {PLATE_REGIONS[index % len(PLATE_REGIONS)]}"
        prefix = VIN_PREFIXES[brand]
        vin = f"{prefix}{index + 1:08d}"
        result.append(
            {
                "client": client_ids[client_phone],
                "brand": brand,
                "model": model,
                "year": year,
                "plate": plate,
                "vin": vin,
                "mileage": 12000 + (index * 7350) % 180000,
            },
        )
    return result


def services_data() -> list[dict[str, Any]]:
    return [
        {"name": name, "category": category, "price": price, "norm_hours": norm_hours}
        for name, category, price, norm_hours in SERVICE_ROWS
    ]


def parts_data() -> list[dict[str, Any]]:
    return [
        {
            "article": article,
            "name": name,
            "manufacturer": manufacturer,
            "purchase_price": purchase_price,
            "sale_price": sale_price,
            "stock": stock,
        }
        for article, name, manufacturer, purchase_price, sale_price, stock in PART_ROWS
    ]


def work_orders_data(
    client_ids: dict[str, int],
    car_ids: dict[str, int],
) -> list[dict[str, Any]]:
    today = datetime.now(UTC).date()
    car_rows = cars_data(client_ids)
    result: list[dict[str, Any]] = []
    for index in range(40):
        car = car_rows[index % len(car_rows)]
        status = ORDER_STATUSES[index % len(ORDER_STATUSES)]
        if status in {"issued", "canceled"}:
            received = today - timedelta(days=10 + index % 20)
            planned = received + timedelta(days=2 + index % 4)
        else:
            received = today - timedelta(days=index % 6)
            planned = today + timedelta(days=1 + index % 5)
        result.append(
            {
                "number": f"ЗН-{index + 1:04d}",
                "client": car["client"],
                "car": car_ids[car["vin"]],
                "status": status,
                "received_date": received.isoformat(),
                "planned_issue_date": planned.isoformat(),
                "labor_amount": 30000 + (index * 17300) % 380000,
                "parts_amount": 15000 + (index * 21700) % 520000,
                "reason": ORDER_REASONS[index % len(ORDER_REASONS)],
                "master": ORDER_MASTERS[index % len(ORDER_MASTERS)],
            },
        )
    return result


def ensure_records(
    api: Api,
    slug: str,
    records: list[dict[str, Any]],
    key_field: str,
    created: Counter[str],
) -> dict[str, int]:
    existing_rows = fetch_all(api, f"/api/collections/{slug}/records")
    ids_by_key: dict[str, int] = {}
    for row in existing_rows:
        key = row.get("data", {}).get(key_field)
        if isinstance(key, str):
            ids_by_key[key] = int(row["id"])
    for record in records:
        key = str(record[key_field])
        if key in ids_by_key:
            continue
        response = api.post(
            f"/api/collections/{slug}/records",
            json_body=record,
            expected=(201,),
            idempotency_key=(
                f"{SEED_KEY_PREFIX}-{slug}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"
            ),
        )
        ids_by_key[key] = int(response["id"])
        created[f"records_{slug}"] += 1
    created[f"total_{slug}"] = len(ids_by_key)
    return ids_by_key


def seed_collection_records(api: Api, created: Counter[str]) -> None:
    client_ids = ensure_records(api, "clients", clients_data(), "phone", created)
    car_ids = ensure_records(api, "cars", cars_data(client_ids), "vin", created)
    ensure_records(api, "services", services_data(), "name", created)
    ensure_records(api, "parts", parts_data(), "article", created)
    ensure_records(api, "work-orders", work_orders_data(client_ids, car_ids), "number", created)


def seed_companies(
    api: Api,
    manager_email: str,
    created: Counter[str],
) -> dict[str, int]:
    existing = fetch_all(api, "/api/crm/companies")
    by_external: dict[str, int] = {}
    for row in existing:
        external_id = row.get("external_id")
        if isinstance(external_id, str):
            by_external[external_id] = int(row["id"])
    for index, row in enumerate(COMPANY_ROWS):
        external_id = f"{SEED_KEY_PREFIX}-company-{index + 1:02d}"
        if external_id in by_external:
            continue
        name, domain, email, phone, description, tags = row
        payload = {
            "name": name,
            "domain": domain,
            "email": email,
            "phone": phone,
            "description": description,
            "tags": list(tags),
            "owner": manager_email,
            "external_id": external_id,
        }
        response = api.post(
            "/api/crm/companies",
            json_body=payload,
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-company-{index + 1:02d}",
        )
        by_external[external_id] = int(response["id"])
        created["companies"] += 1
    created["total_companies"] = len(by_external)
    return by_external


def seed_contacts(
    api: Api,
    company_ids: list[int],
    manager_email: str,
    created: Counter[str],
) -> dict[str, int]:
    existing = fetch_all(api, "/api/crm/contacts")
    by_external: dict[str, int] = {}
    for row in existing:
        external_id = row.get("external_id")
        if isinstance(external_id, str):
            by_external[external_id] = int(row["id"])
    for index, row in enumerate(CONTACT_ROWS):
        external_id = f"{SEED_KEY_PREFIX}-contact-{index + 1:02d}"
        if external_id in by_external:
            continue
        first_name, last_name, username, position, company_index = row
        company_id = company_ids[company_index]
        company_domain = COMPANY_ROWS[company_index][1]
        payload = {
            "first_name": first_name,
            "last_name": last_name,
            "email": f"{username}@{company_domain}",
            "phone": f"+7999200{index + 1:04d}",
            "position": position,
            "company_id": company_id,
            "owner": manager_email,
            "tags": ["демо"],
            "external_id": external_id,
        }
        response = api.post(
            "/api/crm/contacts",
            json_body=payload,
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-contact-{index + 1:02d}",
        )
        by_external[external_id] = int(response["id"])
        created["contacts"] += 1
    created["total_contacts"] = len(by_external)
    return by_external


def find_stage_path(start: str, target: str) -> list[str]:
    if start == target:
        return []
    queue: list[tuple[str, list[str]]] = [(start, [])]
    seen = {start}
    while queue:
        current, path = queue.pop(0)
        for source, destination in PIPELINE_TRANSITIONS:
            if source != current or destination in seen:
                continue
            next_path = [*path, destination]
            if destination == target:
                return next_path
            seen.add(destination)
            queue.append((destination, next_path))
    fail(f"Нет разрешённого пути из стадии «{start}» в «{target}»")


def ensure_pipeline(api: Api, created: Counter[str]) -> tuple[int, dict[str, int], dict[int, str]]:
    pipelines = api.get("/api/crm/pipelines").get("items") or []
    pipeline = next((item for item in pipelines if item.get("name") == PIPELINE_NAME), None)
    if pipeline is None:
        payload = {
            "name": PIPELINE_NAME,
            "description": "Воронка ремонта автомобилей: от заявки до выдачи",
            "stages": [
                {
                    "name": name,
                    "kind": kind,
                    "probability": probability,
                    "order": index,
                }
                for index, (name, kind, probability) in enumerate(PIPELINE_STAGES)
            ],
            "auto_transitions": False,
        }
        pipeline = api.post(
            "/api/crm/pipelines",
            json_body=payload,
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-pipeline-repair",
        )
        created["pipelines"] += 1
    pipeline_id = int(pipeline["id"])
    stages = {stage["name"]: int(stage["id"]) for stage in pipeline.get("stages") or []}
    missing = [name for name, _, _ in PIPELINE_STAGES if name not in stages]
    for index, name in enumerate(missing):
        kind = next(item[1] for item in PIPELINE_STAGES if item[0] == name)
        probability = next(item[2] for item in PIPELINE_STAGES if item[0] == name)
        stage_order = next(
            order for order, item in enumerate(PIPELINE_STAGES) if item[0] == name
        )
        created_stage = api.post(
            f"/api/crm/pipelines/{pipeline_id}/stages",
            json_body={
                "name": name,
                "kind": kind,
                "probability": probability,
                "order": len(stages) + index,
            },
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-pipeline-stage-{pipeline_id}-{stage_order}",
        )
        stages[name] = int(created_stage["id"])
        created["pipeline_stages"] += 1
    transitions = [
        {"from": stages[source], "to": stages[destination]}
        for source, destination in PIPELINE_TRANSITIONS
    ]
    current_transitions = [
        {"from": item.get("from_stage_id"), "to": item.get("to_stage_id")}
        for item in pipeline.get("transitions") or []
    ]
    if current_transitions != transitions or pipeline.get("auto_transitions") is not False:
        api.patch(
            f"/api/crm/pipelines/{pipeline_id}",
            json_body={"transitions": transitions, "auto_transitions": False},
            expected=(200,),
        )
        created["pipelines_updated"] += 1
    stage_names = {stage_id: name for name, stage_id in stages.items()}
    return pipeline_id, stages, stage_names


def seed_deals(
    api: Api,
    pipeline_id: int,
    stages: dict[str, int],
    stage_names: dict[int, str],
    contact_ids: list[int],
    company_ids: list[int],
    manager_email: str,
    created: Counter[str],
) -> dict[str, int]:
    existing = fetch_all(api, "/api/crm/deals")
    deals_by_external: dict[str, dict[str, Any]] = {}
    for row in existing:
        external_id = row.get("external_id")
        if isinstance(external_id, str):
            deals_by_external[external_id] = row
    order_by_name = {name: index for index, (name, _, _) in enumerate(PIPELINE_STAGES)}
    for index, row in enumerate(DEAL_ROWS):
        title, contact_index, target_stage, amount_minor, lost_reason = row
        external_id = f"{SEED_KEY_PREFIX}-deal-{index + 1:02d}"
        deal = deals_by_external.get(external_id)
        if deal is None:
            company_index = CONTACT_ROWS[contact_index][4]
            payload = {
                "title": title,
                "description": "Демо-сделка автосервиса",
                "pipeline_id": pipeline_id,
                "stage_id": stages["Заявка"],
                "contact_id": contact_ids[contact_index],
                "company_id": company_ids[company_index],
                "amount_minor": amount_minor,
                "currency": "RUB",
                "external_id": external_id,
                "owner": manager_email,
                "tags": ["демо", "ремонт"],
                "custom_fields": {"seed": True, "source": "seed_autoservice_demo"},
            }
            deal = api.post(
                "/api/crm/deals",
                json_body=payload,
                expected=(201,),
                idempotency_key=f"{SEED_KEY_PREFIX}-deal-{index + 1:02d}",
            )
            created["deals"] += 1
            deals_by_external[external_id] = deal
        deal_id = int(deal["id"])
        current_stage = stage_names.get(int(deal["stage_id"]))
        if current_stage is None:
            fail(f"Сделка {deal_id} ссылается на неизвестную стадию {deal['stage_id']}")
        if current_stage != target_stage:
            for next_stage in find_stage_path(current_stage, target_stage):
                stage_payload: dict[str, Any] = {"stage_id": stages[next_stage]}
                if next_stage == "Отказ":
                    stage_payload["lost_reason"] = lost_reason or "Клиент отказался от ремонта"
                deal = api.post(
                    f"/api/crm/deals/{deal_id}/stage",
                    json_body=stage_payload,
                    expected=(200,),
                    idempotency_key=(
                        f"{SEED_KEY_PREFIX}-deal-{index + 1:02d}-stage-"
                        f"{order_by_name[next_stage]}"
                    ),
                )
                current_stage = next_stage
                created["deal_transitions"] += 1
    created["total_deals"] = len(deals_by_external)
    result: dict[str, int] = {}
    for external_id, deal in deals_by_external.items():
        if external_id.startswith(f"{SEED_KEY_PREFIX}-deal-"):
            result[external_id] = int(deal["id"])
    return result


def seed_timeline(
    api: Api,
    deal_ids: dict[str, int],
    created: Counter[str],
) -> None:
    now = datetime.now(UTC)
    activities_by_deal: dict[int, list[dict[str, Any]]] = {}
    comments_by_deal: dict[int, list[dict[str, Any]]] = {}
    for index, row in enumerate(ACTIVITY_ROWS):
        deal_index, kind, title, body, author, days_ago = row
        external_id = f"{SEED_KEY_PREFIX}-deal-{deal_index + 1:02d}"
        deal_id = deal_ids.get(external_id)
        if deal_id is None:
            fail(f"Сделка {external_id} не найдена для активности")
        existing = activities_by_deal.setdefault(
            deal_id,
            fetch_all(api, f"/api/crm/timeline/deal/{deal_id}"),
        )
        if any(
            item.get("kind") == kind and item.get("title") == title and item.get("body") == body
            for item in existing
        ):
            continue
        payload = {
            "kind": kind,
            "title": title,
            "body": body,
            "occurred_at": (now - timedelta(days=days_ago)).isoformat(),
            "data": {"author": author, "source": "seed"},
        }
        api.post(
            f"/api/crm/timeline/deal/{deal_id}/activities",
            json_body=payload,
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-activity-{index + 1:02d}",
        )
        existing.append(payload)
        created["activities"] += 1
    for index, row in enumerate(COMMENT_ROWS):
        deal_index, body, author, days_ago = row
        external_id = f"{SEED_KEY_PREFIX}-deal-{deal_index + 1:02d}"
        deal_id = deal_ids.get(external_id)
        if deal_id is None:
            fail(f"Сделка {external_id} не найдена для комментария")
        existing = comments_by_deal.setdefault(
            deal_id,
            fetch_all(api, f"/api/crm/timeline/deal/{deal_id}/comments"),
        )
        if any(item.get("body") == body for item in existing):
            continue
        payload = {"body": body, "author": author}
        api.post(
            f"/api/crm/timeline/deal/{deal_id}/comments",
            json_body=payload,
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-comment-{index + 1:02d}",
        )
        existing.append(payload)
        created["comments"] += 1


def task_due_times(kind: str) -> tuple[datetime, datetime]:
    now = datetime.now(UTC)
    if kind == "overdue_6h":
        due = now - timedelta(hours=6)
    elif kind == "overdue_1d":
        due = now - timedelta(days=1)
    elif kind == "overdue_2d":
        due = now - timedelta(days=2)
    elif kind == "today":
        end_of_today = datetime.combine(now.date() + timedelta(days=1), time(0, 0), tzinfo=UTC)
        due = end_of_today - timedelta(minutes=5)
    elif kind == "tomorrow":
        tomorrow = now.date() + timedelta(days=1)
        due = datetime.combine(tomorrow, time(12, 0), tzinfo=UTC)
    else:
        fail(f"Неизвестный срок задачи: {kind}")
    remind_at = due - timedelta(hours=1)
    return due, remind_at


def seed_tasks(
    api: Api,
    deal_ids: dict[str, int],
    contact_ids: list[int],
    company_ids: list[int],
    created: Counter[str],
) -> None:
    existing_titles = {task.get("title") for task in fetch_all(api, "/api/crm/tasks")}
    for index, row in enumerate(TASK_ROWS):
        title, description, deal_index, assignee, priority, due_kind = row
        if title in existing_titles:
            continue
        external_id = f"{SEED_KEY_PREFIX}-deal-{deal_index + 1:02d}"
        deal_id = deal_ids.get(external_id)
        if deal_id is None:
            fail(f"Сделка {external_id} не найдена для задачи")
        deal = api.get(f"/api/crm/deals/{deal_id}")
        due_at, remind_at = task_due_times(due_kind)
        payload = {
            "title": title,
            "description": description,
            "deal_id": deal_id,
            "contact_id": deal.get("contact_id"),
            "company_id": deal.get("company_id"),
            "assignee": assignee,
            "due_at": due_at.isoformat(),
            "remind_at": remind_at.isoformat(),
            "reminder_recipient": assignee,
            "priority": priority,
            "status": "open",
        }
        api.post(
            "/api/crm/tasks",
            json_body=payload,
            expected=(201,),
            idempotency_key=f"{SEED_KEY_PREFIX}-task-{index + 1:02d}",
        )
        existing_titles.add(title)
        created["tasks"] += 1


def verify_seed(api: Api, pipeline_id: int) -> dict[str, Any]:
    collections = api.get("/api/collections").get("items") or []
    collection_counts: dict[str, int] = {}
    for collection in collections:
        slug = str(collection["slug"])
        collection_counts[slug] = int(api.get(f"/api/collections/{slug}/records", params={"limit": 1})["total"])
    work_order_items = fetch_all(api, "/api/collections/work-orders/records")
    totals_valid = all(
        int(item["data"].get("total", 0))
        == int(item["data"].get("labor_amount", 0)) + int(item["data"].get("parts_amount", 0))
        for item in work_order_items
    )
    phones_valid = all(
        isinstance(item["data"].get("owner_phone"), str)
        and re.fullmatch(r"\+7\d{10}", str(item["data"].get("owner_phone")))
        for item in work_order_items
    )
    client_items = fetch_all(api, "/api/collections/clients/records")
    cars_total = collection_counts.get("cars", 0)
    work_orders_total = collection_counts.get("work-orders", 0)
    rollups_valid = (
        sum(int(item["data"].get("cars_count") or 0) for item in client_items) == cars_total
        and sum(int(item["data"].get("orders_count") or 0) for item in client_items)
        == work_orders_total
        and sum(int(item["data"].get("orders_total") or 0) for item in client_items)
        == sum(int(item["data"].get("total") or 0) for item in work_order_items)
    )
    views_total = 0
    for slug in ("clients", "cars", "work-orders"):
        views_total += int(api.get(f"/api/collections/{slug}/views").get("total", 0))
    board = api.get(
        "/api/collections/work-orders/board",
        params={"group_by": "status", "limit": 1},
    )
    board_counts = {
        str(column.get("value")): int(column.get("count", 0))
        for column in board.get("columns") or []
    }
    funnel = api.get("/api/crm/reports/funnel", params={"pipeline_id": pipeline_id})
    funnel_counts = {
        str(stage.get("name")): {
            "deal_count": int(stage.get("deal_count", 0)),
            "amount_minor": int(stage.get("amount_minor", 0)),
        }
        for stage in funnel.get("stages") or []
    }
    revenue = api.get("/api/crm/reports/revenue", params={"pipeline_id": pipeline_id})
    managers = api.get("/api/crm/reports/managers", params={"pipeline_id": pipeline_id})
    overdue = api.get("/api/crm/reports/overdue-tasks")
    tasks = fetch_all(api, "/api/crm/tasks")
    reminders = fetch_all(api, "/api/crm/reminders")
    contacts = api.get("/api/crm/contacts", params={"limit": 1})
    companies = api.get("/api/crm/companies", params={"limit": 1})
    deals = api.get("/api/crm/deals", params={"limit": 1})
    users = api.get("/api/users")
    roles = api.get("/api/roles")
    return {
        "collections": collection_counts,
        "work_order_totals_valid": totals_valid,
        "phones_valid": phones_valid,
        "rollups_valid": rollups_valid,
        "views": views_total,
        "users": int(users.get("total", 0)),
        "roles": int(roles.get("total", 0)),
        "board": board_counts,
        "board_total": int(board.get("total", 0)),
        "funnel": funnel_counts,
        "funnel_total": funnel.get("total"),
        "revenue_totals": revenue.get("totals"),
        "managers": [
            {
                "owner": item.get("owner"),
                "deals": item.get("deals"),
                "won_deals": item.get("won_deals"),
                "won_amount_minor": item.get("won_amount_minor"),
            }
            for item in managers.get("items") or []
        ],
        "overdue_tasks": int(overdue.get("total", 0)),
        "tasks": len(tasks),
        "reminders": len(reminders),
        "companies": int(companies.get("total", 0)),
        "contacts": int(contacts.get("total", 0)),
        "deals": int(deals.get("total", 0)),
    }


def verify_roles(base_url: str, password: str | None) -> dict[str, Any]:
    if not password:
        return {"status": "skipped", "reason": "пароль демо-пользователей не задан в этом запуске"}
    result: dict[str, Any] = {}
    with Api(base_url) as manager_api:
        if not try_login(manager_api, DEMO_MANAGER_EMAIL, password):
            return {"status": "skipped", "reason": "не удалось войти менеджером"}
        navigation = manager_api.get("/api/navigation")
        result["manager_sections"] = sorted(
            str(section["slug"]) for section in navigation.get("sections") or []
        )
    with Api(base_url) as master_api:
        if not try_login(master_api, DEMO_MASTER_EMAIL, password):
            result["status"] = "partial"
            result["reason"] = "не удалось войти мастером"
            return result
        navigation = master_api.get("/api/navigation")
        result["master_sections"] = sorted(
            str(section["slug"]) for section in navigation.get("sections") or []
        )
        parts_schema = master_api.get("/api/collections/parts")
        result["master_parts_fields"] = sorted(
            str(field["key"]) for field in parts_schema.get("fields") or []
        )
        parts_records = master_api.get("/api/collections/parts/records", params={"limit": 1})
        first_data = (parts_records.get("items") or [{}])[0].get("data", {})
        result["master_parts_has_purchase_price"] = "purchase_price" in first_data
        work_orders = master_api.get("/api/collections/work-orders/records", params={"limit": 1})
        result["master_can_read_work_orders"] = int(work_orders.get("total", 0)) > 0
        try:
            master_api.get("/api/collections/clients")
            result["master_clients_forbidden"] = False
        except ApiError as exc:
            result["master_clients_forbidden"] = exc.status_code == 403
    result["status"] = "ok"
    return result


def print_summary(
    created: Counter[str],
    verification: dict[str, Any],
    role_verification: dict[str, Any],
    password: str | None,
    password_generated: bool,
) -> None:
    print("=== Демо-данные автосервиса ===")
    print(
        "Создано за запуск: "
        f"коллекций={created['collections']}, полей={created['fields']}, "
        f"пунктов меню={created['menu_items']}, представлений={created['views']}, "
        f"обновлено представлений={created['views_updated']}, ролей={created['roles']}, "
        f"пользователей={created['users']}, сброшено паролей={created['passwords_reset']}, "
        f"записей клиентов={created['records_clients']}, автомобилей={created['records_cars']}, "
        f"услуг={created['records_services']}, запчастей={created['records_parts']}, "
        f"заказ-нарядов={created['records_work-orders']}, "
        f"компаний={created['companies']}, контактов={created['contacts']}, "
        f"сделок={created['deals']}, переходов сделок={created['deal_transitions']}, "
        f"задач={created['tasks']}, активностей={created['activities']}, "
        f"комментариев={created['comments']}, воронок={created['pipelines']}"
    )
    collections = verification["collections"]
    print(
        "Всего в системе: "
        f"clients={collections.get('clients', 0)}, cars={collections.get('cars', 0)}, "
        f"services={collections.get('services', 0)}, parts={collections.get('parts', 0)}, "
        f"work-orders={collections.get('work-orders', 0)}, "
        f"companies={verification['companies']}, contacts={verification['contacts']}, "
        f"deals={verification['deals']}, tasks={verification['tasks']}, "
        f"reminders={verification['reminders']}, views={verification['views']}, "
        f"roles={verification['roles']}, users={verification['users']}"
    )
    print(
        "Проверка данных: "
        f"итог=работы+запчасти={verification['work_order_totals_valid']}, "
        f"телефоны=+7XXXXXXXXXX={verification['phones_valid']}, "
        f"rollup клиентов={verification['rollups_valid']}"
    )
    print(
        "Канбан «Заказ-наряды»: "
        f"колонки={json.dumps(verification['board'], ensure_ascii=False)}, "
        f"total={verification['board_total']}"
    )
    print(f"Воронка «Ремонт»: stages={json.dumps(verification['funnel'], ensure_ascii=False)}")
    print(f"Итог воронки: {json.dumps(verification['funnel_total'], ensure_ascii=False)}")
    print(f"Выручка по won-сделкам: {json.dumps(verification['revenue_totals'], ensure_ascii=False)}")
    print(f"Менеджеры: {json.dumps(verification['managers'], ensure_ascii=False)}")
    print(f"Просроченных задач: {verification['overdue_tasks']}")
    print(f"Проверка ролей: {json.dumps(role_verification, ensure_ascii=False)}")
    print(
        "Демо-пользователи: "
        f"{DEMO_MANAGER_EMAIL} (Менеджер сервиса), "
        f"{DEMO_MASTER_EMAIL} (Мастер), "
        f"{DEMO_SENIOR_MASTER_EMAIL} (Мастер)"
    )
    if password and password_generated:
        print("Пароль демо-пользователей сгенерирован и выведен выше.")
    elif password and not password_generated:
        print("Пароль демо-пользователей взят из CRM_DEMO_PASSWORD")
    else:
        print("Демо-пользователи уже существовали; пароль не изменялся")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Наполнение демо-CRM автосервиса")
    parser.add_argument(
        "--core-url",
        default=None,
        help="адрес ядра CRM; по умолчанию CRM_CORE_URL из .env или http://127.0.0.1:8000",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    env = load_env()
    core_url = args.core_url or env.get("CRM_CORE_URL") or DEFAULT_CORE_URL
    email = env.get("CRM_SUPERADMIN_EMAIL")
    password = env.get("CRM_SUPERADMIN_PASSWORD")
    if not email or not password:
        fail("Нужны CRM_SUPERADMIN_EMAIL и CRM_SUPERADMIN_PASSWORD в .env или окружении")
    created: Counter[str] = Counter()
    with Api(core_url) as api:
        login(api, email, password)
        ensure_collections(api, created)
        ensure_rollups(api, created)
        ensure_views(api, created)
        role_ids = ensure_roles(api, created)
        _, demo_password, password_generated = ensure_users(
            api,
            core_url,
            env,
            role_ids,
            created,
        )
        seed_collection_records(api, created)
        company_ids_by_external = seed_companies(api, DEMO_MANAGER_EMAIL, created)
        company_ids = [company_ids_by_external[f"{SEED_KEY_PREFIX}-company-{index + 1:02d}"] for index in range(10)]
        contact_ids_by_external = seed_contacts(api, company_ids, DEMO_MANAGER_EMAIL, created)
        contact_ids = [
            contact_ids_by_external[f"{SEED_KEY_PREFIX}-contact-{index + 1:02d}"]
            for index in range(len(CONTACT_ROWS))
        ]
        pipeline_id, stages, stage_names = ensure_pipeline(api, created)
        deal_ids = seed_deals(
            api,
            pipeline_id,
            stages,
            stage_names,
            contact_ids,
            company_ids,
            DEMO_MANAGER_EMAIL,
            created,
        )
        seed_timeline(api, deal_ids, created)
        seed_tasks(api, deal_ids, contact_ids, company_ids, created)
        verification = verify_seed(api, pipeline_id)
    role_verification = verify_roles(core_url, demo_password)
    print_summary(created, verification, role_verification, demo_password, password_generated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
