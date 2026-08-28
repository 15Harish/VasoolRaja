from datetime import date
from decimal import Decimal
from models.domain import Payment,CreditNote
from financial_engine.calculations import calculate_outstanding,calculate_overdue_days,calculate_interest
def test_reconciliation_is_deterministic():
    payments=[Payment(reference='P1',amount=Decimal('300000'),paid_date=date(2025,1,1))]
    credits=[CreditNote(reference='C1',amount=Decimal('50000'))]
    assert calculate_outstanding(Decimal('500000'),payments,credits)==Decimal('150000')
def test_overdue_and_interest():
    assert calculate_overdue_days(date(2025,1,1),date(2025,1,11))==10
    assert calculate_interest(Decimal('100000'),Decimal('18'),10)==Decimal('493.15')
