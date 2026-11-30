import streamlit as st
from supabase import create_client, Client
from datetime import datetime
import pandas as pd

st.set_page_config(page_title="Library Seat Manager", page_icon="📚", layout="wide")

def get_supabase() -> Client:
    return create_client(
        st.secrets["supabase"]["url"],
        st.secrets["supabase"]["service_role_key"]
    )

db = get_supabase()

def get_seats():
    result = db.table("seat_status").select("seat_number,status").order("seat_number").execute()
    return result.data or []

def get_assignments():
    result = db.table("seat_assignments").select("seat_number,student_name").order("seat_number").execute()
    return result.data or []

def save_seat(seat_number: int, status: str, student_name: str):
    # Public table contains status only. Names are stored separately.
    db.table("seat_status").upsert(
        {"seat_number": seat_number, "status": status},
        on_conflict="seat_number"
    ).execute()

    if status == "Occupied" and student_name.strip():
        db.table("seat_assignments").upsert(
            {"seat_number": seat_number, "student_name": student_name.strip()},
            on_conflict="seat_number"
        ).execute()
    else:
        db.table("seat_assignments").delete().eq("seat_number", seat_number).execute()

def initialize_seats():
    existing = {int(x["seat_number"]) for x in get_seats()}
    missing = [n for n in range(1, 71) if n not in existing]
    if missing:
        db.table("seat_status").insert(
            [{"seat_number": n, "status": "Available"} for n in missing]
        ).execute()

def admin_page():
    st.title("🔐 Library Admin")
    if not st.session_state.get("admin_logged_in", False):
        with st.form("admin_login"):
            password = st.text_input("Admin password", type="password")
            submitted = st.form_submit_button("Login", type="primary")
        if submitted:
            if password == st.secrets["admin"]["password"]:
                st.session_state.admin_logged_in = True
                st.rerun()
            else:
                st.error("Incorrect password.")
        return

    col1, col2 = st.columns([1, 1])
    with col1:
        if st.button("Logout"):
            st.session_state.admin_logged_in = False
            st.rerun()
    with col2:
        if st.button("Refresh"):
            st.rerun()

    try:
        initialize_seats()
        seats = get_seats()
        assignments = get_assignments()
    except Exception as e:
        st.error("Database connection failed. Check your Supabase setup and secrets.")
        st.exception(e)
        return

    assignment_map = {int(a["seat_number"]): a["student_name"] for a in assignments}
    status_map = {int(s["seat_number"]): s["status"] for s in seats}

    occupied = sum(1 for s in seats if s["status"] == "Occupied")
    blocked = sum(1 for s in seats if s["status"] == "Blocked")
    available = 70 - occupied - blocked
    m1, m2, m3 = st.columns(3)
    m1.metric("Available", available)
    m2.metric("Occupied", occupied)
    m3.metric("Blocked", blocked)

    st.subheader("Update a seat")
    with st.form("update_seat"):
        seat_no = st.selectbox("Seat number", list(range(1, 71)))
        current_status = status_map.get(seat_no, "Available")
        current_name = assignment_map.get(seat_no, "")
        status_options = ["Available", "Occupied", "Blocked"]
        selected_status = st.selectbox(
            "Seat status", status_options,
            index=status_options.index(current_status) if current_status in status_options else 0
        )
        student_name = st.text_input("Student name (admin only)", value=current_name)
        save_clicked = st.form_submit_button("Save changes", type="primary")

    if save_clicked:
        if selected_status == "Occupied" and not student_name.strip():
            st.error("Enter the student name for an occupied seat.")
        else:
            try:
                save_seat(seat_no, selected_status, student_name)
                st.success(f"Seat {seat_no:02d} updated.")
                st.rerun()
            except Exception as e:
                st.error("Could not update the seat.")
                st.exception(e)

    st.subheader("All seats (admin view)")
    rows = []
    for n in range(1, 71):
        rows.append({
            "Seat": f"{n:02d}",
            "Status": status_map.get(n, "Available"),
            "Student": assignment_map.get(n, "")
        })
    df = pd.DataFrame(rows)
    search = st.text_input("Search by student name or seat number")
    if search:
        df = df[
            df["Student"].str.contains(search, case=False, na=False)
            | df["Seat"].str.contains(search, case=False, na=False)
        ]
    st.dataframe(df, use_container_width=True, hide_index=True)

def student_page():
    st.title("📚 Library Seat Availability")
    st.caption("Green = available · Red = occupied · Gray = blocked")
    if st.button("Refresh availability"):
        st.rerun()
    try:
        initialize_seats()
        seats = get_seats()
    except Exception:
        st.error("Seat availability is temporarily unavailable. Please try again.")
        return

    status_map = {int(s["seat_number"]): s["status"] for s in seats}
    available = sum(1 for n in range(1, 71) if status_map.get(n, "Available") == "Available")
    occupied = sum(1 for s in seats if s["status"] == "Occupied")
    blocked = sum(1 for s in seats if s["status"] == "Blocked")
    c1, c2, c3 = st.columns(3)
    c1.metric("Available", available)
    c2.metric("Occupied", occupied)
    c3.metric("Blocked", blocked)

    # This page queries only seat_status, which has no student-name column.
    st.markdown("""
    <style>
    .seat-grid {display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;}
    .seat {padding:13px 4px;border-radius:9px;text-align:center;color:white;
           font-weight:700;font-size:15px;}
    .available {background:#16a34a;}
    .occupied {background:#dc2626;}
    .blocked {background:#64748b;}
    @media(max-width:600px){.seat-grid{grid-template-columns:repeat(5,minmax(0,1fr));gap:6px}
      .seat{padding:11px 2px;font-size:13px}}
    </style>
    """, unsafe_allow_html=True)
    html = ['<div class="seat-grid">']
    for n in range(1, 71):
        status = status_map.get(n, "Available")
        css = {"Available": "available", "Occupied": "occupied", "Blocked": "blocked"}.get(status, "available")
        label = {"Available": "Free", "Occupied": "Taken", "Blocked": "Blocked"}.get(status, "Free")
        html.append(f'<div class="seat {css}" title="{label}">Seat {n:02d}</div>')
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)

    st.caption("Seat colors show availability only. Student names are not displayed.")

st.sidebar.title("Library")
page = st.sidebar.radio("Open page", ["Seat Availability", "Admin"])
if page == "Admin":
    admin_page()
else:
    student_page()
