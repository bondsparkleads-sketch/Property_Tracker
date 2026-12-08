def calculate_sa_closing_costs(purchase_price: float, bond_amount: float) -> dict:
    # 1. Transfer Duty (SA SARS threshold: R0 up to R1,100,000)
    if purchase_price <= 1100000:
        transfer_duty = 0.0
    elif purchase_price <= 1512500:
        transfer_duty = (purchase_price - 1100000) * 0.03
    else:
        transfer_duty = 12375 + (purchase_price - 1512500) * 0.06

    # 2. Estimated Transfer Attorney Fees + VAT + Deeds Office/Postages (SA Tariff Guideline)
    if purchase_price <= 1000000:
        transfer_attorney = 24500.0
    else:
        transfer_attorney = 28500.0

    # 3. Estimated Bond Registration Fees (if taking a bond)
    if bond_amount <= 0:
        bond_attorney = 0.0
    elif bond_amount <= 1000000:
        bond_attorney = 23500.0
    else:
        bond_attorney = 27500.0

    total_closing = transfer_duty + transfer_attorney + bond_attorney
    return {
        "transfer_duty": transfer_duty,
        "transfer_attorney": transfer_attorney,
        "bond_attorney": bond_attorney,
        "total_closing": total_closing
    }

def calculate_monthly_bond(principal: float, annual_rate_pct: float, years: int = 20) -> float:
    if principal <= 0:
        return 0.0
    monthly_rate = (annual_rate_pct / 100) / 12
    n_payments = years * 12
    return principal * (monthly_rate * (1 + monthly_rate) ** n_payments) / ((1 + monthly_rate) ** n_payments - 1)

def max_loan_from_payment(monthly_payment: float, annual_rate_pct: float, years: int = 20) -> float:
    if monthly_payment <= 0:
        return 0.0
    monthly_rate = (annual_rate_pct / 100) / 12
    n_payments = years * 12
    return monthly_payment * ((1 + monthly_rate) ** n_payments - 1) / (monthly_rate * (1 + monthly_rate) ** n_payments)
