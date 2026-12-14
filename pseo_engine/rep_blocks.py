"""Representative-page enrichment blocks (R-04, V2).

Each of the 30 curated representative calculators gets:
- one ``data-unique-block`` section with a comparison table and a responsive inline SVG chart
- worked example (``id="example"``), cautions (``id="cautions"``), source table (``id="sources"``),
  and calculation method (``id="method"``)
- links to related deep financial/tax guides under ``guides/``

When live data is unavailable (``is_live=False``), data-dependent representatives (deposit, apt)
omit ``data-unique-block`` so the index policy marks them ``noindex``.
"""

from __future__ import annotations

import html
from typing import Any, Iterable

from pseo_engine.calculators import calculate_deposit, calculate_loan, calculate_saving
from pseo_engine.charts import bar_chart_svg, column_chart_svg
from pseo_engine.extra_calculators import (
    calculate_kr_auto_finance,
    calculate_kr_realestate_cost,
    calculate_kr_salary,
    calculate_kr_severance,
    calculate_year_end_refund,
)
from pseo_engine.rates import load_rates, settlement_year

# Backward-compatible directory representative map
REPRESENTATIVES: dict[str, str] = {
    "deposit": "deposit/deposit-5000man-12m.html",
    "saving": "saving/saving-100man-12m.html",
    "invest": "invest/dca-100man-20y-7pct.html",
    "loan": "loan/mortgage-3eok-30y.html",
    "salary": "salary/salary-5000man.html",
    "severance": "severance/sev-350man-5y.html",
    "tax": "tax/gift-adult-child-1eok.html",
    "apt": "apt/gangnam.html",
    "cheongyak": "cheongyak/all.html",
    "realestate": "realestate/re-12eok-1h.html",
    "subsidy": "subsidy/all-youth.html",
    "startup": "startup/all.html",
    "medical": "medical/all.html",
    "auto": "auto/auto-3000man-36m.html",
    "life": "life/pension-350man-20y.html",
    "convert": "convert/area-84m2-to-pyeong.html",
    "tools": "tools/json-formatter.html",
}

# Exact 30 curated representative pages kept in sitemap.xml alongside home, 7 hubs, guides index, 12 guides
REPRESENTATIVE_TOOLS: tuple[str, ...] = (
    # Savings (5)
    "deposit/deposit-5000man-12m.html",
    "deposit/deposit-10000man-12m.html",
    "saving/saving-100man-12m.html",
    "invest/dca-100man-20y-7pct.html",
    "invest/avg-10000-20000.html",
    # Loan (3)
    "loan/mortgage-3eok-30y.html",
    "loan/mortgage-5eok-20y.html",
    "loan/jeonse-2eok-2y.html",
    # Salary / Tax (6)
    "salary/salary-5000man.html",
    "salary/year-end-refund.html",
    "severance/sev-350man-5y.html",
    "tax/gift-adult-child-1eok.html",
    "tax/freelance-5000man.html",
    "tax/capgains-10000man-3y.html",
    # Real Estate (3)
    "apt/gangnam.html",
    "cheongyak/all.html",
    "realestate/re-12eok-1h.html",
    # Gov Support (4)
    "subsidy/all-youth.html",
    "subsidy/all-family.html",
    "subsidy/all-smallbiz.html",
    "startup/all.html",
    # Life (5)
    "medical/all.html",
    "auto/auto-3000man-36m.html",
    "life/customs-150-200usd.html",
    "life/pension-350man-20y.html",
    "life/jw-10000man-45.html",
    # Convert / Tools (4)
    "convert/area-84m2-to-pyeong.html",
    "convert/bmi-kr-172cm-62kg.html",
    "tools/image-converter.html",
    "tools/json-formatter.html",
)
REPRESENTATIVE_SET: frozenset[str] = frozenset(REPRESENTATIVE_TOOLS)

esc = html.escape

_PREFIX_REP: tuple[tuple[str, str], ...] = (
    ("deposit/deposit-10000man", "deposit/deposit-10000man-12m.html"),
    ("deposit/", "deposit/deposit-5000man-12m.html"),
    ("saving/", "saving/saving-100man-12m.html"),
    ("invest/dca-", "invest/dca-100man-20y-7pct.html"),
    ("invest/avg-", "invest/avg-10000-20000.html"),
    ("loan/jeonse-", "loan/jeonse-2eok-2y.html"),
    ("loan/mortgage-5eok", "loan/mortgage-5eok-20y.html"),
    ("loan/", "loan/mortgage-3eok-30y.html"),
    ("salary/year-end", "salary/year-end-refund.html"),
    ("salary/", "salary/salary-5000man.html"),
    ("severance/", "severance/sev-350man-5y.html"),
    ("tax/gift-", "tax/gift-adult-child-1eok.html"),
    ("tax/freelance-", "tax/freelance-5000man.html"),
    ("tax/capgains-", "tax/capgains-10000man-3y.html"),
    ("apt/", "apt/gangnam.html"),
    ("cheongyak/", "cheongyak/all.html"),
    ("realestate/", "realestate/re-12eok-1h.html"),
    ("subsidy/", "subsidy/all-youth.html"),
    ("startup/", "startup/all.html"),
    ("medical/", "medical/all.html"),
    ("auto/", "auto/auto-3000man-36m.html"),
    ("life/customs-", "life/customs-150-200usd.html"),
    ("life/pension-", "life/pension-350man-20y.html"),
    ("life/jw-", "life/jw-10000man-45.html"),
    ("convert/area-", "convert/area-84m2-to-pyeong.html"),
    ("convert/bmi-kr-", "convert/bmi-kr-172cm-62kg.html"),
    ("convert/bmi-en-", "convert/bmi-kr-172cm-62kg.html"),
    ("convert/margin-", "invest/dca-100man-20y-7pct.html"),
    ("tools/image-", "tools/image-converter.html"),
    ("tools/", "tools/json-formatter.html"),
    ("en/mortgage-", "loan/mortgage-3eok-30y.html"),
    ("en/compound-", "invest/dca-100man-20y-7pct.html"),
    ("en-pro/us-auto-", "auto/auto-3000man-36m.html"),
    ("en-pro/hourly-", "salary/salary-5000man.html"),
    ("en-pro/saas-", "invest/dca-100man-20y-7pct.html"),
    ("en-tools/", "tools/json-formatter.html"),
)


def representative_for_rel(rel: str) -> str:
    """Return the closest representative calculator path (dist-relative) for any page path."""
    clean = rel.lstrip("/")
    if clean in REPRESENTATIVE_SET:
        return clean
    if clean.startswith("subsidy/"):
        if "family" in clean:
            return "subsidy/all-family.html"
        if "smallbiz" in clean:
            return "subsidy/all-smallbiz.html"
        return "subsidy/all-youth.html"
    for prefix, target in _PREFIX_REP:
        if clean.startswith(prefix):
            return target
    return "index.html"


def _won(n: float) -> str:
    return f"{int(round(n)):,}원"


def _man_label(n: float) -> str:
    m = round(n / 10_000)
    if m >= 10_000 and m % 10_000 == 0:
        return f"{m // 10_000}억"
    return f"{m:,}만"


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


def _guide_links_section(guides: list[tuple[str, str]]) -> str:
    items = "".join(f'<li><a href="../guides/{esc(slug)}">{esc(title)}</a></li>' for slug, title in guides)
    return (
        '<section class="card guide-links"><h2>관련 심층 가이드</h2>'
        f"<ul>{items}</ul></section>"
    )


def deposit_rep_block(deposits: list[Any], as_of: str, is_live: bool, *, amount: int = 50_000_000) -> str:
    top = sorted(deposits, key=lambda p: p.max_rate_pct, reverse=True)[:10]
    rate = top[0].max_rate_pct if top else 3.0
    if amount >= 100_000_000:
        ex12 = calculate_deposit(amount, 12, rate, "general")
        ex_half = calculate_deposit(50_000_000, 12, rate, "general")
        unique = ""
        if top and is_live:
            term_rows = []
            chart_cols = []
            for m in (6, 12, 24, 36):
                r_m = calculate_deposit(amount, m, rate, "general")
                term_rows.append(
                    f"<tr><td>{m}개월</td>"
                    f'<td class="num">{_won(r_m.gross_interest_krw)}</td>'
                    f'<td class="num">{_won(r_m.tax_krw)}</td>'
                    f'<td class="num">{_won(r_m.net_interest_krw)}</td>'
                    f'<td class="num">{_won(r_m.maturity_amount_krw)}</td></tr>'
                )
                cls = "ygg-bar" if m == 12 else ("ygg-bar--ok" if m >= 24 else "ygg-bar--muted")
                chart_cols.append((f"{m}개월", float(r_m.net_interest_krw), _man_label(r_m.net_interest_krw) + "원", cls))
            chart = column_chart_svg(
                f"1억 원 거치식 예금 만기별 세후 이자 추이 (연 {rate:.2f}%)",
                chart_cols,
                caption=f"일반과세 15.4% 원천징수 후 단리 환산 ({as_of})",
            )
            unique = (
                '<section class="card" data-unique-block="deposit-1eok-strategy">'
                "<h2>1억 원 정기예금 만기별·분산예치 전략 비교</h2>"
                f"{chart}"
                '<div class="table-wrap table-wrap--wide" tabindex="0" role="region" aria-label="1억 원 예금 만기별 비교표">'
                f"<table><caption>연 {rate:.2f}% 일반과세 15.4% 가정 · 기준일 {esc(as_of)}</caption>"
                "<thead><tr><th>예치 기간</th><th>세전 이자</th><th>이자소득세</th><th>세후 수령 이자</th><th>만기 총 수령액</th></tr></thead>"
                f"<tbody>{''.join(term_rows)}</tbody></table></div></section>"
            )
        guides = _guide_links_section([
            ("deposit-vs-saving-guide.html", "예금 vs 적금 실질 수익률 비교와 과세유형 선택 가이드"),
            ("isa-dca-compound-guide.html", "ISA·연금저축 적립식 복리와 세제혜택 비교 가이드"),
        ])
        return unique + f"""
<section class="card" id="example"><h2>1억 원 분산예치·과세 시뮬레이션 예시</h2>
<p>1억 원을 연 {rate:.2f}%로 12개월 한 계좌에 넣으면 세전 이자는 {_won(ex12.gross_interest_krw)}, 세후 이자는 {_won(ex12.net_interest_krw)}이며 만기 총액은 원금과 이자를 합쳐 1억 원을 초과합니다. 반면 서로 다른 두 금융회사에 5,000만 원씩 나누어 예치하면 계좌당 세후 이자 {_won(ex_half.net_interest_krw)}가 발생해 원리금 합산이 각각 1억 원 한도 안에서 보호됩니다.</p></section>
<section class="card" id="cautions"><h2>고액 거치식 예금 가입 전 확인사항</h2><ul>
<li>예금자보호법상 금융회사별 1인당 보호 한도는 원금과 소정의 이자를 합쳐 1억 원까지이므로, 이자 포함 초과분 보호를 원하면 은행을 나누어 예치하는 편이 안전합니다.</li>
<li>연간 타 이자·배당소득을 합산해 2,000만 원을 넘으면 금융소득종합과세 대상이 되므로 만기 연도 귀속 시점을 분산해 두는 것이 유리합니다.</li>
<li>만기 전 급전이 필요할 경우 전액 해지보다 일부해지 가능 상품이나 분할 예치를 활용하면 약정이율 손실을 줄일 수 있습니다.</li></ul></section>
{_source_table([
    ("정기예금 최고금리", "금융감독원 금융상품통합비교공시", as_of),
    ("예금자보호 한도 기준", "예금보험공사", "2026-01-01"),
    ("금융소득종합과세 기준", "국세청 소득세법", "2026-01-01"),
])}
<section class="card" id="method"><h2>만기별 환산 및 과세 계산 원리</h2>
<p>단리 예치 시 기간별 세전 이자는 원금 1억 원 × 연이율 × (예치 개월 ÷ 12)로 산출합니다. 원천징수 단계에서는 일반과세 15.4%(소득세 14% + 지방소득세 1.4%)를 차감하고, 세금우대·비과세 종합저축 대상자는 자격 요건을 충족한 계좌 한도 내에서 낮은 세율을 적용해 실수령액을 구합니다.</p></section>
{guides}
"""

    ex = calculate_deposit(amount, 12, rate, "general")
    chart = ""
    if top:
        chart_rows = [
            (p.bank_name[:8], p.max_rate_pct, f"{p.max_rate_pct:.2f}%", "ygg-bar" if i == 0 else "ygg-bar--muted")
            for i, p in enumerate(top[:5])
        ]
        chart = bar_chart_svg(
            "상위 예금 상품 최고 금리 비교 (%)",
            chart_rows,
            caption=f"금융감독원 금융상품통합비교공시 공시 기준 ({as_of})",
        )
    unique = ""
    if top and is_live:
        rows = "".join(
            f"<tr><td>{i}</td><td>{esc(p.bank_name)}</td><td>{esc(p.product_name)}</td>"
            f'<td class="num">{p.base_rate_pct:.2f}%</td><td class="num">{p.max_rate_pct:.2f}%</td></tr>'
            for i, p in enumerate(top, 1)
        )
        unique = (
            '<section class="card" data-unique-block="deposit-bank-top10"><h2>은행별 정기예금 최고 금리 상위 10</h2>'
            f"{chart}"
            '<div class="table-wrap" tabindex="0" role="region" aria-label="은행별 금리 상위 10">'
            f"<table><caption>금융감독원 금융상품통합비교공시 공시 · 기준일 {esc(as_of)}</caption>"
            "<thead><tr><th>순위</th><th>금융회사</th><th>상품</th><th>기본</th><th>최고</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></div></section>"
        )
    amt_txt = f"{amount // 10_000:,}만 원"
    guides = _guide_links_section([
        ("deposit-vs-saving-guide.html", "예금 vs 적금 실질 수익률 비교와 과세유형 선택 가이드"),
        ("isa-dca-compound-guide.html", "ISA·연금저축 적립식 복리와 세제혜택 비교 가이드"),
    ])
    return unique + f"""
<section class="card" id="example"><h2>계산 예시</h2>
<p>{amt_txt}을 연 {rate:.2f}%로 12개월 맡기면 세전 이자는 {_won(ex.gross_interest_krw)}이고, 이자소득세 15.4%({_won(ex.tax_krw)})를 빼면 세후 이자는 {_won(ex.net_interest_krw)}예요.</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>
<li>최고 금리는 우대 조건을 모두 채웠을 때의 값이에요. 조건은 상품 설명서에서 확인해 주세요.</li>
<li>중도해지하면 약정 금리보다 낮은 중도해지 이율이 적용돼요.</li>
<li>예금자보호는 금융회사별 1인당 원금과 이자를 합쳐 1억 원까지예요.</li></ul></section>
{_source_table([("정기예금 금리", "금융감독원 금융상품통합비교공시", as_of), ("이자소득세율 15.4%", "소득세법·지방세법", "2026-01-01")])}
<section class="card" id="method"><h2>계산 방법</h2>
<p>단리 정기예금 이자는 원금 × 연 이율 × 개월 수 ÷ 12로 구해요. 세후 이자는 세전 이자에서 이자소득세(일반과세 15.4%, 세금우대 9.5%, 비과세 0%)를 뺀 값이고, 만기 수령액은 원금에 세후 이자를 더한 금액이에요.</p></section>
{guides}
"""


def saving_rep_block(savings: list[Any], as_of: str) -> str:
    top = sorted(savings, key=lambda p: p.max_rate_pct, reverse=True)[:5]
    rate = top[0].max_rate_pct if top else 4.0
    rows = []
    chart_cols = []
    for tax_code, label in (("general", "일반과세 15.4%"), ("tax_benefit", "세금우대 9.5%"), ("tax_free", "비과세 0%")):
        res = calculate_saving(1_000_000, 12, rate, tax_code)
        rows.append(
            f'<tr><td>{esc(label)}</td><td class="num">{_won(res.total_principal_krw)}</td>'
            f'<td class="num">{_won(res.tax_krw)}</td><td class="num">{_won(res.net_interest_krw)}</td>'
            f'<td class="num">{_won(res.maturity_amount_krw)}</td></tr>'
        )
        chart_cols.append((label.split()[0], float(res.net_interest_krw), _won(res.net_interest_krw),
                           "ygg-bar--ok" if tax_code == "tax_free" else "ygg-bar"))
    chart = column_chart_svg(
        f"월 100만 원 12개월 적금 과세유형별 세후 이자 (연 {rate:.2f}%)",
        chart_cols,
        caption="이자소득세율 차이에 따른 세후 수령 이자 비교",
    )
    ex = calculate_saving(1_000_000, 12, rate, "general")
    guides = _guide_links_section([
        ("deposit-vs-saving-guide.html", "예금 vs 적금 실질 수익률 비교와 과세유형 선택 가이드"),
        ("isa-dca-compound-guide.html", "ISA·연금저축 적립식 복리와 세제혜택 비교 가이드"),
    ])
    return f"""
<section class="card" data-unique-block="saving-tax-brackets"><h2>과세 유형별 월 100만 원 적금 만기 비교 (연 {rate:.2f}%)</h2>
{chart}
<div class="table-wrap table-wrap--wide" tabindex="0" role="region" aria-label="과세 유형별 적금 비교표">
<table><caption>12개월 정액적립식 단리 가정</caption>
<thead><tr><th>과세 유형</th><th>납입 원금</th><th>이자소득세</th><th>세후 이자</th><th>만기 실수령</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></section>
<section class="card" id="example"><h2>계산 예시</h2>
<p>매월 100만 원씩 연 {rate:.2f}%로 12개월 모으면 원금 1,200만 원에 일반과세 세후 이자 {_won(ex.net_interest_krw)}가 붙어 총 {_won(ex.maturity_amount_krw)}을 받아요.</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>
<li>정액적립식 적금은 매달 납입 회차별 잔여 기간만큼만 이자가 붙으므로 총이자는 예금의 약 절반 수준이에요.</li>
<li>월 납입 한도와 우대금리 조건을 상품 가입 전 확인해 주세요.</li></ul></section>
{_source_table([("정기적금 금리", "금융감독원 금융상품통합비교공시", as_of), ("이자소득세율", "소득세법 제129조", "2026-01-01")])}
<section class="card" id="method"><h2>계산 방법</h2>
<p>정액적립식 단리 적금 세전 이자는 월납입액 × (연이율 ÷ 12) × n(n+1) ÷ 2로 계산한 뒤 과세 유형별 세율(15.4%, 9.5%, 0%)을 차감해요.</p></section>
{guides}
"""


def loan_rep_block(amount: int, months: int, label: str, as_of: str) -> str:
    if amount >= 500_000_000 and months == 240:
        years = months // 12
        ei = calculate_loan(amount, months, 4.0, "equal_installment")
        ep = calculate_loan(amount, months, 4.0, "equal_principal")
        bl = calculate_loan(amount, months, 4.0, "bullet")
        methods = [
            ("원리금균등", ei, "ygg-bar"),
            ("원금균등", ep, "ygg-bar--ok"),
            ("만기일시", bl, "ygg-bar--warn"),
        ]
        m_rows = []
        chart_cols = []
        for m_name, res, cls in methods:
            annual_burden = res.first_month_payment_krw * 12
            req_income = round(annual_burden / 0.40)
            m_rows.append(
                f"<tr><td>{esc(m_name)}</td>"
                f'<td class="num">{_won(res.first_month_payment_krw)}</td>'
                f'<td class="num">{_won(res.total_interest_krw)}</td>'
                f'<td class="num">{_won(annual_burden)}</td>'
                f'<td class="num">{_man_label(req_income)}원</td></tr>'
            )
            chart_cols.append((m_name, float(res.total_interest_krw), _man_label(res.total_interest_krw) + "원", cls))
        chart = column_chart_svg(
            f"5억 원 {years}년 상환방식별 총 이자 비교 (연 4.0%)",
            chart_cols,
            caption="원금균등은 초기 납입이 크고 총 이자가 가장 적으며 만기일시는 총 이자 부담이 큽니다",
        )
        guides = _guide_links_section([
            ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교"),
            ("jeonse-vs-wolse-guide.html", "전세대출 vs 월세 손익분기점 및 전환율 계산 가이드"),
        ])
        return f"""
<section class="card" data-unique-block="loan-5eok-dsr-strategy"><h2>5억 원 20년 주담대 상환방식·DSR 40% 역산 비교 (연 4.0%)</h2>
{chart}
<div class="table-wrap table-wrap--wide" tabindex="0" role="region" aria-label="상환방식별 DSR 추정 비교표">
<table><caption>타 부채 없음 · 첫해 월 상환액×12 ÷ 0.40 기준 추정</caption>
<thead><tr><th>상환 방식</th><th>첫달 납입액</th><th>총 누적 이자</th><th>연간 원리금</th><th>DSR 40% 필요 연봉</th></tr></thead>
<tbody>{''.join(m_rows)}</tbody></table></div></section>
<section class="card" id="example"><h2>원금균등 vs 원리금균등 이자 절감 예시</h2>
<p>5억 원을 연 4.0%로 20년 상환할 때 원리금균등 첫달 납입액은 {_won(ei.first_month_payment_krw)}, 총 이자는 {_won(ei.total_interest_krw)}입니다. 반면 원금균등은 첫달 {_won(ep.first_month_payment_krw)}으로 시작해 매달 부담이 줄며 총 이자는 {_won(ep.total_interest_krw)}로 원리금균등보다 {_won(ei.total_interest_krw - ep.total_interest_krw)} 적습니다.</p></section>
<section class="card" id="cautions"><h2>DSR 규제·20년 vs 30년 만기 유의사항</h2><ul>
<li>스트레스 DSR 제도에서는 약정금리에 가산금리를 얹어 한도를 산정하므로 실제 승인 가능 한도는 위 표의 단순 연봉 기준보다 낮게 나올 수 있습니다.</li>
<li>20년 만기는 30년 만기보다 월 납입 부담이 커서 DSR 비율이 빠르게 올라가는 대신 총 누적 이자를 크게 줄일 수 있습니다.</li>
<li>중도상환수수료 면제 비율(보통 연간 최초 대출금의 10% 내외)을 활용하면 원리금균등으로 출발해 여유 자금을 상환해도 이자 절감 효과를 볼 수 있습니다.</li></ul></section>
{_source_table([
    ("주담대 공시 금리", "금융감독원 금융상품통합비교공시", as_of),
    ("DSR 규제 비율", "금융위원회 가계부채 관리기준", "2026-01-01"),
])}
<section class="card" id="method"><h2>DSR 역산 및 상환방식 산출 공식</h2>
<p>필요 연소득은 (첫해 월 상환액 × 12) ÷ 0.40으로 역산해 총부채원리금상환비율 40% 상한 통과 최소 소득을 추정합니다. 원금균등은 매달 원금 5억 원 ÷ 240개월에 잔여 원금 월이자를 더해 시간이 지날수록 상환액이 감소합니다.</p></section>
{guides}
"""

    rows = []
    chart_cols = []
    for r in (3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0):
        res = calculate_loan(amount, months, r, "equal_installment")
        rows.append(
            f'<tr><td class="num">{r:.1f}%</td><td class="num">{_won(res.first_month_payment_krw)}</td>'
            f'<td class="num">{_won(res.total_interest_krw)}</td></tr>'
        )
        if r in (3.0, 4.0, 5.0, 6.0):
            cls = "ygg-bar" if r == 4.0 else ("ygg-bar--warn" if r >= 5.0 else "ygg-bar--ok")
            chart_cols.append((f"{r:.1f}%", float(res.first_month_payment_krw), _won(res.first_month_payment_krw), cls))
    years = months // 12
    ex = calculate_loan(amount, months, 4.0, "equal_installment")
    chart = column_chart_svg(
        f"금리별 월 상환액 비교 ({label} {amount // 10_000:,}만 원 · {years}년)",
        chart_cols,
        caption="원리금균등상환 기준 월 납입 부담 비교",
    )
    guides = _guide_links_section([
        ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교"),
        ("jeonse-vs-wolse-guide.html", "전세대출 vs 월세 손익분기점 및 전환율 계산 가이드"),
    ])
    return f"""
<section class="card" data-unique-block="loan-rate-brackets"><h2>금리 구간별 월 상환액({esc(label)} {amount // 10_000:,}만 원 · {years}년 · 원리금균등)</h2>
{chart}
<div class="table-wrap" tabindex="0" role="region" aria-label="금리 구간별 상환표">
<table><caption>연 금리별 월 상환액과 총 이자</caption><thead><tr><th>연 금리</th><th>월 상환액</th><th>총 이자</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div></section>
<section class="card" id="example"><h2>계산 예시</h2>
<p>{amount // 10_000:,}만 원을 연 4.0%, {years}년 원리금균등으로 빌리면 매달 {_won(ex.first_month_payment_krw)}을 갚고 총 이자는 {_won(ex.total_interest_krw)}예요.</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>
<li>실제 금리는 신용점수·LTV·DSR·우대 조건에 따라 달라져요.</li>
<li>중도상환수수료와 인지세·보증료는 이 계산에 넣지 않았어요.</li>
<li>변동금리는 기준금리 변동에 따라 월 상환액이 바뀌어요.</li></ul></section>
{_source_table([("대출 공시 금리", "금융감독원 금융상품통합비교공시", as_of), ("상환 공식", "원리금균등·원금균등·만기일시 표준 공식", as_of)])}
<section class="card" id="method"><h2>계산 방법</h2>
<p>원리금균등 월 상환액은 원금 × 월이율 × (1+월이율)^개월 ÷ ((1+월이율)^개월 − 1)로 구해요. 원금균등은 매달 같은 원금에 남은 잔액의 이자를 더하고, 만기일시는 매달 이자만 내고 마지막 달에 원금을 갚아요.</p></section>
{guides}
"""


def salary_rep_block(year: int) -> str:
    rows = []
    chart_cols = []
    for sal in (30_000_000, 40_000_000, 50_000_000, 60_000_000, 70_000_000, 80_000_000, 100_000_000):
        r = calculate_kr_salary(sal, year=year)
        social = r.national_pension_krw + r.health_insurance_krw + r.long_term_care_krw + r.employment_insurance_krw
        tax = r.income_tax_krw + r.local_income_tax_krw
        rows.append(
            f'<tr><td class="num">{sal // 10_000:,}만 원</td><td class="num">{_won(social)}</td>'
            f'<td class="num">{_won(tax)}</td><td class="num">{_won(r.monthly_net_krw)}</td></tr>'
        )
        if sal in (30_000_000, 50_000_000, 70_000_000, 100_000_000):
            cls = "ygg-bar" if sal == 50_000_000 else "ygg-bar--muted"
            chart_cols.append((f"{sal // 10_000:,}만", float(r.monthly_net_krw), _man_label(r.monthly_net_krw) + "원", cls))
    ex = calculate_kr_salary(50_000_000, year=year)
    chart = column_chart_svg(
        f"{year}년 연봉 구간별 월 실수령액 비교",
        chart_cols,
        caption="비과세 식대 월 20만 원, 본인 1인 공제 기준",
    )
    guides = _guide_links_section([
        ("salary-deduction-guide.html", "연봉 실수령액 4대보험 요율과 세전·세후 계산 가이드"),
        ("year-end-tax-refund-guide.html", "연말정산 환급 전략과 연금저축·IRP 세액공제 가이드"),
    ])
    return f"""
<section class="card" data-unique-block="salary-brackets"><h2>{year}년 연봉 구간별 월 공제표</h2>
{chart}
<div class="table-wrap table-wrap--wide" tabindex="0" role="region" aria-label="연봉 구간별 공제표">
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
{guides}
"""


def _generic_rep_block(
    *,
    block_id: str,
    title: str,
    chart_html: str,
    table_caption: str,
    headers: list[str],
    rows: list[list[str]],
    example_text: str,
    cautions: list[str],
    sources: list[tuple[str, str, str]],
    method_text: str,
    guides: list[tuple[str, str]],
    emit_unique_attr: bool = True,
) -> str:
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    tbody = "".join(
        "<tr>" + "".join(
            f'<td class="num">{esc(cell)}</td>' if idx > 0 and any(ch.isdigit() for ch in cell) else f"<td>{esc(cell)}</td>"
            for idx, cell in enumerate(row)
        ) + "</tr>"
        for row in rows
    )
    wide = " table-wrap--wide" if len(headers) >= 4 else ""
    uniq_attr = f' data-unique-block="{esc(block_id)}"' if emit_unique_attr else ""
    caut_li = "".join(f"<li>{esc(c)}</li>" for c in cautions)
    return f"""
<section class="card"{uniq_attr}><h2>{esc(title)}</h2>
{chart_html}
<div class="table-wrap{wide}" tabindex="0" role="region" aria-label="{esc(title)}">
<table><caption>{esc(table_caption)}</caption><thead><tr>{th}</tr></thead><tbody>{tbody}</tbody></table>
</div></section>
<section class="card" id="example"><h2>계산 예시</h2><p>{esc(example_text)}</p></section>
<section class="card" id="cautions"><h2>주의사항</h2><ul>{caut_li}</ul></section>
{_source_table(sources)}
<section class="card" id="method"><h2>계산 방법</h2><p>{esc(method_text)}</p></section>
{_guide_links_section(guides)}
"""


def rep_block_for(
    rel: str,
    *,
    as_of: str = "2026-12-03",
    is_live: bool = True,
    deposits: list[Any] | None = None,
    savings: list[Any] | None = None,
    year: int | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    """Return enriched V2 block for any of the 30 curated representative paths."""
    if rel not in REPRESENTATIVE_SET:
        return ""
    yr = year or settlement_year()
    extra = extra or {}

    if rel == "deposit/deposit-5000man-12m.html":
        return deposit_rep_block(deposits or [], as_of, is_live, amount=50_000_000)
    if rel == "deposit/deposit-10000man-12m.html":
        return deposit_rep_block(deposits or [], as_of, is_live, amount=100_000_000)
    if rel == "saving/saving-100man-12m.html":
        return saving_rep_block(savings or [], as_of)
    if rel == "loan/mortgage-3eok-30y.html":
        return loan_rep_block(300_000_000, 360, "주택담보대출", as_of)
    if rel == "loan/mortgage-5eok-20y.html":
        return loan_rep_block(500_000_000, 240, "주택담보대출", as_of)
    if rel == "loan/jeonse-2eok-2y.html":
        return loan_rep_block(200_000_000, 24, "전세자금대출", as_of)
    if rel == "salary/salary-5000man.html":
        return salary_rep_block(yr)

    if rel == "invest/dca-100man-20y-7pct.html":
        def _fv(m: int, y: int, r: float) -> tuple[int, int]:
            mr = r / 100 / 12
            n = y * 12
            fv = round(m * ((1 + mr) ** n - 1) / mr)
            return m * n, fv
        rows, cols = [], []
        for y in (10, 15, 20, 30):
            pr, fv = _fv(1_000_000, y, 7.0)
            rows.append([f"{y}년", _won(pr), _won(fv - pr), _won(fv)])
            cols.append((f"{y}년", float(fv), _man_label(fv), "ygg-bar" if y == 20 else "ygg-bar--muted"))
        pr20, fv20 = _fv(1_000_000, 20, 7.0)
        return _generic_rep_block(
            block_id="invest-dca-brackets",
            title="월 100만 원 적립식 투자 기간별 복리 성장표 (연 7%)",
            chart_html=column_chart_svg("기간별 원금 대비 복리 자산 성장", cols, caption="월복리 세전 가정 · ISA/연금저축 비교 참고"),
            table_caption="매월 말 동일 금액 적립 가정 (수수료·세금 제외)",
            headers=["투자 기간", "총 납입 원금", "복리 수익금", "예상 최종 자산"],
            rows=rows,
            example_text=f"매월 100만 원씩 연 7% 수익률로 20년 모으면 납입 원금 {_won(pr20)}이 복리 효과로 약 {_won(fv20)}이 돼요.",
            cautions=["주식·ETF 적립식 투자는 원금 손실 가능성이 있고 연 수익률은 가정치예요.", "일반 계좌와 ISA·연금저축 계좌는 과세 방식이 달라 세후 수익이 달라져요."],
            sources=[("월복리 미래가치 공식", "금융수학 표준 식", as_of), ("ISA 과세이연", "조세특례제한법 제91조의18", "2026-01-01")],
            method_text="월 적립금 × ((1 + 월이율)^총개월수 − 1) ÷ 월이율 공식으로 세전 복리 최종 자산을 계산해요.",
            guides=[("isa-dca-compound-guide.html", "ISA·연금저축 적립식 복리와 세제혜택 비교 가이드"),
                    ("deposit-vs-saving-guide.html", "예금 vs 적금 실질 수익률 비교와 과세유형 선택 가이드")],
        )

    if rel == "invest/avg-10000-20000.html":
        rows, cols = [], []
        for add_q in (50, 100, 200, 300):
            avg = round((10_000 * 100 + 20_000 * add_q) / (100 + add_q))
            tot = 10_000 * 100 + 20_000 * add_q
            rows.append([f"{add_q}주 추가", f"{100 + add_q}주", _won(avg), _won(tot)])
            cols.append((f"+{add_q}주", float(avg), f"{avg:,}원", "ygg-bar" if add_q == 100 else "ygg-bar--muted"))
        return _generic_rep_block(
            block_id="invest-avg-brackets",
            title="추가 매수 수량별 평균 단가 변화표 (기존 1만 원 100주 + 추가 2만 원)",
            chart_html=column_chart_svg("추가 수량별 평균 단가 변화", cols, caption="기존 100주(10,000원)에 20,000원 추가 매수 시"),
            table_caption="수수료·제세금 제외 산술 가중평균 단가",
            headers=["추가 매수", "총 수량", "최종 평단가", "총 매수 금액"],
            rows=rows,
            example_text="10,000원에 100주를 가진 상태에서 20,000원에 100주를 추가 매수하면 총 200주, 평균 단가는 15,000원이 돼요.",
            cautions=["매매 수수료와 유관기관 제비용, 해외주식 환율은 포함하지 않았어요.", "단순 평균 단가 조정보다 기업 펀더멘털과 비중 관리가 우선이에요."],
            sources=[("가중평균 매입가 공식", "거래대금 합계 ÷ 총 보유수량", as_of)],
            method_text="(기존 단가 × 기존 수량 + 추가 단가 × 추가 수량) ÷ (기존 수량 + 추가 수량)으로 평균 단가를 계산해요.",
            guides=[("isa-dca-compound-guide.html", "ISA·연금저축 적립식 복리와 세제혜택 비교 가이드"),
                    ("gift-and-capgains-tax-guide.html", "증여세·양도소득세 공제 한도와 세율 구간 가이드")],
        )

    if rel == "salary/year-end-refund.html":
        rates = load_rates(yr)
        rows, cols = [], []
        for prepaid in (1_000_000, 2_000_000, 3_000_000, 4_000_000):
            base = calculate_year_end_refund(50_000_000, prepaid, year=yr)
            with_p = calculate_year_end_refund(50_000_000, prepaid, pension_account_krw=6_000_000, year=yr)
            rows.append([_won(prepaid), _won(base.determined_tax_krw),
                         f"{'환급' if base.refund_krw >= 0 else '납부'} {_won(abs(base.refund_krw))}",
                         f"{'환급' if with_p.refund_krw >= 0 else '납부'} {_won(abs(with_p.refund_krw))}"])
            cols.append((_man_label(prepaid), float(max(0, with_p.refund_krw)),
                         _man_label(max(0, with_p.refund_krw)), "ygg-bar--ok" if with_p.refund_krw >= 0 else "ygg-bar--warn"))
        sample = calculate_year_end_refund(50_000_000, 2_000_000, pension_account_krw=6_000_000, year=yr)
        return _generic_rep_block(
            block_id="yearend-pension-brackets",
            title=f"{yr}년 귀속 기납부세액·연금계좌 납입별 환급 시뮬레이션 (총급여 5,000만 원)",
            chart_html=column_chart_svg("연금저축·IRP 600만 원 납입 시 기납부별 예상 환급액", cols, caption="지방소득세 포함 · 본인 기본공제 가정"),
            table_caption="신용카드·의료비·교육비 추가 공제 제외 단순 시뮬레이션",
            headers=["원천징수 소득세", "기본 결정세액", "연금 미납입 시", "연금 600만 납입 시"],
            rows=rows,
            example_text=f"총급여 5,000만 원, 원천징수 소득세 200만 원인 근로자가 연금저축·IRP에 600만 원을 넣으면 세액공제로 약 {_won(abs(sample.refund_krw))} {'환급' if sample.refund_krw >= 0 else '추가 납부'}이 예상돼요.",
            cautions=["신용카드 등 소득공제와 의료비·보험료 특별세액공제는 반영하지 않아 실제 환급액과 차이가 있을 수 있어요.", "실제 신고 전 국세청 홈택스 연말정산 간소화 미리보기를 확인하세요."],
            sources=[("소득세율·세액공제", "소득세법 제55조·제59조의3", f"{yr}-01-01"), ("국세청 연말정산", "국세청 안내", f"{yr}-01-01")],
            method_text="총급여에서 근로소득공제·기본공제·4대보험을 차감한 과세표준에 세율을 적용하고 근로소득세액공제·연금세액공제를 뺀 결정세액과 기납부세액을 비교해요.",
            guides=[("year-end-tax-refund-guide.html", "연말정산 환급 전략과 연금저축·IRP 세액공제 가이드"),
                    ("salary-deduction-guide.html", "연봉 실수령액 4대보험 요율과 세전·세후 계산 가이드")],
        )

    if rel == "severance/sev-350man-5y.html":
        rows, cols = [], []
        for yrs in (1, 3, 5, 10, 15):
            res = calculate_kr_severance(3_500_000, yrs)
            rows.append([f"{yrs}년", _won(res["severance_gross_krw"]), f"{res['unemployment_days']}일", _won(res["total_unemployment_krw"])])
            cols.append((f"{yrs}년", float(res["severance_gross_krw"]), _man_label(res["severance_gross_krw"]),
                         "ygg-bar" if yrs == 5 else "ygg-bar--muted"))
        res5 = calculate_kr_severance(3_500_000, 5)
        return _generic_rep_block(
            block_id="severance-tenure-brackets",
            title="근속연수별 법정 퇴직금 및 실업급여 상한 비교 (월 350만 원 기준)",
            chart_html=column_chart_svg("근속연수별 예상 법정 퇴직금 (세전)", cols, caption="퇴직 전 3개월 평균 임금 월 350만 원 기준"),
            table_caption="퇴직소득세 차감 전 세전 기준 · 실업급여는 비자발적 퇴직 및 고용보험 가입 가정",
            headers=["근속연수", "법정 퇴직금(세전)", "실업급여 일수", "예상 실업급여 총액"],
            rows=rows,
            example_text=f"월 평균 350만 원으로 5년 근속하면 세전 법정 퇴직금은 약 {_won(res5['severance_gross_krw'])}이고, 실업급여 요건 충족 시 {res5['unemployment_days']}일간 총 {_won(res5['total_unemployment_krw'])}을 받을 수 있어요.",
            cautions=["만 55세 미만 퇴직 시 퇴직금은 개인형 퇴직연금(IRP) 계좌로 지급받는 것이 원칙이에요.", "자진 퇴사 등 수급 제한 사유에 해당하면 실업급여가 지급되지 않을 수 있어요."],
            sources=[("퇴직급여 산식", "고용노동부 퇴직급여 제도", as_of), ("구직급여 상·하한액", "고용보험법", as_of)],
            method_text="1일 평균임금(퇴직 전 3개월 임금 ÷ 91일) × 30일 × (계속근로일수 ÷ 365)로 법정 퇴직금을 산정해요.",
            guides=[("severance-irp-guide.html", "퇴직금 산정 공식과 IRP 의무이전·퇴직소득세 절세 가이드"),
                    ("salary-deduction-guide.html", "연봉 실수령액 4대보험 요율과 세전·세후 계산 가이드")],
        )

    if rel == "tax/gift-adult-child-1eok.html":
        def _gift(amt: int, ded: int) -> tuple[int, int]:
            base = max(0, amt - ded)
            brackets = [(100_000_000, 0.1, 0), (500_000_000, 0.2, 10_000_000), (1_000_000_000, 0.3, 60_000_000),
                        (3_000_000_000, 0.4, 160_000_000), (None, 0.5, 460_000_000)]
            calc = 0
            for lim, rate, sub in brackets:
                if lim is None or base <= lim:
                    calc = round(base * rate - sub)
                    break
            return base, round(max(0, calc) * 0.97)
        rows, cols = [], []
        for who, ded in (("배우자(6억)", 600_000_000), ("직계존비속 성년(5천만)", 50_000_000), ("미성년 자녀(2천만)", 20_000_000), ("기타친족(1천만)", 10_000_000)):
            b, tx = _gift(100_000_000, ded)
            rows.append([who, _won(ded), _won(b), _won(tx)])
            cols.append((who.split("(")[0], float(tx), _won(tx), "ygg-bar" if "성년" in who else "ygg-bar--muted"))
        b_ad, tx_ad = _gift(100_000_000, 50_000_000)
        return _generic_rep_block(
            block_id="gift-relation-brackets",
            title="증여자 관계별 1억 원 증여세 비교표 (10년 합산 공제)",
            chart_html=bar_chart_svg("1억 원 증여 시 수증자별 예상 증여세", cols, caption="기한 내 자진신고 세액공제 3% 반영"),
            table_caption="동일인(직계존속) 10년 이내 기증여 합산 0원 가정",
            headers=["수증자 관계", "10년 공제한도", "과세표준", "예상 증여세"],
            rows=rows,
            example_text=f"성년 자녀에게 1억 원을 증여하면 공제 5,000만 원을 뺀 과세표준 {_won(b_ad)}에 10% 세율과 3% 신고세액공제가 적용되어 납부세액은 {_won(tx_ad)}이에요.",
            cautions=["직계존속(부모·조부모)으로부터 10년 내 이미 증여받은 재산이 있다면 합산 과세돼요.", "신고기한(증여일이 속한 달의 말일부터 3개월)이 지나면 3% 공제가 사라지고 가산세가 부과돼요."],
            sources=[("증여재산 공제·세율", "국세청 상속세 및 증여세법", as_of)],
            method_text="(증여재산가액 − 10년 합산 증여재산공제)로 과세표준을 구한 뒤 누진세율(10%~50%)을 적용하고 자진신고 공제 3%를 빼요.",
            guides=[("gift-and-capgains-tax-guide.html", "증여세·양도소득세 공제 한도와 세율 구간 가이드"),
                    ("realestate-acquisition-tax-guide.html", "주택 수별 취득세·생애최초 감면과 중개보수 가이드")],
        )

    if rel == "tax/freelance-5000man.html":
        def _fl(rev: int, exp_pct: int) -> tuple[int, int, int]:
            pre = round(rev * 0.033)
            base = max(0, round(rev * (1 - exp_pct / 100) - 1_500_000))
            brackets = [(14_000_000, 0.06, 0), (50_000_000, 0.15, 1_260_000), (88_000_000, 0.24, 5_760_000), (None, 0.35, 15_440_000)]
            tax = 0
            for lim, rt, sub in brackets:
                if lim is None or base <= lim:
                    tax = round(max(0, (base * rt - sub) * 1.1 - 70_000))
                    break
            return pre, tax, pre - tax
        rows, cols = [], []
        for rev in (24_000_000, 36_000_000, 50_000_000, 75_000_000, 100_000_000):
            pre, fin, diff = _fl(rev, 60)
            lbl = f"{'환급' if diff >= 0 else '납부'} {_won(abs(diff))}"
            rows.append([_won(rev), _won(pre), _won(fin), lbl])
            cols.append((_man_label(rev), float(fin), _man_label(fin), "ygg-bar" if rev == 50_000_000 else "ygg-bar--muted"))
        pre50, fin50, diff50 = _fl(50_000_000, 60)
        return _generic_rep_block(
            block_id="freelance-income-brackets",
            title="프리랜서 연수입 구간별 3.3% 기납부 대비 결정세액 (경비율 60%)",
            chart_html=column_chart_svg("연수입별 예상 종합소득세 결정세액", cols, caption="단순경비율 60%·본인 기본공제 가정 (지방소득세 포함)"),
            table_caption="실제 업종코드별 단순·기준경비율에 따라 필요경비 공제율이 달라져요",
            headers=["연간 수입금액", "3.3% 기납부세액", "예상 결정세액", "차액 (환급/납부)"],
            rows=rows,
            example_text=f"연수입 5,000만 원 프리랜서가 60% 경비율을 인정받으면 3.3% 기납부세액 {_won(pre50)} 대비 결정세액 {_won(fin50)}으로 약 {_won(abs(diff50))} {'환급' if diff50 >= 0 else '추가 납부'}이 예상돼요.",
            cautions=["직전 연도 수입이 업종별 기준금액 이상이면 단순경비율이 아닌 기준경비율이 적용되어 장부 기장이 유리할 수 있어요.", "국민연금 지역가입자와 건강보험료 정산 금액은 별도예요."],
            sources=[("종합소득세율·원천징수", "국세청 소득세법", as_of)],
            method_text="총수입금액 × (1 − 필요경비율)에서 인적공제를 뺀 과세표준에 종합소득세율과 지방소득세(10%)를 곱해 이미 낸 3.3%와 정산해요.",
            guides=[("freelance-tax-guide.html", "프리랜서 3.3% 종합소득세 환급 조건과 경비율 절세 가이드"),
                    ("year-end-tax-refund-guide.html", "연말정산 환급 전략과 연금저축·IRP 세액공제 가이드")],
        )

    if rel == "tax/capgains-10000man-3y.html":
        def _cg(gain: int, years: int) -> tuple[int, int]:
            ded_pct = min(0.30, years * 0.02) if years >= 3 else 0.0
            base = max(0, round(gain * (1 - ded_pct) - 2_500_000))
            brackets = [(14_000_000, 0.06, 0), (50_000_000, 0.15, 1_260_000), (88_000_000, 0.24, 5_760_000), (150_000_000, 0.35, 15_440_000), (None, 0.38, 19_940_000)]
            tax = 0
            for lim, rt, sub in brackets:
                if lim is None or base <= lim:
                    tax = round(max(0, (base * rt - sub) * 1.1))
                    break
            return base, tax
        rows, cols = [], []
        for y in (1, 3, 5, 10, 15):
            b, tx = _cg(100_000_000, y)
            pct = f"{min(30, y * 2) if y >= 3 else 0}%"
            rows.append([f"{y}년 보유", pct, _won(b), _won(tx)])
            cols.append((f"{y}년", float(tx), _man_label(tx), "ygg-bar" if y == 3 else "ygg-bar--muted"))
        b3, tx3 = _cg(100_000_000, 3)
        return _generic_rep_block(
            block_id="capgains-holding-brackets",
            title="보유기간별 장기보유특별공제 및 양도세 비교 (양도차익 1억 원)",
            chart_html=column_chart_svg("보유기간별 예상 양도소득세 (지방세 포함)", cols, caption="일반 부동산 연 2% 장기보유특별공제(최대 30%) 및 기본공제 250만 원 적용"),
            table_caption="1세대 1주택 비과세 미적용 과세 주택/토지 기준",
            headers=["보유기간", "장특공제율", "과세표준", "예상 양도세"],
            rows=rows,
            example_text=f"양도차익 1억 원 자산을 3년 보유하면 장특공제 6%와 기본공제 250만 원을 뺀 과세표준 {_won(b3)}에 대해 지방소득세 포함 {_won(tx3)}이 산출돼요.",
            cautions=["1세대 1주택 실거래가 12억 원 이하 요건을 채우면 양도세가 비과세될 수 있어요.", "다주택 중과 유예 여부와 필요경비 영수증 인정 범위는 세법 개정에 따라 달라져요."],
            sources=[("양도소득세율·장특공제", "국세청 소득세법 제95조·제104조", as_of)],
            method_text="(양도차익 − 장기보유특별공제 − 양도소득 기본공제 250만 원)에 누진세율과 지방소득세 10%를 적용해 계산해요.",
            guides=[("gift-and-capgains-tax-guide.html", "증여세·양도소득세 공제 한도와 세율 구간 가이드"),
                    ("realestate-acquisition-tax-guide.html", "주택 수별 취득세·생애최초 감면과 중개보수 가이드")],
        )

    if rel == "apt/gangnam.html":
        trades = extra.get("trades") or []
        avg_eok = float(extra.get("avg_eok") or 20.0)
        area_m2 = 84.0
        rows, cols = [], []
        for ratio_eok in (max(5.0, round(avg_eok * 0.8, 1)), avg_eok, round(avg_eok * 1.2, 1)):
            ltv_amt = int(ratio_eok * 100_000_000 * 0.6)
            loan_r = calculate_loan(ltv_amt, 360, 4.0, "equal_installment")
            per_py = round((ratio_eok * 100_000_000) / (area_m2 / 3.305785))
            rows.append([f"{ratio_eok:.1f}억 원", _won(per_py), _won(ltv_amt), _won(loan_r.first_month_payment_krw)])
            cols.append((f"{ratio_eok:.1f}억", float(loan_r.first_month_payment_krw), _man_label(loan_r.first_month_payment_krw),
                         "ygg-bar" if abs(ratio_eok - avg_eok) < 0.1 else "ygg-bar--muted"))
        # NOTE: data-unique-block on apt/gangnam is controlled by apt-trades in public_hubs when live;
        # keep supplementary block without data-unique-block so missing live data properly triggers R-04 noindex!
        ex_loan = calculate_loan(int(avg_eok * 100_000_000 * 0.6), 360, 4.0, "equal_installment")
        return _generic_rep_block(
            block_id="apt-pyeong-matrix",
            title="강남구 전용 84㎡ 매매가별 평당가·LTV 60% 월 상환액 비교",
            chart_html=column_chart_svg("매매가 구간별 LTV 60% 주담대 월 상환액 (30년 연 4%)", cols, caption="국토교통부 실거래가 시세 참고"),
            table_caption="규제지역 여부와 개인 DSR 한도에 따라 실제 대출 가능 금액이 달라져요",
            headers=["매매가", "전용 평당가", "LTV 60% 대출", "월 상환액(연 4%)"],
            rows=rows,
            example_text=f"강남구 전용 84㎡를 {avg_eok:.1f}억 원에 매수하며 LTV 60%를 연 4.0% 30년으로 빌리면 월 상환액은 약 {_won(ex_loan.first_month_payment_krw)}이에요.",
            cautions=["규제지역·생애최초 여부에 따라 LTV 상한과 스트레스 DSR 금리가 크게 달라져요.", "실거래가는 계약일과 등기 반영 시점 간 시차가 있어요."],
            sources=[("아파트 매매 실거래가", "국토교통부 실거래가 공개시스템", as_of)],
            method_text="매매가를 전용 평수(㎡ ÷ 3.3058)로 나눠 평당가를 구하고, 매매가 × LTV 대출금을 원리금균등 공식으로 환산해요.",
            guides=[("realestate-acquisition-tax-guide.html", "주택 수별 취득세·생애최초 감면과 중개보수 가이드"),
                    ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교")],
            emit_unique_attr=bool(trades and is_live),
        )

    if rel == "cheongyak/all.html":
        rows = [
            ["낮음 (30~45점)", "무주택 3년 미만·부양 0~1명", "추첨제 85㎡ 초과 · 특별공급·무순위 검토"],
            ["중상위 (46~60점)", "무주택 8년+·부양 2명 · 통장 10년+", "수도권 비인기·중소형 가점제 도전"],
            ["상위 (61~74점)", "무주택 12년+·부양 3명+·통장 13년+", "서울·분당 등 선호 단지 당첨권 진입"],
            ["최상위 (75~84점)", "무주택 15년+·부양 4명+·통장 15년+", "강남권 주요 단지 가점제 최상위 구간"],
        ]
        cols = [("무주택기간", 32.0, "32점", "ygg-bar"), ("부양가족수", 35.0, "35점", "ygg-bar--ok"), ("통장가입", 17.0, "17점", "ygg-bar--muted")]
        return _generic_rep_block(
            block_id="cheongyak-score-bands",
            title="청약가점 84점 만점 항목 배점 및 점수대별 전략 비교",
            chart_html=bar_chart_svg("청약가점 84점 항목별 최대 배점", cols, caption="한국부동산원 청약홈 주택공급에 관한 규칙 기준"),
            table_caption="민영주택 가점제 기준 점수 구간 요약",
            headers=["가점 구간", "예상 요건", "유리한 청약 전략"],
            rows=rows,
            example_text="무주택기간 7년(16점), 부양가족 2명(15점), 청약통장 10년(12점)이면 총 43점으로 중상위 가점대이며 추첨제나 생애최초 특별공급을 함께 비교하면 좋아요.",
            cautions=["무주택기간은 만 30세(혼인 시 혼인신고일)부터 산정하고, 유주택 세대는 0점이에요.", "배우자 통장 가입기간 합산 및 세대주 요건은 모집공고문을 반드시 확인하세요."],
            sources=[("청약가점 산정 기준", "한국부동산원 청약홈", as_of)],
            method_text="주택공급에 관한 규칙 제28조 별표1에 따라 무주택기간(0~32점), 부양가족 수(5~35점), 청약통장 가입기간(1~17점)을 합산해요.",
            guides=[("realestate-acquisition-tax-guide.html", "주택 수별 취득세·생애최초 감면과 중개보수 가이드"),
                    ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교")],
        )

    if rel == "realestate/re-12eok-1h.html":
        rows, cols = [], []
        for houses, lbl in ((1, "1주택 일반"), (2, "2주택 조정"), (3, "3주택+")):
            r = calculate_kr_realestate_cost(1_200_000_000, houses)
            rows.append([lbl, f"{r['acq_rate_pct']:.1f}%", _won(int(r["total_tax_krw"])),
                         _won(int(r["brokerage_fee_krw"])), _won(int(r["total_closing_cost_krw"]))])
            cols.append((lbl, float(r["total_closing_cost_krw"]), _man_label(r["total_closing_cost_krw"]),
                         "ygg-bar" if houses == 1 else "ygg-bar--warn"))
        r1 = calculate_kr_realestate_cost(1_200_000_000, 1)
        return _generic_rep_block(
            block_id="realestate-cost-brackets",
            title="12억 원 아파트 보유 주택 수별 취득세·중개보수 비교",
            chart_html=column_chart_svg("주택 수별 12억 원 매수 총 부대비용 비교", cols, caption="취득세+지방교육세 및 중개보수 상한 합계"),
            table_caption="국민주택규모(85㎡) 이하 농어촌특별세 비과세 · 중개보수 부가세 별도 가정",
            headers=["주택 수", "취득세율", "취득세+교육세", "중개보수 상한", "합계 부대비용"],
            rows=rows,
            example_text=f"12억 원 주택을 1주택자가 매수하면 취득세율 3%(+교육세 0.3%)로 세금 {_won(int(r1['total_tax_krw']))}, 복비 상한 {_won(int(r1['brokerage_fee_krw']))}이 들어요.",
            cautions=["일시적 2주택·비조정대상지역 주택은 중과 예외가 적용될 수 있어요.", "전용 85㎡ 초과 주택은 농어촌특별세(0.2% 등)가 추가돼요."],
            sources=[("취득세율·생애최초 감면", "행정안전부 지방세법", as_of), ("중개보수 요율표", "국토교통부 공인중개사법 시행규칙", as_of)],
            method_text="취득가액 × 보유 주택 수별 세율로 취득세를 구하고 지방교육세(10% 등)와 법정 중개보수 상한(매매가 구간별 0.4%~0.7%)을 더해요.",
            guides=[("realestate-acquisition-tax-guide.html", "주택 수별 취득세·생애최초 감면과 중개보수 가이드"),
                    ("gift-and-capgains-tax-guide.html", "증여세·양도소득세 공제 한도와 세율 구간 가이드")],
        )

    if rel in ("subsidy/all-youth.html", "subsidy/all-family.html", "subsidy/all-smallbiz.html"):
        spec = {
            "subsidy/all-youth.html": ("청년", "청년 대상 소득구간별 주요 정책금융·현금 지원 비교",
                                        [("중위소득 비율 60% 이하", "월세·생계형 지원 + 저축계좌", "우선 신청 가능"),
                                         ("중위소득 비율 100% 이하", "청년월세·청년도약계좌 정부기여금", "대부분 해당"),
                                         ("중위소득 비율 150% 이하", "청년도약계좌·일부 지자체 주거지원", "조건부 해당"),
                                         ("중위소득 비율 150% 초과", "교육·취업역량 보편 지원 중심", "소득 무관 사업 위주")],
                                        [("중위 60%", 4.0, "최대 범위", "ygg-bar--ok"), ("중위 1배", 3.0, "핵심 범위", "ygg-bar"), ("중위 150%", 2.0, "선택 범위", "ygg-bar--muted")],
                                        "청년도약계좌, 청년월세 지원 등 청년 지원금은 가구 기준 중위소득과 만 나이(19~34세)를 함께 봐야 해요."),
            "subsidy/all-family.html": ("신혼·출산 가구", "출산·보육 가구 소득수준별 지원 제도 비교",
                                         [("중위소득 비율 60% 이하", "기저귀·분유·긴급돌봄 우선지원", "최대 지원"),
                                          ("중위소득 비율 100% 이하", "신생아 특례·아이돌봄 정부지원 가형", "대부분 해당"),
                                          ("중위소득 비율 150% 이하", "신생아 특례 대출·지자체 출산장려금", "조건부 해당"),
                                          ("보편 지원(무관)", "부모급여·아동수당·첫만남이용권", "소득 무관 지급")],
                                         [("부모급여", 100.0, "월 100만(0세)", "ygg-bar"), ("첫만남이용권", 200.0, "200만 바우처", "ygg-bar--ok"), ("아동수당", 10.0, "월 10만", "ygg-bar--muted")],
                                         "부모급여와 첫만남이용권은 소득 기준 없이 출생신고 후 행복출산 원스톱으로 신청할 수 있어요."),
            "subsidy/all-smallbiz.html": ("소상공인", "소상공인 매출·업력 조건별 정책자금·지원 유형 비교",
                                           [("매출 3억 이하", "영세 소상공인 전기요금·배달비 지원", "우선 검토"),
                                            ("업력 1년 미만", "초기창업·신사업창업사관학교 연계", "창업 트랙"),
                                            ("업력 3년 이상", "소진공 성장촉진·스마트상점 지원", "성장 트랙"),
                                            ("폐업·재기", "희망리턴패키지 점포철거·재취업", "재기 트랙")],
                                           [("경영안정자금", 7000.0, "최대 7천만", "ygg-bar"), ("점포철거지원", 400.0, "최대 400만", "ygg-bar--ok"), ("스마트상점", 500.0, "최대 500만", "ygg-bar--muted")],
                                           "소상공인 지원은 연 매출액, 상시 근로자 수, 업력, 세금 체납 여부를 기준으로 대상 여부가 갈려요."),
        }[rel]
        who, chart_t, tbl_rows, cols, ex_txt = spec
        return _generic_rep_block(
            block_id=f"subsidy-{who}-matrix",
            title=f"전국 {who} 지원금 소득·자격 요건 비교",
            chart_html=bar_chart_svg(chart_t, cols, caption="행정안전부 보조금24 공개 서비스 정보 기준"),
            table_caption="지자체별 예산 소진 시기와 세부 소득기준이 달라질 수 있어요",
            headers=["기준 구간", "핵심 지원 유형", "진단 결과"],
            rows=tbl_rows,
            example_text=ex_txt,
            cautions=["중위소득 기준과 가구원 수 산정 방식(건강보험료 기준 등)을 정부24 공고에서 꼭 확인하세요.", "동일 목적 현금성 지원금은 중복 수혜가 제한될 수 있어요."],
            sources=[("공공서비스 지원금", "행정안전부 보조금24", as_of)],
            method_text="선택한 나이와 가구 기준 중위소득 구간을 각 지원사업의 최대 허용 기준과 비교해 우선 검토 대상을 선별해요.",
            guides=[("year-end-tax-refund-guide.html", "연말정산 환급 전략과 연금저축·IRP 세액공제 가이드"),
                    ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교")],
        )

    if rel == "startup/all.html":
        rows = [
            ["예비창업패키지", "사업자등록 전 예비창업자", "사업화 자금·전담 멘토링"],
            ["초기창업패키지", "창업 3년 이내 기업", "시제품 제작·마케팅 자금"],
            ["창업도약패키지", "창업 3~7년 기업", "스케일업·대기업 협업"],
            ["청년창업사관학교", "만 39세 이하(업력 3년 내)", "입주 공간·사업화 원스톱"],
        ]
        cols = [("예비창업", 1.0, "업력 0년", "ygg-bar--ok"), ("초기창업", 3.0, "3년 이내", "ygg-bar"), ("도약패키지", 7.0, "3~7년", "ygg-bar--muted")]
        return _generic_rep_block(
            block_id="startup-stage-matrix",
            title="성장 단계별 정부 창업지원사업 구분",
            chart_html=bar_chart_svg("창업지원사업 단계별 대상 업력 상한(년)", cols, caption="창업진흥원 K-Startup 공고 기준"),
            table_caption="연도별 공고 일정과 최대 지원 한도는 K-Startup 원문을 확인하세요",
            headers=["대표 사업군", "신청 업력 요건", "주요 지원 내용"],
            rows=rows,
            example_text="예비창업자는 사업화 키워드로 예비창업패키지를, 업력 3년 이하 법인·개인은 초기창업패키지를 우선 탐색하면 공고 매칭이 빠릅니다.",
            cautions=["동일 연도에 중소벤처기업부 창업사업화 지원사업 간 중복 수혜가 제한돼요.", "자부담(현금·현물) 비율과 우대 가점 서류를 미리 준비해야 해요."],
            sources=[("창업지원사업 공고", "창업진흥원 K-Startup", as_of)],
            method_text="모집 중인 K-Startup 공고의 제목·분야·지역 문자열을 바로 검색해 업력에 맞는 공고를 필터링해요.",
            guides=[("freelance-tax-guide.html", "프리랜서 3.3% 종합소득세 환급 조건과 경비율 절세 가이드"),
                    ("year-end-tax-refund-guide.html", "연말정산 환급 전략과 연금저축·IRP 세액공제 가이드")],
        )

    if rel == "medical/all.html":
        rows, cols = [], []
        for cov, noncov, label in ((100_000, 100_000, "소액 외래"), (100_000, 300_000, "MRI·도수 1회"), (200_000, 600_000, "중증 검사")):
            s_cov = max(20_000, round(cov * 0.2))
            s_non = max(30_000, round(noncov * 0.3))
            me = s_cov + s_non
            refund = max(0, cov + noncov - me)
            rows.append([label, _won(cov + noncov), _won(me), _won(refund)])
            cols.append((label, float(refund), _man_label(refund), "ygg-bar--ok"))
        return _generic_rep_block(
            block_id="medical-silson-matrix",
            title="4세대 실손보험 급여(20%)·비급여(30%) 환급 시뮬레이션",
            chart_html=column_chart_svg("진료비 유형별 4세대 실손보험 예상 환급액", cols, caption="공제 최소금액(급여 2만 원·비급여 3만 원 가정) 반영"),
            table_caption="가입 세대(1~4세대) 및 비급여 특약 연간 한도·할증 구간에 따라 실제 보상액이 달라져요",
            headers=["진료 사례", "총 지출 진료비", "최종 본인부담", "예상 실손 환급"],
            rows=rows,
            example_text="급여 본인부담금 10만 원과 비급여 30만 원을 내면 4세대 실손은 급여 2만 원·비급여 9만 원(총 11만 원)을 제외한 29만 원을 환급해요.",
            cautions=["비급여 진료비는 병원 규모·지역별로 차이가 크므로 방문 전 심평원 비급여 가격 공개를 확인하세요.", "도수치료·비급여 주사 등 일부 항목은 연간 횟수와 한도 제한이 있어요."],
            sources=[("비급여 진료비 코드", "건강보험심사평가원 비급여 진료비 정보", as_of), ("4세대 실손 자기부담", "금융감독원 표준약관", "2026-01-01")],
            method_text="급여는 max(공제최소금액, 급여×20%), 비급여는 max(3만 원, 비급여×30%)로 본인부담금을 계산해 총 진료비에서 차감해요.",
            guides=[("auto-medical-customs-guide.html", "자동차 할부·실손보험·해외직구 관부가세 절약 가이드"),
                    ("pension-retirement-guide.html", "국민연금 예상 수령액과 조기·연기연금 비교 가이드")],
        )

    if rel == "auto/auto-3000man-36m.html":
        rows, cols = [], []
        for m in (24, 36, 48, 60):
            r = calculate_kr_auto_finance(30_000_000, m)
            rows.append([f"{m}개월", _won(r["acq_tax_krw"]), _won(r["monthly_payment_krw"]), _won(r["total_interest_krw"])])
            cols.append((f"{m}개월", float(r["monthly_payment_krw"]), _man_label(r["monthly_payment_krw"]),
                         "ygg-bar" if m == 36 else "ygg-bar--muted"))
        r36 = calculate_kr_auto_finance(30_000_000, 36)
        return _generic_rep_block(
            block_id="auto-term-brackets",
            title="3,000만 원 신차 할부 기간별 월 납입금·총이자 비교 (선수금 20%, 연 5.5%)",
            chart_html=column_chart_svg("할부 기간별 월 납입금 비교", cols, caption="공급가(차량가÷1.1) 기준 승용차 취등록세 7% 별도 산출"),
            table_caption="친환경차·경차·다자녀 취등록세 감면 미적용 일반 승용차 기준",
            headers=["할부 기간", "예상 취등록세(7%)", "월 할부 납입금", "총 할부 이자"],
            rows=rows,
            example_text=f"3,000만 원 차량을 선수금 20%·연 5.5%·36개월로 사면 취등록세는 약 {_won(r36['acq_tax_krw'])}, 월 할부금은 {_won(r36['monthly_payment_krw'])}이에요.",
            cautions=["공채 할인 비용, 번호판 등록비, 자동차보험료는 초기 출고 시 추가로 발생해요.", "할부 기간이 길수록 월 납입금은 줄지만 총 이자가 늘어나요."],
            sources=[("자동차 취득세율 7%", "행정안전부 지방세법", as_of), ("할부금융 금리 공시", "여신금융협회 비교공시", as_of)],
            method_text="취등록세는 (차량가÷1.1)×7%로 계산하고, 대출원금(차량가−선수금)을 원리금균등 상환 공식에 넣어 월 할부금을 구해요.",
            guides=[("auto-medical-customs-guide.html", "자동차 할부·실손보험·해외직구 관부가세 절약 가이드"),
                    ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교")],
        )

    if rel == "life/customs-150-200usd.html":
        rows, cols = [], []
        for usd in (140, 150, 200, 300, 500):
            krw = usd * 1380
            taxable = usd > 150
            duty = round(krw * 0.08) if taxable else 0
            vat = round((krw + duty) * 0.1) if taxable else 0
            rows.append([f"${usd}", "면세" if not taxable else "과세 전환", _won(duty), _won(vat), _won(krw + duty + vat)])
            cols.append((f"${usd}", float(duty + vat), _won(duty + vat), "ygg-bar--ok" if not taxable else "ygg-bar--warn"))
        return _generic_rep_block(
            block_id="customs-threshold-matrix",
            title="해외직구 금액대별 관부가세 비교표 (목록통관 $150 기준, 환율 1,380원)",
            chart_html=column_chart_svg("직구 금액대별 관·부가세 세액 비교", cols, caption="$150 초과 즉시 전체 금액(물품가+국제배송비)에 과세"),
            table_caption="일반 의류·잡화 기본 관세율 8% 가정 (미국 발송 일반 물품 목록통관은 $200 면세)",
            headers=["물품 가액", "면세 판정", "예상 관세(8%)", "부가세(10%)", "총 예상 지출"],
            rows=rows,
            example_text="일본·유럽 직구에서 $150 이하이면 관부가세가 0원이지만 $200이면 환율 1,380원 기준 관세 22,080원과 부가세 29,808원이 붙어 총 지출이 약 327,888원이 돼요.",
            cautions=["면세 한도는 결제일 환율이 아니라 입항일 주의 관세청 고시 과세환율로 판정해요.", "같은 날 같은 국가에서 입항하는 여러 건은 합산과세될 수 있어요."],
            sources=[("특송물품 면세한도·과세환율", "관세청", as_of)],
            method_text="USD 결제액이 면세 한도를 넘으면 (원화 가액 × 관세율)로 관세를 구하고, (원화 가액 + 관세) × 10%를 부가세로 더해요.",
            guides=[("auto-medical-customs-guide.html", "자동차 할부·실손보험·해외직구 관부가세 절약 가이드"),
                    ("deposit-vs-saving-guide.html", "예금 vs 적금 실질 수익률 비교와 과세유형 선택 가이드")],
        )

    if rel == "life/pension-350man-20y.html":
        def _pen(monthly: int, years: int) -> int:
            return round(monthly * 0.215 * (years / 20))
        rows, cols = [], []
        for age, mult, lbl in ((60, 0.70, "60세 조기(-30%)"), (65, 1.00, "65세 정상"), (68, 1.216, "68세 연기(+21.6%)"), (70, 1.36, "70세 연기(+36%)")):
            amt = round(_pen(3_500_000, 20) * mult)
            rows.append([lbl, f"지급 비율 {int(mult * 100)}%", _won(amt), _won(amt * 12)])
            cols.append((f"{age}세", float(amt), _man_label(amt) + "원", "ygg-bar" if age == 65 else ("ygg-bar--warn" if age < 65 else "ygg-bar--ok")))
        base_m = _pen(3_500_000, 20)
        return _generic_rep_block(
            block_id="pension-timing-matrix",
            title="국민연금 수령 시기별 예상 월 수령액 비교 (월소득 350만 원 · 20년)",
            chart_html=column_chart_svg("수령 개시 연령별 예상 월 연금 비교", cols, caption="조기수령 연 6% 감액 · 연기수령 연 7.2% 가산(국민연금법)"),
            table_caption="가입자 전체 평균소득(A값) 연동 전 단순 근사표",
            headers=["수령 시점", "지급률", "예상 월 수령액", "예상 연 수령액"],
            rows=rows,
            example_text=f"평균 월소득 350만 원으로 20년 납부하면 만 65세 정상 수령 월액은 약 {_won(base_m)}이며, 70세로 5년 연기하면 월 {_won(round(base_m * 1.36))}까지 늘어나요.",
            cautions=["조기·연기연금은 신청 전 기대수명, 건강보험 피부양자 소득요건, 다른 노후 소득과 함께 비교해야 해요.", "실제 예상 수령액은 국민연금공단 '내 연금 알아보기'에서 정확히 조회할 수 있어요."],
            sources=[("노령연금 산식·조기연기 비율", "국민연금공단", as_of)],
            method_text="기준소득월액과 가입기간(최소 10년) 비례 근사식을 바탕으로 정상(65세), 조기(연 6% 감액), 연기(연 7.2% 증액) 월액을 비교해요.",
            guides=[("pension-retirement-guide.html", "국민연금 예상 수령액과 조기·연기연금 비교 가이드"),
                    ("severance-irp-guide.html", "퇴직금 산정 공식과 IRP 의무이전·퇴직소득세 절세 가이드")],
        )

    if rel == "life/jw-10000man-45.html":
        rows, cols = [], []
        for dep in (50_000_000, 100_000_000, 150_000_000, 200_000_000):
            m45 = round((dep * 0.045) / 12)
            m55 = round((dep * 0.055) / 12)
            rows.append([_won(dep), _won(m45), _won(m55), _won(m55 * 12)])
            cols.append((_man_label(dep), float(m45), _man_label(m45) + "원", "ygg-bar" if dep == 100_000_000 else "ygg-bar--muted"))
        return _generic_rep_block(
            block_id="jw-conversion-matrix",
            title="보증금 차액 및 전환율별 적정 월세 비교표",
            chart_html=column_chart_svg("보증금 차액별 월세 환산액 (전환율 연 4.5%)", cols, caption="주택임대차보호법 시행령 법정 상한(한국은행 기준금리+2.0%p) 참고"),
            table_caption="보증금 증액·감액 시 월세 조정 금액 산정용",
            headers=["보증금 차액", "전환율 4.5% 월세", "전환율 5.5% 월세", "연간 월세(5.5%)"],
            rows=rows,
            example_text="전세 보증금을 1억 원 줄이는 대신 연 4.5% 전환율을 적용하면 적정 월세는 매달 375,000원(연 450만 원)이에요.",
            cautions=["법정 전월세 전환율 상한은 한국은행 기준금리 + 2.0%p이므로 계약 체결 시점 기준금리를 확인하세요.", "임대차 신규 계약이 아니라 감액·전환 갱신 시 상한 규정이 직접 적용돼요."],
            sources=[("전월세 전환율 상한", "한국은행·법무부 주택임대차보호법", as_of)],
            method_text="전환할 보증금 차액 × 연 전월세 전환율(%) ÷ 12개월 공식으로 적정 월세를 산출해요.",
            guides=[("jeonse-vs-wolse-guide.html", "전세대출 vs 월세 손익분기점 및 전환율 계산 가이드"),
                    ("mortgage-repayment-guide.html", "주택담보대출 원리금균등·원금균등·만기일시 상환 총이자 비교")],
        )

    if rel == "convert/area-84m2-to-pyeong.html":
        rows, cols = [], []
        for m2, typ in ((39, "원룸·소형"), (59, "24~25평형"), (74, "29~30평형"), (84, "32~34평형"), (101, "38~40평형"), (114, "42~45평형")):
            py = m2 / 3.305785
            rows.append([f"{m2}㎡", f"{py:.2f}평", f"약 {round(py * 1.32)}평형", typ])
            cols.append((f"{m2}㎡", round(py, 1), f"{py:.1f}평", "ygg-bar" if m2 == 84 else "ygg-bar--muted"))
        return _generic_rep_block(
            block_id="area-pyeong-matrix",
            title="아파트 대표 전용면적(㎡)별 평수·공급 평형 조견표",
            chart_html=column_chart_svg("대표 전용면적별 전용 평수 비교", cols, caption="국가기술표준원 법정계량단위 1평 = 3.305785㎡ 기준"),
            table_caption="일반 아파트 주거공용면적 약 32% 가정 공급 평형 환산",
            headers=["전용면적", "전용 평수", "일반 공급평형", "주거 유형"],
            rows=rows,
            example_text="국민평형으로 불리는 전용 84㎡는 84 ÷ 3.3058 = 약 25.4평이며, 복도·계단 등 공용면적을 합친 공급면적 기준으로는 33~34평형에 해당해요.",
            cautions=["오피스텔과 신축 주상복합은 전용률이 낮아 같은 전용 84㎡라도 계약면적이 넓게 표시될 수 있어요.", "계약서와 등기부등본에는 법정계량단위인 ㎡를 사용해요."],
            sources=[("법정계량단위 환산", "국가기술표준원 계량법", "2007-07-01")],
            method_text="전용면적(㎡)을 3.305785로 나누어 전용 평수를 구하고, 아파트 평균 전용률 역수(약 1.32)를 곱해 일반 평형을 추정해요.",
            guides=[("realestate-acquisition-tax-guide.html", "주택 수별 취득세·생애최초 감면과 중개보수 가이드"),
                    ("jeonse-vs-wolse-guide.html", "전세대출 vs 월세 손익분기점 및 전환율 계산 가이드")],
        )

    if rel == "convert/bmi-kr-172cm-62kg.html":
        rows = [
            ["18.5 미만", "저체중", "체중 미달 관리 필요"],
            ["18.5 ~ 22.9", "정상 체중", "표준 건강 범위 유지"],
            ["23.0 ~ 24.9", "과체중(위험체중)", "식단·유산소 관리 권장"],
            ["25.0 ~ 29.9", "1단계 비만", "대사질환 예방 관리 필요"],
            ["30.0 이상", "2단계 이상 비만", "전문의 상담 권장"],
        ]
        cols = [("저체중 상한", 18.5, "18.5", "ygg-bar--muted"), ("현재(예시)", 21.0, "21.0", "ygg-bar--ok"), ("과체중", 23.0, "23.0", "ygg-bar--warn"), ("비만", 25.0, "25.0", "ygg-bar--warn")]
        return _generic_rep_block(
            block_id="bmi-kr-brackets",
            title="대한비만학회 성인 체질량지수(BMI) 판정 기준표",
            chart_html=bar_chart_svg("BMI 기준 구간 및 예시(172cm · 62kg) 비교", cols, caption="대한비만학회 아시아-태평양 성인 기준"),
            table_caption="신장 172cm 기준 정상 체중 범위는 약 54.7kg ~ 67.7kg이에요",
            headers=["BMI 범위", "판정 구분", "관리 방향"],
            rows=rows,
            example_text="키 172cm·몸무게 62kg이면 BMI는 21.0으로 정상 범위이며, 만 30세 기준 기초대사량(BMR) 약 1,520kcal·활동 유지 칼로리(TDEE) 약 2,090kcal이에요.",
            cautions=["BMI는 근육량과 체지방을 구분하지 못하므로 운동선수는 높게 나올 수 있어요.", "건강검진이나 의학적 진단을 대신하지 않아요."],
            sources=[("아시아인 비만 기준", "대한비만학회 진료지침", as_of)],
            method_text="BMI는 체중(kg) ÷ 키(m)²로 계산하고, 기초대사량(BMR)은 Mifflin-St Jeor 공식을 적용한 뒤 활동계수 1.375를 곱해 TDEE를 구해요.",
            guides=[("pension-retirement-guide.html", "국민연금 예상 수령액과 조기·연기연금 비교 가이드"),
                    ("auto-medical-customs-guide.html", "자동차 할부·실손보험·해외직구 관부가세 절약 가이드")],
        )

    if rel == "tools/image-converter.html":
        rows = [
            ["PNG", "무손실", "투명(알파) 지원", "UI 아이콘·캡처·로고"],
            ["JPEG", "손실 압축", "투명 미지원", "사진·배경 이미지 용량 절감"],
            ["WebP", "손실/무손실", "투명 지원", "웹 페이지 속도 최적화(25~35% 절감)"],
        ]
        cols = [("PNG(원본)", 100.0, "원본 기준", "ygg-bar--muted"), ("JPEG(85%)", 38.0, "약 38%", "ygg-bar"), ("WebP(85%)", 28.0, "약 28%", "ygg-bar--ok")]
        return _generic_rep_block(
            block_id="image-format-matrix",
            title="이미지 포맷(PNG · JPEG · WebP) 용량·특성 비교표",
            chart_html=bar_chart_svg("사진 기준 동일 화질 상대 파일 크기 비율", cols, caption="일반 사진 85% 품질 변환 시 상대 파일 용량 예시(원본 100% 비율 대비)"),
            table_caption="브라우저 Canvas API 로컬 변환 · 외부 서버 전송 없음",
            headers=["포맷", "압축 방식", "투명 배경", "권장 활용처"],
            rows=rows,
            example_text="1MB PNG 스크린샷을 품질 85% WebP로 바꾸면 투명 배경은 유지하면서 파일 용량을 약 70% 가까이 줄여 웹 로딩 속도를 높일 수 있어요.",
            cautions=["투명 배경이 있는 PNG를 JPEG로 바꾸면 투명 영역이 검은색 또는 흰색으로 채워져요.", "매우 큰 원본 이미지(4K 이상)는 브라우저 메모리 제한에 따라 처리 시간이 걸릴 수 있어요."],
            sources=[("HTML Canvas toBlob 명세", "W3C / WHATWG 웹 표준", as_of)],
            method_text="선택한 이미지를 브라우저 내 <canvas>에 그린 뒤 지정 포맷과 품질(0.1~1.0)로 인코딩해 즉시 다운로드할 수 있게 Blob URL을 만들어요.",
            guides=[("isa-dca-compound-guide.html", "ISA·연금저축 적립식 복리와 세제혜택 비교 가이드"),
                    ("salary-deduction-guide.html", "연봉 실수령액 4대보험 요율과 세전·세후 계산 가이드")],
        )

    if rel == "tools/json-formatter.html":
        rows = [
            ["정렬 (Prettify)", "2칸 들여쓰기", "API 응답 디버깅 및 구조 파악"],
            ["압축 (Minify)", "공백·줄바꿈 제거", "설정 파일·네트워크 전송 용량 감소"],
            ["구문 검증 (Validate)", "JSON.parse 검사", "누락된 쉼표·따옴표 오류 위치 파악"],
        ]
        cols = [("Pretty(가독)", 100.0, "기준(1.0배)", "ygg-bar--muted"), ("Minify(압축)", 72.0, "약 72%", "ygg-bar--ok")]
        return _generic_rep_block(
            block_id="json-format-matrix",
            title="JSON 정렬 vs 압축 활용 기준 및 특성 비교",
            chart_html=bar_chart_svg("일반 API JSON 비율 기준 압축 효과 예시", cols, caption="공백·들여쓰기 제거 비율 (전체 100% 비율 대비 바이트 비중)"),
            table_caption="입력 데이터를 서버 전송 없이 브라우저 로컬 JSON.parse / JSON.stringify로 처리",
            headers=["작업 기능", "출력 형식", "추천 사용 상황"],
            rows=rows,
            example_text="API에서 받은 한 줄 JSON 문자열을 붙여넣고 '정렬'을 누르면 계층 구조가 즉시 들여쓰기 되고, 문법 오류가 있으면 정확한 오류 메시지를 알려줘요.",
            cautions=["후행 쉼표(trailing comma)나 홑따옴표(')는 표준 JSON(RFC 8259)에서 오류가 나요.", "민감한 토큰이 든 JSON도 서버로 전송되지 않고 기기 내에서만 처리돼요."],
            sources=[("JSON 데이터 교환 표준", "IETF RFC 8259", "2017-12-01")],
            method_text="브라우저 내장 JSON.parse()로 문법을 검증한 뒤 JSON.stringify(obj, null, 2)로 정렬하거나 공백 없이 직렬화해요.",
            guides=[("freelance-tax-guide.html", "프리랜서 3.3% 종합소득세 환급 조건과 경비율 절세 가이드"),
                    ("deposit-vs-saving-guide.html", "예금 vs 적금 실질 수익률 비교와 과세유형 선택 가이드")],
        )

    return ""
