from datetime import date
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finance.domain import Expense, Income, Ledger, parse_money

records = [Income(parse_money("500.00"), 1, date(2026, 12, 8)),
           Expense(parse_money("125.50"), 2, date(2026, 12, 8))]
print(Ledger().summarize(records))
