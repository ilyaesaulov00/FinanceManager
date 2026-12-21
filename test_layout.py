"""Проверки подписей и масштаба аналитики без сервера Streamlit."""
import unittest
from decimal import Decimal
from views import category_chart, monthly_chart


class ChartTests(unittest.TestCase):
    def test_category_label(self):
        html = category_chart({"Еда <дом>": Decimal("12.51")})
        self.assertIn("Еда &lt;дом&gt;", html)
        self.assertIn("12,51 ₽", html)

    def test_category_scale(self):
        html = category_chart({"Продукты": 200, "Транспорт": 50})
        self.assertIn("width:100.0000%", html)
        self.assertIn("width:25.0000%", html)

    def test_month_comparison(self):
        html = monthly_chart({"2025-12": (100, 50), "2026-01": (25, 0)})
        self.assertIn("Декабрь 2025", html)
        self.assertIn("Январь 2026", html)
        self.assertIn("width:25.0000%", html)
        self.assertIn("width:0.0000%", html)

    def test_zero(self):
        self.assertIn("0,00 ₽", monthly_chart({"2026-03": (0, 0)}))
