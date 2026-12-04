"""R-15 SERP templates for KO tool pages (plan 6, R-15 / L-10).

Each rule parses the generator's working title, then picks the first template candidate that
fits L-10 (KO title <= 30 chars) *and* keeps the rule's core expression inside the first 15
characters. Descriptions follow ``{입력}을 넣으면 {결과}를 계산해요. {기관} {기준일} 기준.``
(list pages without a calculator say ``정리했어요``) and carry the core expression within the
first 60 characters (Naver snippet).

GSC top queries / Naver search volume are not available yet (plan 10), so the templates are
the hypothesis wording; they are the only place to change when that data arrives.
Category hubs, the calculator home, legal pages and English pages are not templated here
(their titles are fixed in plan 4.3 or follow the EN limit only).

Every rule names its ``{기관}`` except ``ORG_EXEMPT`` (pure arithmetic, no institution's data).
Where a plan R-15 category template cannot be used verbatim (L-10 30 chars, unique titles, core in
the first 15 chars) the rule's first candidate is the plan wording plus the slots that make it
unique, and the shortened fallbacks are listed in ``DEVIATIONS``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

TITLE_MAX_KO = 30
DESC_MAX_KO = 80
CORE_TITLE_SPAN = 15
CORE_DESC_SPAN = 60

AMT = r"(?:\d+억(?: [\d,]+만)?|[\d,]+만) 원"


@dataclass(frozen=True)
class Rule:
    name: str
    rel: str  # regex on the dist-relative path
    title: str  # regex on the working title (named groups = template slots)
    core: str  # core expression (may use slots)
    titles: tuple[str, ...]  # candidates, first that fits wins
    desc_input: str = ""  # "{입력}" (calculator) ; empty -> list-page sentence in desc_list
    desc_result: str = ""
    desc_list: str = ""  # list pages: full first sentence
    org: str = ""  # "{기관}"; empty -> no 기준 sentence
    extra: dict = field(default_factory=dict)


RULES: tuple[Rule, ...] = (
    Rule("deposit", r"^deposit/", rf"^정기예금 (?P<amt>{AMT}) (?P<term>\d+개월) 세후 이자 계산기$", "정기예금",
         ("{amt} 정기예금 {term} 이자 계산 · 세후 금액", "{amt} 정기예금 {term} 이자 계산"),
         "정기예금 {amt}·{term} 조건", "세후 이자와 만기 수령액", org="금융감독원"),
    Rule("saving", r"^saving/", rf"^적금 월 (?P<amt>{AMT}) (?P<term>\d+개월) 만기 수령액 계산기$", "적금",
         ("월 {amt} 적금 {term} 이자 계산 · 세후 금액", "월 {amt} 적금 {term} 이자 계산"),
         "적금 월 {amt}·{term} 조건", "세후 이자와 만기 수령액", org="금융감독원"),
    Rule("dca", r"^invest/dca-", rf"^매월 (?P<amt>{AMT}) (?P<yrs>\d+년) 연 (?P<rate>[\d.]+%) 적립식 복리 계산$", "적립식",
         ("적립식 복리 계산기 · 매월 {amt} {yrs} 연 {rate}", "적립식 복리 · 매월 {amt} {yrs} 연 {rate}"),
         "적립식 매월 {amt}·{yrs}·연 {rate} 조건", "복리 최종 자산과 수익금"),
    Rule("avg", r"^invest/avg-", r"^물타기 평단가 (?P<a>[\d,]+원)→(?P<b>[\d,]+원)$", "평단가",
         ("물타기 평단가 계산 · {a}→{b}", "물타기 평단가 {a}→{b}"),
         "평단가 계산에 기존 매수가 {a}·추가 매수가 {b} 조건", "새 평균 매입 단가와 총 투자금"),
    Rule("loan", r"^loan/", rf"^(?P<kind>주택담보대출|전세자금대출) (?P<amt>{AMT}) (?P<term>\d+년) 월 상환액 계산기$", "{kind}",
         ("{kind} 이자 계산기 · 원리금균등·원금균등 {amt} {term}", "{kind} 이자 계산기 · 원리금균등 {amt} {term}",
          "{kind} 이자 계산기 · {amt} {term}"),
         "{kind} {amt}·{term} 조건", "월 상환액과 총 대출이자", org="금융감독원"),
    Rule("salary", r"^salary/salary-", rf"^(?P<yr>\d{{4}}) 연봉 (?P<amt>{AMT}) 실수령액 계산기$", "연봉 실수령액",
         ("{yr} 연봉 실수령액 계산기 · {amt}", "{yr} 연봉 실수령액 · {amt}"),
         "연봉 실수령액 계산에 {amt} 조건", "4대보험·소득세를 뺀 월 수령액", org="국세청"),
    Rule("severance", r"^severance/", rf"^월급 (?P<amt>{AMT}) (?P<yrs>\d+년) 근속 퇴직금 계산기$", "퇴직금",
         ("퇴직금 계산기 · 월급 {amt} {yrs} 근속", "퇴직금 · 월급 {amt} {yrs} 근속"),
         "퇴직금 계산에 월급 {amt}·근속 {yrs} 조건", "법정 퇴직금과 실업급여", org="고용노동부"),
    Rule("gift", r"^tax/gift-", rf"^(?P<yr>\d{{4}}) (?P<who>.+?) (?P<amt>{AMT}) 증여세 계산기$", "증여세",
         ("{yr} 증여세 계산기 · {who} {amt}", "{yr} 증여세 · {who} {amt}"),
         "증여세 계산에 {who} {amt} 증여 조건", "공제 후 과세표준과 예상 증여세", org="국세청"),
    Rule("freelance", r"^tax/freelance-", rf"^(?P<yr>\d{{4}}) 프리랜서 (?P<amt>{AMT}) 3\.3% 종소세 계산$", "종소세",
         ("{yr} 프리랜서 종소세 계산기 · {amt} 3.3%", "{yr} 프리랜서 종소세 계산기 · {amt}",
          "{yr} 프리랜서 종소세 · {amt}"),
         "연수입 {amt}", "프리랜서 종소세 환급·추가 납부액", org="국세청"),
    Rule("capgains", r"^tax/capgains-", rf"^양도차익 (?P<amt>{AMT}) (?P<yrs>\d+년) 보유 양도세 계산기$", "양도세",
         ("양도세 계산기 · 양도차익 {amt} {yrs} 보유", "양도세 · 양도차익 {amt} {yrs} 보유"),
         "양도세 계산에 양도차익 {amt}·보유 {yrs} 조건", "장기보유특별공제 후 양도소득세", org="국세청"),
    Rule("apt", r"^apt/", r"^(?P<yr>\d{4}) (?P<region>.+?) 아파트 실거래가·전세가율$", "아파트 실거래가",
         ("{region} 아파트 실거래가·전세가율", "{region2} 아파트 실거래가·전세가율", "{region1} 아파트 실거래가·전세가율"),
         "{region} 아파트 실거래가 기준 매매가와 면적", "평당가와 주택담보대출 월 상환액", org="국토교통부"),
    Rule("cheongyak", r"^cheongyak/", r"^(?P<yr>\d{4}) (?P<region>\S+) 청약 일정·청약가점 계산기$", "청약",
         ("{yr} {region} 청약 일정·청약가점 계산기", "{region} 청약가점 계산기 · {yr} 청약 일정"),
         "{region} 청약 무주택기간·부양가족·통장 가입기간", "84점 만점 청약가점", org="청약홈"),
    Rule("re", r"^realestate/", rf"^아파트 (?P<amt>{AMT}) (?P<n>\d주택) 취득세·중개보수$", "취득세",
         ("{amt} {n} 취득세·중개보수 계산기", "{amt} {n} 취득세·중개보수"),
         "취득세 계산에 아파트 {amt}·{n} 조건", "취득세와 중개보수 상한", org="행정안전부"),
    Rule("subsidy", r"^subsidy/", r"^(?P<yr>\d{4}) (?P<region>\S+) (?P<who>.+?) 지원금 자격·신청 방법$", "지원금",
         ("{yr} 정부지원금·창업 지원 정리 · {region} {who}", "{yr} 정부지원금 정리 · {region} {who}",
          "{yr} 정부지원금 · {region} {who}"),
         desc_list="{region} 거주 {who} 대상 지원금의 자격 요건·지원 금액·신청 링크를 정리했어요.", org="보조금24"),
    Rule("startup", r"^startup/", r"^(?P<yr>\d{4}) K-Startup (?P<field>.+?) 창업지원사업 공고$", "창업 지원",
         ("{yr} 창업 지원 정리 · {field}",),
         desc_list="{field} 분야 창업 지원사업 공고를 K-Startup 링크와 함께 정리했어요.", org="K-Startup"),
    Rule("medical", r"^medical/", r"^(?P<yr>\d{4}) (?P<item>.+?) 비급여 진료비·실손 자기부담금$", "비급여",
         ("{item} 비급여 계산기 · 실손 자기부담금", "{item} 비급여 계산기 · 자기부담금", "{item} 비급여 계산기"),
         "{item} 비급여 진료비", "4세대 실손보험 환급액과 자기부담금", org="건강보험심사평가원"),
    Rule("pension", r"^life/pension-", rf"^월소득 (?P<amt>{AMT}) (?P<yrs>\d+년) 납부 국민연금 수령액$", "국민연금",
         ("국민연금 계산기 · 월 수령액 (월소득 {amt} {yrs})", "국민연금 계산기 · 월 수령액 ({amt} {yrs})"),
         "국민연금 계산에 월소득 {amt}·가입 {yrs} 조건", "65세 이후 월 수령액", org="국민연금공단"),
    Rule("customs", r"^life/customs-", r"^(?P<where>.+?) 해외직구 (?P<usd>\$[\d,]+) 관부가세 계산기$", "관부가세",
         ("해외직구 관부가세 계산기 · 면세 여부 ({where} {usd})", "관부가세 계산기 · 면세 여부 ({where} {usd})",
          "관부가세 계산기 · 세액 ({where} {usd})"),
         "{where} {usd} 직구 금액", "관부가세와 면세 한도 초과 여부", org="관세청"),
    Rule("jw", r"^life/jw-", rf"^보증금 (?P<amt>{AMT}) 전환율 (?P<rate>[\d.]+%) 전월세 전환 계산$", "전월세",
         ("전월세 전환 계산기 · 적정 월세 ({amt} {rate})", "전월세 계산기 · 적정 월세 ({amt} {rate})",
          "전월세 계산기 · 월세 ({amt} {rate})", "전월세 계산기 · 월세 {amt} {rate}"),
         "전월세 전환에 보증금 {amt}·전환율 {rate} 조건", "적정 월세 금액", org="한국은행"),
    Rule("auto", r"^auto/", rf"^자동차 (?P<amt>{AMT}) (?P<term>\d+개월) 할부·취등록세 계산$", "자동차 할부",
         ("자동차 할부 계산기 · 월 할부금 ({amt} {term})", "자동차 할부 계산기 · 월 할부금 {amt} {term}",
          "자동차 할부 계산기 · 월납 {amt} {term}"),
         "자동차 할부 계산에 차량가 {amt}·{term} 조건", "월 할부금과 취등록세", org="행정안전부"),
    Rule("area", r"^convert/area-", r"^전용 (?P<m2>[\d.]+㎡) 몇 평\? (?P<py>[\d.]+평) 환산$", "평 ↔ ㎡ 변환",
         ("평 ↔ ㎡ 변환 계산기 · 전용 {m2} {py}", "평 ↔ ㎡ 변환 계산기 · 전용 {m2}"),
         "전용 {m2} 면적", "평 ↔ ㎡ 변환과 공급면적 기준 평형"),
    Rule("bmi", r"^convert/bmi-kr-", r"^키 (?P<cm>\d+cm) (?P<kg>\d+kg) BMI·기초대사량 계산기$", "BMI",
         ("BMI·기초대사량 계산기 · 키 {cm} {kg}", "BMI·기초대사량 · 키 {cm} {kg}"),
         "BMI 계산에 키 {cm}·몸무게 {kg} 조건", "BMI와 기초대사량, 권장 칼로리", org="대한비만학회"),
)


# Rules without a 기준 sentence: the page is a formula over the user's own numbers, no source data.
ORG_EXEMPT: frozenset[str] = frozenset({"dca", "avg", "area"})

# Plan R-15 category template -> the fixed wording each rule keeps, and why it may be shortened.
PLAN_WORDING: dict[str, str] = {
    "deposit": "이자 계산",  # savings: {금액} 정기예금 이자 계산 · 세후 금액 ({기간} sits before 이자 계산)
    "loan": "이자 계산기 · 원리금균등",  # loan: 대출 이자 계산기 · 원리금균등·원금균등
    "salary": "연봉 실수령액 계산기",  # salary-tax: {연도} 연봉 실수령액 계산기
    "apt": "아파트 실거래가·전세가율",  # realestate: {지역} 아파트 실거래가·전세가율
    "subsidy": "정부지원금",  # gov-support: {연도} 정부지원금·창업 지원 정리
    "startup": "창업 지원 정리",
    "pension": "국민연금 계산기 · 월 수령액",  # life: {도구} 계산기 · {핵심 결과}
    "customs": "관부가세 계산기 · ",
    "jw": "계산기 · ",  # {도구} = '전월세 전환' or '전월세', {핵심 결과} = '적정 월세' or '월세'
    "auto": "자동차 할부 계산기 · 월",
    "medical": "비급여 계산기",
    "area": "평 ↔ ㎡ 변환 계산기",  # convert-tools: 평 ↔ ㎡ 변환 계산기
}
DEVIATIONS: dict[str, str] = {
    "deposit": "{기간} added: 12 deposit pages differ by amount and term only, so it splits the plan wording "
               "('{금액} 정기예금 {기간} 이자 계산'); '· 세후 금액' is dropped when the first candidate passes "
               "30 chars, i.e. a comma amount ('1,000만 원 정기예금 12개월 이자 계산 · 세후 금액' = 32)",
    "loan": "'대출' is the product slot ({kind}); '·원금균등' dropped when {amt} {term} (needed for unique "
            "titles) would pass 30 chars",
    "subsidy": "plan joins 정부지원금 and 창업 지원 in one hub title; with {region} {who} it passes 30, so "
               "subsidy keeps '정부지원금 정리' and startup keeps '창업 지원 정리' ('창업 지원' after "
               "'정부지원금·' would sit past the first 15 chars)",
    "startup": "see subsidy",
    "jw": "'전환' and then '적정' dropped as the deposit amount grows (30 chars)",
    "auto": "'월 할부금' shortened to '월납' for long amounts (30 chars)",
    "customs": "'해외직구' dropped and result shortened to '세액' when the region list is long",
    "pension": "result first, conditions in one parenthesis (L-10 parentheses <= 1)",
}

# Test hook: when a list, apply() appends (rel, directory rule name or None, applied rule name or None).
TRACE: list[tuple[str, str | None, str | None]] | None = None


def _has_batchim(ch: str) -> bool:
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    return ch in "013678LMNRlmnr"  # 영·일·삼·육·칠·팔, 엘·엠·엔·알


def josa(word: str, pair: str = "을를") -> str:
    w = word.rstrip()
    return w + (pair[0] if w and _has_batchim(w[-1]) else pair[1])


def _slots(rule: Rule, m: re.Match) -> dict[str, str]:
    s = {k: v for k, v in m.groupdict().items() if v is not None}
    if "item" in s:
        s["item"] = re.sub(r"\s*비급여$", "", s["item"]).strip()
    if "region" in s:
        toks = s["region"].split()
        s["region2"] = " ".join(toks[-2:])
        s["region1"] = toks[-1]
    return s


def core_of(rule: Rule, slots: dict[str, str]) -> str:
    return rule.core.format(**slots)


def rule_for_rel(rel: str) -> Rule | None:
    return next((r for r in RULES if re.search(r.rel, rel)), None)


def match(rel: str, title: str) -> tuple[Rule, dict[str, str]] | None:
    rule = rule_for_rel(rel)
    if rule is None:
        return None
    m = re.match(rule.title, title.strip())
    return (rule, _slots(rule, m)) if m else None


def core_in_front(text: str, core: str, span: int = CORE_TITLE_SPAN) -> bool:
    i = text.find(core)
    return i >= 0 and i + len(core) <= span


def build_title(rule: Rule, slots: dict[str, str]) -> str | None:
    core = core_of(rule, slots)
    for cand in rule.titles:
        t = cand.format(**slots)
        if len(t) <= TITLE_MAX_KO and core_in_front(t, core) and t.count("(") <= 1:
            return t
    return None


def build_description(rule: Rule, slots: dict[str, str], as_of: str) -> str | None:
    if rule.desc_list:
        first = rule.desc_list.format(**slots)
    elif rule.desc_input:
        first = f"{josa(rule.desc_input.format(**slots))} 넣으면 {josa(rule.desc_result.format(**slots))} 계산해요."
    else:
        return None
    # the 기준 sentence is never dropped to fit: a too-long first sentence fails the template
    d = f"{first} {rule.org} {as_of} 기준." if (rule.org and as_of) else first
    if len(d) > DESC_MAX_KO or not core_in_front(d, core_of(rule, slots), CORE_DESC_SPAN):
        return None
    return d


def apply(rel: str, title: str, description: str, as_of: str) -> tuple[str, str, str | None]:
    """(title, description, rule name or None) for a KO tool page; unmatched pages pass through."""
    hit = match(rel, title)
    result: tuple[str, str, str | None] = (title, description, None)
    if hit:
        rule, slots = hit
        new_t, new_d = build_title(rule, slots), build_description(rule, slots, as_of)
        if new_t is not None and new_d is not None:
            result = (new_t, new_d, rule.name)
    if TRACE is not None:
        dir_rule = rule_for_rel(rel)
        TRACE.append((rel, dir_rule.name if dir_rule else None, result[2]))
    return result
