import streamlit as st
from supabase import create_client, Client
from datetime import datetime
import pandas as pd
import html as html_lib
import smtplib
from email.message import EmailMessage

st.set_page_config(page_title="Library Seat Manager", page_icon="📚", layout="wide")

def get_supabase() -> Client:
    return create_client(
        st.secrets["supabase"]["url"],
        st.secrets["supabase"]["service_role_key"]
    )

db = get_supabase()


def send_issue_email(student_name: str, seat_number: str, description: str):
    """Send a student's issue to the configured library admin email."""
    email_settings = st.secrets["email"]
    submitted_at = datetime.now()

    message = EmailMessage()
    message["Subject"] = (
        "Library Issue | "
        + submitted_at.strftime("%d-%m-%Y %I:%M %p")
    )
    message["From"] = email_settings["sender_email"]
    message["To"] = email_settings["recipient_email"]

    # Use real newline characters so the email displays as readable paragraphs.
    body = (
        "New Issue Raised - Library Seat Manager\n\n"
        f"Student name: {student_name or 'Not provided'}\n"
        f"Seat number: {seat_number or 'Not specified'}\n"
        f"Submitted at: {submitted_at.strftime('%d-%m-%Y %I:%M:%S %p')}\n\n"
        "Issue description:\n"
        f"{description.strip()}"
    )
    message.set_content(body)

    with smtplib.SMTP(
        email_settings.get("smtp_host", "smtp.gmail.com"),
        int(email_settings.get("smtp_port", 587)),
    ) as smtp:
        smtp.starttls()
        smtp.login(email_settings["sender_email"], email_settings["app_password"])
        smtp.send_message(message)

def get_seats():
    result = db.table("seat_status").select("seat_number,status").lte("seat_number", 68).order("seat_number").execute()
    rows = result.data or []
    # Normalise case/whitespace so values like "occupied" or " BLOCKED " still match.
    for row in rows:
        row["status"] = str(row.get("status") or "Available").strip().capitalize()
    return rows

def get_assignments():
    result = db.table("seat_assignments").select("seat_number,student_name").lte("seat_number", 68).order("seat_number").execute()
    return result.data or []

def get_student_master():
    # Names are synced daily from the other student application.
    result = (
        db.table("student_details")
        .select("id,student_name")
        .eq("isActive", 1)
        .order("student_name")
        .execute()
    )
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
    missing = [n for n in range(1, 69) if n not in existing]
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
    available = 68 - occupied - blocked
    m1, m2, m3 = st.columns(3)
    m1.metric("Available", available)
    m2.metric("Occupied", occupied)
    m3.metric("Blocked", blocked)

    st.subheader("Update a seat")

    # Keep the seat selector outside the form so the page reruns immediately
    # when the admin chooses a different seat.
    seat_no = st.selectbox("Seat number", list(range(1, 69)), key="admin_selected_seat")
    current_status = status_map.get(seat_no, "Available")
    current_name = assignment_map.get(seat_no, "")

    status_options = ["Available", "Occupied", "Blocked"]
    student_names = sorted({
        str(row.get("student_name", "")).strip()
        for row in student_master
        if str(row.get("student_name", "")).strip()
    }, key=str.casefold)

    student_options = [""]
    if current_name and current_name not in student_names:
        student_options.append(current_name)
    student_options.extend(name for name in student_names if name not in student_options)

    # Unique widget keys per seat prevent one seat's selection from affecting another.
    with st.form(f"update_seat_form_{seat_no}"):
        selected_status = st.selectbox(
            "Seat status",
            status_options,
            index=status_options.index(current_status) if current_status in status_options else 0,
            key=f"seat_status_{seat_no}",
        )
        current_name_index = student_options.index(current_name) if current_name in student_options else 0
        student_name = st.selectbox(
            "Student name (from synced student list)",
            options=student_options,
            index=current_name_index,
            key=f"seat_student_{seat_no}",
            help="Start typing a student name to search the daily-synced student_master list. Leave blank for no student.",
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
    for n in range(1, 69):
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
    except Exception as e:
        st.error("Seat availability is temporarily unavailable. Please try again.")
        st.exception(e)
        return

    status_map = {int(s["seat_number"]): s["status"] for s in seats}
    assignment_map = {int(a["seat_number"]): a["student_name"] for a in assignments}
    available = sum(1 for n in range(1, 69) if status_map.get(n, "Available") == "Available")
    occupied = sum(1 for s in seats if s["status"] == "Occupied")
    blocked = sum(1 for s in seats if s["status"] == "Blocked")
    c1, c2, c3 = st.columns(3)
    c1.metric("Available", available)
    c2.metric("Occupied", occupied)
    c3.metric("Blocked", blocked)

    # Actual room layout from the user's latest drawing (68 seats).
    # Grid uses 19 columns to preserve the aisle and right-side seat block.
    st.markdown("""
    <style>
    .room-scroll {width:100%; overflow-x:auto; padding:6px 2px 12px;}
    .room-map {display:grid; grid-template-columns:repeat(16,minmax(56px,1fr));
       grid-template-rows:repeat(11,62px); gap:6px; min-width:1180px;
       position:relative; padding:8px; border:1px solid #dbe3ea; border-radius:14px;
       background:#f8fafc;}
    .room-seat {display:flex; flex-direction:column; align-items:center; justify-content:center;
       gap:2px; border-radius:7px; color:white; font-weight:700; font-size:13px;
       line-height:0.5; padding:4px 5px; min-width:0; overflow:hidden;
       box-shadow:0 1px 2px rgba(15,23,42,.12);}
    .seat-number {font-size:11px; font-weight:800;}
    .seat-name {font-size:09px; font-weight:600; line-height:1.12;
       text-align:center; width:100%; max-width:100%; overflow-wrap:anywhere;
       word-break:normal; white-space:normal;}
    .available {background:#16a34a;}
    .occupied {background:#dc2626;}
    .blocked {background:#64748b;}
    .room-area {display:flex; align-items:flex-end; justify-content:center;
        text-align:center; font-size:12px; font-weight:700; line-height:1.15;
        padding:8px 4px; box-sizing:border-box; min-width:0; overflow:hidden;}
    .ladies-section-label {grid-column:1 / span 5; grid-row:9;
        display:flex; align-items:center; justify-content:center;
        background:#fce5d6; color:#111827; font-size:13px; font-weight:700;
        text-align:center; border-radius:4px;}
    .ladies-toilet {grid-column:11 / span 1; grid-row:9 / span 2;
        background:#F23DBD; color:white; border-radius:2px;align-items:center; justify-content:center;}
    .gents-toilet {grid-column:12 / span 1; grid-row:9 / span 2;
        background:#53DDF5; color:#111827; border-radius:2px;align-items:center; justify-content:center;}
    .room-entrance {grid-column:13; grid-row:9 / span 3; display:flex;
       align-items:center; justify-content:center; font-size:14px; font-weight:900;
       line-height:1.0; letter-spacing:.5px; writing-mode:vertical-rl;
       color:#075985; background:#dbeafe;
       border:2px solid #60a5fa; border-radius:8px; padding:3px;
       width:32px; max-width:32px; justify-self:center; align-self:stretch;}
    .room-entrance span {font-size:12px; letter-spacing:1.5px;}
    .room-front {grid-column:1 / -1; grid-row:1; text-align:center;
       font-size:11px; color:#475569; font-weight:600; align-self:center;}
    @media(max-width:600px){.room-map{grid-template-rows:repeat(16,56px);gap:5px}}
    </style>
    """, unsafe_allow_html=True)

    # Spreadsheet seat positions, represented as (seat number, grid column, grid row).
    # Columns/rows are 1-based. The aisle/entrance gap is intentionally compact.
    seat_positions = [
        # Row 2: seats 1-15 from left to right.
        *[(n, n + 1, 2) for n in range(1, 16)],

        # Row 3: seats 30-16 from left to right.
        *[(31 - n, n + 1, 3) for n in range(1, 16)],

        # Row 5: 31-33, 34-36, and seat 65 on the right.
        (31, 5, 5), (32, 6, 5), (33, 7, 5),
        (34, 8, 5), (35, 9, 5), (36, 10, 5),
        (65, 11, 5),

        # Far-right vertical block, top to bottom.
        (66, 16, 5), (67, 16, 6), (68, 16, 7),

        # Row 8: 44-42, then 41-37, with seat 68 at far right.
        (44, 5, 7), (43, 6, 7), (42, 7, 7),
        (41, 9, 7), (40, 10, 7), (39, 11, 7),
        (38, 12, 7), (37, 13, 7),

        # Row 9: seats 51-45 from left to right.
        (51, 1, 8), (50, 2, 8), (49, 3, 8),
        (48, 4, 8), (47, 5, 8), (46, 6, 8), (45, 7, 8),

        # Row 12: seats 52-56 and 62-64.
        (52, 1, 10), (53, 2, 10), (54, 3, 10),
        (55, 4, 10), (56, 5, 10),
        (62, 8, 10), (63, 9, 10), (64, 10, 10),

        # Row 13: seats 57-61 from left to right.
        (57, 1, 11), (58, 2, 11), (59, 3, 11),
        (60, 4, 11), (61, 5, 11),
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
    # Facility areas positioned to match the user's marked room plan.
    html.append('<div class="ladies-section-label">LADIES SECTION</div>')
    html.append('<div class="room-area ladies-toilet">LADIES TOILET</div>')
    html.append('<div class="room-area gents-toilet">GENTS TOILET</div>')
    html.append('<div class="room-entrance">↑<span>ENTER</span></div>')
    html.append("</div></div>")
    st.markdown("".join(html), unsafe_allow_html=True)

    st.caption("Occupied seats display the assigned student name. These names are visible to anyone viewing this page.")

    st.divider()
    st.subheader("📝 Raise an issue")
    st.caption("Report a problem with a seat, the library, or this application. Your message will be emailed to the library administrator.")
    with st.form("raise_issue_form", clear_on_submit=True):
        issue_student_name = st.text_input("Your name (optional)")
        issue_seat = st.selectbox(
            "Seat number (optional)",
            options=["Not specified"] + [f"{n:02d}" for n in range(1, 69)],
        )
        issue_description = st.text_area(
            "Describe the issue",
            placeholder="Please explain the issue you are facing...",
            max_chars=2000,
        )
        issue_submitted = st.form_submit_button("Send issue", type="primary")

    if issue_submitted:
        if not issue_description.strip():
            st.error("Please enter a description before sending.")
        else:
            try:
                send_issue_email(
                    issue_student_name.strip(),
                    "" if issue_seat == "Not specified" else issue_seat,
                    issue_description,
                )
                st.success("Your issue has been sent to the library administrator.")
            except Exception:
                st.error("Could not send your issue. Please try again later or inform the library administrator.")


st.sidebar.title("Library")
page = st.sidebar.radio("Open page", ["Seat Availability", "Admin"])
if page == "Admin":
    admin_page()
else:
    student_page()
