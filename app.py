import streamlit as st
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
from datetime import datetime, timezone, timedelta
import uuid
import re
import os

# পেজ কনফিগারেশন
st.set_page_config(page_title="Top Customers", page_icon="🏆", layout="centered")

# বাংলাদেশ সময় (UTC+6)
BD_TZ = timezone(timedelta(hours=6))

# Google Sheet কনফিগারেশন
SHEET_NAME = "Top Customers"
WORKSHEET_NAME = "Sales Data"
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

@st.cache_resource
def get_worksheet():
    """আগে লোকাল credentials.json খুঁজবে, না পেলে Streamlit Cloud-এর st.secrets নেবে"""
    if os.path.exists("credentials.json"):
        creds = Credentials.from_service_account_file("credentials.json", scopes=SCOPES)
    else:
        creds_dict = dict(st.secrets["gcp_service_account"])
        creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    return client.open(SHEET_NAME).worksheet(WORKSHEET_NAME)

def clean_mobile(num):
    """মোবাইল নম্বরের শুরুর 0 নিশ্চিত করা"""
    s = str(num).strip().replace(" ", "").replace("-", "")
    if len(s) == 10 and s.startswith("1"):
        s = "0" + s
    return s

@st.cache_data(ttl=15)
def load_data():
    ws = get_worksheet()
    rows = ws.get_all_values()
    if len(rows) <= 1:
        return pd.DataFrame(columns=[
            "Sale ID", "Date & Time", "Mobile Number",
            "Customer Name", "Purchase Amount (BDT)", "Product / Note", "Customer Type"
        ])
    headers = rows[0]
    df = pd.DataFrame(rows[1:], columns=headers)
    df["Mobile Number"] = df["Mobile Number"].apply(clean_mobile)
    df["Purchase Amount (BDT)"] = pd.to_numeric(
        df["Purchase Amount (BDT)"].astype(str).str.replace(",", "").str.replace("৳", "").str.replace("$", ""),
        errors="coerce"
    ).fillna(0)
    return df

def get_top_customers(df):
    if df.empty:
        return pd.DataFrame()
    valid = df[df["Mobile Number"] != ""].copy()
    if valid.empty:
        return pd.DataFrame()
    summary = (
        valid.groupby("Mobile Number", as_index=False)
        .agg({
            "Customer Name": "last",
            "Sale ID": "count",
            "Purchase Amount (BDT)": "sum",
            "Date & Time": "max",
        })
        .rename(columns={
            "Sale ID": "Total Orders",
            "Purchase Amount (BDT)": "Total Purchase (BDT)",
            "Date & Time": "Last Purchase",
        })
        .sort_values(by="Total Purchase (BDT)", ascending=False)
        .reset_index(drop=True)
    )
    summary.index = summary.index + 1
    return summary

# --- UI শুরু ---
st.title("🏆 দোকানের Top Customer অ্যাপ")

try:
    df = load_data()
    top_df = get_top_customers(df)
except Exception as e:
    st.error(f"Google Sheet কানেক্ট করতে সমস্যা হচ্ছে: {e}")
    st.stop()

tab1, tab2 = st.tabs(["➕ নতুন সেল এন্ট্রি", "🏆 Top Customers"])

# --- ট্যাব ১: সেল এন্ট্রি ---
with tab1:
    customer_type = st.radio(
        "কাস্টমারের ধরন সিলেক্ট করুন:",
        ["Existing Customer", "New Customer"],
        horizontal=True
    )

    existing_map = {}
    if not top_df.empty:
        existing_map = dict(zip(top_df["Mobile Number"], top_df["Customer Name"]))

    if customer_type == "Existing Customer":
        if not existing_map:
            st.warning("এখনো কোনো পুরোনো কাস্টমার নেই। প্রথমে 'New Customer' সিলেক্ট করে এন্ট্রি দিন।")
        else:
            options = [f"{mob} - {name}" for mob, name in existing_map.items()]
            selected = st.selectbox("কাস্টমার খুঁজুন (মোবাইল নম্বর বা নাম লিখুন):", options)
            sel_mobile = selected.split(" - ")[0]
            sel_name = existing_map[sel_mobile]

            st.info(f"**কাস্টমারের নাম:** {sel_name} | **মোবাইল:** {sel_mobile}")
            amount = st.number_input("ক্রয়ের পরিমাণ (টাকা ৳):", min_value=1, step=50, value=100)

            if st.button("সেল সেভ করুন", type="primary", use_container_width=True):
                ws = get_worksheet()
                new_row = [
                    f"S{uuid.uuid4().hex[:6].upper()}",
                    datetime.now(BD_TZ).strftime("%Y-%m-%d %H:%M:%S"),
                    f"'{sel_mobile}",  # শুরুর 0 ধরে রাখার জন্য
                    sel_name,
                    float(amount),
                    "",
                    "Existing Customer"
                ]
                ws.append_row(new_row, value_input_option="USER_ENTERED")
                st.cache_data.clear()
                st.success(f"✅ {sel_name}-এর ৳{amount:,.0f} সফলভাবে যোগ হয়েছে!")
                st.rerun()

    else:  # New Customer
        new_mobile = st.text_input("মোবাইল নম্বর (১১ ডিজিট):", placeholder="017XXXXXXXX")
        new_name = st.text_input("কাস্টমারের নাম:", placeholder="যেমন: রহিম উদ্দিন")
        new_amount = st.number_input("ক্রয়ের পরিমাণ (টাকা ৳):", min_value=1, step=50, value=100, key="new_amt")

        if st.button("নতুন কাস্টমার সেভ করুন", type="primary", use_container_width=True):
            mob_clean = clean_mobile(new_mobile)
            if not re.match(r"^01[3-9]\d{8}$", mob_clean):
                st.error("❌ সঠিক ১১ ডিজিটের বাংলাদেশি মোবাইল নম্বর দিন (যেমন: 017XXXXXXXX)।")
            elif not new_name.strip():
                st.error("❌ কাস্টমারের নাম লিখুন।")
            elif mob_clean in existing_map:
                st.warning(f"⚠️ এই নম্বরটি ইতিমধ্যেই '{existing_map[mob_clean]}' নামে আছে! অনুগ্রহ করে 'Existing Customer' অপশন ব্যবহার করুন।")
            else:
                ws = get_worksheet()
                new_row = [
                    f"S{uuid.uuid4().hex[:6].upper()}",
                    datetime.now(BD_TZ).strftime("%Y-%m-%d %H:%M:%S"),
                    f"'{mob_clean}",
                    new_name.strip(),
                    float(new_amount),
                    "",
                    "New Customer"
                ]
                ws.append_row(new_row, value_input_option="USER_ENTERED")
                st.cache_data.clear()
                st.success(f"✅ নতুন কাস্টমার {new_name}-এর ৳{new_amount:,.0f} সেভ হয়েছে!")
                st.rerun()

# --- ট্যাব ২: Top Customers ---
with tab2:
    if st.button("🔄 রিফ্রেশ করুন"):
        st.cache_data.clear()
        st.rerun()

    if top_df.empty:
        st.info("এখনো কোনো সেলস ডেটা নেই।")
    else:
        col1, col2 = st.columns(2)
        col1.metric("মোট কাস্টমার", len(top_df))
        col2.metric("মোট বিক্রি", f"৳ {top_df['Total Purchase (BDT)'].sum():,.0f}")

        search = st.text_input("কাস্টমার খুঁজুন:", placeholder="নাম বা মোবাইল নম্বর...")
        display_df = top_df.copy()
        if search:
            display_df = display_df[
                display_df["Customer Name"].str.contains(search, case=False, na=False) |
                display_df["Mobile Number"].str.contains(search, case=False, na=False)
            ]

        display_df["Total Purchase (BDT)"] = display_df["Total Purchase (BDT)"].apply(lambda x: f"৳ {x:,.0f}")
        st.dataframe(display_df, use_container_width=True)