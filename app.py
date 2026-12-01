import streamlit as st
from supabase import create_client, Client
from datetime import datetime
import pandas as pd
import html as html_lib

st.set_page_config(page_title="Library Seat Manager", page_icon="📚", layout="wide")

def get_supabase() -> Client:
    return create_client(
        st.secrets["supabase"]["url"],
        st.secrets["supabase"]["service_role_key"]
    )

db = get_supabase()

def get_seats():
    result = db.table("seat_status").select("seat_number,status").lte("seat_number", 67).order("seat_number").execute()
    return result.data or []

def get_assignments():
    result = db.table("seat_assignments").select("seat_number,student_name").lte("seat_number", 67).order("seat_number").execute()
    return result.data or []

def get_student_master():
    # Names are synced daily from the other student application.
    result = db.table("student_master").select("student_id,student_name").order("student_name").execute()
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
    missing = [n for n in range(1, 68) if n not in existing]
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
        student_master = get_student_master()
    except Exception as e:
        st.error("Database connection failed. Check your Supabase setup and secrets.")
        st.exception(e)
        return

    assignment_map = {int(a["seat_number"]): a["student_name"] for a in assignments}
    status_map = {int(s["seat_number"]): s["status"] for s in seats}

    occupied = sum(1 for s in seats if s["status"] == "Occupied")
    blocked = sum(1 for s in seats if s["status"] == "Blocked")
    available = 67 - occupied - blocked
    m1, m2, m3 = st.columns(3)
    m1.metric("Available", available)
    m2.metric("Occupied", occupied)
    m3.metric("Blocked", blocked)

    st.subheader("Update a seat")
    with st.form("update_seat"):
        seat_no = st.selectbox("Seat number", list(range(1, 68)))
        current_status = status_map.get(seat_no, "Available")
        current_name = assignment_map.get(seat_no, "")
        status_options = ["Available", "Occupied", "Blocked"]
        selected_status = st.selectbox(
            "Seat status", status_options,
            index=status_options.index(current_status) if current_status in status_options else 0
        )
        student_names = sorted({
            str(row.get("student_name", "")).strip()
            for row in student_master
            if str(row.get("student_name", "")).strip()
        }, key=str.casefold)

        # Keep the currently assigned name selectable even if it is no longer in the daily master list.
        student_options = [""]
        if current_name and current_name not in student_names:
            student_options.append(current_name)
        student_options.extend(name for name in student_names if name not in student_options)

        current_name_index = student_options.index(current_name) if current_name in student_options else 0
        student_name = st.selectbox(
            "Student name (from synced student list)",
            options=student_options,
            index=current_name_index,
            help="Start typing a student name to search the daily-synced student_master list. Leave blank for no student."
        )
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
    for n in range(1, 68):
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
    # Compact header and summary area without clipping the title.
    st.markdown("""
    <style>
    /* Reduce the top whitespace of this Streamlit page */
    .block-container {
        padding-top: 1rem !important;
        padding-bottom: .75rem !important;
    }

    /* Target Streamlit's title element, not every h1 globally */
    [data-testid="stTitle"] {
        padding-top: 0 !important;
        margin-top: 0 !important;
        margin-bottom: .2rem !important;
    }
    [data-testid="stTitle"] h1 {
        font-size: 1.65rem !important;
        line-height: 1.25 !important;
        margin: 0 !important;
        padding: 0 !important;
    }

    [data-testid="stCaptionContainer"] {
        margin-top: 0 !important;
        margin-bottom: .25rem !important;
    }

    [data-testid="stButton"] button {
        min-height: 2.1rem !important;
        padding: .3rem .7rem !important;
    }

    [data-testid="stHorizontalBlock"] {
        gap: .65rem !important;
    }

    [data-testid="stMetric"] {
        padding: 0 !important;
        margin: 0 !important;
    }
    [data-testid="stMetricLabel"] {
        font-size: .78rem !important;
        margin-bottom: 0 !important;
    }
    [data-testid="stMetricValue"] {
        font-size: 1.35rem !important;
        line-height: 1.1 !important;
    }

    @media(max-width:600px) {
        .block-container {
            padding-top: .55rem !important;
            padding-left: .65rem !important;
            padding-right: .65rem !important;
        }
        [data-testid="stTitle"] h1 {
            font-size: 1.25rem !important;
        }
        [data-testid="stMetricValue"] {
            font-size: 1.15rem !important;
        }
    }
    </style>
    """, unsafe_allow_html=True)
    st.title("📚 Library Seat Availability")
    st.caption("Green = available · Red = occupied · Gray = blocked")
    try:
        initialize_seats()
        seats = get_seats()
        assignments = get_assignments()
    except Exception:
        st.error("Seat availability is temporarily unavailable. Please try again.")
        return

    status_map = {int(s["seat_number"]): s["status"] for s in seats}
    assignment_map = {int(a["seat_number"]): a["student_name"] for a in assignments}
    available = sum(1 for n in range(1, 68) if status_map.get(n, "Available") == "Available")
    occupied = sum(1 for s in seats if s["status"] == "Occupied")
    blocked = sum(1 for s in seats if s["status"] == "Blocked")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Available", available)
    c2.metric("Occupied", occupied)
    c3.metric("Blocked", blocked)
    with c4:
        st.markdown('<div style="height:1.65rem"></div>', unsafe_allow_html=True)
        if st.button("Refresh availability", use_container_width=True):
            st.rerun()

    # Simple serial-number seat grid: 1 to 67.
    st.markdown("""
    <style>
    .seat-list-grid {
        display:grid;
        grid-template-columns:repeat(15, minmax(0, 1fr));
        gap:8px;
        width:100%;
        box-sizing:border-box;
        margin:8px 0 16px;
    }
    .seat-card {
        min-height:78px;
        display:flex;
        flex-direction:column;
        align-items:center;
        justify-content:center;
        gap:5px;
        padding:7px 5px;
        border-radius:10px;
        color:#fff;
        text-align:center;
        box-sizing:border-box;
        overflow:hidden;
        border:1px solid rgba(255,255,255,.35);
        box-shadow:0 2px 5px rgba(15,23,42,.16);
    }
    .seat-card.available {background:#16a34a;}
    .seat-card.occupied {background:#dc2626;}
    .seat-card.blocked {background:#64748b;}
    .seat-card-number {font-size:17px; font-weight:900; line-height:1;}
    .seat-card-name {
        font-size:11px;
        font-weight:600;
        line-height:1.15;
        width:100%;
        overflow-wrap:anywhere;
        display:-webkit-box;
        -webkit-box-orient:vertical;
        -webkit-line-clamp:2;
        overflow:hidden;
    }
    @media(max-width:900px) {
        .seat-list-grid {grid-template-columns:repeat(5, minmax(0, 1fr)); gap:7px;}
        .seat-card {min-height:76px;}
    }
    @media(max-width:600px) {
        .seat-list-grid {grid-template-columns:repeat(4, minmax(0, 1fr)); gap:6px;}
        .seat-card {min-height:72px; padding:6px 3px; border-radius:9px;}
        .seat-card-number {font-size:16px;}
        .seat-card-name {font-size:10px;}
    }
    </style>
    """, unsafe_allow_html=True)

    html = ['<div class="seat-list-grid">']
    for n in range(1, 68):
        status = status_map.get(n, "Available")
        css = {"Available": "available", "Occupied": "occupied", "Blocked": "blocked"}.get(status, "available")
        label = {"Available": "Available", "Occupied": "Occupied", "Blocked": "Blocked"}.get(status, "Available")
        student_name = str(assignment_map.get(n, "") or "").strip()
        safe_name = html_lib.escape(student_name)
        seat_content = f'<span class="seat-card-number">{n:02d}</span>'
        if status == "Occupied" and safe_name:
            seat_content += f'<span class="seat-card-name">{safe_name}</span>'
        html.append(
            f'<div class="seat-card {css}" title="Seat {n:02d} — {label}">'
            f'{seat_content}</div>'
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)

    st.caption("Occupied seats display the assigned student name. These names are visible to anyone viewing this page.")

    # Show the actual physical layout of the Abhyasika at the bottom of the public page.
    st.subheader("Actual Abhyasika Layout")
    st.image("abhyasika_actual_layout.png", caption="Actual seating layout of Dnyansagar Abhyasika", use_container_width=True)


st.sidebar.title("Library")
page = st.sidebar.radio("Open page", ["Seat Availability", "Admin"])
if page == "Admin":
    admin_page()
else:
    student_page()
