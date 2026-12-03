"""Additional Korean (Salary, Severance, Real Estate, Auto) & Global USD calculators."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pseo_engine.rates import load_rates


@dataclass(frozen=True)
class SalaryResult:
    annual_salary_krw: int
    monthly_gross_krw: int
    national_pension_krw: int
    health_insurance_krw: int
    long_term_care_krw: int
    employment_insurance_krw: int
    income_tax_krw: int
    local_income_tax_krw: int
    total_deduction_krw: int
    monthly_net_krw: int


def calculate_kr_salary(
    annual_salary_krw: int,
    non_taxable_monthly_krw: int = 200_000,
    *,
    year: int | None = None,
) -> SalaryResult:
    """Korean monthly take-home pay. 4대보험 요율은 data/rates_{year}.json(R-19)에서 읽는다."""
    if annual_salary_krw <= 0:
        raise ValueError("annual_salary_krw must be > 0")
    r = load_rates(year)["rates"]
    monthly_gross = int(round(annual_salary_krw / 12))
    taxable_monthly = max(0, monthly_gross - non_taxable_monthly_krw)

    pension_base = min(taxable_monthly, r["national_pension_base_cap_krw"]["value"])
    national_pension = int(round(pension_base * r["national_pension_employee"]["value"]))
    health_ins = int(round(taxable_monthly * r["health_insurance_employee"]["value"]))
    long_term_care = int(round(health_ins * r["long_term_care_of_health"]["value"]))
    employment_ins = int(round(taxable_monthly * r["employment_insurance_employee"]["value"]))

    # 근로소득세 간이 근사 (연봉 구간 누진 적용)
    annual_taxable = taxable_monthly * 12
    # 근로소득공제 및 기본공제 근사 반영 후 과세표준
    if annual_taxable <= 15_000_000:
        est_annual_tax = annual_taxable * 0.015
    elif annual_taxable <= 45_000_000:
        est_annual_tax = 225_000 + (annual_taxable - 15_000_000) * 0.06
    elif annual_taxable <= 88_000_000:
        est_annual_tax = 2_025_000 + (annual_taxable - 45_000_000) * 0.145
    elif annual_taxable <= 150_000_000:
        est_annual_tax = 8_260_000 + (annual_taxable - 88_000_000) * 0.24
    else:
        est_annual_tax = 23_140_000 + (annual_taxable - 150_000_000) * 0.33

    income_tax = int(round(est_annual_tax / 12))
    local_tax = int(round(income_tax * r["local_income_tax_of_income_tax"]["value"]))
    total_ded = national_pension + health_ins + long_term_care + employment_ins + income_tax + local_tax
    monthly_net = max(0, monthly_gross - total_ded)
    return SalaryResult(
        annual_salary_krw=annual_salary_krw,
        monthly_gross_krw=monthly_gross,
        national_pension_krw=national_pension,
        health_insurance_krw=health_ins,
        long_term_care_krw=long_term_care,
        employment_insurance_krw=employment_ins,
        income_tax_krw=income_tax,
        local_income_tax_krw=local_tax,
        total_deduction_krw=total_ded,
        monthly_net_krw=monthly_net,
    )


def calculate_kr_severance(monthly_salary_krw: int, years: int) -> dict[str, int]:
    """Calculate statutory Korean severance pay & estimated unemployment benefit."""
    if monthly_salary_krw <= 0 or years <= 0:
        raise ValueError("monthly_salary_krw and years must be > 0")
    days = years * 365
    daily_avg = (monthly_salary_krw * 3) / 91.0
    severance_gross = int(round(daily_avg * 30 * (days / 365.0)))
    # 실업급여 일액 (평균임금 60%, 상한 66,000원 / 하한 64,192원 기준 근사)
    daily_unemp = min(66_000, max(64_192, int(round(daily_avg * 0.6))))
    benefit_days = 120 if years < 1 else (150 if years < 3 else (180 if years < 5 else (210 if years < 10 else 240)))
    return {
        "severance_gross_krw": severance_gross,
        "daily_unemployment_krw": daily_unemp,
        "unemployment_days": benefit_days,
        "total_unemployment_krw": daily_unemp * benefit_days,
    }


def calculate_kr_realestate_cost(price_krw: int, houses_owned: int = 1) -> dict[str, float | int]:
    """Calculate Korean residential acquisition tax + brokerage fee cap."""
    if price_krw <= 0:
        raise ValueError("price_krw must be > 0")
    # 취득세율 (1주택: 6억 이하 1%, 6~9억 선형 1~3%, 9억 초과 3% / 2주택 8% / 3주택+ 12% 조정기준 참고)
    if houses_owned == 1:
        if price_krw <= 600_000_000:
            acq_rate = 0.01
        elif price_krw <= 900_000_000:
            acq_rate = ((price_krw / 100_000_000) * (2 / 3) - 3) / 100.0
        else:
            acq_rate = 0.03
    elif houses_owned == 2:
        acq_rate = 0.08
    else:
        acq_rate = 0.12

    acq_tax = int(round(price_krw * acq_rate))
    local_edu_tax = int(round(acq_tax * 0.10))
    total_tax = acq_tax + local_edu_tax

    # 주택 매매 중개보수 상한요율
    if price_krw < 200_000_000:
        broker_rate = 0.005
    elif price_krw < 900_000_000:
        broker_rate = 0.004
    elif price_krw < 1_200_000_000:
        broker_rate = 0.005
    elif price_krw < 1_500_000_000:
        broker_rate = 0.006
    else:
        broker_rate = 0.007
    brokerage_fee = int(round(price_krw * broker_rate))
    return {
        "acq_rate_pct": round(acq_rate * 100, 2),
        "acq_tax_krw": acq_tax,
        "local_edu_tax_krw": local_edu_tax,
        "total_tax_krw": total_tax,
        "broker_rate_pct": round(broker_rate * 100, 2),
        "brokerage_fee_krw": brokerage_fee,
        "total_closing_cost_krw": total_tax + brokerage_fee,
    }


def calculate_kr_auto_finance(
    car_price_krw: int,
    months: int,
    annual_rate_pct: float = 5.5,
    down_payment_pct: float = 20.0,
) -> dict[str, int]:
    """Calculate Korean car acquisition tax (7% passenger) + monthly installment."""
    if car_price_krw <= 0 or months <= 0:
        raise ValueError("car_price_krw and months must be > 0")
    # 비영업용 승용차 취득세 7% (공급가액 기준 = 차량가 / 1.1 * 0.07)
    acq_tax = int(round((car_price_krw / 1.1) * 0.07))
    down_payment = int(round(car_price_krw * (down_payment_pct / 100.0)))
    loan_principal = max(0, car_price_krw - down_payment)
    mr = (annual_rate_pct / 100.0) / 12.0
    if mr == 0 or loan_principal == 0:
        monthly = int(round(loan_principal / months))
    else:
        factor = (1.0 + mr) ** months
        monthly = int(round(loan_principal * (mr * factor) / (factor - 1.0)))
    total_interest = max(0, monthly * months - loan_principal)
    return {
        "acq_tax_krw": acq_tax,
        "down_payment_krw": down_payment,
        "loan_principal_krw": loan_principal,
        "monthly_payment_krw": monthly,
        "total_interest_krw": total_interest,
    }


def calculate_usd_mortgage(principal_usd: int, years: int, annual_rate_pct: float = 6.25) -> dict[str, int]:
    """Calculate US fixed-rate mortgage monthly P&I payment and total interest."""
    months = years * 12
    mr = (annual_rate_pct / 100.0) / 12.0
    factor = (1.0 + mr) ** months
    pmt = int(round(principal_usd * (mr * factor) / (factor - 1.0)))
    total_paid = pmt * months
    return {
        "monthly_payment_usd": pmt,
        "total_interest_usd": max(0, total_paid - principal_usd),
        "total_payment_usd": total_paid,
    }


def calculate_usd_compound(
    initial_usd: int,
    monthly_contrib_usd: int,
    years: int,
    annual_return_pct: float = 8.0,
) -> dict[str, int]:
    """Calculate US compound interest / 401(k) future value."""
    months = years * 12
    mr = (annual_return_pct / 100.0) / 12.0
    fv_initial = initial_usd * ((1.0 + mr) ** months)
    fv_contrib = monthly_contrib_usd * (((1.0 + mr) ** months - 1.0) / mr)
    total_val = int(round(fv_initial + fv_contrib))
    total_contrib = initial_usd + monthly_contrib_usd * months
    return {
        "future_value_usd": total_val,
        "total_contributions_usd": total_contrib,
        "total_growth_usd": max(0, total_val - total_contrib),
    }


def _earned_income_deduction(total_salary: int) -> int:
    """근로소득공제(소득세법 제47조), 한도 2,000만 원."""
    t = total_salary
    if t <= 5_000_000:
        d = t * 0.7
    elif t <= 15_000_000:
        d = 3_500_000 + (t - 5_000_000) * 0.4
    elif t <= 45_000_000:
        d = 7_500_000 + (t - 15_000_000) * 0.15
    elif t <= 100_000_000:
        d = 12_000_000 + (t - 45_000_000) * 0.05
    else:
        d = 14_750_000 + (t - 100_000_000) * 0.02
    return int(min(d, 20_000_000))


def _progressive_tax(base: int, brackets: list[list[Any]]) -> int:
    for upper, rate_, progressive in brackets:
        if upper is None or base <= upper:
            return max(0, int(round(base * rate_ - progressive)))
    return 0


def _earned_income_tax_credit(calculated_tax: int, total_salary: int) -> int:
    """근로소득세액공제(소득세법 제59조) 근사."""
    if calculated_tax <= 1_300_000:
        credit = calculated_tax * 0.55
    else:
        credit = 715_000 + (calculated_tax - 1_300_000) * 0.30
    if total_salary <= 33_000_000:
        limit = 740_000
    elif total_salary <= 70_000_000:
        limit = max(660_000, 740_000 - (total_salary - 33_000_000) * 0.008)
    else:
        limit = max(500_000, 660_000 - (total_salary - 70_000_000) * 0.5)
    return int(min(credit, limit))


@dataclass(frozen=True)
class YearEndRefundResult:
    total_salary_krw: int
    taxable_base_krw: int
    calculated_tax_krw: int
    determined_tax_krw: int  # 결정세액(지방소득세 포함)
    prepaid_tax_krw: int  # 기납부세액(지방소득세 포함)
    refund_krw: int  # 양수 = 환급 예상, 음수 = 추가 납부 예상


def calculate_year_end_refund(
    total_salary_krw: int,
    prepaid_income_tax_krw: int,
    *,
    dependents: int = 1,
    pension_account_krw: int = 0,
    year: int | None = None,
) -> YearEndRefundResult:
    """연말정산 환급 예상(예시 가정: 신용카드·의료비·교육비·자녀 공제 제외).

    prepaid_income_tax_krw는 1년간 원천징수된 소득세(지방소득세 제외) 합계다.
    """
    if total_salary_krw <= 0 or prepaid_income_tax_krw < 0 or dependents < 1:
        raise ValueError("invalid input")
    r = load_rates(year)["rates"]
    monthly = total_salary_krw / 12
    social = 12 * (
        min(monthly, r["national_pension_base_cap_krw"]["value"]) * r["national_pension_employee"]["value"]
        + monthly * r["health_insurance_employee"]["value"] * (1 + r["long_term_care_of_health"]["value"])
        + monthly * r["employment_insurance_employee"]["value"]
    )
    earned_income = total_salary_krw - _earned_income_deduction(total_salary_krw)
    base = max(0, int(earned_income - dependents * r["basic_deduction_per_person_krw"]["value"] - social))
    calculated = _progressive_tax(base, r["income_tax_brackets"]["value"])
    credit = _earned_income_tax_credit(calculated, total_salary_krw)
    pension_rate = 0.15 if total_salary_krw <= 55_000_000 else 0.12
    pension_credit = int(min(pension_account_krw, r["pension_account_credit_limit_krw"]["value"]) * pension_rate)
    determined = max(0, calculated - credit - pension_credit - r["standard_tax_credit_krw"]["value"])
    local = r["local_income_tax_of_income_tax"]["value"]
    determined_total = int(round(determined * (1 + local)))
    prepaid_total = int(round(prepaid_income_tax_krw * (1 + local)))
    return YearEndRefundResult(
        total_salary_krw=total_salary_krw,
        taxable_base_krw=base,
        calculated_tax_krw=calculated,
        determined_tax_krw=determined_total,
        prepaid_tax_krw=prepaid_total,
        refund_krw=prepaid_total - determined_total,
    )
