import sqlite3
from datetime import date, datetime
from pathlib import Path
import pandas as pd
import streamlit as st

DB_FILE = Path("advocate_cases.db")

st.set_page_config(page_title="Advocate Case Manager", page_icon="⚖️", layout="wide")

def get_conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            address TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            case_number TEXT,
            case_type TEXT,
            court TEXT,
            judge_name TEXT,
            filing_date TEXT,
            status TEXT DEFAULT 'Pending',
            opposing_party TEXT,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(client_id) REFERENCES clients(id)
        );

        CREATE TABLE IF NOT EXISTS hearings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            hearing_date TEXT NOT NULL,
            judge_name TEXT,
            purpose TEXT,
            order_summary TEXT,
            next_date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(case_id) REFERENCES cases(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER,
            task_title TEXT NOT NULL,
            due_date TEXT,
            priority TEXT DEFAULT 'Normal',
            status TEXT DEFAULT 'Pending',
            details TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(case_id) REFERENCES cases(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS fees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_date TEXT,
            description TEXT,
            payment_status TEXT DEFAULT 'Due',
            FOREIGN KEY(case_id) REFERENCES cases(id) ON DELETE CASCADE
        );
        """)
        conn.commit()

def run_query(sql, params=(), fetch=False):
    with get_conn() as conn:
        cur = conn.execute(sql, params)
        rows = cur.fetchall() if fetch else None
        conn.commit()
        return rows

def clients_df():
    return pd.read_sql_query("SELECT * FROM clients ORDER BY name", get_conn())

def cases_df():
    return pd.read_sql_query("""
        SELECT c.*, cl.name AS client_name, cl.phone AS client_phone
        FROM cases c JOIN clients cl ON cl.id=c.client_id
        ORDER BY c.id DESC
    """, get_conn())

def hearings_df():
    return pd.read_sql_query("""
        SELECT h.*, c.title AS case_title, c.case_number, cl.name AS client_name
        FROM hearings h JOIN cases c ON c.id=h.case_id
        JOIN clients cl ON cl.id=c.client_id
        ORDER BY h.hearing_date DESC, h.id DESC
    """, get_conn())

def case_options():
    df = cases_df()
    if df.empty:
        return {}
    return {
        int(row["id"]): f'#{row["id"]} | {row["case_number"] or "No case no."} | {row["title"]} — {row["client_name"]}'
        for _, row in df.iterrows()
    }

init_db()
st.title("⚖️ Advocate Case Management System")
st.caption("Client records • Case details • Court hearings • Next dates • Tasks • Fees")

with get_conn() as conn:
    total_clients = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
    total_cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    pending_cases = conn.execute("SELECT COUNT(*) FROM cases WHERE status='Pending'").fetchone()[0]
    today_str = date.today().isoformat()
    upcoming = conn.execute(
        "SELECT COUNT(*) FROM hearings WHERE next_date IS NOT NULL AND next_date >= ?",
        (today_str,)
    ).fetchone()[0]

m1, m2, m3, m4 = st.columns(4)
m1.metric("Clients", total_clients)
m2.metric("Total cases", total_cases)
m3.metric("Pending cases", pending_cases)
m4.metric("Future next dates recorded", upcoming)

pages = [
    "Dashboard", "Add client", "Client directory", "Add case", "Case register",
    "Record hearing / next date", "Hearing calendar", "Tasks", "Fees",
    "Reports / export"
]
page = st.sidebar.radio("Navigation", pages)

opts = case_options()

if page == "Dashboard":
    st.subheader("Office dashboard")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Next hearings")
        h = pd.read_sql_query("""
            SELECT h.hearing_date, h.next_date, h.judge_name, h.purpose,
                   c.case_number, c.title, cl.name AS client_name
            FROM hearings h JOIN cases c ON c.id=h.case_id
            JOIN clients cl ON cl.id=c.client_id
            WHERE h.next_date IS NOT NULL
            ORDER BY h.next_date ASC LIMIT 15
        """, get_conn())
        if not h.empty:
            st.dataframe(h, use_container_width=True, hide_index=True)
        else:
            st.info("No next hearing dates have been recorded.")
    with c2:
        st.markdown("#### Overdue / pending tasks")
        t = pd.read_sql_query("""
            SELECT t.task_title, t.due_date, t.priority, t.status,
                   c.case_number, c.title AS case_title
            FROM tasks t LEFT JOIN cases c ON c.id=t.case_id
            WHERE t.status != 'Completed'
            ORDER BY CASE WHEN t.due_date IS NULL THEN 1 ELSE 0 END, t.due_date
            LIMIT 15
        """, get_conn())
        if not t.empty:
            st.dataframe(t, use_container_width=True, hide_index=True)
        else:
            st.success("No pending tasks.")

    st.markdown("#### Important daily checks")
    st.write("- Confirm tomorrow's cause list and every hearing date from the official court source.")
    st.write("- Check whether any order changes the next date or creates a filing deadline.")
    st.write("- Review pending drafting, filing, service, evidence, and client follow-up tasks.")

elif page == "Add client":
    st.subheader("Register a client")
    with st.form("client_form", clear_on_submit=True):
        name = st.text_input("Client full name *")
        phone = st.text_input("Phone")
        email = st.text_input("Email")
        address = st.text_area("Address")
        submitted = st.form_submit_button("Save client")
    if submitted:
        if not name.strip():
            st.error("Client name is required.")
        else:
            run_query("INSERT INTO clients(name,phone,email,address) VALUES(?,?,?,?)",
                      (name.strip(), phone.strip(), email.strip(), address.strip()))
            st.success("Client saved.")

elif page == "Client directory":
    st.subheader("Client directory")
    df = clients_df()
    q = st.text_input("Search client by name or phone")
    if q:
        df = df[df["name"].str.contains(q, case=False, na=False) |
                df["phone"].fillna("").str.contains(q, case=False, na=False)]
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("Client IDs are used when registering cases.")

elif page == "Add case":
    st.subheader("Register a case")
    clients = clients_df()
    if clients.empty:
        st.warning("Add a client first.")
    else:
        client_map = {int(r["id"]): r["name"] for _, r in clients.iterrows()}
        with st.form("case_form", clear_on_submit=True):
            client_id = st.selectbox("Client *", list(client_map), format_func=lambda x: client_map[x])
            title = st.text_input("Case title / short description *")
            case_number = st.text_input("Court case number (as shown on court record)")
            case_type = st.selectbox("Case type", ["Civil", "Criminal", "Family", "Property", "Consumer", "Labour", "Commercial", "Other"])
            court = st.text_input("Court name / location")
            judge = st.text_input("Judge name (if known)")
            filing_date = st.date_input("Filing date", value=None)
            opposing = st.text_input("Opposite party")
            status = st.selectbox("Case status", ["Pending", "Disposed", "Transferred", "Withdrawn", "Other"])
            notes = st.text_area("Case notes")
            submitted = st.form_submit_button("Save case")
        if submitted:
            if not title.strip():
                st.error("Case title is required.")
            else:
                run_query("""INSERT INTO cases
                    (client_id,title,case_number,case_type,court,judge_name,filing_date,status,opposing_party,notes)
                    VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (client_id,title.strip(),case_number.strip(),case_type,court.strip(),judge.strip(),
                     filing_date.isoformat() if filing_date else None,status,opposing.strip(),notes.strip()))
                st.success("Case registered.")

elif page == "Case register":
    st.subheader("All cases")
    df = cases_df()
    q = st.text_input("Search by case number, title, client, court or status")
    if q and not df.empty:
        mask = False
        for col in ["case_number","title","client_name","court","status"]:
            mask = mask | df[col].fillna("").astype(str).str.contains(q, case=False, na=False)
        df = df[mask]
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.caption("To change a case status, use the update panel below.")
    if not df.empty:
        selected = st.selectbox("Select case to update", df["id"].tolist(),
                                format_func=lambda x: f'#{x} — {df.loc[df.id==x, "title"].iloc[0]}')
        current = df.loc[df.id==selected, "status"].iloc[0]
        new_status = st.selectbox("New status", ["Pending","Disposed","Transferred","Withdrawn","Other"],
                                  index=["Pending","Disposed","Transferred","Withdrawn","Other"].index(current)
                                  if current in ["Pending","Disposed","Transferred","Withdrawn","Other"] else 0)
        if st.button("Update case status"):
            run_query("UPDATE cases SET status=? WHERE id=?", (new_status, int(selected)))
            st.success("Status updated. Refresh the page if needed.")

elif page == "Record hearing / next date":
    st.subheader("Record a court hearing and judge's next date")
    if not opts:
        st.warning("Register a case first.")
    else:
        with st.form("hearing_form", clear_on_submit=True):
            case_id = st.selectbox("Select case *", list(opts), format_func=lambda x: opts[x])
            hearing_date = st.date_input("Date of hearing *", value=date.today())
            judge = st.text_input("Judge / court officer (if known)")
            purpose = st.text_input("Purpose / stage of hearing")
            order_summary = st.text_area("Order / proceedings summary")
            next_date = st.date_input("Next date given by court", value=None)
            submitted = st.form_submit_button("Save hearing")
        if submitted:
            if next_date and next_date < hearing_date:
                st.error("Next date cannot be earlier than the hearing date. Check the entry.")
            else:
                run_query("""INSERT INTO hearings
                    (case_id,hearing_date,judge_name,purpose,order_summary,next_date)
                    VALUES(?,?,?,?,?,?)""",
                    (case_id,hearing_date.isoformat(),judge.strip(),purpose.strip(),order_summary.strip(),
                     next_date.isoformat() if next_date else None))
                st.success("Hearing and next date saved.")

elif page == "Hearing calendar":
    st.subheader("Hearing history and next dates")
    df = hearings_df()
    if not df.empty:
        start = st.date_input("Show dates from", value=date.today())
        filtered = df[df["next_date"].notna() & (df["next_date"] >= start.isoformat())]
        st.markdown("#### Upcoming next dates")
        st.dataframe(filtered.sort_values("next_date"), use_container_width=True, hide_index=True)
        st.markdown("#### Complete hearing history")
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No hearing records yet.")

elif page == "Tasks":
    st.subheader("Case tasks / work diary")
    with st.expander("Add a task", expanded=True):
        with st.form("task_form", clear_on_submit=True):
            task_title = st.text_input("Task title *")
            task_case = st.selectbox("Related case (optional)", [None] + list(opts),
                                     format_func=lambda x: "General office task" if x is None else opts[x])
            due = st.date_input("Due date", value=None)
            priority = st.selectbox("Priority", ["Low","Normal","High","Urgent"])
            details = st.text_area("Details / checklist")
            submitted = st.form_submit_button("Add task")
        if submitted:
            if not task_title.strip():
                st.error("Task title is required.")
            else:
                run_query("""INSERT INTO tasks(case_id,task_title,due_date,priority,details)
                    VALUES(?,?,?,?,?)""",
                    (task_case,task_title.strip(),due.isoformat() if due else None,priority,details.strip()))
                st.success("Task added.")
    tasks = pd.read_sql_query("""
        SELECT t.*, c.case_number, c.title AS case_title
        FROM tasks t LEFT JOIN cases c ON c.id=t.case_id
        ORDER BY CASE WHEN t.status='Completed' THEN 1 ELSE 0 END, t.due_date
    """, get_conn())
    st.markdown("#### Task list")
    st.dataframe(tasks, use_container_width=True, hide_index=True)
    pending = tasks[tasks["status"] != "Completed"]
    if not pending.empty:
        task_id = st.selectbox("Select task to mark complete", pending["id"].tolist(),
                               format_func=lambda x: pending.loc[pending.id==x, "task_title"].iloc[0])
        if st.button("Mark task completed"):
            run_query("UPDATE tasks SET status='Completed' WHERE id=?", (int(task_id),))
            st.success("Task marked completed.")

elif page == "Fees":
    st.subheader("Fees and payment register")
    if not opts:
        st.warning("Register a case first.")
    else:
        with st.form("fee_form", clear_on_submit=True):
            case_id = st.selectbox("Related case", list(opts), format_func=lambda x: opts[x])
            amount = st.number_input("Amount (₹)", min_value=0.0, step=500.0)
            payment_date = st.date_input("Payment date", value=None)
            description = st.text_input("Description (professional fee / expense / installment)")
            payment_status = st.selectbox("Payment status", ["Due","Partially paid","Paid"])
            submitted = st.form_submit_button("Save fee entry")
        if submitted:
            if amount <= 0:
                st.error("Enter an amount greater than zero.")
            else:
                run_query("""INSERT INTO fees(case_id,amount,payment_date,description,payment_status)
                    VALUES(?,?,?,?,?)""",
                    (case_id,amount,payment_date.isoformat() if payment_date else None,description.strip(),payment_status))
                st.success("Fee entry saved.")
    fee_df = pd.read_sql_query("""
        SELECT f.*, c.case_number, c.title AS case_title, cl.name AS client_name
        FROM fees f JOIN cases c ON c.id=f.case_id
        JOIN clients cl ON cl.id=c.client_id ORDER BY f.id DESC
    """, get_conn())
    if not fee_df.empty:
        st.dataframe(fee_df, use_container_width=True, hide_index=True)
        st.metric("Total recorded fees (all statuses)", f'₹{fee_df["amount"].sum():,.2f}')
    else:
        st.info("No fee entries yet.")

elif page == "Reports / export":
    st.subheader("Reports and CSV export")
    for label, df in [("Clients", clients_df()), ("Cases", cases_df()), ("Hearings", hearings_df())]:
        st.markdown(f"#### {label}")
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.download_button(
            f"Download {label.lower()} CSV",
            data=df.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{label.lower()}_report.csv",
            mime="text/csv",
            key=f"download_{label}"
        )

st.sidebar.divider()
st.sidebar.caption(f"Database file: {DB_FILE.resolve()}")
st.sidebar.caption("Keep this file backed up and access-controlled.")
