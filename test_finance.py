import unittest
from datetime import date
from decimal import Decimal

from budgets import calculate
from goals import create, forecast, purchase, release, reserve
from models import Budget, Category, Goal, Transaction
from operations import available, balance, change

day = date(2025, 5, 1)
income = Category("Доход", "income")
expense = Category("Продукты", "expense")
limit = Budget(expense, day, 15000)
goal = Goal("Ноутбук", 35000, 10000)
history = [
    Transaction(i, income, 15000 if i == 1 else 5000, date(2025, i, 1))
    for i in range(1, 5)
]


class FinanceTests(unittest.TestCase):
    def test_01_balance(self):
        self.assertEqual(available(history, goal.reserved), 20000)
        self.assertEqual(balance(history), 30000)

    def test_02_filter(self):
        items = history + [
            Transaction(5, expense, 12000, day),
            Transaction(6, expense, 100, date(2025, 4, 30)),
            Transaction(7, Category("Кино", "expense"), 300, day),
        ]
        self.assertEqual(calculate(limit, items)[:3], (12000, 3000, 80))

    def test_03_forecast(self):
        self.assertEqual(forecast(goal, history, day)[0], 5)

    def test_04_purchase(self):
        items, closed = purchase(Goal("Еда", 10000, 10000), history, expense, day, 5)
        self.assertIsNone(closed)
        self.assertEqual(balance(items), 20000)
        self.assertEqual(calculate(limit, items)[1], 5000)

    def test_05_amount(self):
        for value in (0, -1, None, "abc", "0.001", "NaN", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Transaction(1, income, value, day)

    def test_06_missing(self):
        with self.assertRaises(ValueError):
            change(history, 99, None)
        with self.assertRaises(ValueError):
            forecast(None, history, day)

    def test_07_protected(self):
        with self.assertRaises(ValueError):
            change(history, None, Transaction(5, expense, 20001, day), goal.reserved)
        self.assertEqual(balance(history), 30000)

    def test_08_exact(self):
        self.assertEqual(
            calculate(limit, [Transaction(1, expense, 15000, day)])[1:],
            (0, 100, "Лимит исчерпан"),
        )

    def test_09_empty(self):
        self.assertIsNone(forecast(goal, [], day)[0])
        self.assertEqual(calculate(limit, [])[1], 15000)

    def test_10_done(self):
        self.assertEqual(forecast(Goal("Цель", 1, 1), [], day)[0], 0)

    def test_11_deficit(self):
        for amount in (15000, 16000):
            self.assertIsNone(
                forecast(
                    goal,
                    history + [Transaction(5, expense, amount, date(2025, 4, 2))],
                    day,
                )[0]
            )

    def test_12_unique(self):
        with self.assertRaises(ValueError):
            create(goal, "Вторая", 5)

    def test_13_round_up(self):
        self.assertEqual(forecast(Goal("Тест", "5000,01"), history, day)[0], 2)

    def test_14_update(self):
        edited = change(history, 1, Transaction(1, income, "1,20", day))
        self.assertEqual(balance(edited), Decimal("15001.20"))
        self.assertEqual(balance(change(edited, 1, None)), 15000)

    def test_15_reserve(self):
        self.assertEqual(release(reserve(goal, 500, history), 500), goal)
        with self.assertRaises(ValueError):
            release(goal, 10001)
        with self.assertRaises(ValueError):
            purchase(goal, history, expense, day, 5)

    def test_16_dates(self):
        with self.assertRaises(ValueError):
            forecast(goal, history, date(2025, 2, 1))
        with self.assertRaises(ValueError):
            forecast(goal, None, day)
        with self.assertRaises(ValueError):
            Budget(income, day, 5)

    def test_17_skip_months(self):
        data = [
            Transaction(1, income, 1, date(2024, 11, 1)),
            Transaction(2, income, 300, date(2025, 1, 1)),
        ]
        self.assertEqual(forecast(Goal("Тест", 300), data, date(2025, 3, 1))[0], 3)

    def test_18_over(self):
        self.assertEqual(
            calculate(limit, [Transaction(1, expense, 16000, day)])[1], -1000
        )


if __name__ == "__main__":
    unittest.main()
