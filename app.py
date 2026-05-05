from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from io import StringIO

import pandas as pd
import streamlit as st


MAY_31_2026 = pd.Timestamp("2026-05-31").date()
CENT = Decimal("0.01")


st.set_page_config(
    page_title="Payments Reconciliation",
    layout="wide",
)


REQUIRED_LEDGER_COLUMNS = {
    "txn_id",
    "created_at",
    "amount_gross",
    "platform_fee",
    "amount_net",
}

REQUIRED_BANK_COLUMNS = {
    "stmt_id",
    "txn_id",
    "settled_at",
    "received_amount",
}


def money(value: object) -> Decimal:
    if pd.isna(value):
        return Decimal("0.00")
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def display_money(value: object) -> str:
    return f"${money(value):,.2f}"


def validate_columns(df: pd.DataFrame, required: set[str], label: str) -> list[str]:
    missing = sorted(required - set(df.columns))
    if missing:
        st.error(f"{label} is missing required column(s): {', '.join(missing)}")
    return missing


@st.cache_data(show_spinner=False)
def load_csv(uploaded_file) -> pd.DataFrame:
    content = uploaded_file.getvalue().decode("utf-8-sig")
    return pd.read_csv(StringIO(content), dtype={"txn_id": "string", "stmt_id": "string"})


def prepare_ledger(df: pd.DataFrame) -> pd.DataFrame:
    ledger = df.copy()
    ledger["txn_id"] = ledger["txn_id"].astype("string").str.strip()
    ledger["created_at"] = pd.to_datetime(ledger["created_at"], errors="coerce")
    ledger["amount_gross"] = pd.to_numeric(ledger["amount_gross"], errors="coerce")
    ledger["platform_fee"] = pd.to_numeric(ledger["platform_fee"], errors="coerce")
    ledger["amount_net"] = pd.to_numeric(ledger["amount_net"], errors="coerce")
    return ledger


def prepare_bank(df: pd.DataFrame) -> pd.DataFrame:
    bank = df.copy()
    bank["txn_id"] = bank["txn_id"].astype("string").str.strip()
    bank["stmt_id"] = bank["stmt_id"].astype("string").str.strip()
    bank["settled_at"] = pd.to_datetime(bank["settled_at"], errors="coerce")
    bank["received_amount"] = pd.to_numeric(bank["received_amount"], errors="coerce")
    return bank


def summarize_transactions(ledger: pd.DataFrame, bank: pd.DataFrame) -> pd.DataFrame:
    ledger_summary = (
        ledger.groupby("txn_id", dropna=False)
        .agg(
            ledger_rows=("txn_id", "size"),
            created_at=("created_at", "min"),
            amount_gross=("amount_gross", "sum"),
            platform_fee=("platform_fee", "sum"),
            amount_net=("amount_net", "sum"),
        )
        .reset_index()
    )

    bank_summary = (
        bank.groupby("txn_id", dropna=False)
        .agg(
            bank_rows=("txn_id", "size"),
            stmt_ids=("stmt_id", lambda values: ", ".join(values.dropna().astype(str))),
            settled_at=("settled_at", "min"),
            received_amount=("received_amount", "sum"),
        )
        .reset_index()
    )

    merged = ledger_summary.merge(bank_summary, on="txn_id", how="outer", indicator=True)
    for column in ["ledger_rows", "bank_rows", "amount_net", "received_amount"]:
        merged[column] = merged[column].fillna(0)

    merged["difference"] = merged["received_amount"] - merged["amount_net"]
    merged["abs_difference"] = merged["difference"].abs()
    return merged


def categorize_gaps(
    merged: pd.DataFrame,
    ledger: pd.DataFrame,
    bank: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    timing = merged[
        (merged["_merge"] == "left_only")
        & (merged["created_at"].dt.date == MAY_31_2026)
    ].copy()

    duplicates = bank[bank.duplicated("txn_id", keep=False)].sort_values(["txn_id", "settled_at"]).copy()

    orphan_refunds = merged[
        (merged["_merge"] == "right_only")
        & (merged["received_amount"] < 0)
    ].copy()

    matched = merged[merged["_merge"] == "both"].copy()
    rounding_dust = matched[
        (matched["abs_difference"] > 0)
        & (matched["abs_difference"] < 0.01)
    ].copy()

    true_variance = matched[matched["abs_difference"] >= 0.01].copy()

    ledger_missing_bank = merged[
        (merged["_merge"] == "left_only")
        & ~(merged["created_at"].dt.date == MAY_31_2026)
    ].copy()

    bank_missing_ledger = merged[
        (merged["_merge"] == "right_only")
        & ~(merged["received_amount"] < 0)
    ].copy()

    return {
        "Timing Gaps": timing,
        "Duplicate Settlements": duplicates,
        "Orphan Refunds": orphan_refunds,
        "Rounding Dust": rounding_dust,
        "True Variance": true_variance,
        "Ledger Missing From Bank": ledger_missing_bank,
        "Bank Missing From Ledger": bank_missing_ledger,
    }


def format_gap_table(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df

    formatted = df.copy()
    money_columns = [
        "amount_gross",
        "platform_fee",
        "amount_net",
        "received_amount",
        "difference",
        "abs_difference",
    ]
    for column in money_columns:
        if column in formatted.columns:
            formatted[column] = formatted[column].map(display_money)

    for column in ["created_at", "settled_at"]:
        if column in formatted.columns:
            formatted[column] = pd.to_datetime(formatted[column], errors="coerce").dt.strftime("%Y-%m-%d")

    if "_merge" in formatted.columns:
        formatted = formatted.drop(columns=["_merge"])

    return formatted


st.title("Payments Reconciliation")
st.caption("Read-only analysis of platform ledger entries against bank statement settlements.")

with st.sidebar:
    st.header("Upload CSVs")
    ledger_file = st.file_uploader("Platform Ledger CSV", type="csv")
    bank_file = st.file_uploader("Bank Statement CSV", type="csv")

    st.divider()
    st.write("Expected ledger columns")
    st.code(", ".join(sorted(REQUIRED_LEDGER_COLUMNS)), language="text")
    st.write("Expected bank columns")
    st.code(", ".join(sorted(REQUIRED_BANK_COLUMNS)), language="text")


if not ledger_file or not bank_file:
    st.info("Upload both CSV files to run reconciliation.")
    st.stop()


try:
    raw_ledger = load_csv(ledger_file)
    raw_bank = load_csv(bank_file)
except Exception as exc:
    st.error(f"Unable to read one of the CSV files: {exc}")
    st.stop()


if validate_columns(raw_ledger, REQUIRED_LEDGER_COLUMNS, "Platform Ledger"):
    st.stop()
if validate_columns(raw_bank, REQUIRED_BANK_COLUMNS, "Bank Statement"):
    st.stop()


ledger_df = prepare_ledger(raw_ledger)
bank_df = prepare_bank(raw_bank)
reconciled_df = summarize_transactions(ledger_df, bank_df)
gaps = categorize_gaps(reconciled_df, ledger_df, bank_df)

total_ledger_net = ledger_df["amount_net"].fillna(0).sum()
total_bank_received = bank_df["received_amount"].fillna(0).sum()
total_discrepancy = total_bank_received - total_ledger_net

st.subheader("Executive Dashboard")
metric_1, metric_2, metric_3 = st.columns(3)
metric_1.metric("Total Ledger Net", display_money(total_ledger_net))
metric_2.metric("Total Bank Received", display_money(total_bank_received))
metric_3.metric("Total Discrepancy", display_money(total_discrepancy))

st.subheader("Gap Breakdown")
summary_rows = []
for category, table in gaps.items():
    if category == "Duplicate Settlements":
        impact = table["received_amount"].fillna(0).sum()
    elif "difference" in table.columns:
        impact = table["difference"].fillna(0).sum()
    elif "received_amount" in table.columns:
        impact = table["received_amount"].fillna(0).sum()
    else:
        impact = 0

    summary_rows.append(
        {
            "Category": category,
            "Count": len(table),
            "Net Impact": display_money(impact),
        }
    )

st.dataframe(pd.DataFrame(summary_rows), hide_index=True, use_container_width=True)

tabs = st.tabs(list(gaps.keys()) + ["Full Outer Join"])

for tab, (category, table) in zip(tabs, gaps.items()):
    with tab:
        st.markdown(f"**{category}**")
        if table.empty:
            st.success("No records found.")
        else:
            st.dataframe(format_gap_table(table), hide_index=True, use_container_width=True)

with tabs[-1]:
    st.markdown("**Full Outer Join Result**")
    st.dataframe(format_gap_table(reconciled_df), hide_index=True, use_container_width=True)
