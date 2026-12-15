from datetime import date

from budgets import calculate
from models import Budget, Category, Transaction
from operations import balance, change


def demo():
    today = date.today()
    food = Category("Продукты", "expense")
    salary = Category("Зарплата", "income")
    items = [Transaction(1, salary, 30000, today)]
    limit = Budget(food, today, 15000)
    for amount in (12000, 15000, 16000):
        result = change(items, None, Transaction(2, food, amount, today))
        print("Потрачено, остаток, %, статус:", *calculate(limit, result))
        print("Баланс", balance(result))


def scenario():
    import goals
    from operations import available

    salary = Category("Зарплата", "income")
    tech = Category("Техника", "expense")
    day = date(2025, 5, 1)
    items = [
        Transaction(i, salary, 15000 if i == 1 else 5000, date(2025, i, 1))
        for i in range(1, 5)
    ]
    goal = goals.create(None, "Ноутбук", 35000)
    goal = goals.reserve(goal, 10000, items)
    print(
        "Баланс / резерв / доступно:",
        balance(items),
        goal.reserved,
        available(items, goal.reserved),
    )
    print("Прогноз, мес.:", *goals.forecast(goal, items, day))
    try:
        change(items, None, Transaction(5, tech, 21000, day), goal.reserved)
    except ValueError as exc:
        print("Проверка защиты:", exc)
    else:
        raise AssertionError("Резерв не защищён")
    items = change(items, None, Transaction(5, salary, 25000, day), goal.reserved)
    goal = goals.reserve(goal, 25000, items)
    items, goal = goals.purchase(goal, items, tech, day, 6)
    print("После покупки: баланс", balance(items), "₽, цель закрыта:", goal is None)
    print("Бюджет на технику:", *calculate(Budget(tech, day, 35000), items))


if __name__ == "__main__":
    print("1. Доход → покупка → контроль месячного лимита")
    demo()
    print("2. Резерв → прогноз → пополнение → покупка")
    scenario()
