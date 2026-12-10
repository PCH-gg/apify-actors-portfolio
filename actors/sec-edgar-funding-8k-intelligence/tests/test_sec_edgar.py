"""Comprehensive offline unit tests for US SEC EDGAR Form D & 8-K Intelligence."""

from __future__ import annotations

import asyncio
import json
import unittest

from src.clients import HttpResponse
from src.engine import SecQueryConfig, run_sec_query
from src.parsers import parse_8k_hit, parse_company_tickers, parse_form_d_xml

SAMPLE_STARTUP_XML = """<?xml version="1.0"?>
<edgarSubmission>
  <submissionType>D</submissionType>
  <primaryIssuer>
    <cik>0002199999</cik>
    <entityName>Apex Robotics AI, Inc.</entityName>
    <issuerAddress>
      <street1>100 Main St</street1>
      <city>SAN FRANCISCO</city>
      <stateOrCountry>CA</stateOrCountry>
      <zipCode>94105</zipCode>
    </issuerAddress>
    <jurisdictionOfInc>DELAWARE</jurisdictionOfInc>
    <entityType>Corporation</entityType>
    <yearOfInc><withinFiveYears>true</withinFiveYears><value>2025</value></yearOfInc>
  </primaryIssuer>
  <offeringData>
    <industryGroup><industryGroupType>Other Technology</industryGroupType></industryGroup>
    <issuerSize><revenueRange>$1 - $1,000,000</revenueRange></issuerSize>
    <federalExemptionsExclusions><item>06b</item></federalExemptionsExclusions>
    <typeOfFiling>
      <newOrAmendment><isAmendment>false</isAmendment></newOrAmendment>
      <dateOfFirstSale><value>2026-12-01</value></dateOfFirstSale>
    </typeOfFiling>
    <typesOfSecuritiesOffered><isEquityType>true</isEquityType></typesOfSecuritiesOffered>
    <minimumInvestmentAccepted>25000</minimumInvestmentAccepted>
    <offeringSalesAmounts>
      <totalOfferingAmount>15000000</totalOfferingAmount>
      <totalAmountSold>12500000</totalAmountSold>
      <totalRemaining>2500000</totalRemaining>
    </offeringSalesAmounts>
    <investors><totalNumberAlreadyInvested>14</totalNumberAlreadyInvested></investors>
  </offeringData>
</edgarSubmission>
"""

SAMPLE_FUND_XML = """<?xml version="1.0"?>
<edgarSubmission>
  <submissionType>D</submissionType>
  <primaryIssuer>
    <cik>0002169588</cik>
    <entityName>San Diego Angel Conference Fund VIII, LLC</entityName>
    <issuerAddress><city>SAN DIEGO</city><stateOrCountry>CA</stateOrCountry></issuerAddress>
    <entityType>Limited Liability Company</entityType>
  </primaryIssuer>
  <offeringData>
    <industryGroup><industryGroupType>Investing</industryGroupType></industryGroup>
    <typesOfSecuritiesOffered><isPooledInvestmentFundType>true</isPooledInvestmentFundType></typesOfSecuritiesOffered>
    <offeringSalesAmounts>
      <totalOfferingAmount>346500</totalOfferingAmount>
      <totalAmountSold>346500</totalAmountSold>
      <totalRemaining>0</totalRemaining>
    </offeringSalesAmounts>
  </offeringData>
</edgarSubmission>
"""

SAMPLE_EFTS_D = {
    "hits": {
        "hits": [
            {
                "_source": {
                    "ciks": ["0002199999"],
                    "adsh": "0002199999-26-000001",
                    "file_date": "2026-12-09",
                    "display_names": ["Apex Robotics AI, Inc. (CIK 0002199999)"],
                    "biz_states": ["CA"],
                    "biz_locations": ["San Francisco, CA"],
                }
            },
            {
                "_source": {
                    "ciks": ["0002169588"],
                    "adsh": "0002169588-26-000001",
                    "file_date": "2026-12-09",
                    "display_names": ["San Diego Angel Conference Fund VIII, LLC (CIK 0002169588)"],
                    "biz_states": ["CA"],
                    "biz_locations": ["San Diego, CA"],
                }
            },
        ]
    }
}

SAMPLE_EFTS_8K = {
    "hits": {
        "hits": [
            {
                "_source": {
                    "ciks": ["0000320193"],
                    "adsh": "0000320193-26-000099",
                    "form": "8-K",
                    "file_date": "2026-12-09",
                    "display_names": ["Apple Inc. (CIK 0000320193)"],
                    "biz_states": ["CA"],
                    "biz_locations": ["Cupertino, CA"],
                    "items": ["1.05", "5.02"],
                }
            }
        ]
    }
}

SAMPLE_TICKERS = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}


class FakeHttpClient:
    def __init__(self, responses: dict[str, HttpResponse]) -> None:
        self._responses = responses

    async def get(self, url: str, *, timeout: float = 20.0) -> HttpResponse:
        for key, resp in self._responses.items():
            if key in url:
                return resp
        return HttpResponse(url=url, status_code=404, text="")


class TestSecEdgar(unittest.TestCase):
    def test_form_d_startup_vs_fund_and_no_pii(self) -> None:
        startup = parse_form_d_xml(
            SAMPLE_STARTUP_XML, accession_number="0002199999-26-000001", filing_date="2026-12-09"
        )
        assert startup is not None
        self.assertFalse(startup["isInvestmentFund"])
        self.assertEqual(startup["totalAmountSoldUsd"], 12500000.0)
        self.assertEqual(startup["totalOfferingAmountUsd"], 15000000.0)
        self.assertEqual(startup["state"], "CA")
        self.assertGreaterEqual(startup["signalScore"], 80)
        # Ensure zero personal street addresses/phones leaked
        self.assertNotIn("100 Main St", json.dumps(startup))

        fund = parse_form_d_xml(
            SAMPLE_FUND_XML, accession_number="0002169588-26-000001", filing_date="2026-12-09"
        )
        assert fund is not None
        self.assertTrue(fund["isInvestmentFund"])

    def test_8k_item_decoding_and_ticker_mapping(self) -> None:
        tickers = parse_company_tickers(SAMPLE_TICKERS)
        self.assertEqual(tickers["0000320193"], "AAPL")
        rec = parse_8k_hit(SAMPLE_EFTS_8K["hits"]["hits"][0], cik_to_ticker=tickers)
        assert rec is not None
        self.assertEqual(rec["ticker"], "AAPL")
        self.assertIn("Cybersecurity Incident", rec["eventTags"])
        self.assertIn("Executive Change", rec["eventTags"])
        self.assertGreaterEqual(rec["signalScore"], 80)

    def test_engine_filters_funds_and_8k_items(self) -> None:
        http = FakeHttpClient(
            {
                "forms=D": HttpResponse(url="efts-d", status_code=200, text=json.dumps(SAMPLE_EFTS_D)),
                "2199999": HttpResponse(url="xml-startup", status_code=200, text=SAMPLE_STARTUP_XML),
                "2169588": HttpResponse(url="xml-fund", status_code=200, text=SAMPLE_FUND_XML),
                "forms=8-K": HttpResponse(url="efts-8k", status_code=200, text=json.dumps(SAMPLE_EFTS_8K)),
                "company_tickers.json": HttpResponse(url="tickers", status_code=200, text=json.dumps(SAMPLE_TICKERS)),
            }
        )

        # Exclude investment funds -> only Apex Robotics AI returned
        startups = asyncio.run(
            run_sec_query(
                http,
                SecQueryConfig(mode="form_d_funding", exclude_investment_funds=True, min_amount_sold_usd=1_000_000),
            )
        )
        self.assertEqual(len(startups), 1)
        self.assertEqual(startups[0]["entityName"], "Apex Robotics AI, Inc.")

        # 8-K filtered by Item 1.05 (Cybersecurity)
        events = asyncio.run(
            run_sec_query(http, SecQueryConfig(mode="sec_8k_events", item_codes=["1.05"]))
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["ticker"], "AAPL")


if __name__ == "__main__":
    unittest.main()
