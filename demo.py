from datetime import date
from models import Category, Transaction, Budget
from operations import change, balance
from budgets import calculate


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


if __name__ == "__main__":
    demo()
