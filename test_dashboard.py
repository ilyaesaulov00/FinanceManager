"""Проверка данных и форматирования главного экрана."""

import unittest
from datetime import date
from decimal import Decimal

from dashboard import cash, goal_card, line, recent, ring, series
from models import Category, Goal, Transaction


class OverviewTest(unittest.TestCase):
    def test_year_boundary(self):
        pay = Category("Доход", "income")
        food = Category("Еда", "expense")
        records = [
            Transaction(1, pay, 80, date(2023, 11, 30)),
            Transaction(2, food, 30, date(2023, 12, 31)),
            Transaction(3, pay, 15, date(2024, 1, 1)),
            Transaction(4, food, 5, date(2024, 1, 1)),
        ]
        points = series(records, date(2024, 1, 2), 2)
        self.assertEqual(points[0], (date(2023, 12, 1), 80))
        self.assertEqual([v for _, v in points[-3:]], [50, 60, 60])

    def test_empty_observer(self):
        self.assertIn("Нет операций для просмотра", recent([], readonly=True))

    def test_empty(self):
        self.assertIn("Пока расходов нет", ring({}))
        self.assertIn("первого дохода", recent([]))
        self.assertIn("Первая цель", goal_card(None))

    def test_month_start(self):
        points = series([], date(2024, 2, 1), 1)
        self.assertEqual(len(points), 1)
        self.assertIn("<svg", line(points))

    def test_kopecks(self):
        self.assertEqual(cash(Decimal("23940.05")), "23 940,05 ₽")

    def test_escaping(self):
        self.assertIn("&lt;b&gt;", goal_card(Goal("<b>", 100, 25)))
        self.assertIn("25%", goal_card(Goal("Покупка", 100, 25)))
        self.assertNotIn(
            "<img>",
            recent(
                [Transaction(1, Category("Оплата", "income"), 1, date.today(), "<img>")]
            ),
        )
