import csv
import unittest
from datetime import date
from io import StringIO

from models import Category, Transaction
from reports import select, summary, transactions_csv, report_csv

food = Category("Еда", "expense")
salary = Category("Оклад", "income")
day = date(2025, 2, 1)
rows = [
    Transaction(1, salary, 1000, day),
    Transaction(2, food, 200, day, 'Кафе; "Тест"'),
    Transaction(3, food, 100, day, "=1+1"),
    Transaction(4, food, 500, date(2025, 1, 1)),
]


def decode(data):
    return list(csv.reader(StringIO(data.decode("utf-8-sig")), delimiter=";"))


class ReportTests(unittest.TestCase):
    def test_combined(self):
        self.assertEqual(
            select(rows, "кафЕ", "expense", day, day, ["Еда"], "200", "200"), [rows[1]]
        )
        self.assertEqual(select(rows, "нет"), [])

    def test_sort(self):
        for direction in [True, False]:
            result = select(rows, order="Сумма", descending=direction)
            self.assertEqual(
                [x.amount for x in result],
                sorted([100, 200, 500, 1000], reverse=direction),
            )

    def test_invalid(self):
        with self.assertRaises(ValueError):
            select(rows, low="50", high="10")

    def test_stats(self):
        metrics, cats, months = summary(rows, day, day)
        self.assertEqual(list(metrics.values()), [1000, 300, 700, 3, 150, 200])
        self.assertEqual(cats, {"Еда": 300})
        self.assertEqual(months, {"2025-02": [1000, 300]})

    def test_empty(self):
        self.assertEqual(sum(summary([], day, day)[0].values()), 0)

    def test_csv(self):
        data = transactions_csv(rows)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(decode(data)[2][-1], rows[1].note)
        self.assertEqual(decode(data)[3][-1], "'=1+1")
        self.assertEqual(len(decode(transactions_csv(select(rows, "Кафе")))), 2)

    def test_report_csv(self):
        report = decode(report_csv(*summary(rows, day, day), day, day))
        self.assertIn(["Еда", "300,00"], report)
        self.assertIn(["2025-02", "1000,00", "300,00"], report)
