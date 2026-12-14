"""Convert all 4 theory books into delivery/*.zip with visual before/after QA sheets."""
from pathlib import Path
from build_theory_book import convert_book

PROJ = Path(__file__).resolve().parent.parent
INPUT = PROJ / "input"
DELIVERY = PROJ / "delivery"
QA = PROJ / "work" / "qa"
QA.mkdir(parents=True, exist_ok=True)

BOOKS = [
    {
        "slug": "hvac",
        "src": INPUT / "공조냉동기계기사 필기 이론",
        "out": DELIVERY / "공조냉동기계기사-필기-이론.zip",
        "title": "공조냉동기계기사 필기 핵심이론 (2025)",
        "cert": "공조냉동기계기사",
        "preset": "phone-scan",
        "max_width": 1450,
        "quality": 84,
        "toc": [
            {"level": 1, "title": "표지 및 출제기준", "page": 1},
        ],
    },
    {
        "slug": "elec",
        "src": INPUT / "전기기사 필기 이론",
        "out": DELIVERY / "전기기사-필기-이론.zip",
        "title": "전기기사 필기 핵심이론 (한권끝장)",
        "cert": "전기기사",
        "preset": "phone-scan",
        "max_width": 1450,
        "quality": 84,
        "toc": [
            {"level": 1, "title": "핵심 이론 안내", "page": 1},
        ],
    },
    {
        "slug": "fire_prac",
        "src": INPUT / "2026 소방설비기사 실기 전기분야",
        "out": DELIVERY / "2026-소방설비기사-실기-전기분야-이론.zip",
        "title": "2026 소방설비기사 실기 전기분야 이론",
        "cert": "소방설비기사(전기)",
        "preset": "clean",
        "max_width": 1600,
        "quality": 86,
        "toc": [
            {"level": 1, "title": "표지 및 시험 정보", "page": 1},
        ],
    },
    {
        "slug": "fire_writ",
        "src": INPUT / "2026 소방설비기사 필기",
        "out": DELIVERY / "2026-소방설비기사-필기-이론.zip",
        "title": "2026 소방설비기사 필기 핵심이론 (초스피드 기억법)",
        "cert": "소방설비기사(전기)",
        "preset": "clean",
        "max_width": 1600,
        "quality": 86,
        "toc": [
            {"level": 1, "title": "표지 및 차례", "page": 1},
            {"level": 1, "title": "제1편 소방원론", "page": 9},
            {"level": 2, "title": "제1장 화재론", "page": 9},
            {"level": 2, "title": "제2장 방화론", "page": 18},
            {"level": 1, "title": "제2편 소방관계법규", "page": 23},
            {"level": 1, "title": "제3편 소방전기일반", "page": 46},
            {"level": 2, "title": "제1장 직류회로", "page": 46},
            {"level": 2, "title": "제2장 정전계", "page": 47},
            {"level": 2, "title": "제3장 자기", "page": 49},
            {"level": 2, "title": "제4장 교류회로", "page": 51},
            {"level": 2, "title": "제5장 자동제어", "page": 54},
            {"level": 1, "title": "제4편 소방전기시설의 구조 및 원리", "page": 56},
            {"level": 2, "title": "제1장 경보설비의 구조 및 원리", "page": 56},
            {"level": 2, "title": "제2장 피난구조설비 및 소화활동설비", "page": 61},
            {"level": 2, "title": "제3장 소방전기시설", "page": 62},
        ],
    },
]


def main():
    for b in BOOKS:
        print(f"\n=== Converting {b['title']} ({b['preset']}) ===", flush=True)
        convert_book(
            src_dir=b["src"],
            out_zip=b["out"],
            title=b["title"],
            certificate=b["cert"],
            preset=b["preset"],
            toc=b["toc"],
            max_width=b["max_width"],
            quality=b["quality"],
            qa_sheet_path=QA / f"qa_{b['slug']}.jpg",
        )
    print("\nALL 4 THEORY BOOKS CONVERTED!", flush=True)


if __name__ == "__main__":
    main()
