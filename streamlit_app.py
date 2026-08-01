"""
Landline Validity Checker — Stable Local Version
Always reloads page after each number — no Back button dependency.
"""
import asyncio
import re
import sys
import warnings
from io import BytesIO

import pandas as pd
import streamlit as st


if sys.platform == "win32":
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


def extract_amount_from_text(text, allow_zero=False):
    """Extract a bill amount from visible text."""
    if not text:
        return ""

    normalized_text = re.sub(r"\s+", " ", str(text).strip())
    if not normalized_text:
        return ""

    patterns = [
        r"(?:AED|د\.إ)\s*([0-9,\.]+(?:\.[0-9]{2})?)",
        r"(?:Bill|Amount|Due|Outstanding|الفاتورة|المستحق)\s*[:\-]?\s*([0-9,\.]+(?:\.[0-9]{2})?)",
    ]

    for pattern in patterns:
        match = re.search(pattern, normalized_text, re.I)
        if match:
            amount_text = match.group(1).replace(",", "")
            try:
                amount_value = float(amount_text)
            except ValueError:
                continue
            if allow_zero or amount_value > 0:
                return f"{amount_value:.2f}"
    return ""


def extract_bill_amount(page):
    """Extract the bill amount from the page, matching the working sync script."""
    try:
        bill_input = page.locator("#amountPaid")
        if bill_input.is_visible():
            bill = bill_input.input_value().strip()
            if bill:
                amount = extract_amount_from_text(bill, allow_zero=True)
                if amount:
                    return amount
                try:
                    amount_value = float(bill.replace(",", ""))
                except ValueError:
                    pass
                else:
                    if amount_value > 0:
                        return f"{amount_value:.2f}"
    except Exception:
        pass

    return ""


def check_numbers(numbers, delay_ms, progress_cb, status_cb, log_cb):
    from playwright.sync_api import expect, sync_playwright

    TARGET = "https://eand.ae/ecare/c/quick-pay"
    results = []
    total = len(numbers)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        page.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>false});")

        try:
            for idx, number in enumerate(numbers):
                status_cb(f"⏳ ({idx + 1}/{total}) Checking: **{number}**")
                log_cb(f"({idx + 1}/{total}) → {number}")

                status, bill = "Error", ""

                try:
                    page.goto(TARGET, timeout=60000)
                    page.wait_for_selector('input[type="tel"]', timeout=10000)
                    page.fill('input[type="tel"]', number)
                    page.click('button:has-text("Next")')

                    valid_selector = page.locator("#amountPaid")
                    invalid_selector = page.locator("text=Invalid account number")

                    expect(valid_selector.or_(invalid_selector)).to_be_visible(timeout=10000)

                    if valid_selector.is_visible():
                        status = "Valid"
                        bill = extract_bill_amount(page)
                        log_cb(f"  ✅ Valid — Bill: {bill}")
                    elif invalid_selector.is_visible():
                        status = "Invalid"
                        bill = ""
                        log_cb("  ❌ Invalid")
                    else:
                        status = "Unknown"
                        log_cb("  ❓ Unknown")

                except Exception as e:
                    status = "Error"
                    bill = ""
                    log_cb(f"  ⚠️ Error: {str(e)[:80]}")

                results.append({"number": number, "status": status, "bill": bill})
                progress_cb((idx + 1) / total)

                if idx < total - 1:
                    page.wait_for_timeout(delay_ms)

        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass

    return results


# ── UI ────────────────────────────────────────────────────────────────────────
st.set_page_config(page_title="Landline Validity Checker", page_icon="📋", layout="wide")
st.markdown("<style>.stProgress>div>div{background:#00b4d8}</style>", unsafe_allow_html=True)
st.title("📋 Landline Validity Checker")
st.markdown("Upload an Excel file with landline numbers to check validity on the E&D portal.")

uploaded_file = st.file_uploader("Upload Excel file (.xlsx / .xls)", type=["xlsx", "xls"])

if uploaded_file:
    try:
        df = pd.read_excel(uploaded_file, dtype={"Landline": str})

        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].astype(str)
            elif df[col].dtype == "object":
                df[col] = df[col].astype(str)

        st.subheader("📊 Preview")
        st.dataframe(df.head(10), width="stretch")
        st.caption(f"Total rows: {len(df)}")

        with st.expander("⚙️ Settings"):
            delay_ms = st.slider(
                "Delay between numbers (ms)", 500, 3000, 1000, step=250,
                help="Lower = faster. Increase only if errors appear.",
            )

        if st.button("🚀 Start Validity Check", type="primary"):
            progress_bar = st.progress(0)
            status_placeholder = st.empty()
            log_placeholder = st.empty()
            log_lines = []

            def log(msg):
                log_lines.append(msg)
                log_placeholder.code("\n".join(log_lines[-10:]))

            desired_column = "Landline"

            normalized_columns = {
                re.sub(r"\s+", "", str(col).strip().lower()): col
                for col in df.columns
            }
            normalized_key = re.sub(r"\s+", "", desired_column.lower())

            if normalized_key not in normalized_columns:
                st.error(f"❌ File must have a column named **'{desired_column}'**.")
                st.stop()

            required_column = normalized_columns[normalized_key]
            rows = []
            numbers = []
            for raw_value in df[required_column].astype(str):
                raw_value = raw_value.strip()
                digits = re.sub(r"[^0-9]", "", raw_value)
                if not digits:
                    rows.append({"original": raw_value, "normalized": None})
                    continue
                if not digits.startswith("0"):
                    digits = "0" + digits
                rows.append({"original": raw_value, "normalized": digits})
                numbers.append(digits)

            results = check_numbers(
                numbers=numbers,
                delay_ms=delay_ms,
                progress_cb=lambda v: progress_bar.progress(v),
                status_cb=lambda m: status_placeholder.info(m),
                log_cb=log,
            )

            mapped_results = []
            result_idx = 0
            for row in rows:
                if row["normalized"] is None:
                    mapped_results.append({"number": row["original"], "status": "Error", "bill": "No number"})
                else:
                    mapped_results.append(results[result_idx])
                    result_idx += 1
            results = mapped_results

            while len(results) < len(numbers):
                results.append({"number": numbers[len(results)], "status": "Error", "bill": "Not reached"})

            df["Status"] = [r["status"] for r in results]
            df["Bill"] = [r["bill"] for r in results]

            status_placeholder.success("✅ Done!")
            log_placeholder.empty()

            st.subheader("📋 Results")
            st.dataframe(df, width="stretch")

            out = BytesIO()
            with pd.ExcelWriter(out, engine="openpyxl") as w:
                df.to_excel(w, index=False)
            out.seek(0)

            st.download_button(
                "📥 Download Results",
                data=out.getvalue(),
                file_name="validity_results.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

            st.subheader("📊 Summary")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total", len(df))
            c2.metric("✅ Valid", int((df["Status"] == "Valid").sum()))
            c3.metric("❌ Invalid", int((df["Status"] == "Invalid").sum()))
            c4.metric("⚠️ Errors", int((df["Status"] == "Error").sum()))

    except Exception as e:
        error_text = str(e)
        if "reCAPTCHA" in error_text or "automation protection" in error_text:
            st.error("❌ The E&D portal blocked the check due to reCAPTCHA/automation protection.")
            st.info("This usually happens after multiple checks. Please try again later.")
        else:
            st.error(f"❌ Error: {e}")
            st.info("Make sure your file is a valid .xlsx with a 'Landline' column.")
