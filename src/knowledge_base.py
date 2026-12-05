"""Dynamic TF-IDF retrieval over verified official Groww & Groww MF ELSS fee disclosures."""

from __future__ import annotations

from typing import TypedDict

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class FeeKnowledgeEntry(TypedDict):
    category: str
    title: str
    official_links: list[str]
    verified_facts: list[str]


OFFICIAL_FACT_CLAUSES: list[dict[str, str]] = [
    {
        "id": "zero_amc_direct_mf",
        "tags": "amc free zero commission account opening mutual fund elss direct",
        "fact": "Groww charges ₹0 account opening fee, ₹0 Demat Annual Maintenance Charge (AMC), and ₹0 commission on Direct Mutual Funds, including Groww ELSS Tax Saver Fund.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "dp_sell_charges",
        "tags": "dp charge dp charges cdsl depository sell equity hidden deduction contract note",
        "fact": "DP (Depository Participant) charges apply only when selling delivery equity holdings (₹0 on buy): per sell transaction per ISIN, the depository fee is ₹3.50 (male) or ₹3.25 (female) plus a ₹16.50 Groww DP fee, plus 18% GST.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "statutory_levies",
        "tags": "stt stamp duty exchange transaction sebi turnover ipft hidden tax charges",
        "fact": "Statutory and exchange levies apply per executed order: STT (0.1% buy/sell on equity delivery; 0.025% sell on intraday), Stamp Duty (0.015% equity buy; 0.003% intraday buy; 0.005% mutual fund purchase), NSE/BSE Exchange Transaction Charges (NSE 0.00297%, BSE 0.00375%), SEBI Turnover Charge (0.0001%), and IPFT (0.0001%).",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "gst_18_percent",
        "tags": "gst 18% brokerage dp exchange sebi ddpi api delayed payment",
        "fact": "18% GST applies specifically to brokerage, DP charges, exchange transaction charges, SEBI turnover fees, IPFT, DDPI (₹100 + GST), delayed payment charges (0.05%/day), and API charges.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "brokerage_equity_fo",
        "tags": "brokerage f&o option intraday delivery small order costly expensive",
        "fact": "Equity delivery, intraday, and F&O orders incur per-order brokerage as published on Groww's pricing schedule, alongside mandatory exchange, SEBI, STT, and 18% GST levies documented per trade in the official contract note.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "mtf_interest_and_brokerage",
        "tags": "mtf margin interest square off negative balance funded brokerage",
        "fact": "Margin Trading Facility (MTF) orders incur 0.1% per-order brokerage plus 14.95% p.a. interest on the funded amount, and intraday-to-MTF conversions carry 0.1% per-order MTF buy brokerage.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "upi_mandate_and_dpc",
        "tags": "upi mandate negative balance delayed payment api subscription auto renew",
        "fact": "Orders placed via UPI Mandate balance incur 1% equity brokerage without a maximum cap, delayed payment charges accrue at 0.05% per day (inclusive of GST), and API/DDPI charges appear on the ledger and contract note.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "mf_exit_load",
        "tags": "exit load mutual fund redeem redemption switch fee",
        "fact": "Exit load is a fee charged by the Mutual Fund AMC (not Groww) when units are redeemed or switched before the scheme's specified holding period; an approximate exit load is displayed while placing the redemption order.",
        "url": "https://groww.in/help/mutual-funds/order/what-is-exit-load--71",
    },
    {
        "id": "elss_lock_in_and_ter",
        "tags": "elss tax saver lock-in 3 year expense ratio ter stamp duty sip",
        "fact": "Groww ELSS Tax Saver Fund (Direct Growth) has Nil exit load, a 1.47% Total Expense Ratio (TER), 0.005% statutory stamp duty on purchases, ₹500 minimum SIP/lump sum, and a mandatory 3-year statutory lock-in per installment.",
        "url": "https://groww.in/mutual-funds/groww-elss-tax-saver-fund-direct-growth",
    },
    {
        "id": "demat_vs_soa_restat",
        "tags": "soa demat swp redemption restat mutual fund folio",
        "fact": "Mutual fund units held in Demat form vs. Statement of Account (SOA) follow separate redemption/SWP workflows, and Restat-SOA/Redemption processing carries ₹20 + GST on Demat holdings.",
        "url": "https://groww.in/pricing",
    },
    {
        "id": "switch_regular_to_direct",
        "tags": "switch regular direct mutual fund charges tax",
        "fact": "Groww charges ₹0 to switch from Regular to Direct mutual fund plans, though the fund house's exit load and applicable capital gains tax still apply if switched within the exit-load window.",
        "url": "https://groww.in/help/mutual-funds/switch-to-direct/what-are-the-charges-to-switch-from-regular-to-direct-84",
    },
]

ALL_OFFICIAL_FACTS_TEXT = " ".join(c["fact"] for c in OFFICIAL_FACT_CLAUSES)

CATEGORY_QUERY_HINTS: dict[str, str] = {
    "dp_and_hidden_post_trade_charges": "DP charges CDSL depository sell post-trade hidden contract note GST statutory levies",
    "brokerage_and_small_order_fees": "brokerage F&O option intraday equity small order statutory taxes contract note",
    "mtf_and_api_subscription_charges": "MTF interest margin square-off negative balance API delayed payment UPI mandate",
    "mf_exit_load_stamp_duty_soa": "mutual fund ELSS lock-in 3 year exit load stamp duty Demat SOA SWP switch",
}


def retrieve_fee_knowledge(
    query: str,
    fee_category: str = "dp_and_hidden_post_trade_charges",
    top_k: int = 6,
) -> FeeKnowledgeEntry:
    """Dynamically retrieve the most relevant verified Groww facts & 2 official URLs for this pull."""
    corpus = [f"{c['tags']} {c['fact']}" for c in OFFICIAL_FACT_CLAUSES]
    enriched_query = f"{query} {CATEGORY_QUERY_HINTS.get(fee_category, '')}".strip()

    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
    mat = vec.fit_transform(corpus + [enriched_query])
    sims = cosine_similarity(mat[-1], mat[:-1]).ravel()

    ranked_indices = np.argsort(sims)[::-1][:top_k]
    selected = [OFFICIAL_FACT_CLAUSES[int(i)] for i in ranked_indices]

    # Always keep at most 2 unique official source links prioritized by top-ranked retrieved clauses
    links: list[str] = []
    for clause in selected:
        if clause["url"] not in links:
            links.append(clause["url"])
        if len(links) == 2:
            break
    if len(links) < 2:
        for fallback_url in (
            "https://groww.in/pricing",
            "https://groww.in/help/mutual-funds/order/what-is-exit-load--71",
        ):
            if fallback_url not in links:
                links.append(fallback_url)
            if len(links) == 2:
                break

    return {
        "category": fee_category,
        "title": "Retrieved Groww & Groww MF Official Disclosures",
        "official_links": links[:2],
        "verified_facts": [c["fact"] for c in selected],
    }


def get_fee_knowledge(fee_category: str) -> FeeKnowledgeEntry:
    """Backward-compatible wrapper returning dynamically retrieved facts for a category."""
    return retrieve_fee_knowledge(
        query=CATEGORY_QUERY_HINTS.get(fee_category, fee_category),
        fee_category=fee_category,
        top_k=6,
    )
