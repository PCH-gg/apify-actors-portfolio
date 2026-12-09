"""Comprehensive offline unit tests for EMA EU Pharma Intelligence."""

from __future__ import annotations

import asyncio
import json
import unittest

from src.clients import HttpResponse
from src.engine import EMA_ENDPOINTS, EmaQueryConfig, run_ema_query
from src.parsers import (
    parse_ema_dhpc_safety,
    parse_ema_medicines,
    parse_ema_orphan_designations,
    parse_ema_shortages,
)

SAMPLE_SHORTAGES = {
    "meta": {"total_records": 2, "timestamp": "2026-12-09T18:11:38Z"},
    "data": [
        {
            "category": "Human",
            "medicine_affected": "Xenpozyme",
            "supply_shortage_status": "",
            "international_non_proprietary_name_inn_or_common_name": "olipudase alfa",
            "therapeutic_area_mesh": "ASMD",
            "availability_of_alternatives": "No alternatives available.",
            "expected_resolution": "Mid 2030",
            "first_published_date": "07/12/2026",
            "last_updated_date": "",
            "shortage_url": "https://www.ema.europa.eu/en/medicines/human/shortages/xenpozyme",
        },
        {
            "category": "Human",
            "medicine_affected": "NovoSeven",
            "supply_shortage_status": "Shortage resolved",
            "international_non_proprietary_name_inn_or_common_name": "eptacog alfa",
            "first_published_date": "12/05/2025",
            "last_updated_date": "02/12/2026",
            "shortage_url": "https://www.ema.europa.eu/en/medicines/human/shortages/novoseven",
        },
    ],
}

SAMPLE_MEDICINES = {
    "meta": {"total_records": 1, "timestamp": "2026-12-09T18:07:05Z"},
    "data": [
        {
            "category": "Human",
            "name_of_medicine": "Steqeyma",
            "ema_product_number": "EMEA/H/C/005918",
            "medicine_status": "Authorised",
            "active_substance": "ustekinumab",
            "atc_code_human": "L04AC05",
            "therapeutic_area_mesh": "Psoriasis;Crohn Disease",
            "therapeutic_indication": "Plaque psoriasis&nbsp;&nbsp;for adults.",
            "marketing_authorisation_developer_applicant_holder": "Celltrion Healthcare",
            "first_published_date": "01/09/2024",
            "last_updated_date": "08/12/2026",
            "medicine_url": "https://www.ema.europa.eu/en/medicines/human/EPAR/steqeyma",
        }
    ],
}

SAMPLE_ORPHANS = {
    "meta": {"total_records": 1, "timestamp": "2026-12-09T18:11:36Z"},
    "data": [
        {
            "medicine_name": "Xenpozyme",
            "active_substance": "olipudase alfa",
            "date_of_designation_or_refusal": "19/09/2001",
            "intended_use": "Treatment of Niemann-Pick disease",
            "eu_designation_number": "EU/3/01/056",
            "status": "Positive",
            "first_published_date": "01/01/2016",
            "last_updated_date": "01/12/2026",
            "orphan_designation_url": "https://www.ema.europa.eu/en/medicines/human/orphan-designations/eu-3-01-056",
        }
    ],
}

SAMPLE_DHPC = {
    "meta": {"total_records": 1, "timestamp": "2026-12-09T18:05:05Z"},
    "data": [
        {
            "category": "Human",
            "name_of_medicine": "Caelyx pegylated liposomal",
            "active_substances": "doxorubicin hydrochloride",
            "dhpc_type": "Quality defect",
            "atc_code_human": "L01DB",
            "dissemination_date": "30/10/2026",
            "first_published_date": "17/11/2026",
            "dhpc_url": "https://www.ema.europa.eu/en/medicines/dhpc/caelyx-pegylated-liposomal",
        }
    ],
}


class FakeHttpClient:
    def __init__(self, routes: dict[str, HttpResponse]) -> None:
        self._routes = routes

    async def get(self, url: str, *, timeout: float = 30.0) -> HttpResponse:
        return self._routes.get(url, HttpResponse(url=url, status_code=404, text=""))


class TestEmaParsersAndEngine(unittest.TestCase):
    def test_parsers_clean_dates_and_entities(self) -> None:
        s = parse_ema_shortages(SAMPLE_SHORTAGES)
        self.assertEqual(len(s), 2)
        self.assertFalse(s[0]["isShortageResolved"])
        self.assertTrue(s[1]["isShortageResolved"])
        self.assertEqual(s[0]["publishedDate"], "2026-12-07")

        m = parse_ema_medicines(SAMPLE_MEDICINES)
        self.assertEqual(m[0]["therapeuticIndication"], "Plaque psoriasis for adults.")
        self.assertEqual(m[0]["atcCode"], "L04AC05")

        o = parse_ema_orphan_designations(SAMPLE_ORPHANS)
        self.assertEqual(o[0]["emaReference"], "EU/3/01/056")

        d = parse_ema_dhpc_safety(SAMPLE_DHPC)
        self.assertEqual(d[0]["disseminationDate"], "2026-10-30")

    def test_engine_feed_and_drug_dossier(self) -> None:
        routes = {
            EMA_ENDPOINTS["shortages"][0]: HttpResponse(url="", status_code=200, text=json.dumps(SAMPLE_SHORTAGES)),
            EMA_ENDPOINTS["medicines"][0]: HttpResponse(url="", status_code=200, text=json.dumps(SAMPLE_MEDICINES)),
            EMA_ENDPOINTS["orphan_designations"][0]: HttpResponse(url="", status_code=200, text=json.dumps(SAMPLE_ORPHANS)),
            EMA_ENDPOINTS["dhpc_safety"][0]: HttpResponse(url="", status_code=200, text=json.dumps(SAMPLE_DHPC)),
        }
        http = FakeHttpClient(routes)

        # Feed mode with onlyActiveShortages=True should skip NovoSeven
        feed = asyncio.run(
            run_ema_query(
                http,
                EmaQueryConfig(
                    mode="feed",
                    datasets=["shortages"],
                    only_active_shortages=True,
                ),
            )
        )
        self.assertEqual(len(feed), 1)
        self.assertEqual(feed[0]["medicineName"], "Xenpozyme")

        # Drug dossier mode across all 4 datasets
        dossiers = asyncio.run(
            run_ema_query(
                http,
                EmaQueryConfig(
                    mode="drug_dossier",
                    datasets=["shortages", "medicines", "orphan_designations", "dhpc_safety"],
                    keywords=["olipudase", "doxorubicin"],
                ),
            )
        )
        self.assertEqual(len(dossiers), 2)
        self.assertEqual(dossiers[0]["activeShortagesCount"], 1)
        self.assertEqual(dossiers[0]["orphanDesignationsCount"], 1)
        self.assertEqual(dossiers[0]["status"], "Active Supply Shortage")
        self.assertEqual(dossiers[1]["dhpcSafetyAlertsCount"], 1)


if __name__ == "__main__":
    unittest.main()
