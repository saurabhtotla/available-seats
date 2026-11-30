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
    st.title("📚 Library Seat Availability")
    st.caption("Green = available · Red = occupied · Gray = blocked")
    if st.button("Refresh availability"):
        st.rerun()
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
    c1, c2, c3 = st.columns(3)
    c1.metric("Available", available)
    c2.metric("Occupied", occupied)
    c3.metric("Blocked", blocked)

    # Actual room layout from the user's supplied drawing (67 seats).
    # Grid coordinates follow the drawing: 19 columns x 16 rows.
    st.markdown("""
    <style>
    .room-scroll {width:100%; max-width:100%; overflow-x:auto; overflow-y:hidden;
       -webkit-overflow-scrolling:touch; padding:8px 2px 16px; box-sizing:border-box;}
    .room-map {display:grid; grid-template-columns:repeat(19,minmax(48px,1fr));
       grid-template-rows:repeat(16,58px); gap:5px; min-width:1020px;
       position:relative; padding:10px; border:1px solid #cbd5e1; border-radius:14px;
       background:#f8fafc; box-sizing:border-box;}
    .room-seat {display:flex; flex-direction:column; align-items:center; justify-content:center;
       gap:3px; border-radius:9px; color:white; font-weight:700; font-size:14px;
       line-height:1.1; padding:4px 5px; min-width:0; min-height:0;
       overflow:hidden; box-sizing:border-box; text-align:center;
       box-shadow:0 2px 4px rgba(15,23,42,.18); border:1px solid rgba(255,255,255,.22);}
    .seat-number {font-size:15px; font-weight:900; flex:0 0 auto;}
    .seat-name {font-size:11px; font-weight:650; line-height:1.15;
       text-align:center; width:100%; max-width:100%; overflow-wrap:anywhere;
       white-space:normal; display:-webkit-box; -webkit-box-orient:vertical;
       -webkit-line-clamp:3; overflow:hidden;}
    .available {background:#16a34a;}
    .occupied {background:#dc2626;}
    .blocked {background:#64748b;}
    .room-entrance {grid-column:16; grid-row:8 / span 6; display:flex;
       align-items:center; justify-content:center; font-size:14px; font-weight:900;
       line-height:1.1; letter-spacing:.6px; writing-mode:vertical-rl;
       transform:rotate(180deg); color:#ffffff; background:#155e75;
       border:2px solid #0f172a; border-radius:0;
       padding:4px; width:100%; max-width:100%; box-sizing:border-box;
       justify-self:stretch; align-self:stretch;
       clip-path:polygon(50% 0,100% 18%,76% 18%,76% 100%,24% 100%,24% 18%,0 18%);}
    .room-front {grid-column:1 / -1; grid-row:1; text-align:center;
       font-size:11px; color:#475569; font-weight:600; align-self:center;}
    @media(max-width:600px){
       .room-map {grid-template-columns:repeat(19,64px);
          grid-template-rows:repeat(16,72px); gap:5px; min-width:1320px;
          padding:10px;}
       .room-seat {border-radius:10px; padding:5px 4px;}
       .seat-number {font-size:16px;}
       .seat-name {font-size:12px; line-height:1.15; -webkit-line-clamp:3;}
       .room-front {font-size:14px;}
       .room-entrance {font-size:16px;}
    }
    </style>
    """, unsafe_allow_html=True)

    # Spreadsheet seat positions, represented as (seat number, grid column, grid row).
    # Columns/rows are 1-based. The aisle/entrance gap is intentionally compact.
    seat_positions = [
        # Top block: 1-15, then 30-16
        *[(n, n + 2, 2) for n in range(1, 16)],
        *[(31 - n, n + 2, 3) for n in range(1, 16)],

        # Seats 31-33 and 34-36
        (31, 5, 5), (32, 6, 5), (33, 7, 5),
        (34, 10, 5), (35, 11, 5), (36, 12, 5),

        # Right-side vertical seats
        (67, 17, 6), (66, 17, 7), (65, 17, 8),

        # Upper middle block (matches the supplied seat-layout screenshot)
        (44, 5, 8), (43, 6, 8), (42, 7, 8),
        (41, 10, 8), (40, 11, 8), (39, 12, 8),
        (38, 13, 8), (37, 14, 8),

        # Row below: 51-48 on the left, 47-45 beside them
        (51, 1, 9), (50, 2, 9), (49, 3, 9), (48, 4, 9),
        (47, 5, 9), (46, 6, 9), (45, 7, 9),

        # Bottom block: 52-56 and 62-64
        (52, 1, 12), (53, 2, 12), (54, 3, 12),
        (55, 4, 12), (56, 5, 12),
        (62, 8, 12), (63, 9, 12), (64, 10, 12),

        # Bottom row: 61-57, left to right
        (61, 1, 13), (60, 2, 13), (59, 3, 13),
        (58, 4, 13), (57, 5, 13),
    ]
    html = ['<div class="room-scroll"><div class="room-map">']
    html.append('<div class="room-front">FRONT / BOARD</div>')
    for n, col, row in seat_positions:
        status = status_map.get(n, "Available")
        css = {"Available": "available", "Occupied": "occupied", "Blocked": "blocked"}.get(status, "available")
        label = {"Available": "Available", "Occupied": "Occupied", "Blocked": "Blocked"}.get(status, "Available")
        student_name = str(assignment_map.get(n, "") or "").strip()
        safe_name = html_lib.escape(student_name)
        seat_content = f'<span class="seat-number">{n:02d}</span>'
        if status == "Occupied" and safe_name:
            seat_content += f'<span class="seat-name">{safe_name}</span>'
        html.append(
            f'<div class="room-seat {css}" style="grid-column:{col};grid-row:{row}" '
            f'title="Seat {n:02d} — {label}">{seat_content}</div>'
        )
    html.append('<div class="room-entrance">ENTRANCE</div>')
    html.append("</div></div>")
    st.markdown("".join(html), unsafe_allow_html=True)
    st.caption("On mobile, swipe the seat map left or right to view all seats.")

    st.caption("Occupied seats display the assigned student name. These names are visible to anyone viewing this page.")

st.sidebar.title("Library")
page = st.sidebar.radio("Open page", ["Seat Availability", "Admin"])
if page == "Admin":
    admin_page()
else:
    student_page()
