"""Build 토익보카 (498p) and 해석공식 (158p) with Stage 2 edge-spiral removal, nonlinear mesh, FG/BG cleanup & TOC."""
import argparse
from pathlib import Path
from build_theory_book import convert_book

PROJ = Path(__file__).resolve().parent.parent
INPUT = PROJ / "input"
DELIVERY = PROJ / "delivery"
QA = PROJ / "work" / "qa"

TOEIC_VOCA_TOC = [
    {"level": 1, "title": "DAY 01 · 백수탈출 (채용)", "page": 1},
    {"level": 1, "title": "DAY 02", "page": 17},
    {"level": 1, "title": "DAY 03", "page": 33},
    {"level": 1, "title": "DAY 04", "page": 49},
    {"level": 1, "title": "DAY 05", "page": 65},
    {"level": 1, "title": "DAY 06", "page": 81},
    {"level": 1, "title": "DAY 07", "page": 97},
    {"level": 1, "title": "DAY 08", "page": 113},
    {"level": 1, "title": "DAY 09", "page": 129},
    {"level": 1, "title": "DAY 10", "page": 143},
    {"level": 1, "title": "DAY 11", "page": 161},
    {"level": 1, "title": "DAY 12", "page": 179},
    {"level": 1, "title": "DAY 13", "page": 195},
    {"level": 1, "title": "DAY 14", "page": 211},
    {"level": 1, "title": "DAY 15", "page": 227},
    {"level": 1, "title": "DAY 16", "page": 243},
    {"level": 1, "title": "DAY 17", "page": 259},
    {"level": 1, "title": "DAY 18", "page": 275},
    {"level": 1, "title": "DAY 19", "page": 289},
    {"level": 1, "title": "DAY 20", "page": 305},
    {"level": 1, "title": "DAY 21", "page": 323},
    {"level": 1, "title": "DAY 22", "page": 339},
    {"level": 1, "title": "DAY 23", "page": 357},
    {"level": 1, "title": "DAY 24", "page": 373},
    {"level": 1, "title": "DAY 25", "page": 387},
    {"level": 1, "title": "DAY 26", "page": 403},
    {"level": 1, "title": "DAY 27", "page": 419},
    {"level": 1, "title": "DAY 28", "page": 433},
    {"level": 1, "title": "DAY 29", "page": 447},
    {"level": 1, "title": "DAY 30", "page": 463},
    {"level": 1, "title": "정답 및 해석·해설", "page": 479},
    {"level": 1, "title": "토익 필수 이디엄 표현 120", "page": 491},
]

HAESEOK_TOC = [
    {"level": 1, "title": "본문 · Unit 1 문장의 틀", "page": 1},
    {"level": 1, "title": "본문 · Unit 2 시제와 태", "page": 11},
    {"level": 1, "title": "본문 · Unit 3", "page": 19},
    {"level": 1, "title": "본문 · Unit 4", "page": 31},
    {"level": 1, "title": "본문 · Unit 5", "page": 51},
    {"level": 1, "title": "본문 · Unit 6", "page": 65},
    {"level": 1, "title": "본문 · Unit 7", "page": 81},
    {"level": 1, "title": "본문 · Unit 8", "page": 97},
    {"level": 1, "title": "친절한 해석 (해설) · Unit 1", "page": 113},
    {"level": 2, "title": "Unit 2 시제와 태", "page": 117},
    {"level": 2, "title": "Unit 3", "page": 120},
    {"level": 2, "title": "Unit 4", "page": 125},
    {"level": 2, "title": "Unit 5", "page": 133},
    {"level": 2, "title": "Unit 6", "page": 139},
    {"level": 2, "title": "Unit 7", "page": 145},
    {"level": 2, "title": "Unit 8", "page": 151},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["all", "haeseok", "toeic"], default="all")
    args = ap.parse_args()

    if args.only in ("all", "haeseok"):
        print("=== Building 해석공식 BASIC 3.0 (158p, Edge-Spiral + Stage2) ===", flush=True)
        convert_book(
            src_dir=INPUT / "해석공식",
            out_zip=DELIVERY / "해석공식-BASIC-3.0.zip",
            title="해석공식 BASIC 3.0",
            certificate="영어",
            preset="phone-scan",
            toc=HAESEOK_TOC,
            max_width=1450,
            quality=84,
            qa_sheet_path=QA / "qa_haeseok_v3.jpg",
            audit_json_path=QA / "audit_haeseok_v3.json",
        )

    if args.only in ("all", "toeic"):
        print("\n=== Building 해커스 토익 기출 보카 (498p, Edge-Spiral + Stage2) ===", flush=True)
        convert_book(
            src_dir=INPUT / "토익보카",
            out_zip=DELIVERY / "해커스-토익-기출보카.zip",
            title="해커스 토익 기출 보카 (30일 완성)",
            certificate="토익",
            preset="phone-scan",
            toc=TOEIC_VOCA_TOC,
            max_width=1450,
            quality=84,
            qa_sheet_path=QA / "qa_toeic_voca_v3.jpg",
            audit_json_path=QA / "audit_toeic_voca_v3.json",
        )

    print("\nENGLISH BOOK BUILD COMPLETE!", flush=True)


if __name__ == "__main__":
    main()
