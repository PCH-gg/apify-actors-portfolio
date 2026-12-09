"""Comprehensive offline unit tests for EU Safety Gate + US openFDA + US CPSC monitor."""

from __future__ import annotations

import asyncio
import json
import unittest

from src.clients import HttpResponse
from src.engine import EU_WEEKLY_LIST_URL, SafetyQueryConfig, run_safety_query
from src.parsers import (
    build_compliance_check_report,
    extract_regulations,
    parse_cpsc_recalls_json,
    parse_eu_weekly_detail_xml,
    parse_eu_weekly_list_xml,
    parse_openfda_enforcement_json,
)

SAMPLE_EU_LIST_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Safety-Gate>
  <weeklyReport>
    <report_language>en</report_language>
    <reference>Report-2026-48</reference>
    <publicationDate>04/12/2026</publicationDate>
    <year>2026</year><month>12</month><day>4</day><week>48</week>
    <URL>https://ec.europa.eu/safety-gate-alerts/api/download/weeklyReport/detail/xml/10000334?language=en</URL>
  </weeklyReport>
</Safety-Gate>
"""

SAMPLE_EU_DETAIL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Safety-Gate>
  <report_language>en</report_language>
  <report_date>04/12/2026</report_date>
  <notifications>
    <caseNumber>SR/03545/26</caseNumber>
    <publicationDate>02-12-2026</publicationDate>
    <reference><![CDATA[https://ec.europa.eu/safety-gate-alerts/screen/webReport/alertDetail/10119468]]></reference>
    <category><![CDATA[Electrical appliances and equipment]]></category>
    <product><![CDATA[USB-C Wall Charger]]></product>
    <brand><![CDATA[FastVolt]]></brand>
    <name><![CDATA[65W GaN Charger]]></name>
    <type_numberOfModel><![CDATA[FV-65]]></type_numberOfModel>
    <barcode><![CDATA[6901234567890]]></barcode>
    <riskType><![CDATA[Electric shock, Fire]]></riskType>
    <danger><![CDATA[Insufficient insulation can cause electric shock and fire. Does not comply with the Low Voltage Directive and RoHS 2.]]></danger>
    <measures><![CDATA[Withdrawal of the product from the market and recall from end users.]]></measures>
    <notifyingCountry>Germany</notifyingCountry>
    <countryOfOrigin>People's Republic of China</countryOfOrigin>
    <level>Serious risk</level>
    <onlineTrader><![CDATA[Amazon]]></onlineTrader>
    <pictures>
      <picture><![CDATA[https://ec.europa.eu/safety-gate-alerts/public/api/notification/image/11246213]]></picture>
    </pictures>
  </notifications>
  <notifications>
    <caseNumber>SR/03546/26</caseNumber>
    <publicationDate>02-12-2026</publicationDate>
    <category><![CDATA[Motor vehicles]]></category>
    <product><![CDATA[Passenger car]]></product>
    <brand><![CDATA[AutoCo]]></brand>
    <riskType><![CDATA[Injuries]]></riskType>
    <danger><![CDATA[Brake hose leak.]]></danger>
    <level>Serious risk</level>
  </notifications>
</Safety-Gate>
"""

SAMPLE_OPENFDA_JSON = {
    "results": [
        {
            "recall_number": "Z-1001-2026",
            "event_id": "99001",
            "classification": "Class I",
            "status": "Ongoing",
            "product_type": "Devices",
            "recalling_firm": "MedPower Inc",
            "country": "United States",
            "product_description": "Portable USB-C Battery Charger Module for Patient Monitor",
            "reason_for_recall": "Lithium battery may overheat and pose a fire and burn hazard.",
            "report_date": "20261201",
            "voluntary_mandated": "Voluntary: Firm initiated",
            "code_info": "GTIN: 20884521128009 LOT 2026A",
        }
    ]
}

SAMPLE_CPSC_WITH_ERROR_STUB = [
    {
        "RecallID": 0,
        "RecallNumber": None,
        "Title": "Error retrieving Recalls: The underlying provider failed on Open.",
    },
    {
        "RecallID": 9942,
        "RecallNumber": "26-112",
        "RecallDate": "2026-11-28T00:00:00",
        "Title": "Plush Baby Toy Recalled Due to Choking Hazard",
        "URL": "https://www.cpsc.gov/Recalls/2026/plush-toy",
        "Products": [{"Name": "Soft Plush Toy", "Type": "Toys", "Model": "PT-99"}],
        "Manufacturers": [{"Name": "TinyWorld LLC"}],
        "ManufacturerCountries": [{"Country": "China"}],
        "ProductUPCs": [{"UPC": "812345678901"}],
        "Hazards": [{"Name": "Small eyes can detach, posing a choking hazard to young children under CPSIA."}],
        "Remedies": [{"Name": "Full refund"}],
        "Retailers": [{"Name": "Amazon.com"}],
        "Images": [{"URL": "https://www.cpsc.gov/img/toy.jpg"}],
    },
]


class FakeHttpClient:
    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self._responses = responses

    async def get(self, url: str, *, max_bytes: int = 8 * 1024 * 1024, timeout: float = 20.0) -> HttpResponse:
        for prefix, resp in self._responses.items():
            if url == prefix or url.startswith(prefix):
                return resp
        return HttpResponse(url=url, status_code=404, text="")


class TestSafetyParsers(unittest.TestCase):
    def test_extract_regulations(self) -> None:
        regs = extract_regulations("Fails Low Voltage Directive, RoHS 2, and EN 71 Toy Safety Directive.")
        self.assertIn("EU Low Voltage Directive (LVD)", regs)
        self.assertIn("EU RoHS 2 Directive", regs)
        self.assertIn("EU Toy Safety Directive", regs)

    def test_eu_weekly_list_and_detail_xml(self) -> None:
        reports = parse_eu_weekly_list_xml(SAMPLE_EU_LIST_XML)
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]["publicationDate"], "2026-12-04")

        alerts = parse_eu_weekly_detail_xml(SAMPLE_EU_DETAIL_XML)
        self.assertEqual(len(alerts), 2)
        charger = alerts[0]
        self.assertEqual(charger["alertId"], "SR/03545/26")
        self.assertEqual(charger["publishedDate"], "2026-12-02")
        self.assertEqual(charger["severity"], "Critical")
        self.assertEqual(charger["barcodeOrGtin"], "6901234567890")
        self.assertEqual(charger["onlineTrader"], "Amazon")
        self.assertIn("EU Low Voltage Directive (LVD)", charger["violatedRegulations"])
        self.assertGreaterEqual(charger["complianceRiskScore"], 90)

    def test_openfda_parser(self) -> None:
        alerts = parse_openfda_enforcement_json(SAMPLE_OPENFDA_JSON, domain_kind="device")
        self.assertEqual(len(alerts), 1)
        a = alerts[0]
        self.assertEqual(a["source"], "US_FDA_DEVICE")
        self.assertEqual(a["severity"], "Critical")
        self.assertEqual(a["publishedDate"], "2026-12-01")
        self.assertEqual(a["barcodeOrGtin"], "20884521128009")

    def test_cpsc_filters_out_backend_error_stub(self) -> None:
        alerts = parse_cpsc_recalls_json(SAMPLE_CPSC_WITH_ERROR_STUB)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["alertId"], "26-112")
        self.assertEqual(alerts[0]["barcodeOrGtin"], "812345678901")
        self.assertEqual(alerts[0]["severity"], "Critical")


class TestSafetyEngine(unittest.TestCase):
    def _mock_http(self) -> FakeHttpClient:
        return FakeHttpClient(
            {
                EU_WEEKLY_LIST_URL: HttpResponse(url=EU_WEEKLY_LIST_URL, status_code=200, text=SAMPLE_EU_LIST_XML),
                "https://ec.europa.eu/safety-gate-alerts/api/download/weeklyReport/detail/xml/10000334": HttpResponse(
                    url="https://ec.europa.eu/safety-gate-alerts/api/download/weeklyReport/detail/xml/10000334",
                    status_code=200,
                    text=SAMPLE_EU_DETAIL_XML,
                ),
                "https://api.fda.gov/device/enforcement.json": HttpResponse(
                    url="https://api.fda.gov/device/enforcement.json",
                    status_code=200,
                    text=json.dumps(SAMPLE_OPENFDA_JSON),
                ),
                "https://www.saferproducts.gov/RestWebServices/Recall": HttpResponse(
                    url="https://www.saferproducts.gov/RestWebServices/Recall",
                    status_code=200,
                    text=json.dumps(SAMPLE_CPSC_WITH_ERROR_STUB),
                ),
            }
        )

    def test_feed_mode_excludes_motor_vehicles_and_filters_keywords(self) -> None:
        cfg = SafetyQueryConfig(
            mode="feed",
            sources=["eu_safety_gate", "us_fda_device", "us_cpsc"],
            keywords=["charger"],
            exclude_motor_vehicles=True,
            eu_weeks_back=1,
        )
        items = asyncio.run(run_safety_query(self._mock_http(), cfg))
        self.assertEqual(len(items), 2)
        sources = {i["source"] for i in items}
        self.assertEqual(sources, {"EU_SAFETY_GATE", "US_FDA_DEVICE"})

    def test_compliance_check_mode_aggregates_risk(self) -> None:
        cfg = SafetyQueryConfig(
            mode="compliance_check",
            sources=["eu_safety_gate", "us_fda_device", "us_cpsc"],
            keywords=["charger", "plush toy"],
            exclude_motor_vehicles=True,
            eu_weeks_back=1,
        )
        reports = asyncio.run(run_safety_query(self._mock_http(), cfg))
        self.assertEqual(len(reports), 2)
        charger_rep = reports[0]
        self.assertEqual(charger_rep["recordType"], "compliance_precheck")
        self.assertEqual(charger_rep["euSafetyGateMatches"], 1)
        self.assertEqual(charger_rep["usFdaMatches"], 1)
        self.assertGreaterEqual(charger_rep["complianceRiskScore"], 40)

        toy_rep = reports[1]
        self.assertEqual(toy_rep["usCpscMatches"], 1)


if __name__ == "__main__":
    unittest.main()
