"""Comprehensive offline unit tests for US HTSUS Tariff & Trade Duty Intelligence."""

from __future__ import annotations

import asyncio
import json
import unittest

from src.clients import HttpResponse
from src.engine import TariffQueryConfig, run_tariff_query
from src.parsers import (
    parse_ad_valorem_pct,
    parse_federal_register_notices,
    parse_fta_programs,
    parse_usitc_hts_rows,
)

SAMPLE_USITC_ROWS = [
    {
        "htsno": "8507.60.00",
        "indent": "1",
        "description": "Lithium-ion batteries",
        "general": "3.4%",
        "special": "Free (A,AU,KR,S,SG)",
        "other": "40%",
        "units": None,
        "footnotes": [{"value": "See 9903.88.03 for Section 301 additional duty."}],
    },
    {
        "htsno": "8507.60.00.10",
        "indent": "2",
        "description": "For electrically powered vehicles",
        "general": "",
        "special": "",
        "other": "",
        "units": ["No.", "kg"],
        "footnotes": [],
    },
    {
        "htsno": "8507.60.00.30",
        "indent": "3",
        "description": "Battery energy storage systems",
        "general": "",
        "special": "",
        "other": "",
        "units": ["No.", "kg"],
        "footnotes": [],
    },
]

SAMPLE_FR_PAYLOAD = {
    "results": [
        {
            "document_number": "2026-11158",
            "title": "Notice of Section 301 Tariff Action on Lithium Batteries (9903.88.03)",
            "type": "Notice",
            "abstract": "USTR modifies Section 301 tariff duties for subheading 9903.88.03.",
            "publication_date": "2026-06-04",
            "html_url": "https://www.federalregister.gov/documents/2026/06/04/2026-11158",
            "pdf_url": "https://www.govinfo.gov/content/pkg/FR-2026-06-04/pdf/2026-11158.pdf",
            "agencies": [{"name": "Office of the United States Trade Representative"}],
        }
    ]
}


class FakeHttpClient:
    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self._responses = responses

    async def get(self, url: str, *, timeout: float = 20.0) -> HttpResponse:
        for prefix, resp in self._responses.items():
            if url.startswith(prefix):
                return resp
        return HttpResponse(url=url, status_code=404, text="")


class TestTariffParsers(unittest.TestCase):
    def test_ad_valorem_and_fta_parsing(self) -> None:
        self.assertEqual(parse_ad_valorem_pct("3.4%"), 3.4)
        self.assertEqual(parse_ad_valorem_pct("Free"), 0.0)
        self.assertIsNone(parse_ad_valorem_pct("2.5 cents/kg"))
        ftas = parse_fta_programs("Free (A,AU,KR,S,SG)")
        self.assertIn("USMCA (Mexico/Canada)", ftas)
        self.assertIn("Korea KORUS FTA", ftas)
        self.assertIn("Australia FTA", ftas)

    def test_parent_duty_inheritance_and_ch99_footnotes(self) -> None:
        parsed = parse_usitc_hts_rows(SAMPLE_USITC_ROWS, query="8507.60")
        self.assertEqual(len(parsed), 3)
        leaf = parsed[2]
        self.assertEqual(leaf["htsno"], "8507.60.00.30")
        self.assertEqual(leaf["htsDigits"], 10)
        # Inherited from parent 8507.60.00!
        self.assertEqual(leaf["effectiveGeneralRate"], "3.4%")
        self.assertEqual(leaf["estimatedAdValoremPct"], 3.4)
        self.assertEqual(leaf["effectiveColumn2Rate"], "40%")
        self.assertEqual(leaf["rateInheritedFrom"], "8507.60.00")
        self.assertIn("9903.88.03", leaf["chapter99Codes"])
        self.assertIn("Lithium-ion batteries > For electrically powered vehicles > Battery energy storage systems", leaf["parentBreadcrumb"])

    def test_federal_register_parser(self) -> None:
        notices = parse_federal_register_notices(SAMPLE_FR_PAYLOAD, query="section 301")
        self.assertEqual(len(notices), 1)
        n = notices[0]
        self.assertEqual(n["documentNumber"], "2026-11158")
        self.assertIn("Section 301", n["tradeActionTags"])
        self.assertIn("9903.88.03", n["chapter99Codes"])


class TestTariffEngine(unittest.TestCase):
    def test_hts_lookup_and_tariff_alerts_modes(self) -> None:
        http = FakeHttpClient(
            {
                "https://hts.usitc.gov/reststop/search": HttpResponse(
                    url="https://hts.usitc.gov/reststop/search",
                    status_code=200,
                    text=json.dumps(SAMPLE_USITC_ROWS),
                ),
                "https://www.federalregister.gov/api/v1/documents.json": HttpResponse(
                    url="https://www.federalregister.gov/api/v1/documents.json",
                    status_code=200,
                    text=json.dumps(SAMPLE_FR_PAYLOAD),
                ),
            }
        )
        hts_items = asyncio.run(
            run_tariff_query(http, TariffQueryConfig(mode="hts_lookup", queries=["8507.60"], only_ten_digit_codes=True))
        )
        self.assertEqual(len(hts_items), 3)
        self.assertEqual(hts_items[0]["relatedNoticeCount"], 1)

        alert_items = asyncio.run(
            run_tariff_query(http, TariffQueryConfig(mode="tariff_alerts", queries=["section 301"]))
        )
        self.assertEqual(len(alert_items), 1)
        self.assertEqual(alert_items[0]["recordType"], "federal_register_tariff_notice")


if __name__ == "__main__":
    unittest.main()
