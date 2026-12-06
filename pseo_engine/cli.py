"""CLI entry point for pSEO Revenue Autopilot."""

from __future__ import annotations

import argparse
import functools
import http.server
import os
import socketserver
import sys
from pathlib import Path

from datetime import datetime, timezone

from pseo_engine.aff_policy import FALLBACK_LINKS, health_check_links
from pseo_engine.adsense_guardian import (
    learn_from_rejection,
    render_guardian_markdown,
    rollback_policy,
    run_guardian,
    write_guardian_outputs,
)
from pseo_engine.autopilot_brain import (
    HealthReport,
    check_affiliate_links,
    load_last_good_snapshot,
    save_last_good_snapshot,
    track_evolution,
    write_health_outputs,
)
from pseo_engine.calculators import simulate_pseo_monthly_revenue
from pseo_engine.config import SiteConfig
from pseo_engine.fetchers import (
    FinancialProduct,
    SubsidyProgram,
    fetch_financial_products,
    fetch_subsidy_programs,
)
from pseo_engine.generator import generate_site
from pseo_engine.index_policy import HashRun
from pseo_engine.indexer import submit_indexnow
from pseo_engine.seo_audit import audit_dist
from pseo_engine.social_poster import compose_daily_briefing, post_to_x


EXIT_NO_DATA = 2  # P-02: live API failed and no last-good snapshot -> skip deploy


def _gha_warning(msg: str) -> None:
    print(f"::warning title=pseo_data::{msg}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"- WARNING: {msg}\n")


def x_result_annotation(res: dict) -> str | None:
    """P-22: X API 402 (no credits / plan) is a warning, not a failure (plan 7.1)."""
    if res.get("status") == 402:
        return "::warning title=x_autopost_402::X API returned 402 (payment required); post skipped, build continues"
    return None


def resolve_primary_data(cfg: SiteConfig, products, fin_src: str, subsidies, sub_src: str):
    """P-02: production builds never publish seed data.

    Returns (products, fin_src, subsidies, sub_src, ok). In DRY_RUN seed data is allowed
    (developer preview). Otherwise a seed source is replaced by ``data/last_good/<name>.json``;
    when that snapshot is missing ``ok`` is False and the caller exits with EXIT_NO_DATA.
    """
    if cfg.dry_run:
        return products, fin_src, subsidies, sub_src, True
    ok = True
    if fin_src.startswith("seed_"):
        snap = load_last_good_snapshot(cfg.data_dir, "finlife")
        if snap is None:
            _gha_warning("finlife live fetch failed and data/last_good/finlife.json is missing; deploy skipped")
            ok = False
        else:
            items, fin_src = snap
            products = [FinancialProduct(**it) for it in items]
            _gha_warning(f"finlife live fetch failed; using {fin_src}")
    if sub_src.startswith("seed_"):
        snap = load_last_good_snapshot(cfg.data_dir, "subsidy24")
        if snap is None:
            _gha_warning("subsidy24 live fetch failed and data/last_good/subsidy24.json is missing; deploy skipped")
            ok = False
        else:
            items, sub_src = snap
            subsidies = [SubsidyProgram(**it) for it in items]
            _gha_warning(f"subsidy24 live fetch failed; using {sub_src}")
    return products, fin_src, subsidies, sub_src, ok


def cmd_run(cfg: SiteConfig) -> int:
    products, fin_src = fetch_financial_products(cfg)
    subsidies, sub_src = fetch_subsidy_programs(cfg)

    # 1) Save last-good live snapshots (restored by actions/cache in CI, never committed)
    if fin_src.startswith("live_"):
        save_last_good_snapshot(cfg.data_dir, "finlife", [p.__dict__ for p in products], fin_src)
    if sub_src.startswith("live_"):
        save_last_good_snapshot(cfg.data_dir, "subsidy24", [s.__dict__ for s in subsidies], sub_src)

    products, fin_src, subsidies, sub_src, data_ok = resolve_primary_data(
        cfg, products, fin_src, subsidies, sub_src
    )
    if not data_ok:
        return EXIT_NO_DATA
    # Developer banner only in DRY_RUN (P-02)
    is_sample = cfg.dry_run and (fin_src.startswith("seed_") or sub_src.startswith("seed_"))

    # 2) Affiliate LinkGuard: fallbacks + finance CPA only when review env vars allow it (R-11)
    link_map = health_check_links()
    _resolved_links, link_healths, healed_events = check_affiliate_links(
        link_map,
        fallback_url=FALLBACK_LINKS[0],
        dry_run=cfg.dry_run,
    )

    # R-16: snapshot page hashes before the build; cache miss -> live sitemap lastmod, IndexNow 0
    stale_status = cfg.dist_dir / "status.html"
    if stale_status.exists():
        stale_status.unlink()
    hash_run = HashRun.begin(cfg.data_dir, cfg.site_url, live_fetch=not cfg.dry_run)
    pages = generate_site(cfg, products, subsidies, is_sample_data=is_sample, hash_run=hash_run)

    # 3) Autonomous AdSense Guardian (evaluate -> quarantine auto-heal -> policy evolution -> deploy gate)
    guardian_decision = run_guardian(
        cfg.dist_dir,
        site_url=cfg.site_url,
        data_dir=cfg.data_dir,
        monetization_mode=cfg.monetization_mode,
        adsense_client_id=cfg.adsense_client_id,
        is_sample_data=is_sample,
        auto_heal=True,
        persist_learning=True,
    )
    if guardian_decision.healed_pages:
        hash_run.indexable -= set(guardian_decision.healed_pages)
    guardian_report_path = write_guardian_outputs(cfg.data_dir, guardian_decision)

    report = audit_dist(cfg.dist_dir, site_url=cfg.site_url, data_dir=cfg.data_dir)
    if guardian_decision.verdict == "BLOCK_DEPLOY":
        print(
            f"::error title=adsense_guardian_block::score={guardian_decision.readiness_score:.1f} "
            f"critical={len(guardian_decision.evaluation.critical_findings)}"
        )
        index_result = {"mode": "blocked", "count": 0, "message": "blocked by AdSense Guardian"}
    else:
        index_result = submit_indexnow(cfg, hash_run.indexnow_urls())

    # 4) Self-Evolution tracking (detect new high-rate / new subsidy items vs previous run)
    highlights = [f"[금리] {p.bank_name} {p.product_name} ({p.max_rate_pct:.2f}%)" for p in products[:5]] + [
        f"[보조금] {s.title} ({s.agency})" for s in subsidies[:5]
    ]
    new_evo = track_evolution(cfg.data_dir, highlights)

    overall = "HEALTHY" if (report.passed and not healed_events) else ("DEGRADED" if report.passed else "CRITICAL")
    health = HealthReport(
        checked_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        overall_status=overall,
        api_sources={"finlife": fin_src, "subsidy24": sub_src},
        api_counts={"finlife": len(products), "subsidy24": len(subsidies)},
        link_checks=link_healths,
        total_pages=len(pages),
        seo_audit_passed=report.passed,
        evolution_new_items=new_evo,
        self_healed_events=healed_events,
    )
    status_path = write_health_outputs(cfg.data_dir, cfg.dist_dir, health, cfg.site_name)

    print(f"[1/6] 금융 데이터 수집 완료: {len(products)}건 ({fin_src})")
    print(f"[2/6] 보조금 데이터 수집 완료: {len(subsidies)}건 ({sub_src})")
    print(f"[3/6] pSEO 정적 사이트 빌드 완료: {len(pages)}개 페이지 -> {cfg.dist_dir}")
    print(
        f"[4/6] 애드센스 자율판단 게이트: {guardian_decision.verdict} "
        f"(준비도 {guardian_decision.readiness_score:.1f}점, 격리 {len(guardian_decision.healed_pages)}건, "
        f"연속 {guardian_decision.green_streak}/{guardian_decision.required_green_streak}회) -> {guardian_report_path}"
    )
    print(
        f"[5/6] SEO 품질 감사: {'PASS' if report.passed else 'FAIL'} "
        f"(HTML {report.total_html_pages}개, 깨진 링크 {len(report.broken_internal_links)}건, "
        f"중복 제목 {len(report.duplicate_titles)}건)"
    )
    print(
        f"[6/6] 자가진단·진화 리포트: {overall} | 제휴 링크 {sum(1 for l in link_healths if l.alive)}/{len(link_healths)} 정상 "
        f"| 신규 탐지 {len(new_evo)}건 -> {status_path}"
    )
    print(f"      IndexNow: {index_result['message']}")
    if os.environ.get("ENABLE_X_AUTOPOST", "").strip().lower() in {"1", "true", "yes"} and guardian_decision.verdict != "BLOCK_DEPLOY":
        top_p = max(products, key=lambda x: x.max_rate_pct, default=None)
        top_s = subsidies[0] if subsidies else None
        rate_line = (
            f"오늘의 최고 금리: {top_p.bank_name} {top_p.product_name} (최고 연 {top_p.max_rate_pct:.2f}%)"
            if top_p
            else "6대 공공 API 금리·실거래가 업데이트 완료"
        )
        sub_line = (
            f"핵심 지원금: {top_s.title} ({top_s.agency})"
            if top_s
            else "2026 보조금24·청약홈·K-Startup 공고 최신화 완료"
        )
        x_res = post_to_x(compose_daily_briefing(cfg.site_url, rate_line, sub_line), dry_run=cfg.dry_run)
        note = x_result_annotation(x_res)
        if note:
            print(note)
            summary = os.environ.get("GITHUB_STEP_SUMMARY", "")
            if summary:
                with open(summary, "a", encoding="utf-8") as fh:
                    fh.write("- WARNING: X API 402, daily post skipped (status=unknown)\n")
        print(f"      X Auto-Post: mode={x_res.get('mode')} status={x_res.get('status', '-')}")
    return 0 if (report.passed and guardian_decision.verdict != "BLOCK_DEPLOY") else 1


def cmd_audit(cfg: SiteConfig, *, summary: bool = False) -> int:
    report = audit_dist(cfg.dist_dir, site_url=cfg.site_url, data_dir=cfg.data_dir)
    print(f"총 HTML 페이지: {report.total_html_pages}")
    print(f"중복 제목: {len(report.duplicate_titles)}")
    print(f"중복 설명: {len(report.duplicate_descriptions)}")
    print(f"깨진 내부 링크: {len(report.broken_internal_links)}")
    print(f"JSON-LD 오류: {len(report.invalid_json_ld)}")
    print(f"YMYL 면책 누락: {len(report.missing_ymyl_disclaimer)}")
    print(f"인터랙티브 위젯 누락: {len(report.missing_interactive_widget)}")
    print(f"필수 파일 누락: {len(report.missing_core_files)}")
    print(f"noindex+타 canonical 충돌: {len(report.index_conflicts)}")
    print(f"FAQPage JSON-LD: {len(report.faq_page_ld)}")
    print(f"GSC CSV 오류: {len(report.gsc_errors)}")
    if summary:
        for line in report.summary_lines():
            print(f"  {line}")
    print(f"최종 결과: {'PASS' if report.passed else 'FAIL'}")
    return 0 if report.passed else 1


def cmd_guardian(cfg: SiteConfig, *, no_heal: bool = False, as_json: bool = False) -> int:
    import json

    decision = run_guardian(
        cfg.dist_dir,
        site_url=cfg.site_url,
        data_dir=cfg.data_dir,
        monetization_mode=cfg.monetization_mode,
        adsense_client_id=cfg.adsense_client_id,
        is_sample_data=cfg.dry_run,
        auto_heal=not no_heal,
        persist_learning=False,
    )
    if as_json:
        out = {
            "verdict": decision.verdict,
            "readiness_score": decision.readiness_score,
            "submission_ready": decision.submission_ready,
            "green_streak": decision.green_streak,
            "required_green_streak": decision.required_green_streak,
            "healed_pages": decision.healed_pages,
            "recommended_monetization_mode": decision.recommended_monetization_mode,
            "monetization_ready": decision.monetization_ready,
            "monetization_reason": decision.monetization_reason,
            "pillar_scores": decision.evaluation.pillar_scores,
            "critical_count": len(decision.evaluation.critical_findings),
            "warning_count": len(decision.evaluation.warning_findings),
            "max_pairwise_jaccard": decision.evaluation.max_pairwise_jaccard,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(render_guardian_markdown(decision))
    return 1 if decision.verdict == "BLOCK_DEPLOY" else 0


def cmd_learn_rejection(cfg: SiteConfig, *, reason: str, urls: str = "", notes: str = "") -> int:
    import json

    affected = [u.strip() for u in (urls or "").split(",") if u.strip()]
    res = learn_from_rejection(cfg.data_dir, reason, affected_urls=affected, notes=notes)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_guardian_rollback(cfg: SiteConfig, *, gen: int) -> int:
    import json

    res = rollback_policy(cfg.data_dir, gen)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


class _ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def cmd_serve(cfg: SiteConfig, port: int) -> int:
    if not (cfg.dist_dir / "index.html").exists():
        print("dist/index.html이 없어 먼저 빌드를 실행합니다...")
        if cmd_run(cfg) != 0:
            return 1
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(cfg.dist_dir))
    with _ReusableTCPServer(("127.0.0.1", port), handler) as httpd:
        print(f"로컬 미리보기 서버 실행 중: http://127.0.0.1:{port}/index.html (종료: Ctrl+C)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n서버를 종료합니다.")
    return 0


def cmd_revenue_sim() -> int:
    print("=== 한국 금융·보조금 pSEO 예상 월수익 시뮬레이션 (보수적 기준: RPM 9,000원, 제휴 CPA 25,000원) ===")
    for pv in (10_000, 30_000, 50_000, 100_000, 300_000):
        s = simulate_pseo_monthly_revenue(pv)
        print(
            f"월 PV {pv:>7,} | 애드센스 {s['adsense_revenue_krw']:>9,}원 "
            f"+ 제휴({s['affiliate_conversions']:>3}건) {s['affiliate_revenue_krw']:>9,}원 "
            f"= 합계 {s['total_monthly_revenue_krw']:>10,}원/월"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pseo-autopilot",
        description="공공데이터 기반 완전 자동화 pSEO 수익 파이프라인 CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="데이터 수집 -> SEO 페이지 빌드 -> 애드센스 자율판단 -> SEO 감사 -> IndexNow 실행")
    audit_p = sub.add_parser("audit", help="dist/ 디렉터리 SEO·YMYL 품질 감사")
    audit_p.add_argument("--summary", action="store_true", help="디렉터리별 index/noindex/canonical 수 출력")
    guard_p = sub.add_parser("guardian", help="dist/ 애드센스 승인 거부 방지 자율판단 스코어카드")
    guard_p.add_argument("--no-heal", action="store_true", help="자동 격리 치유 없이 진단만 수행")
    guard_p.add_argument("--json", action="store_true", help="JSON 형식으로 출력")
    rej_p = sub.add_parser("learn-rejection", help="애드센스 심사 반려 사유를 자율학습 정책에 반영")
    rej_p.add_argument("--reason", required=True, help="반려 사유 원문 또는 코드")
    rej_p.add_argument("--urls", default="", help="문제가 지적된 쉼표 구분 상대/전체 URL")
    rej_p.add_argument("--notes", default="", help="운영자 참고 메모")
    rb_p = sub.add_parser("guardian-rollback", help="학습 이력의 특정 세대(gen) 정책으로 안전 롤백")
    rb_p.add_argument("--gen", type=int, required=True, help="복원할 정책 generation 번호 (0=기본값)")
    serve_p = sub.add_parser("serve", help="빌드된 dist/ 로컬 미리보기 서버 실행")
    serve_p.add_argument("--port", type=int, default=8080, help="로컬 포트 (기본: 8080)")
    sub.add_parser("revenue-sim", help="월간 트래픽별 예상 애드센스 + CPA 수익 시뮬레이션")

    args = parser.parse_args(argv)
    cfg = SiteConfig.from_env(Path.cwd())

    if args.command == "run":
        return cmd_run(cfg)
    if args.command == "audit":
        return cmd_audit(cfg, summary=args.summary)
    if args.command == "guardian":
        return cmd_guardian(cfg, no_heal=args.no_heal, as_json=args.json)
    if args.command == "learn-rejection":
        return cmd_learn_rejection(cfg, reason=args.reason, urls=args.urls, notes=args.notes)
    if args.command == "guardian-rollback":
        return cmd_guardian_rollback(cfg, gen=args.gen)
    if args.command == "serve":
        return cmd_serve(cfg, args.port)
    if args.command == "revenue-sim":
        return cmd_revenue_sim()
    return 1


if __name__ == "__main__":
    sys.exit(main())
