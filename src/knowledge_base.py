"""Grounded official Groww & Groww Mutual Fund ELSS fee facts for Step 3 Fee Explainer."""

from __future__ import annotations

from typing import TypedDict


class FeeKnowledgeEntry(TypedDict):
    category: str
    title: str
    official_links: list[str]
    verified_facts: list[str]


FEE_KNOWLEDGE_BASE: dict[str, FeeKnowledgeEntry] = {
    "dp_and_hidden_post_trade_charges": {
        "category": "dp_and_hidden_post_trade_charges",
        "title": "DP (Depository Participant) Charges, Statutory Levies & Post-Trade Deductions",
        "official_links": [
            "https://groww.in/pricing",
            "https://groww.in/help/mutual-funds/order/what-is-exit-load--71",
        ],
        "verified_facts": [
            "Groww charges ₹0 account opening fee, ₹0 Demat Annual Maintenance Charge (AMC), and ₹0 commission on Direct Mutual Funds (including Groww ELSS Tax Saver Fund).",
            "DP (Depository Participant) charges apply only when selling delivery equity holdings (₹0 on buy): Depository fee is ₹3.50 (male) or ₹3.25 (female) plus Groww DP fee of ₹16.50, plus 18% GST per sell transaction per ISIN.",
            "Government and exchange levies are collected as per regulation on every executed order: STT (0.1% buy/sell on equity delivery; 0.025% sell on intraday), Stamp Duty (0.015% equity buy; 0.005% mutual fund purchase), Exchange Transaction Charges, SEBI Turnover Charge (0.0001%), and IPFT (0.0001%).",
            "18% GST applies specifically to brokerage, DP charges, exchange transaction charges, SEBI turnover fees, IPFT, DDPI (₹100 + GST), delayed payment charges (0.05%/day), and API charges.",
            "For Mutual Funds held in Demat form vs. SOA, Restat-SOA/Redemption processing carries ₹20 + GST; for mutual fund redemptions within an AMC's exit-load window, the scheme exit load is deducted by the AMC (Groww ELSS Tax Saver Fund has Nil exit load and a 3-year statutory lock-in).",
            "Full itemized post-trade deductions appear in the official contract note and ledger; users can review applicable DP/exit load notes on the order confirmation screen before placing a sell or redeem order.",
        ],
    },
    "brokerage_and_small_order_fees": {
        "category": "brokerage_and_small_order_fees",
        "title": "Groww Equity, F&O, MTF & Statutory Charges Breakdown",
        "official_links": [
            "https://groww.in/pricing",
            "https://www.growwmf.in/downloads/factsheets",
        ],
        "verified_facts": [
            "Groww charges ₹0 account opening fee, ₹0 Demat Annual Maintenance Charge (AMC), and ₹0 commission on Direct Mutual Funds (including Groww ELSS Tax Saver Fund).",
            "Brokerage is charged per executed order as published on Groww's pricing schedule; for Margin Trading Facility (MTF) orders, brokerage is 0.1% per order plus 14.95% p.a. interest on the funded amount.",
            "Every executed equity or F&O trade also incurs mandatory statutory and exchange levies—STT, Stamp Duty, Exchange Transaction Charges (NSE/BSE), SEBI Turnover Charge (0.0001%), and IPFT (0.0001%)—which add to headline brokerage on frequent or high-volume trades.",
            "18% GST applies to brokerage, DP charges, exchange transaction charges, SEBI turnover fees, IPFT, DDPI (₹100 + GST), delayed payment charges (0.05%/day), and API charges.",
            "On delivery equity sell orders, DP (Depository Participant) charges apply once per scrip per day: ₹3.50 (male) or ₹3.25 (female) depository fee plus ₹16.50 Groww DP fee, plus 18% GST (₹0 on buy).",
            "Itemized brokerage, DP charges, exchange fees, and statutory taxes are documented per trade in the official contract note and Groww ledger.",
        ],
    },
    "mf_exit_load_stamp_duty_soa": {
        "category": "mf_exit_load_stamp_duty_soa",
        "title": "Mutual Fund Exit Load, Stamp Duty, ELSS 3-Year Lock-In & Demat/SOA Rules",
        "official_links": [
            "https://groww.in/help/mutual-funds/order/what-is-exit-load--71",
            "https://groww.in/mutual-funds/groww-elss-tax-saver-fund-direct-growth",
        ],
        "verified_facts": [
            "Groww charges ₹0 platform fee or commission to buy, switch, or redeem Direct Mutual Funds.",
            "Exit load is a fee charged by the Mutual Fund AMC (not Groww) if units are redeemed or switched before the scheme's specified holding period; an approximate exit load is displayed during redemption.",
            "Groww ELSS Tax Saver Fund (Direct Growth) has Nil exit load, a 1.47% Total Expense Ratio (TER), and a mandatory 3-year statutory lock-in period per installment during which units cannot be redeemed.",
            "A statutory Stamp Duty of 0.005% applies to all mutual fund purchase transactions (including SIP installments), effective July 1, 2020.",
            "Switching from Regular to Direct plans carries ₹0 fee from Groww, though the AMC's exit load and capital gains tax apply if switched within the scheme's exit-load period.",
            "Mutual fund units held in Demat vs. Statement of Account (SOA) follow separate redemption/SWP/Restat-SOA workflows (Restat-SOA/Redemption is ₹20 + GST on Demat).",
        ],
    },
}


def get_fee_knowledge(fee_category: str) -> FeeKnowledgeEntry:
    """Return official grounded fee facts for the detected fee category."""
    return FEE_KNOWLEDGE_BASE.get(
        fee_category,
        FEE_KNOWLEDGE_BASE["dp_and_hidden_post_trade_charges"],
    )
