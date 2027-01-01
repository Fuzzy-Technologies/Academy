"""An explicitly synthetic author rehearsal for an inventory with no manifest."""

from pathlib import Path

from .build import Write


def Pair(en: str, ru: str) -> dict[str, str]:
    """Build a translation pair."""

    return {"en": en, "ru": ru}


def Example(source: Path) -> None:
    """Exercise all three boundaries without guessing anything about real course material."""

    folder = source / "counting"
    folder.mkdir(parents=True)
    titles = {}
    steps: list[dict] = []

    for i, size in enumerate((2, 3, 5), 1):
        module = f"period-{i}"
        lecture = f"groups-{i}"
        test = f"test-{i}"
        titles[module] = Pair(f"Period {i} · Groups of {size}", f"Период {i} · Группы по {size}")
        steps.append(dict(
            id=lecture, module=module, kind="lesson", minutes=2,
            title=Pair(f"Count in groups of {size}", f"Считаем группами по {size}"),
            pages=[
                dict(id="task", title=Pair("A collection", "Коллекция"), text=Pair(
                    f"A collector sorts coins into packets of {size}. How many coins are in two full packets?",
                    f"Коллекционер раскладывает монеты по {size} в пакет. Сколько монет в двух полных пакетах?"
                )),
                dict(id="example", title=Pair("Check by adding", "Проверка сложением"), text=Pair(
                    f"Two packets contain ${size}+{size}={2 * size}$ coins. Now add one more packet.",
                    f"В двух пакетах ${size}+{size}={2 * size}$ монет. Добавьте ещё один пакет."
                )),
            ],
        ))
        Write(folder / f"{lecture}.json", {"threshold": 1, "questions": [{
            "id": f"three-{i}", "kind": "number", "review": lecture, "answer": str(size * 3),
            "text": Pair("How many coins are in three packets?", "Сколько монет в трёх пакетах?"),
        }]})
        steps.append(dict(id=test, kind="exam", module=module, minutes=1, scope="period",
                          title=Pair(f"Period {i} test", f"Тест по периоду {i}")))
        values = [size * 4, size * 2, size * 3]
        values = values[i - 1:] + values[:i - 1]
        Write(folder / f"{test}.json", {"threshold": 1, "questions": [{
            "id": f"four-{i}", "kind": "choice", "review": lecture,
            "text": Pair(f"Four packets of {size}. How many coins?", f"Сколько монет в четырёх пакетах по {size}?"),
            "options": {f"v{n}": Pair(str(v), str(v)) for n, v in enumerate(values)},
            "answer": f"v{values.index(size * 4)}",
        }]})

    steps.append(dict(id="total", kind="exam", module="period-3", scope="final", minutes=1,
                      title=Pair("Count the collection", "Пересчитайте коллекцию")))
    Write(folder / "total.json", {"threshold": 1, "questions": [{
        "id": "combined", "kind": "number", "review": "groups-1", "answer": "10",
        "text": Pair("One packet of each size (2, 3, 5). How many coins in total?",
                     "У вас по одному пакету каждого размера (2, 3, 5). Сколько всего монет?"),
    }]})
    Write(folder / "course.json", dict(
        id="counting", access="paid", price="10.00", label=Pair("Synthetic example", "Учебный пример"),
        title=Pair("Sample course · Counting coins", "Пример курса · Считаем монеты"),
        intro=Pair("Synthetic data for testing the reader and simulated checkout. No real payment.",
                   "Здесь только тестовые данные для проверки уроков и покупки. Деньги не списываются."),
        modules=list(titles), open_modules=["period-1"], period_titles=titles, steps=steps,
        conditions=dict(goal=Pair("Count by grouping.", "Считать предметы группами."),
                        audience=Pair("Course authors.", "Для авторов курсов."),
                        prerequisites=Pair("A browser.", "Браузер."), document="none"),
    ))
