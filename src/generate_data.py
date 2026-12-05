"""Generate synthetic raw exports that look like real support-tool exports.

Run:
    python -m src.generate_data                      # data ends yesterday
    python -m src.generate_data --end-date 2026-12-04

Writes 4 CSV files to data/raw/. Each file copies the column names of a real
tool (Clockify, a Zendesk-like helpdesk, a mailbox export, an HR list), so the
files do NOT share clean names. Problems are injected on purpose so the
pipeline has something to catch - they are listed in docs/data_issues.md.
"""
import argparse
import csv
import math
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

SEED = 42
N_WEEKS = 13
DOMAIN = "supportco.example"
RAW_DIR = Path("data/raw")

# (full name, team, contracted hours per week). agent_id = A001, A002, ...
AGENTS = [
    ("Emily Carter", "EN", 40), ("James Walker", "EN", 40),
    ("Olivia Bennett", "EN", 40), ("Daniel Hughes", "EN", 40),
    ("Sophie Turner", "EN", 30), ("Michael Reed", "EN", 40),
    ("Laura Collins", "EN", 40), ("Ryan Foster", "EN", 40),
    ("Grace Mitchell", "EN", 40), ("Thomas Wright", "EN", 30),
    ("Anastasia Volkova", "RU", 40), ("Dmitry Sokolov", "RU", 40),
    ("Elena Morozova", "RU", 40), ("Sergey Kuznetsov", "RU", 30),
    ("Irina Pavlova", "RU", 40), ("Alexei Smirnov", "RU", 40),
    ("Olga Fedorova", "RU", 40), ("Maxim Orlov", "RU", 40),
    ("Anna Ozola", "LV", 40), ("Janis Berzins", "LV", 40),
    ("Liga Kalnina", "LV", 30), ("Martins Liepins", "LV", 40),
    ("Ilze Krumina", "LV", 40), ("Kristaps Vitols", "LV", 30),
    ("Zane Jansone", "LV", 40),
]

# Agents that make the report tell a story
STAR = "A003"            # solves many tickets, fast replies, happy customers
STRUGGLING = "A022"      # slow, often leaves early
NEW_JOINER = "A018"      # starts in week 5
ON_LEAVE = "A007"        # away for the whole of week 9
CHANGED_EMAIL = "A020"   # email address changes in week 7
OLD_EMAIL = f"j.berzins@{DOMAIN}"
BACKLOG_TEAM = "RU"      # demand grows from week 8, backlog builds up

# How Clockify spells some names (people type their own name there)
MESSY_NAMES = {
    "A004": "daniel hughes",
    "A013": "SERGEY KUZNETSOV",
    "A019": "Anna  Ozola",
    "A023": " Kristaps Vitols ",
}
# The helpdesk shows these agents' emails with capital letters
CAPITALISED_EMAILS = {"A011", "A015"}

SHIFT_START = {"early": time(8, 0), "late": time(11, 0)}  # 08-17 and 11-20


def make_agents(rng, first_monday):
    """Build the agent list with hidden 'performance' settings."""
    agents = []
    for n, (name, team, hours) in enumerate(AGENTS, start=1):
        agent_id = f"A{n:03d}"
        first, last = name.lower().split()
        agent = {
            "agent_id": agent_id,
            "full_name": name,
            "work_email": f"{first}.{last}@{DOMAIN}",
            "team": team,
            "contracted": hours,
            "shift": "early" if n % 2 else "late",
            # joined some time before the data starts
            "start_date": date(2019, 1, 1) + timedelta(days=rng.randint(0, 2200)),
            "speed": rng.uniform(1.2, 1.6),        # tickets per working hour
            "reply_factor": rng.uniform(0.85, 1.15),  # >1 = slower first reply
            "csat_good": rng.uniform(0.86, 0.94),  # share of "good" ratings
        }
        if agent_id == STAR:
            agent.update(speed=2.2, reply_factor=0.6, csat_good=0.97)
        if agent_id == STRUGGLING:
            agent.update(speed=0.8, reply_factor=1.8, csat_good=0.70)
        if agent_id == NEW_JOINER:
            agent["start_date"] = first_monday + timedelta(weeks=4)  # week 5
        agents.append(agent)
    return agents


def email_at(agent, moment, change_day):
    """The address an agent used at a given moment (one agent changed it)."""
    if agent["agent_id"] == CHANGED_EMAIL and moment.date() < change_day:
        return OLD_EMAIL
    return agent["work_email"]


def workdays(first_day, last_day):
    """All Monday-Friday dates between two dates (inclusive)."""
    days = []
    day = first_day
    while day <= last_day:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def skip_weekend(moment):
    """Move a Saturday/Sunday timestamp to the following Monday."""
    if moment.weekday() >= 5:
        moment += timedelta(days=7 - moment.weekday())
    return moment


def is_working(agent, day, week, rng):
    if day < agent["start_date"]:
        return False
    if agent["agent_id"] == ON_LEAVE and week == 9:
        return False
    return rng.random() > 0.02  # ~2% random sick days


def clockify_row(agent, name, email, start, end, description):
    """One row in the Clockify export format (end can be missing)."""
    return {
        "User": name,
        "Email": email,
        "Start Date": start.strftime("%d/%m/%Y"),
        "Start Time": start.strftime("%H:%M"),
        "End Date": end.strftime("%d/%m/%Y") if end else "",
        "End Time": end.strftime("%H:%M") if end else "",
        "Duration (h)": f"{(end - start).total_seconds() / 3600:.2f}" if end else "",
        "Description": description,
    }


def add_time_entries(rows, agent, day, rng, change_day, stats):
    """Write one working day to the time tracker. Returns (start, end, work hours)."""
    full_time = agent["contracted"] == 40
    planned = datetime.combine(day, SHIFT_START[agent["shift"]])
    length = timedelta(hours=9 if full_time else 6.5)  # includes the break
    start = planned + timedelta(minutes=rng.randint(-10, 5))
    end = planned + length + timedelta(minutes=rng.randint(-10, 20))
    if agent["agent_id"] == STRUGGLING and rng.random() < 0.8:
        end -= timedelta(minutes=rng.randint(120, 200))  # leaves early
    break_len = timedelta(minutes=60 if full_time else 30)
    break_start = start + timedelta(hours=4 if full_time else 3, minutes=rng.randint(-30, 30))

    name = MESSY_NAMES.get(agent["agent_id"], agent["full_name"])
    email = email_at(agent, start, change_day)

    # Shift row: sometimes the timer was never stopped -> no End Time
    if rng.random() < 0.005:
        rows.append(clockify_row(agent, name, email, start, None, "Shift"))
        stats["missing_end_time"] += 1
    else:
        rows.append(clockify_row(agent, name, email, start, end, "Shift"))
    rows.append(clockify_row(agent, name, email, break_start, break_start + break_len, "Break"))

    # Meetings and training happen INSIDE the shift (already counted as shift time)
    if day.weekday() == 0:
        meeting = start + timedelta(hours=1)
        rows.append(clockify_row(agent, name, email, meeting, meeting + timedelta(minutes=30), "Meeting"))
    if rng.random() < 0.03:
        training = start + timedelta(hours=5)
        rows.append(clockify_row(agent, name, email, training, training + timedelta(hours=1), "Training"))

    # Overlap: agent restarted the timer, so the last 45 minutes are logged twice
    if rng.random() < 0.01:
        rows.append(clockify_row(agent, name, email, end - timedelta(minutes=45), end, "Shift"))
        stats["overlapping_entries"] += 1

    work_hours = (end - start - break_len).total_seconds() / 3600
    return start, end, work_hours


def make_tickets(agent, week, shift_start, shift_end, work_hours, rng, export_time):
    """Tickets handled by one agent on one day."""
    # From week 8 the backlog team gets a few more tickets each week and
    # resolves them more and more slowly, so open tickets pile up
    overload = max(0, week - 7) if agent["team"] == BACKLOG_TEAM else 0
    mean = agent["speed"] * work_hours * (1 + 0.04 * overload)
    count = max(0, round(rng.gauss(mean, math.sqrt(mean))))  # random around the mean

    tickets = []
    shift_seconds = (shift_end - shift_start).total_seconds()
    for _ in range(count):
        created = shift_start + timedelta(seconds=rng.uniform(0, shift_seconds))
        channel = rng.choices(["email", "chat", "phone"], weights=[55, 30, 15])[0]
        priority = rng.choices(["low", "normal", "high", "urgent"], weights=[20, 55, 20, 5])[0]

        # Minutes until the first reply: chat/phone are almost instant, email is slower
        typical = {"email": 35, "chat": 3, "phone": 1}[channel]
        typical *= agent["reply_factor"] * (1 + 0.15 * overload)
        first_reply = round(rng.lognormvariate(math.log(typical), 0.7), 1)

        # Hours until solved: most the same day, a few wait days for the customer
        solve_hours = rng.expovariate(1 / (6 * 1.35 ** overload))  # mean 6 h, +35% per overload week
        if rng.random() < 0.03:
            solve_hours += rng.uniform(24, 120)
        solved = skip_weekend(created + timedelta(hours=solve_hours))

        # What the helpdesk shows at export time
        if created + timedelta(minutes=first_reply) > export_time:
            status, first_reply, solved = "new", None, None
        elif solved > export_time:
            status, solved = rng.choice(["open", "pending"]), None
        else:
            status = "solved"

        satisfaction = ""
        if solved and rng.random() < 0.35:  # about 1 in 3 customers rate the ticket
            good_rate = agent["csat_good"] - 0.02 * overload
            satisfaction = "good" if rng.random() < good_rate else "bad"

        tickets.append({
            "agent": agent, "created": created, "solved": solved, "channel": channel,
            "status": status, "priority": priority, "first_reply": first_reply,
            "satisfaction": satisfaction,
        })
    return tickets


def helpdesk_rows(tickets, change_day, rng, stats):
    rows = []
    for t in tickets:
        agent = t["agent"]
        email = email_at(agent, t["created"], change_day)
        if agent["agent_id"] in CAPITALISED_EMAILS:
            email = email.title()  # e.g. Irina.Pavlova@Supportco.Example
        rows.append({
            "ticket_id": t["ticket_id"],
            "created_at": t["created"].strftime("%Y-%m-%d %H:%M:%S"),
            "solved_at": t["solved"].strftime("%Y-%m-%d %H:%M:%S") if t["solved"] else "",
            "assignee_email": email,
            "channel": t["channel"],
            "status": t["status"],
            "priority": t["priority"],
            "first_reply_time_min": "" if t["first_reply"] is None else t["first_reply"],
            "satisfaction": t["satisfaction"],
        })
    # ~1% of tickets appear twice (the export was run over overlapping pages)
    duplicates = rng.sample(rows, k=len(rows) // 100)
    stats["duplicate_tickets"] = len(duplicates)
    rows += [dict(row) for row in duplicates]
    rows.sort(key=lambda r: (r["created_at"], r["ticket_id"]))
    return rows


def mailbox_rows(tickets, change_day, rng, export_time, stats):
    """Email tickets create an inbound message, a reply and sometimes a follow-up."""
    messages = []  # (moment, agent_address, direction, thread_id)
    for t in tickets:
        if t["channel"] != "email":
            continue
        agent, thread = t["agent"], f"T{t['ticket_id']}"
        messages.append((t["created"], email_at(agent, t["created"], change_day), "inbound", thread))
        if t["first_reply"] is not None:
            reply = t["created"] + timedelta(minutes=t["first_reply"])
            messages.append((reply, email_at(agent, reply, change_day), "outbound", thread))
            follow_up = reply + timedelta(hours=rng.uniform(1, 30))
            if rng.random() < 0.5 and follow_up <= export_time:
                messages.append((follow_up, email_at(agent, follow_up, change_day), "outbound", thread))
    messages.sort()

    rows = []
    for n, (moment, address, direction, thread) in enumerate(messages, start=1):
        # Most rows use ISO format; ~10% come from an older export in email style
        if rng.random() < 0.10:
            timestamp = moment.strftime("%a, %d %b %Y %H:%M:%S")
            stats["email_style_timestamps"] += 1
        else:
            timestamp = moment.strftime("%Y-%m-%dT%H:%M:%S")
        rows.append({"message_id": f"msg-{n:07d}", "timestamp": timestamp,
                     "agent_address": address, "direction": direction, "thread_id": thread})
    return rows


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def generate(end_date, out_dir=RAW_DIR, seed=SEED):
    """Create all four exports. Returns a dict with counts of injected issues."""
    rng = random.Random(seed)  # same seed -> same data every time
    first_monday = end_date - timedelta(days=end_date.weekday(), weeks=N_WEEKS - 1)
    change_day = first_monday + timedelta(weeks=6)  # Monday of week 7
    export_time = datetime.combine(end_date, time(23, 59))
    agents = make_agents(rng, first_monday)
    stats = {"missing_end_time": 0, "overlapping_entries": 0, "email_style_timestamps": 0}

    time_rows, tickets = [], []
    for day in workdays(first_monday, end_date):
        week = (day - first_monday).days // 7 + 1
        for agent in agents:
            if not is_working(agent, day, week, rng):
                continue
            start, end, hours = add_time_entries(time_rows, agent, day, rng, change_day, stats)
            tickets += make_tickets(agent, week, start, end, hours, rng, export_time)

    tickets.sort(key=lambda t: t["created"])
    for n, t in enumerate(tickets):
        t["ticket_id"] = 100001 + n

    hr_rows = [{
        "agent_id": a["agent_id"], "full_name": a["full_name"], "work_email": a["work_email"],
        "team": a["team"], "start_date": a["start_date"].isoformat(),
        "contracted_hours_per_week": a["contracted"],
    } for a in agents]

    write_csv(out_dir / "agents.csv", hr_rows)
    write_csv(out_dir / "clockify_time_entries.csv", time_rows)
    write_csv(out_dir / "helpdesk_tickets.csv", helpdesk_rows(tickets, change_day, rng, stats))
    write_csv(out_dir / "mailbox_log.csv", mailbox_rows(tickets, change_day, rng, export_time, stats))
    return stats


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic support exports.")
    parser.add_argument("--end-date", help="last day of data, YYYY-MM-DD (default: yesterday)")
    parser.add_argument("--out-dir", default=str(RAW_DIR))
    args = parser.parse_args()

    end = date.fromisoformat(args.end_date) if args.end_date else date.today() - timedelta(days=1)
    stats = generate(end, Path(args.out_dir))
    print(f"Raw exports written to {args.out_dir} (data ends {end})")
    for path in sorted(Path(args.out_dir).glob("*.csv")):
        with open(path, encoding="utf-8") as f:
            rows = sum(1 for _ in f) - 1  # minus the header line
        print(f"  {path.name:28} {rows:>7,} rows")
    print("Injected issues:", ", ".join(f"{k}={v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()
