"""Read the closing date and the employer out of posts written as free text."""

import re
import sqlite3
from datetime import date, timedelta
from html import unescape
from pathlib import Path

from .rescore import FEED_MAX_AGES, parse_date

DB_PATH = Path("data/agent.db")

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
    r"|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?\b"
YEAR = r"(?:,?\s+(?P<year>20\d\d)\b)?"
DATES = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\b{DAY}\s+(?:of\s+)?{MONTH}{YEAR}",
        rf"\b{MONTH}\s+{DAY}{YEAR}",
        r"\b(?P<year>20\d\d)-(?P<month>\d\d)-(?P<day>\d\d)\b",
    )
]
CLOSING = re.compile(
    r"\bdeadlines?\b|\bclosing date\b|\bapply (?:by|before)\b|\bdue\b(?! to\b)"
    r"|\bapplications? closes?\b",
    re.IGNORECASE,
)
STAYS_OPEN = re.compile(
    r"\buntil\b[^.]{0,40}\bfilled\b|\brolling (?:basis|deadline|applications?)\b", re.IGNORECASE
)
SENTENCE_END = re.compile(r"[.!?)]\s")
WINDOW = 160

NAME = r"[A-Z][\w'’-]+"
AT = r"(?:\bat|@) (?:the )?"
UNIVERSITY = rf"((?:{NAME} )?University of {NAME}(?: {NAME})?|{NAME}(?: {NAME})? University\b)"
# Without "at", a comma or the start of the title, "Join Aarhus University" would match.
TITLE_UNIVERSITY = re.compile(rf"(?:^|, (?:the )?|{AT}){UNIVERSITY}")
AT_UNIVERSITY = re.compile(AT + UNIVERSITY)
AT_PLACE = re.compile(rf"{AT}({NAME}(?: {NAME}){{0,2}})")


def plain(text):
    return unescape(re.sub(r"<[^>]+>", " ", text or ""))


def dates_in(text, posted):
    """Return (position, date) for every date, in order. A missing year is the next one."""
    found = []
    for pattern in DATES:
        for match in pattern.finditer(text):
            month = match["month"].lower()
            number = int(month) if month.isdigit() else MONTHS.index(month[:3]) + 1
            years = [int(match["year"])] if match["year"] else [posted.year, posted.year + 1]
            for year in years:
                try:
                    day = date(year, number, int(match["day"]))
                except ValueError:
                    continue
                if match["year"] or day >= posted:
                    found.append((match.end(), day))
                    break
    return sorted(found)


def find_deadline(title, description, posted):
    """Return the last day to apply, or None when the post is not clear about it."""
    text = f"{plain(title)}\n\n{plain(description)}"
    if STAYS_OPEN.search(text):
        return None
    deadlines = []
    for closing in CLOSING.finditer(text):
        rest = text[closing.end():closing.end() + WINDOW].split("\n\n")[0]
        end = SENTENCE_END.search(rest)
        rest = rest[:end.start()] if end else rest
        dates = dates_in(rest, posted)
        if not dates:
            continue
        position, first = dates[0]
        same_line = rest[:position] + rest[position:].split("\n")[0]
        if any(other != first for _, other in dates_in(same_line, posted)):
            return None  # Several rounds or positions: a guess could hide an open one.
        if posted <= first <= posted + timedelta(days=365):
            deadlines.append(first)
    return max(deadlines, default=None)


def find_employer(title, description):
    """Return the university or lab a mailing-list post names, or None."""
    title = plain(title).strip()
    start = " ".join(plain(description)[:600].split())
    match = (
        TITLE_UNIVERSITY.search(title) or AT_PLACE.search(title) or AT_UNIVERSITY.search(start)
    )
    return match[1] if match else None


def fill_missing(connection):
    """Store closing dates and employers that stored posts state only in their text."""
    sources = tuple(FEED_MAX_AGES)
    rows = connection.execute(
        f"""
        SELECT id, title, description, posted_date, source, company, deadline
        FROM seen_items
        WHERE source IN ({", ".join("?" * len(sources))})
          AND COALESCE(type, '') != 'event'
        """,
        sources,
    ).fetchall()
    filled = 0
    for job_id, title, description, posted_date, source, company, deadline in rows:
        posted = parse_date(posted_date)
        new_deadline = deadline
        if not deadline and posted:
            found = find_deadline(title, description, posted.date())
            new_deadline = found.isoformat() if found else None
        new_company = company
        if not company and source == "TYPES/announce":
            new_company = find_employer(title, description)
        if (new_deadline, new_company) != (deadline, company):
            connection.execute(
                "UPDATE seen_items SET deadline = ?, company = ? WHERE id = ?",
                (new_deadline, new_company, job_id),
            )
            filled += 1
    connection.commit()
    return filled


def main():
    connection = sqlite3.connect(DB_PATH)
    try:
        print(f"Posts with new details: {fill_missing(connection)}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
