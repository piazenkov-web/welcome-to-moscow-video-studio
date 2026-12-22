"""Offline editorial planning only; no rendering or publication."""
import argparse
import json
from pathlib import Path
from datetime import datetime, date
from zoneinfo import ZoneInfo

TOPICS = {
    "humor": ["Кот выбирает квартиру", "Пёс проверяет чистоту", "Хозяин и неожиданный гость", "Чемодан больше хозяина", "Кот-консьерж", "Пёс ищет метро", "Спор о подушках", "Заселение мечты"],
    "tour": ["Кухня", "Спальня", "Рабочее место", "Ванная", "Семейное размещение", "Вход и маршрут"],
    "moscow": ["Прогулка по центру", "Музеи", "Парки", "Метро", "Выходные"],
    "comparison": ["Кухня или ресторан", "Квартира или номер", "Поездка семьёй", "Работа в поездке"],
    "corporate": ["Документы для командировки", "Размещение команды", "Рабочая поездка"],
    "offers": ["Свободные даты", "Предложение дня"],
    "experiment": ["История гостя", "Вопрос зрителю"],
}

def plan(day):
    jobs = []
    for category, topics in TOPICS.items():
        for topic in topics:
            ident = f"{day}-{len(jobs)+1:02d}"
            jobs.append(dict(id=ident, category=category, topic=topic,
                status="needs_script_and_assets", duration_seconds=25,
                language="ru", resolution=[1080,1920], fps=30,
                utm_content=ident, requires_verified_inventory=category in {"offers","tour"},
                publish=False, paid_api_budget=0))
    assert len(jobs)==30
    return jobs

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(ZoneInfo("Europe/Moscow")).date())
    parser.add_argument("--output", type=Path, default=Path("output/plans"))
    args=parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    target=args.output / f"{args.date}.json"
    if not target.exists():
        with target.open("x", encoding="utf-8") as f:
            json.dump(plan(args.date), f, ensure_ascii=False, indent=2)
    print(target)
