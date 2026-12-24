"""Calendar-period statistics, independent of the Qt presentation."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from calendar import monthrange
from datetime import date, timedelta

from config.formats import book_format

DAY = timedelta(days=1)


def period_bounds(mode, today, *, year=None, custom=None, earliest=None):
    if mode == "today":
        return today, today
    if mode == "week":
        return today - today.weekday() * DAY, today
    if mode == "month":
        return today.replace(day=1), today
    if mode == "year":
        year = min(year or today.year, today.year)
        return date(year, 1, 1), min(today, date(year, 12, 31))
    if mode == "custom":
        a, b = sorted(custom)
        return min(a, today), min(b, today)
    return min(earliest or today, today), today


def previous_bounds(mode, start, end):
    if mode == "all":
        return None
    if mode in ("year", "month"):
        last = start - DAY
        first = last.replace(day=1, month=1 if mode == "year" else last.month)
        month = end.month if mode == "year" else last.month
        limit = monthrange(first.year, month)[1]
        return first, date(first.year, month, min(end.day, limit))
    length = 7 if mode == "week" else (end - start).days + 1
    return start - length * DAY, end - length * DAY


@dataclass
class Day:
    seconds: int = 0
    audio: int = 0
    pages: int = 0
    finished: int = 0
    manual: int = 0
    legacy: int = 0
    legacy_seconds: int = 0
    titles: set = field(default_factory=set)
    completions: set = field(default_factory=set)
    formats: Counter = field(default_factory=Counter)
    book_times: Counter = field(default_factory=Counter)

    @property
    def active(self):
        return bool(self.seconds or self.pages or self.audio)


class ReadingReport:
    def __init__(self, books, logs, today):
        self.today = today
        self.books = {b["ref"]: b for b in books}
        self.days = defaultdict(Day)
        for book in books:
            finished = book.get("finished")
            if finished and finished <= today and book["status"] == "completed":
                day = self.days[finished]
                day.finished += 1
                day.completions.add(book["ref"])
        for entry in logs:
            try:
                when = date.fromisoformat(entry["date"])
                pages = max(0, int(entry.get("pages", 0)))
                seconds = max(0, int(entry.get("seconds", 0)))
            except (KeyError, TypeError, ValueError):
                continue
            if when > today or not (pages or seconds):
                continue
            day = self.days[when]
            ref = entry.get("book_ref", "")
            source = entry.get("source")
            if source == "manual" or entry.get("book_type") == "physical":
                day.titles.add(ref)
                day.manual += pages
                continue
            if source not in ("reading", "listening"):
                # Before source tracking, manual progress and timed views could
                # share a row. Do not present those pages as measured reading.
                day.titles.add(ref)
                day.legacy += pages
                day.legacy_seconds += seconds
                continue
            day.titles.add(ref)
            if source == "listening":
                day.audio += seconds
            else:
                day.seconds += seconds
                day.pages += pages
                day.formats[book_format(ref)] += seconds
                if seconds:
                    day.book_times[ref] += seconds
        self.earliest = min(self.days, default=today)

    def summarize(self, start, end):
        total = Day()
        active = []
        authors = Counter()
        for when, day in self.days.items():
            if not start <= when <= end:
                continue
            if day.active:
                active.append(when)
            for key in ("seconds", "pages", "audio", "finished", "manual", "legacy", "legacy_seconds"):
                setattr(total, key, getattr(total, key) + getattr(day, key))
            total.formats.update(day.formats)
            total.book_times.update(day.book_times)
            total.completions.update(day.completions)
        for ref, seconds in total.book_times.items():
            author = self.books.get(ref, {}).get("author")
            if author:
                authors[author] += seconds
        best = streak = 0
        last = None
        for when in sorted(active):
            streak = streak + 1 if last and when == last + DAY else 1
            best = max(streak, best)
            last = when
        if not last or (last < end and not (end == self.today and last == end - DAY)):
            streak = 0
        return total, len(active), streak, best, authors

    def series(self, start, end, metric):
        length = (end - start).days + 1
        unit = "day" if length <= 31 else "week" if length <= 120 else "month" if length <= 730 else "year"
        result = []
        cursor = start
        while cursor <= end:
            if unit == "day":
                until = cursor
            elif unit == "week":
                until = cursor + (6 - cursor.weekday()) * DAY
            elif unit == "month":
                until = cursor.replace(day=monthrange(cursor.year, cursor.month)[1])
            else:
                until = cursor.replace(month=12, day=31)
            result.append([cursor, min(end, until), 0])
            cursor = until + DAY
        for when, day in self.days.items():
            if start <= when <= end:
                for bucket in result:
                    if bucket[0] <= when <= bucket[1]:
                        bucket[2] += getattr(day, metric)
                        break
        return unit, result
