import streamlit as st
from datetime import date
from models import Category, Transaction, Budget
from budgets import calculate

st.title("Проверка месячного бюджета")
food = Category("Продукты", "expense")
today = date.today()
limit = st.text_input("Лимит", "15000")
cost = st.text_input("Покупка", "12000")
try:
    result = calculate(Budget(food, today, limit), [Transaction(1, food, cost, today)])
    st.write("Расход, остаток, %, статус", *result)
except ValueError as exc:
    st.error(str(exc))
