"""Rate table + year-end tax settlement (연말정산) refund estimator section (P-06, P-23)."""

from __future__ import annotations

import html
import json
from typing import Any, Callable

RATE_LABELS: list[tuple[str, str]] = [
    ("national_pension_employee", "국민연금(근로자)"),
    ("national_pension_base_cap_krw", "국민연금 기준소득월액 상한"),
    ("health_insurance_employee", "건강보험(근로자)"),
    ("long_term_care_of_health", "장기요양보험(건강보험료 대비)"),
    ("employment_insurance_employee", "고용보험(근로자)"),
]


def _fmt_value(key: str, value: Any) -> str:
    if key.endswith("_krw"):
        return f"{int(value):,}원"
    return f"{value * 100:.3f}".rstrip("0").rstrip(".") + "%"


def rates_table_html(rates: dict[str, Any], esc_fn: Callable[[Any], str] = html.escape) -> str:
    rows = []
    for key, label in RATE_LABELS:
        item = rates["rates"][key]
        status = item.get("status", "확인 필요")
        value = _fmt_value(key, item["value"])
        shown = value if status == "확정" else f"{value} (확인 필요)"
        rows.append(
            f"<tr><td>{esc_fn(label)}</td><td class=\"num\">{esc_fn(shown)}</td>"
            f"<td>{esc_fn(item.get('source', ''))} · {esc_fn(item.get('effective_from', ''))}</td></tr>"
        )
    year = rates["effective_year"]
    return (
        f'<section class="card" id="rates" data-rates-year="{year}">'
        f"<h2>{year}년 4대보험 요율과 출처</h2>"
        '<div class="table-wrap" tabindex="0" role="region" aria-label="4대보험 요율표">'
        f"<table><caption>{year}년 근로자 부담 요율(시행일 기준)</caption>"
        "<thead><tr><th>항목</th><th>요율</th><th>출처·시행일</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
        "<p class=\"source-note\">'확인 필요' 표시는 공식 고시를 다시 확인하기 전 값이에요. 계산 결과는 참고용이에요.</p>"
        "</section>"
    )


def salary_rate_data_attrs(rates: dict[str, Any]) -> str:
    r = rates["rates"]
    attrs = {
        "data-np-rate": r["national_pension_employee"]["value"],
        "data-np-cap": r["national_pension_base_cap_krw"]["value"],
        "data-hi-rate": r["health_insurance_employee"]["value"],
        "data-ltc-rate": r["long_term_care_of_health"]["value"],
        "data-ei-rate": r["employment_insurance_employee"]["value"],
        "data-local-rate": r["local_income_tax_of_income_tax"]["value"],
        "data-rates-year": rates["effective_year"],
    }
    return " ".join(f'{k}="{html.escape(str(v))}"' for k, v in attrs.items())


def _js_rates(rates: dict[str, Any]) -> str:
    r = rates["rates"]
    payload = {
        "npRate": r["national_pension_employee"]["value"],
        "npCap": r["national_pension_base_cap_krw"]["value"],
        "hiRate": r["health_insurance_employee"]["value"],
        "ltcRate": r["long_term_care_of_health"]["value"],
        "eiRate": r["employment_insurance_employee"]["value"],
        "local": r["local_income_tax_of_income_tax"]["value"],
        "brackets": r["income_tax_brackets"]["value"],
        "basic": r["basic_deduction_per_person_krw"]["value"],
        "standard": r["standard_tax_credit_krw"]["value"],
        "pensionLimit": r["pension_account_credit_limit_krw"]["value"],
    }
    return html.escape(json.dumps(payload, separators=(",", ":")), quote=True)


def year_end_section_html(rates: dict[str, Any], esc_fn: Callable[[Any], str] = html.escape) -> str:
    """Reusable 연말정산 환급 예상 section (also meant for the salary-tax category hub, P-09)."""
    from pseo_engine.extra_calculators import calculate_year_end_refund

    year = rates["effective_year"]
    tax_year = year
    ex = calculate_year_end_refund(50_000_000, 2_000_000, dependents=1, pension_account_krw=0, year=year)
    det_txt = f"{ex.determined_tax_krw:,}원"
    ref_txt = (
        f"환급 예상 {ex.refund_krw:,}원" if ex.refund_krw >= 0 else f"추가 납부 예상 {-ex.refund_krw:,}원"
    )
    return f"""
<section class="card" id="year-end-refund" data-widget="year-end-refund" data-rates="{_js_rates(rates)}">
  <h2>{tax_year}년 귀속 연말정산 환급 예상 계산</h2>
  <p>1년 총급여와 이미 떼인 소득세(원천징수 합계)를 넣으면 돌려받을지 더 낼지 예상해 보여 드려요.</p>
  <div class="calc-grid">
    <div class="field"><label for="ye-salary">총급여(연, 원)</label><input id="ye-salary" type="text" inputmode="numeric" enterkeyhint="done" autocomplete="off" data-kind="money" name="total_salary" value="50000000"><div class="chips" role="group" aria-label="빠른 선택"><button type="button" class="chip" data-chip-for="ye-salary" data-value="30000000">3천만</button><button type="button" class="chip" data-chip-for="ye-salary" data-value="50000000">5천만</button><button type="button" class="chip" data-chip-for="ye-salary" data-value="70000000">7천만</button></div></div>
    <div class="field"><label for="ye-prepaid">원천징수된 소득세 합계(지방소득세 제외, 원)</label><input id="ye-prepaid" type="text" inputmode="numeric" enterkeyhint="done" autocomplete="off" data-kind="money" data-zero-ok name="prepaid_tax" value="2000000"></div>
    <div class="field"><label for="ye-dep">기본공제 인원(본인 포함)</label><input id="ye-dep" type="text" inputmode="numeric" enterkeyhint="done" autocomplete="off" data-kind="count" data-min="1" name="dependents" value="1"></div>
    <div class="field"><label for="ye-pension">연금저축·IRP 납입액(연, 원)</label><input id="ye-pension" type="text" inputmode="numeric" enterkeyhint="done" autocomplete="off" data-kind="money" data-zero-ok name="pension_account" value="0"><div class="chips" role="group" aria-label="빠른 선택"><button type="button" class="chip" data-chip-for="ye-pension" data-value="3000000">300만</button><button type="button" class="chip" data-chip-for="ye-pension" data-value="6000000">600만</button><button type="button" class="chip" data-chip-for="ye-pension" data-value="9000000">900만</button></div></div>
  </div>
  <div class="result-strip">
    <div class="metric-box"><div class="metric-label">예상 결정세액(지방소득세 포함)</div><div class="metric-value" data-out="determined">{det_txt}</div></div>
    <div class="metric-box highlight"><div class="metric-label">예상 결과</div><div class="metric-value" data-out="refund" aria-live="polite">{ref_txt}</div></div>
  </div>
  <p class="source-note">예시 가정: 근로소득공제·기본공제·4대보험 공제·근로소득세액공제·연금계좌세액공제·표준세액공제만 반영하고 신용카드·의료비·교육비·자녀 공제는 넣지 않았어요. 세율: 소득세법 제55조, 요율: {year}년 요율표. 실제 금액은 홈택스 연말정산 미리보기에서 확인해 주세요.</p>
</section>
"""


def year_end_refund_page(rates: dict[str, Any], esc_fn: Callable[[Any], str] = html.escape) -> tuple[str, str, str]:
    """Return (title, description, body) for salary/year-end-refund.html."""
    from pseo_engine.rep_blocks import rep_block_for

    year = rates["effective_year"]
    title = f"{year}년 귀속 연말정산 환급 예상 계산기"
    desc = (
        f"총급여와 원천징수 세액을 넣으면 {year}년 귀속 연말정산 환급·추가 납부 예상액을 계산해요. "
        "소득세법 세율표 기준."
    )
    body = f"""
<nav class="breadcrumb"><a href="../index.html">홈</a> › <a href="../index.html#salary-hub">연봉·세금</a> › 연말정산 환급 예상</nav>
<h1>{esc_fn(title)}</h1>
{year_end_section_html(rates, esc_fn)}
{rep_block_for("salary/year-end-refund.html", year=year)}
{rates_table_html(rates, esc_fn)}
"""
    return title, desc, body
