from datetime import date
from decimal import Decimal
from models.domain import Payment, CreditNote

def sum_payments(payments: list[Payment]) -> Decimal: return sum((p.amount for p in payments), Decimal('0'))
def sum_credits(credits: list[CreditNote]) -> Decimal: return sum((c.amount for c in credits), Decimal('0'))
def calculate_outstanding(invoice_amount: Decimal, payments: list[Payment], credits: list[CreditNote]) -> Decimal: return max(Decimal('0'), invoice_amount-sum_payments(payments)-sum_credits(credits))
def calculate_overdue_days(due_date: date, today: date|None=None) -> int: return max(0, ((today or date.today())-due_date).days)
def calculate_interest(principal: Decimal, annual_rate: Decimal, days: int) -> Decimal: return (principal*annual_rate*Decimal(days)/Decimal('36500')).quantize(Decimal('0.01'))
def match_payment_to_invoice(payment: Payment, invoice_number: str) -> bool: return payment.invoice_number in (None, invoice_number)
def apply_credit_note(invoice_amount: Decimal, credit: CreditNote) -> Decimal: return max(Decimal('0'), invoice_amount-credit.amount)
