"""Rule-based, plain-English summary for management (no AI, just if-rules).

Each rule returns a list of (score, sentence). A higher score = more important.
build_insights() collects all of them, sorts by score and keeps the top 5.
"""
from src.metrics import previous_period

SLA_TARGET = 0.90          # 90% of first replies within 60 minutes
MIN_UTILISATION = 0.80     # flag agents below 80% of contracted hours
BACKLOG_ALERT = 0.15       # flag backlog changes of 15% or more


def pct(value):
    return f"{value:.0%}"


def backlog_rule(team_now, team_prev, label):
    """Teams whose open backlog changed a lot vs the previous period."""
    out = []
    for team, row in team_now.iterrows():
        if team not in team_prev.index:
            continue
        before, after = team_prev.loc[team, "backlog_end"], row["backlog_end"]
        if before < 10 or abs(after - before) < 10:
            continue  # ignore tiny numbers: 2 -> 4 tickets is +100% but not news
        change = (after - before) / before
        if abs(change) >= BACKLOG_ALERT:
            verb = "grew" if change > 0 else "fell"
            score = 60 + abs(change) * 100 if change > 0 else 25  # growth is more urgent
            out.append((score, f"{team} team backlog {verb} {abs(change):.0%} {label} "
                               f"({before:.0f} -> {after:.0f} open tickets)"))
    return out


def low_hours_rule(agents_now):
    """Agents who worked less than 80% of their contracted hours."""
    low = agents_now[agents_now["utilisation"] < MIN_UTILISATION].sort_values("utilisation")
    if low.empty:
        return []
    names = []
    for _, row in low.head(4).iterrows():
        note = " - no time logged, check leave" if row["working_hours"] == 0 else ""
        # One decimal (79.8%) so a value just below 80% never prints as "80%"
        names.append(f"{row['name']} {row['utilisation']:.1%}{note}")
    more = f" and {len(low) - 4} more" if len(low) > 4 else ""
    word = "agent" if len(low) == 1 else "agents"
    return [(55 + len(low), f"{len(low)} {word} below {pct(MIN_UTILISATION)} of contracted hours: "
                            f"{', '.join(names)}{more}")]


def sla_rule(team_now, team_prev, label):
    """The team with the lowest SLA, if it is below target."""
    worst_team = team_now["sla_pct"].idxmin()
    sla = team_now.loc[worst_team, "sla_pct"]
    if sla >= SLA_TARGET:
        return []
    text = f"{worst_team} team SLA at {pct(sla)} (target {pct(SLA_TARGET)})"
    if worst_team in team_prev.index:
        points = (sla - team_prev.loc[worst_team, "sla_pct"]) * 100
        text += f", {points:+.0f} pp {label}"
    return [(40 + (SLA_TARGET - sla) * 100, text)]


def productivity_rules(agents_now):
    """Best agent, and anyone far below their team's median tickets per hour."""
    # Only agents who worked at least half their hours, so a short week does not distort it
    worked = agents_now[agents_now["utilisation"] >= 0.5].copy()
    if worked.empty:
        return []
    worked["team_median"] = worked.groupby("team")["tickets_per_hour"].transform("median")
    out = []
    best = worked.loc[worked["tickets_per_hour"].idxmax()]
    out.append((30, f"Best tickets/hour: {best['name']} ({best['team']}) {best['tickets_per_hour']:.2f} "
                    f"vs team median {best['team_median']:.2f}"))
    worst = worked.loc[worked["tickets_per_hour"].idxmin()]
    gap = 1 - worst["tickets_per_hour"] / worst["team_median"]
    if gap >= 0.25:
        out.append((45 + gap * 20, f"Lowest tickets/hour: {worst['name']} ({worst['team']}) "
                                   f"{worst['tickets_per_hour']:.2f}, {gap:.0%} below the team median"))
    return out


def csat_rule(team_now, team_prev, label):
    """Teams whose customer satisfaction dropped by 5 points or more."""
    out = []
    for team, row in team_now.iterrows():
        if team in team_prev.index:
            points = (row["csat_pct"] - team_prev.loc[team, "csat_pct"]) * 100
            if points <= -5:
                out.append((35 - points, f"{team} team CSAT fell to {pct(row['csat_pct'])} ({points:+.0f} pp {label})"))
    return out


def volume_rule(team_now, team_prev, label):
    """Always-true context line: total tickets and hours."""
    solved, hours = team_now["tickets_solved"].sum(), team_now["working_hours"].sum()
    text = f"Team solved {solved:,.0f} tickets in {hours:,.0f} working hours"
    previous = team_prev["tickets_solved"].sum()
    if previous:
        text += f" ({(solved - previous) / previous:+.0%} tickets {label})"
    return [(20, text)]


def build_insights(agent_table, team_table, period, freq, max_bullets=5):
    """Return up to `max_bullets` sentences, most important first."""
    label = "week over week" if freq == "week" else "month over month"
    prev = previous_period(period, freq)
    team_now = team_table[team_table["period"] == period].set_index("team")
    team_prev = team_table[team_table["period"] == prev].set_index("team")
    agents_now = agent_table[agent_table["period"] == period]
    if team_now.empty:
        return ["No data for this period."]

    candidates = (backlog_rule(team_now, team_prev, label) + low_hours_rule(agents_now)
                  + sla_rule(team_now, team_prev, label) + productivity_rules(agents_now)
                  + csat_rule(team_now, team_prev, label) + volume_rule(team_now, team_prev, label))
    candidates.sort(key=lambda item: item[0], reverse=True)  # most important first
    return [text for _, text in candidates[:max_bullets]]
