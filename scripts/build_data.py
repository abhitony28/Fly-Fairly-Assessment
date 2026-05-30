"""
Source of truth for the curated *metadata layer* that augments OurAirports.

Emits two JSON files into data/curated/:

  overrides.json   Per-IATA metadata that OurAirports doesn't have or
                   gets wrong. Aliases (tourism + colloquial), localized
                   names, metro membership, popularity tier, and city
                   overrides where OurAirports' municipality is wrong for
                   search (e.g. BRU's municipality is "Zaventem", not
                   "Brussels"). Also force-include flags for airports we
                   want in the dataset even though they fail the
                   commercial-service filter (e.g. LOZ for London KY
                   disambiguation).

  metros.json      Multi-airport metros. OurAirports doesn't model these,
                   so we hand-curate the ~15 metros that matter for
                   global search (LON, NYC, TYO, PAR, …).

The merge into a final airports.json happens in scripts/ingest.py.

Override schema:
  {
    "city":         str   # use instead of OurAirports municipality
    "aliases":      [str] # Heathrow, Bali, Goa, ...
    "names":        {lang: str}  # localized names (CJK, Arabic, ...)
    "metro":        str   # metro code if part of one
    "popularity":   0..3  # tier override (else default by type)
    "force_include": bool # include even if it fails the filter
  }
Any field can be omitted; defaults flow from OurAirports / heuristics.
"""
from __future__ import annotations

import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Per-IATA metadata overrides.
#
# Keys are the airports we care about ranking well. Everything else in
# OurAirports just inherits CSV fields + default popularity (large=2,
# medium=1).
# ---------------------------------------------------------------------------

OVERRIDES: dict[str, dict] = {
    # ---------- London UK ----------
    "LHR": {"metro": "LON", "popularity": 3, "aliases": ["Heathrow"],
            "names": {"zh": "希思罗机场", "ja": "ヒースロー空港", "ko": "히드로 공항", "ar": "مطار هيثرو"}},
    "LGW": {"metro": "LON", "popularity": 3, "aliases": ["Gatwick"],
            "names": {"zh": "盖特威克机场", "ja": "ガトウィック空港"}},
    "STN": {"metro": "LON", "popularity": 2, "aliases": ["Stansted"], "city": "London"},
    "LCY": {"metro": "LON", "popularity": 2},
    "LTN": {"metro": "LON", "popularity": 2, "aliases": ["Luton"], "city": "London"},

    # ---------- London Ontario + Kentucky (disambiguation) ----------
    "YXU": {"popularity": 1},
    "LOZ": {"popularity": 0, "force_include": True},  # not scheduled service

    # ---------- New York metro ----------
    "JFK": {"metro": "NYC", "popularity": 3, "aliases": ["Kennedy"],
            "names": {"zh": "肯尼迪国际机场", "ja": "ジョン・F・ケネディ国際空港"}},
    "LGA": {"metro": "NYC", "popularity": 3, "aliases": ["LaGuardia"]},
    "EWR": {"metro": "NYC", "popularity": 3, "aliases": ["Newark"]},

    # ---------- Tokyo ----------
    "HND": {"metro": "TYO", "popularity": 3, "aliases": ["Haneda"], "city": "Tokyo",
            "names": {"ja": "羽田空港", "zh": "羽田机场", "ko": "하네다 공항"}},
    "NRT": {"metro": "TYO", "popularity": 3, "aliases": ["Narita"], "city": "Tokyo",
            "names": {"ja": "成田国際空港", "zh": "成田国际机场", "ko": "나리타 국제공항"}},

    # ---------- Beijing ----------
    "PEK": {"metro": "BJS", "popularity": 3,
            "names": {"zh": "北京首都国际机场", "ja": "北京首都国際空港", "ko": "베이징 서우두 국제공항"}},
    "PKX": {"metro": "BJS", "popularity": 3,
            "names": {"zh": "北京大兴国际机场", "ja": "北京大興国際空港"}},

    # ---------- Shanghai ----------
    "PVG": {"metro": "SHA", "popularity": 3, "aliases": ["Pudong"], "city": "Shanghai",
            "names": {"zh": "上海浦东国际机场", "ja": "上海浦東国際空港"}},
    "SHA": {"metro": "SHA", "popularity": 2, "aliases": ["Hongqiao"],
            "names": {"zh": "上海虹桥国际机场"}},

    # ---------- Seoul ----------
    "ICN": {"metro": "SEL", "popularity": 3, "aliases": ["Incheon"], "city": "Seoul",
            "names": {"ko": "인천국제공항", "zh": "仁川国际机场", "ja": "仁川国際空港"}},
    "GMP": {"metro": "SEL", "popularity": 2, "aliases": ["Gimpo"],
            "names": {"ko": "김포국제공항", "zh": "金浦国际机场"}},

    # ---------- Dubai ----------
    "DXB": {"popularity": 3, "aliases": ["دبي"],
            "names": {"ar": "مطار دبي الدولي", "zh": "迪拜国际机场", "ja": "ドバイ国際空港"}},
    "DWC": {"popularity": 1, "aliases": ["Al Maktoum"],
            "names": {"ar": "مطار آل مكتوم الدولي"}},

    # ---------- São Paulo ----------
    "GRU": {"metro": "SAO", "popularity": 3, "aliases": ["Guarulhos"],
            "names": {"zh": "瓜鲁柳斯国际机场"}},
    "CGH": {"metro": "SAO", "popularity": 2, "aliases": ["Congonhas"]},
    "VCP": {"metro": "SAO", "popularity": 1, "aliases": ["Viracopos"]},

    # ---------- Rome ----------
    "FCO": {"metro": "ROM", "popularity": 3, "aliases": ["Fiumicino", "Roma Fiumicino"],
            "names": {"it": "Aeroporto di Roma–Fiumicino", "zh": "罗马菲乌米奇诺机场"}},
    "CIA": {"metro": "ROM", "popularity": 1, "aliases": ["Ciampino", "Roma Ciampino"],
            "names": {"it": "Aeroporto di Roma–Ciampino"}},

    # ---------- Munich ----------
    "MUC": {"popularity": 3, "aliases": ["München"],
            "names": {"de": "Flughafen München", "zh": "慕尼黑机场", "ja": "ミュンヘン空港"}},

    # ---------- Brussels (city override — OurAirports has Zaventem) ----------
    "BRU": {"popularity": 3, "city": "Brussels", "aliases": ["Zaventem"],
            "names": {"fr": "Aéroport de Bruxelles", "nl": "Luchthaven Brussel"}},

    # ---------- Bahrain ----------
    "BAH": {"popularity": 2, "aliases": ["Bahrain"],
            "names": {"ar": "مطار البحرين الدولي"}},

    # ---------- India ----------
    "BLR": {"popularity": 3, "aliases": ["Bangalore"]},
    "BOM": {"popularity": 3, "aliases": ["Bombay"]},
    "MAA": {"popularity": 2, "aliases": ["Madras"]},
    "CCU": {"popularity": 2, "aliases": ["Calcutta"]},
    "DEL": {"popularity": 3, "aliases": ["New Delhi"]},
    "HYD": {"popularity": 2},
    "GOI": {"popularity": 2, "aliases": ["Goa", "Dabolim"]},
    "GOX": {"popularity": 1, "aliases": ["North Goa", "Mopa"]},

    # ---------- Indonesia (Bali vs Balikpapan defense) ----------
    "DPS": {"popularity": 3, "aliases": ["Bali"], "city": "Denpasar",
            "names": {"id": "Bandar Udara Ngurah Rai", "zh": "巴厘岛伍拉·赖国际机场", "ja": "ングラ・ライ国際空港"}},
    "BPN": {"popularity": 1},
    "CGK": {"popularity": 3},

    # ---------- Hawaii ----------
    "HNL": {"popularity": 2, "aliases": ["Honolulu"], "names": {"ja": "ダニエル・K・イノウエ国際空港"}},
    "OGG": {"popularity": 1, "aliases": ["Maui"]},
    "KOA": {"popularity": 1, "aliases": ["Kona", "Big Island"]},
    "LIH": {"popularity": 1, "aliases": ["Kauai"]},
    "ITO": {"popularity": 0},

    # ---------- Florida ----------
    "MIA": {"popularity": 3, "names": {"es": "Aeropuerto Internacional de Miami"}},
    "MCO": {"popularity": 3, "aliases": ["Orlando"]},
    "TPA": {"popularity": 2},
    "FLL": {"popularity": 2, "aliases": ["Fort Lauderdale"]},

    # ---------- Other US ----------
    "ATL": {"popularity": 3, "aliases": ["Hartsfield"]},
    "DFW": {"popularity": 3, "aliases": ["Dallas Fort Worth"]},
    "LAX": {"popularity": 3, "names": {"zh": "洛杉矶国际机场", "ja": "ロサンゼルス国際空港"}},
    "ORD": {"metro": "CHI", "popularity": 3, "aliases": ["O'Hare"]},
    "MDW": {"metro": "CHI", "popularity": 2, "aliases": ["Midway"]},
    "DEN": {"popularity": 3},
    "SFO": {"popularity": 3},
    "SEA": {"popularity": 3, "aliases": ["SeaTac"]},
    "BOS": {"popularity": 3, "aliases": ["Logan"]},
    "IAD": {"metro": "WAS", "popularity": 2, "aliases": ["Dulles"]},
    "DCA": {"metro": "WAS", "popularity": 2, "aliases": ["Reagan", "National"]},
    "BWI": {"metro": "WAS", "popularity": 2},
    "IAH": {"popularity": 3},
    "PHX": {"popularity": 3},
    "LAS": {"popularity": 3, "aliases": ["McCarran"]},
    "MSP": {"popularity": 2},
    "DTW": {"popularity": 2},
    "PHL": {"popularity": 2},
    "CLT": {"popularity": 2},
    "SAN": {"popularity": 2},
    "SLC": {"popularity": 2},
    "SCL": {"popularity": 3, "names": {"es": "Aeropuerto Internacional Arturo Merino Benítez"}},

    # ---------- Paris ----------
    "CDG": {"metro": "PAR", "popularity": 3, "aliases": ["Charles de Gaulle", "Roissy"],
            "names": {"fr": "Aéroport de Paris-Charles-de-Gaulle", "zh": "巴黎戴高乐机场", "ja": "シャルル・ド・ゴール国際空港"}},
    "ORY": {"metro": "PAR", "popularity": 2, "aliases": ["Orly"],
            "names": {"fr": "Aéroport de Paris-Orly"}},
    "BVA": {"metro": "PAR", "popularity": 1, "aliases": ["Beauvais"]},

    # ---------- Other Europe ----------
    "AMS": {"popularity": 3, "aliases": ["Schiphol"]},
    "FRA": {"popularity": 3, "names": {"zh": "法兰克福机场"}},
    "BER": {"popularity": 2},
    "BCN": {"popularity": 3},
    "MAD": {"popularity": 3, "aliases": ["Barajas"]},
    "ZRH": {"popularity": 3},
    "VIE": {"popularity": 2},
    "CPH": {"popularity": 2},
    "ARN": {"popularity": 2, "aliases": ["Arlanda"]},
    "OSL": {"popularity": 2},
    "HEL": {"popularity": 2},
    "DUB": {"popularity": 2},
    "LIS": {"popularity": 2},
    "ATH": {"popularity": 2},
    "IST": {"popularity": 3, "names": {"ar": "مطار إسطنبول"}},
    "SAW": {"popularity": 2, "aliases": ["Sabiha Gökçen"]},
    "MXP": {"metro": "MIL", "popularity": 3, "aliases": ["Malpensa"]},
    "LIN": {"metro": "MIL", "popularity": 1, "aliases": ["Linate"]},
    "BGY": {"metro": "MIL", "popularity": 1},
    "SVO": {"metro": "MOW", "popularity": 3, "names": {"ru": "Шереметьево"}},
    "DME": {"metro": "MOW", "popularity": 2, "names": {"ru": "Домодедово"}},

    # ---------- Other Asia ----------
    "HKG": {"popularity": 3, "names": {"zh": "香港国际机场", "ja": "香港国際空港"}},
    "TPE": {"popularity": 3, "aliases": ["Taoyuan"], "names": {"zh": "台湾桃园国际机场"}},
    "SIN": {"popularity": 3, "aliases": ["Changi"],
            "names": {"zh": "新加坡樟宜机场", "ja": "シンガポール・チャンギ国際空港"}},
    "KUL": {"popularity": 3},
    "BKK": {"metro": "BKK", "popularity": 3, "aliases": ["Suvarnabhumi"],
            "names": {"th": "ท่าอากาศยานสุวรรณภูมิ", "zh": "曼谷素万那普国际机场"}},
    "DMK": {"metro": "BKK", "popularity": 2, "aliases": ["Don Mueang"],
            "names": {"th": "ท่าอากาศยานดอนเมือง"}},
    "MNL": {"popularity": 2},
    "SGN": {"popularity": 2, "aliases": ["Saigon"]},
    "HAN": {"popularity": 2},
    "CAN": {"popularity": 3, "names": {"zh": "广州白云国际机场"}},
    "SZX": {"popularity": 3, "names": {"zh": "深圳宝安国际机场"}},
    "KIX": {"metro": "OSA", "popularity": 3, "aliases": ["Kansai"],
            "names": {"ja": "関西国際空港", "zh": "关西国际机场"}},
    "ITM": {"metro": "OSA", "popularity": 2, "aliases": ["Itami"],
            "names": {"ja": "大阪国際空港"}},

    # ---------- Middle East / Africa ----------
    "DOH": {"popularity": 3, "names": {"ar": "مطار حمد الدولي"}},
    "AUH": {"popularity": 3, "names": {"ar": "مطار زايد الدولي"}},
    "JED": {"popularity": 2, "names": {"ar": "مطار الملك عبد العزيز الدولي"}},
    "RUH": {"popularity": 2, "names": {"ar": "مطار الملك خالد الدولي"}},
    "TLV": {"popularity": 2, "aliases": ["Ben Gurion"], "names": {"he": "נמל התעופה בן גוריון"}},
    "JNB": {"popularity": 2, "aliases": ["OR Tambo"]},
    "CPT": {"popularity": 2},
    "CAI": {"popularity": 2, "names": {"ar": "مطار القاهرة الدولي"}},
    "NBO": {"popularity": 2},
    "ADD": {"popularity": 2},

    # ---------- Oceania ----------
    "SYD": {"popularity": 3},
    "MEL": {"popularity": 3, "aliases": ["Tullamarine"]},
    "BNE": {"popularity": 2},
    "PER": {"popularity": 2},
    "AKL": {"popularity": 2},

    # ---------- LATAM ----------
    "GIG": {"popularity": 2, "aliases": ["Galeão"]},
    "EZE": {"metro": "BUE", "popularity": 3, "aliases": ["Ezeiza"]},
    "AEP": {"metro": "BUE", "popularity": 1, "aliases": ["Aeroparque"]},
    "LIM": {"popularity": 2},
    "BOG": {"popularity": 2, "aliases": ["El Dorado"]},
    "MEX": {"popularity": 3, "aliases": ["Benito Juárez"]},
    "CUN": {"popularity": 2, "aliases": ["Cancun"]},
    "PTY": {"popularity": 2},

    # ---------- Canada ----------
    "YYZ": {"popularity": 3, "aliases": ["Pearson"]},
    "YVR": {"popularity": 3},
    "YUL": {"popularity": 2, "aliases": ["Trudeau"]},
    "YYC": {"popularity": 2},
    "YOW": {"popularity": 1},

    # ---------- Tulsa, Catania (brief failure cases) ----------
    "TUL": {"popularity": 1},
    "CTA": {"popularity": 2},
}


# ---------------------------------------------------------------------------
# Metros — OurAirports doesn't model multi-airport metros, so we own this.
# ---------------------------------------------------------------------------
METROS: list[dict] = [
    {"code": "LON", "name": "London", "country": "GB", "country_name": "United Kingdom",
     "airports": ["LHR", "LGW", "STN", "LCY", "LTN"], "popularity": 3,
     "aliases": [], "names": {"zh": "伦敦", "ja": "ロンドン", "ko": "런던", "ar": "لندن"}},
    {"code": "NYC", "name": "New York", "country": "US", "country_name": "United States",
     "airports": ["JFK", "LGA", "EWR"], "popularity": 3,
     "aliases": ["NY", "New York City"],
     "names": {"zh": "纽约", "ja": "ニューヨーク", "ko": "뉴욕", "ar": "نيويورك"}},
    {"code": "TYO", "name": "Tokyo", "country": "JP", "country_name": "Japan",
     "airports": ["HND", "NRT"], "popularity": 3,
     "aliases": [], "names": {"ja": "東京", "zh": "东京", "ko": "도쿄"}},
    {"code": "BJS", "name": "Beijing", "country": "CN", "country_name": "China",
     "airports": ["PEK", "PKX"], "popularity": 3,
     "aliases": [], "names": {"zh": "北京", "ja": "北京", "ko": "베이징"}},
    {"code": "SHA", "name": "Shanghai", "country": "CN", "country_name": "China",
     "airports": ["PVG", "SHA"], "popularity": 3,
     "aliases": [], "names": {"zh": "上海", "ja": "上海", "ko": "상하이"}},
    {"code": "SEL", "name": "Seoul", "country": "KR", "country_name": "South Korea",
     "airports": ["ICN", "GMP"], "popularity": 3,
     "aliases": [], "names": {"ko": "서울", "zh": "首尔", "ja": "ソウル"}},
    {"code": "PAR", "name": "Paris", "country": "FR", "country_name": "France",
     "airports": ["CDG", "ORY", "BVA"], "popularity": 3,
     "aliases": [], "names": {"fr": "Paris", "zh": "巴黎", "ja": "パリ"}},
    {"code": "ROM", "name": "Rome", "country": "IT", "country_name": "Italy",
     "airports": ["FCO", "CIA"], "popularity": 3,
     "aliases": ["Roma"], "names": {"it": "Roma", "zh": "罗马", "ja": "ローマ"}},
    {"code": "MIL", "name": "Milan", "country": "IT", "country_name": "Italy",
     "airports": ["MXP", "LIN", "BGY"], "popularity": 2,
     "aliases": ["Milano"], "names": {"it": "Milano"}},
    {"code": "WAS", "name": "Washington", "country": "US", "country_name": "United States",
     "airports": ["IAD", "DCA", "BWI"], "popularity": 2,
     "aliases": ["Washington DC", "DC"], "names": {}},
    {"code": "SAO", "name": "São Paulo", "country": "BR", "country_name": "Brazil",
     "airports": ["GRU", "CGH", "VCP"], "popularity": 3,
     "aliases": ["Sao Paulo"], "names": {"pt": "São Paulo"}},
    {"code": "BUE", "name": "Buenos Aires", "country": "AR", "country_name": "Argentina",
     "airports": ["EZE", "AEP"], "popularity": 2,
     "aliases": [], "names": {"es": "Buenos Aires"}},
    {"code": "MOW", "name": "Moscow", "country": "RU", "country_name": "Russia",
     "airports": ["SVO", "DME"], "popularity": 3,
     "aliases": [], "names": {"ru": "Москва"}},
    {"code": "CHI", "name": "Chicago", "country": "US", "country_name": "United States",
     "airports": ["ORD", "MDW"], "popularity": 3,
     "aliases": [], "names": {}},
    {"code": "BKK", "name": "Bangkok", "country": "TH", "country_name": "Thailand",
     "airports": ["BKK", "DMK"], "popularity": 3,
     "aliases": [], "names": {"th": "กรุงเทพมหานคร", "zh": "曼谷"}},
    {"code": "OSA", "name": "Osaka", "country": "JP", "country_name": "Japan",
     "airports": ["KIX", "ITM"], "popularity": 2,
     "aliases": [], "names": {"ja": "大阪", "zh": "大阪"}},
]


def build() -> None:
    out_dir = Path(__file__).resolve().parent.parent / "data" / "curated"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "overrides.json").write_text(
        json.dumps(OVERRIDES, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    (out_dir / "metros.json").write_text(
        json.dumps(METROS, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Wrote {len(OVERRIDES)} overrides and {len(METROS)} metros to {out_dir}")


if __name__ == "__main__":
    build()
