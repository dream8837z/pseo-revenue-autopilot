"""Representative-page blocks (R-04, P-11).

Each representative page gets one unique data block (``data-unique-block``), a worked example,
cautions, a source table and a method section (``id="method"``). When the data is missing the
unique block is not rendered and the index policy marks the page noindex.
"""

from __future__ import annotations

import html
from typing import Any, Iterable

from pseo_engine.calculators import calculate_deposit, calculate_loan
from pseo_engine.extra_calculators import calculate_kr_salary

# Representative page per directory (used when no GSC CSV is available, R-02).
REPRESENTATIVES: dict[str, str] = {
    "deposit": "deposit/deposit-5000man-12m.html",
    "saving": "saving/saving-100man-12m.html",
    "loan": "loan/mortgage-3eok-30y.html",
    "salary": "salary/salary-5000man.html",
    "severance": "severance/sev-350man-5y.html",
}

esc = html.escape


def _won(n: float) -> str:
    return f"{int(round(n)):,}원"


def _source_table(rows: Iterable[tuple[str, str, str]]) -> str:
    body = "".join(
        f"<tr><td>{esc(a)}</td><td>{esc(b)}</td><td>{esc(c)}</td></tr>" for a, b, c in rows
    )
    return (
        '<section class="card" id="sources"><h2>출처와 기준일</h2>'
        '<div class="table-wrap" tabindex="0" role="region" aria-label="출처 표">'
        "<table><caption>계산에 쓴 데이터</caption><thead><tr><th>데이터</th><th>기관</th><th>기준일</th></tr></thead>"
        f"<tbody>{body}</tbody></table></div></section>"
    )


def deposit_rep_block(deposits: list[Any], as_of: str, is_live: bool) -> str:
    top = sorted(deposits, key=lambda p: p.max_rate_pct, reverse=True)[:10]
    unique = ""
    if top and is_live:
        rows = "".join(
            f"<tr><td>{i}</td><td>{esc(p.bank_name)}</td><td>{esc(p.product_name)}</td>"
            f'<td class="num">{p.base_rate_pct:.2f}%</td><td class="num">{p.max_rate_pct:.2f}%</td></tr>'
            for i, p in enumerate(top, 1)
        )
        unique = (
            '<section class="card" data-unique-block="deposit-bank-top10"><h2>은행별 정기예금 최고 금리 상위 10</h2>'
            '<div class="table-wrap" tabindex="0" role="region" aria-label="은행별 금리 상위 10">'
            f"<table><caption>금융감독원 금융상품통합비교공시 공시 · 기준일 {esc(as_of)}</caption>"
            "<thead><tr><th>순위</th><th>금융회사</th><th>상품</th><th>기본</th><th>최고</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div></section>"
        )
    rate = top[0].max_rate_pct if top else 3.0
    ex = calculate_deposit(50_000_000, 12, rate, "general")
    return unique + f"""
<section class="card" id="example"><h2>계산 예시</h2>
<p>5,000만 원을 연 {rate:.2f}%로 12개월 맡기면 세전 이자는 {_won(ex.gross_interest_krw)}이고, 이자소득세 15.4%({_won(ex.tax_krw)})를 빼면 세후 이자는 {_won(ex.net_interest_krw)}예요.</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>
<li>최고 금리는 우대 조건을 모두 채웠을 때의 값이에요. 조건은 상품 설명서에서 확인해 주세요.</li>
<li>중도해지하면 약정 금리보다 낮은 중도해지 이율이 적용돼요.</li>
<li>예금자보호는 금융회사별 1인당 원금과 이자를 합쳐 1억 원까지예요.</li></ul></section>
{_source_table([("정기예금 금리", "금융감독원 금융상품통합비교공시", as_of), ("이자소득세율 15.4%", "소득세법·지방세법", "2026-01-01")])}
<section class="card" id="method"><h2>계산 방법</h2>
<p>단리 정기예금 이자는 원금 × 연 이율 × 개월 수 ÷ 12로 구해요. 세후 이자는 세전 이자에서 이자소득세(일반과세 15.4%, 세금우대 9.5%, 비과세 0%)를 뺀 값이고, 만기 수령액은 원금에 세후 이자를 더한 금액이에요.</p></section>
"""


def loan_rep_block(amount: int, months: int, label: str, as_of: str) -> str:
    rows = []
    for r in (3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0):
        res = calculate_loan(amount, months, r, "equal_installment")
        rows.append(
            f'<tr><td class="num">{r:.1f}%</td><td class="num">{_won(res.first_month_payment_krw)}</td>'
            f'<td class="num">{_won(res.total_interest_krw)}</td></tr>'
        )
    years = months // 12
    ex = calculate_loan(amount, months, 4.0, "equal_installment")
    return f"""
<section class="card" data-unique-block="loan-rate-brackets"><h2>금리 구간별 월 상환액({esc(label)} {amount // 10_000:,}만 원 · {years}년 · 원리금균등)</h2>
<div class="table-wrap" tabindex="0" role="region" aria-label="금리 구간별 상환표">
<table><caption>연 금리별 월 상환액과 총 이자</caption><thead><tr><th>연 금리</th><th>월 상환액</th><th>총 이자</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></section>
<section class="card" id="example"><h2>계산 예시</h2>
<p>{amount // 10_000:,}만 원을 연 4.0%, {years}년 원리금균등으로 빌리면 매달 {_won(ex.first_month_payment_krw)}을 갚고 총 이자는 {_won(ex.total_interest_krw)}예요.</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>
<li>실제 금리는 신용점수·LTV·DSR·우대 조건에 따라 달라져요.</li>
<li>중도상환수수료와 인지세·보증료는 이 계산에 넣지 않았어요.</li>
<li>변동금리는 기준금리 변동에 따라 월 상환액이 바뀌어요.</li></ul></section>
{_source_table([("주택담보대출 금리", "금융감독원 금융상품통합비교공시", as_of), ("상환 공식", "원리금균등·원금균등·만기일시 표준 공식", as_of)])}
<section class="card" id="method"><h2>계산 방법</h2>
<p>원리금균등 월 상환액은 원금 × 월이율 × (1+월이율)^개월 ÷ ((1+월이율)^개월 − 1)로 구해요. 원금균등은 매달 같은 원금에 남은 잔액의 이자를 더하고, 만기일시는 매달 이자만 내고 마지막 달에 원금을 갚아요.</p></section>
"""


def salary_rep_block(year: int) -> str:
    rows = []
    for sal in (30_000_000, 40_000_000, 50_000_000, 60_000_000, 70_000_000, 80_000_000, 100_000_000):
        r = calculate_kr_salary(sal, year=year)
        social = r.national_pension_krw + r.health_insurance_krw + r.long_term_care_krw + r.employment_insurance_krw
        tax = r.income_tax_krw + r.local_income_tax_krw
        rows.append(
            f'<tr><td class="num">{sal // 10_000:,}만 원</td><td class="num">{_won(social)}</td>'
            f'<td class="num">{_won(tax)}</td><td class="num">{_won(r.monthly_net_krw)}</td></tr>'
        )
    ex = calculate_kr_salary(50_000_000, year=year)
    return f"""
<section class="card" data-unique-block="salary-brackets"><h2>{year}년 연봉 구간별 월 공제표</h2>
<div class="table-wrap" tabindex="0" role="region" aria-label="연봉 구간별 공제표">
<table><caption>비과세 식대 월 20만 원, 부양가족 본인 1명 가정</caption><thead><tr><th>연봉</th><th>4대보험</th><th>소득세·지방세</th><th>월 실수령</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></section>
<section class="card" id="example"><h2>계산 예시</h2>
<p>연봉 5,000만 원이면 세전 월급 {_won(ex.monthly_gross_krw)}에서 4대보험과 세금 {_won(ex.total_deduction_krw)}을 빼 월 실수령액은 약 {_won(ex.monthly_net_krw)}이에요.</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>
<li>소득세는 간이세액표를 단순화한 근사값이라 실제 원천징수액과 다를 수 있어요.</li>
<li>부양가족 수, 비과세 수당, 회사별 공제 항목에 따라 결과가 달라져요.</li>
<li>정확한 연간 세금은 연말정산에서 확정돼요.</li></ul></section>
{_source_table([("4대보험 요율", "보건복지부·고용노동부 고시", f"{year}-01-01"), ("종합소득세율", "소득세법 제55조", "2023-01-01")])}
<section class="card" id="method"><h2>계산 방법</h2>
<p>월 과세 급여(세전 월급 − 비과세)에 국민연금·건강보험·고용보험 근로자 요율을 곱하고, 장기요양보험은 건강보험료에 요율을 곱해요. 소득세는 연 과세 급여 구간별 근사 세율로 구해 12로 나누고, 지방소득세는 소득세의 10%예요.</p></section>
"""
