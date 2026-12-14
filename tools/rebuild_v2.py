"""Rebuild HVAC & Elec with deskew + spine-dewarp + readable contrast + full TOC, and add full TOC to Fire Practical."""
from pathlib import Path
from build_theory_book import convert_book, update_zip_toc_only

PROJ = Path(__file__).resolve().parent.parent
DELIVERY = PROJ / "delivery"
QA = PROJ / "work" / "qa"

HVAC_TOC = [
    {"level": 1, "title": "표지 · 출제기준 · 목차", "page": 1},
    {"level": 1, "title": "제1장 에너지관리 (공기조화)", "page": 14},
    {"level": 2, "title": "Ⅰ. 공기조화의 기초", "page": 16},
    {"level": 2, "title": "Ⅱ. 공기의 성질", "page": 21},
    {"level": 2, "title": "Ⅲ. 공조부하", "page": 32},
    {"level": 2, "title": "Ⅳ. 공조방식", "page": 37},
    {"level": 2, "title": "Ⅴ. 공기조화장치", "page": 44},
    {"level": 2, "title": "Ⅵ. 덕트 및 부속설비", "page": 53},
    {"level": 2, "title": "Ⅶ. 난방", "page": 61},
    {"level": 2, "title": "Ⅷ. 보일러 운전 및 안전관리", "page": 77},
    {"level": 2, "title": "Ⅸ. T.A.B", "page": 82},
    {"level": 1, "title": "제2장 공조냉동 설계 (열역학)", "page": 86},
    {"level": 2, "title": "Ⅰ. 열역학의 기본 사항", "page": 86},
    {"level": 2, "title": "Ⅱ. 순수물질의 성질", "page": 97},
    {"level": 2, "title": "Ⅲ. 이상기체", "page": 99},
    {"level": 2, "title": "Ⅳ. 열역학 제1법칙", "page": 103},
    {"level": 2, "title": "Ⅴ. 열역학 제2법칙", "page": 105},
    {"level": 2, "title": "Ⅵ. 가스 및 증기의 유동", "page": 111},
    {"level": 2, "title": "Ⅶ. 가스 사이클", "page": 112},
    {"level": 2, "title": "Ⅷ. 증기동력 사이클", "page": 116},
    {"level": 1, "title": "제3장 공조냉동 설계 (냉동공학)", "page": 121},
    {"level": 2, "title": "Ⅰ. 냉동의 기초", "page": 121},
    {"level": 2, "title": "Ⅱ. 냉동사이클", "page": 126},
    {"level": 2, "title": "Ⅲ. 냉매", "page": 134},
    {"level": 2, "title": "Ⅳ. 냉동장치 (압축기·응축기·팽창밸브·증발기)", "page": 141},
    {"level": 2, "title": "Ⅴ. 부속기기", "page": 157},
    {"level": 2, "title": "Ⅵ. 냉동기의 시험 및 운전", "page": 166},
    {"level": 2, "title": "Ⅶ. 냉장 부하계산", "page": 169},
    {"level": 1, "title": "제4장 시운전 및 안전관리 (전기제어)", "page": 170},
    {"level": 2, "title": "Ⅰ. 전기의 기초", "page": 170},
    {"level": 2, "title": "Ⅱ. 교류회로", "page": 176},
    {"level": 2, "title": "Ⅲ. 전기기기", "page": 186},
    {"level": 2, "title": "Ⅳ. 전기측정", "page": 199},
    {"level": 2, "title": "Ⅴ. 자동제어", "page": 204},
    {"level": 2, "title": "Ⅵ. 안전관리의 개요", "page": 226},
    {"level": 2, "title": "Ⅶ. 고압가스안전관리법", "page": 234},
    {"level": 2, "title": "Ⅷ. 기계설비법", "page": 253},
    {"level": 2, "title": "냉동관련 법규 예상문제", "page": 267},
    {"level": 1, "title": "제5장 유지보수공사관리 (배관일반)", "page": 293},
    {"level": 2, "title": "Ⅰ. 배관재료", "page": 293},
    {"level": 2, "title": "Ⅱ. 배관공작", "page": 307},
    {"level": 2, "title": "Ⅲ. 배관 도시", "page": 309},
    {"level": 2, "title": "Ⅳ. 급배수·위생설비", "page": 315},
    {"level": 2, "title": "Ⅴ. 공조배관", "page": 322},
    {"level": 2, "title": "Ⅵ. 냉동설비", "page": 326},
    {"level": 2, "title": "Ⅶ. 가스설비", "page": 329},
]

ELEC_TOC = [
    {"level": 1, "title": "핵심 이론 안내", "page": 1},
    {"level": 1, "title": "SUBJECT 01 회로이론·제어공학", "page": 3},
    {"level": 1, "title": "SUBJECT 02 전력공학", "page": 55},
    {"level": 1, "title": "SUBJECT 03 전기자기학", "page": 97},
    {"level": 1, "title": "SUBJECT 04 전기기기", "page": 151},
    {"level": 1, "title": "SUBJECT 05 전기설비기술기준", "page": 213},
]

FIRE_PRAC_TOC = [
    {"level": 1, "title": "표지 · 시험 정보 · 차례", "page": 1},
    {"level": 1, "title": "Chapter 01 경보설비", "page": 12},
    {"level": 2, "title": "01 비상경보설비", "page": 12},
    {"level": 2, "title": "02 비상방송설비", "page": 15},
    {"level": 2, "title": "03 자동화재탐지설비", "page": 21},
    {"level": 2, "title": "04 자동화재속보설비", "page": 74},
    {"level": 2, "title": "05 누전경보기", "page": 76},
    {"level": 2, "title": "06 가스누설경보기", "page": 82},
    {"level": 1, "title": "Chapter 02 피난구조설비", "page": 97},
    {"level": 2, "title": "01 유도등 및 유도표지", "page": 97},
    {"level": 2, "title": "02 비상조명등 및 휴대용 비상조명등", "page": 107},
    {"level": 1, "title": "Chapter 03 소화활동설비", "page": 119},
    {"level": 2, "title": "01 비상콘센트설비", "page": 119},
    {"level": 2, "title": "02 무선통신보조설비", "page": 123},
    {"level": 1, "title": "Chapter 04 전원설비 및 배선공사", "page": 132},
    {"level": 2, "title": "01 전원의 종류", "page": 132},
    {"level": 2, "title": "02 비상전원(예비전원)", "page": 133},
    {"level": 2, "title": "03 소방설비의 배선공사", "page": 139},
    {"level": 1, "title": "Chapter 05 시퀀스 제어", "page": 163},
    {"level": 2, "title": "01 시퀀스 제어회로의 기본 용어", "page": 163},
    {"level": 2, "title": "02 부울대수 · 03 논리회로", "page": 165},
    {"level": 2, "title": "04 소방 관련 시퀀스 회로", "page": 168},
    {"level": 1, "title": "Chapter 06 소방시설의 도면 및 배선결선도", "page": 199},
    {"level": 2, "title": "01 자동화재탐지설비", "page": 199},
    {"level": 2, "title": "02 비상방송설비", "page": 208},
    {"level": 2, "title": "03 옥내소화전설비", "page": 226},
    {"level": 2, "title": "04 습식 스프링클러설비", "page": 233},
    {"level": 2, "title": "05 준비작동식 스프링클러설비", "page": 241},
    {"level": 2, "title": "06 가스계 소화설비", "page": 257},
    {"level": 2, "title": "07 거실 제연설비(상가제연)", "page": 271},
    {"level": 2, "title": "08 특별피난계단 계단실·부속실 제연설비", "page": 277},
    {"level": 2, "title": "09 배연창 설비 · 10 자동방화문 설비", "page": 284},
]


def main():
    inp = PROJ / "input"
    print("=== 1/2 Rebuilding 공조냉동기계기사 필기 핵심이론 (Stage2 Mesh + FG/BG + Uniform + TOC) ===", flush=True)
    convert_book(
        src_dir=inp / "공조냉동기계기사 필기 이론",
        out_zip=DELIVERY / "공조냉동기계기사-필기-이론.zip",
        title="공조냉동기계기사 필기 핵심이론 (2025)",
        certificate="공조냉동기계기사",
        preset="phone-scan",
        toc=HVAC_TOC,
        max_width=1450,
        quality=84,
        qa_sheet_path=QA / "qa_hvac_v3.jpg",
        audit_json_path=QA / "audit_hvac_v3.json",
    )

    print("\n=== 2/2 Rebuilding 전기기사 필기 핵심이론 (Stage2 Mesh + FG/BG + Uniform + TOC) ===", flush=True)
    convert_book(
        src_dir=inp / "전기기사 필기 이론",
        out_zip=DELIVERY / "전기기사-필기-이론.zip",
        title="전기기사 필기 핵심이론 (한권끝장)",
        certificate="전기기사",
        preset="phone-scan",
        toc=ELEC_TOC,
        max_width=1450,
        quality=84,
        qa_sheet_path=QA / "qa_elec_v3.jpg",
        audit_json_path=QA / "audit_elec_v3.json",
    )

    print("\nALL STAGE-2 REBUILDS COMPLETE!", flush=True)


if __name__ == "__main__":
    main()
