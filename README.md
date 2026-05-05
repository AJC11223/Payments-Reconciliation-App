# Payments Reconciliation App

A read-only Streamlit application for reconciling a payments platform ledger against a bank statement.

## Features

- Upload a platform ledger CSV and bank statement CSV.
- Reconcile records with a full outer join on `txn_id`.
- Show executive totals for ledger net, bank received, and discrepancy.
- Categorize reconciliation gaps:
  - Timing gaps for May 31, 2026 ledger transactions missing from the bank statement
  - Duplicate bank settlements
  - Orphan refunds
  - Rounding dust below $0.01
  - True variances of $0.01 or more
  - Other records missing from either side
- Display all results in read-only Streamlit dataframes.

## Expected CSV Schemas

Platform ledger:

```csv
txn_id,created_at,amount_gross,platform_fee,amount_net
```

Bank statement:

```csv
stmt_id,txn_id,settled_at,received_amount
```

## Run Locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Then open:

```text
http://localhost:8501
```

## Deploy

This app can be deployed to Streamlit Community Cloud or another Python hosting provider that supports Streamlit.

For Streamlit Community Cloud:

1. Push this repository to GitHub.
2. Create a new app in Streamlit Community Cloud.
3. Select this repository.
4. Set the main file path to `app.py`.
5. Deploy.

## Data Handling

The app does not write, edit, or export uploaded files. Uploaded CSVs are read in memory only for reconciliation analysis.
