import os
from collections import Counter
from datetime import date

from PySide6.QtCore import QDate, QSignalBlocker, Qt, Signal, QRectF
from PySide6.QtGui import QPainter, QPen, QColor, QFont, QCursor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QGridLayout, QDialog, QSpinBox, QProgressBar, QDateEdit, QTextBrowser,
)

from services.reading_stats import ReadingReport, period_bounds, previous_bounds
from ui.stats_charts import ActivityChart, ReadingCalendar, duration, span
from ui.theme import font_family, ink, set_style, set_icon_label
from config.formats import book_format
from config.i18n import t
from ui.components import load_svg_icon, ModernComboBox, SegmentedControl
from ui.book_card import BookCard


class YearlyGoalDialog(QDialog):
    """Edit the annual reading goal."""

    def __init__(self, current_goal, daily, year, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("ins.edit_goals"))
        self.setFixedWidth(380)
        self.setObjectName("StyledDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        ico = QLabel()
        ico.setFixedSize(30, 30)
        ico.setAlignment(Qt.AlignCenter)
        set_style(ico,
            "background-color: rgba(59, 130, 246, 0.14); "
            "border: 1px solid rgba(59, 130, 246, 0.25); border-radius: 8px;"
        )
        set_icon_label(ico, load_svg_icon("bar-chart", "#60A5FA", 15), 15)

        lbl_title = QLabel(f"{year} · {t('ins.goals')}")
        set_style(lbl_title, "font-size: 16px; font-weight: 700; color: #FAFAFA;")
        hdr_row.addWidget(ico)
        hdr_row.addWidget(lbl_title)
        hdr_row.addStretch()
        layout.addLayout(hdr_row)

        lbl_desc = QLabel(t("stats.goal.dialog_desc"))
        lbl_desc.setWordWrap(True)
        set_style(lbl_desc, "font-size: 12.5px; color: #94A3B8;")
        layout.addWidget(lbl_desc)

        self.spn_goal = QSpinBox()
        self.spn_goal.setRange(1, 1000)
        self.spn_goal.setValue(max(1, int(current_goal or 24)))
        self.spn_goal.setAlignment(Qt.AlignCenter)
        set_style(self.spn_goal, """
            QSpinBox {
                background-color: #090A0F;
                color: #F8FAFC;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 16px;
                font-weight: 700;
            }
            QSpinBox:focus {
                border: 1px solid #3B82F6;
            }
        """)
        layout.addWidget(self.spn_goal)
        layout.addWidget(QLabel(t("ins.daily_goal")))
        self.daily = QSpinBox()
        self.daily.setRange(1, 1440)
        self.daily.setValue(daily)
        layout.addWidget(self.daily)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        btn_cancel = QPushButton(t("dialog.cancel"))
        btn_cancel.setObjectName("GhostBtn")
        btn_cancel.setCursor(QCursor(Qt.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton(t("dialog.save"))
        btn_save.setObjectName("PrimaryBtn")
        btn_save.setCursor(QCursor(Qt.PointingHandCursor))
        btn_save.clicked.connect(self.accept)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addSpacing(2)
        layout.addLayout(btn_row)

    @property
    def goal_value(self) -> int:
        return int(self.spn_goal.value())


class _KpiCard(QFrame):
    """One metric for the selected period."""

    def __init__(self, icon_name: str, accent_hex: str, parent=None):
        super().__init__(parent)
        self.setObjectName("SettingsCard")
        self.setMinimumHeight(108)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.lbl_title = QLabel("")
        self.lbl_title.setWordWrap(True)
        set_style(self.lbl_title,
            "color: #94A3B8; font-size: 11px; font-weight: 700; letter-spacing: 0.7px;"
        )

        ico_box = QLabel()
        ico_box.setFixedSize(28, 28)
        ico_box.setAlignment(Qt.AlignCenter)
        c = QColor(accent_hex)
        set_style(ico_box,
            f"background-color: rgba({c.red()}, {c.green()}, {c.blue()}, 0.14); "
            f"border: 1px solid rgba({c.red()}, {c.green()}, {c.blue()}, 0.28); "
            f"border-radius: 7px;"
        )
        set_icon_label(ico_box, load_svg_icon(icon_name, accent_hex, 14), 14)

        top_row.addWidget(self.lbl_title)
        top_row.addStretch()
        top_row.addWidget(ico_box)

        self.lbl_value = QLabel("0")
        set_style(self.lbl_value,
            "color: #F8FAFC; font-size: 26px; font-weight: 700; letter-spacing: -0.5px;"
        )

        self.lbl_sub = QLabel("")
        self.lbl_sub.setWordWrap(True)
        set_style(self.lbl_sub, "color: #64748B; font-size: 11.5px; font-weight: 500;")

        layout.addLayout(top_row)
        layout.addWidget(self.lbl_value)
        layout.addWidget(self.lbl_sub)

    def set_content(self, title: str, value: str, subtitle: str):
        self.lbl_title.setText(title)
        self.lbl_value.setText(value)
        self.lbl_sub.setText(subtitle)


class DonutChartWidget(QWidget):
    """Donut chart with a text legend."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(175)
        self._slices = []  # [(label, count, color_hex), ...]
        self._center_label = ""

    def set_slices(self, slices: list, center_label: str):
        self._slices = list(slices)
        self._center_label = center_label
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        ring_size = min(132.0, h - 24.0)
        rx = 16.0
        ry = (h - ring_size) / 2.0
        ring_rect = QRectF(rx, ry, ring_size, ring_size)
        thickness = 15.0

        total = sum(max(0, int(s[1])) for s in self._slices)

        # Background ring
        painter.setPen(QPen(QColor(255, 255, 255, 16), thickness, Qt.SolidLine, Qt.FlatCap))
        painter.drawEllipse(ring_rect)

        if total > 0:
            cur_angle_16 = 90 * 16
            non_zero = [s for s in self._slices if s[1] > 0]
            gap_16 = 3 * 16 if len(non_zero) > 1 else 0

            for _, val, col_hex in non_zero:
                span_16 = int(round((val / float(total)) * 360 * 16))
                draw_span = max(16, span_16 - gap_16)
                pen = QPen(QColor(col_hex), thickness, Qt.SolidLine, Qt.FlatCap)
                painter.setPen(pen)
                painter.drawArc(ring_rect, cur_angle_16, -draw_span)
                cur_angle_16 -= span_16

        # Total at the center of the ring
        painter.setPen(ink("#F8FAFC"))
        f_num = QFont(font_family(), 17, QFont.Bold)
        painter.setFont(f_num)
        painter.drawText(
            QRectF(rx, ring_rect.center().y() - 20, ring_size, 24),
            Qt.AlignCenter,
            str(total),
        )

        painter.setPen(ink("#64748B"))
        f_lbl = QFont(font_family(), 8, QFont.DemiBold)
        painter.setFont(f_lbl)
        painter.drawText(
            QRectF(rx, ring_rect.center().y() + 4, ring_size, 16),
            Qt.AlignCenter,
            self._center_label,
        )

        # Chart legend
        leg_x = rx + ring_size + 26.0
        leg_w = max(80.0, w - leg_x - 8.0)
        row_h = 28.0
        start_y = max(12.0, (h - len(self._slices) * row_h) / 2.0)

        for idx, (label, val, col_hex) in enumerate(self._slices):
            y = start_y + idx * row_h
            pct = int(round((val / float(total)) * 100)) if total > 0 else 0

            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(col_hex))
            painter.drawRoundedRect(QRectF(leg_x, y + 6, 10, 10), 3.0, 3.0)

            painter.setPen(ink("#CBD5E1"))
            f_item = QFont(font_family(), 9, QFont.Medium)
            painter.setFont(f_item)
            painter.drawText(
                QRectF(leg_x + 18, y, leg_w - 80, 22),
                Qt.AlignLeft | Qt.AlignVCenter,
                label,
            )

            painter.setPen(ink("#F8FAFC"))
            f_val = QFont(font_family(), 9, QFont.Bold)
            painter.setFont(f_val)
            painter.drawText(
                QRectF(leg_x + leg_w - 76, y, 76, 22),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{val}  (%{pct})",
            )

        painter.end()


class StatsView(QWidget):
    back_to_library = Signal()
    open_archive_requested = Signal()
    PERIODS = ("today", "week", "month", "year", "all", "custom")

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._compact = None
        self.mode = "year"
        self.measure = "seconds"
        self._build_ui()
        self.retranslate_ui()

    def _card(self, title):
        card = QFrame()
        card.setObjectName("SettingsCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(18, 15, 18, 16)
        box.setSpacing(10)
        heading = QLabel()
        heading.setObjectName("SettingsSectionTitle")
        heading.setWordWrap(True)
        self.headings[title] = heading
        box.addWidget(heading)
        return card, box

    @staticmethod
    def _text(box, muted=False):
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        if muted:
            label.setObjectName("PageDescription")
        box.addWidget(label)
        return label

    @staticmethod
    def _progress(box):
        bar = QProgressBar()
        bar.setFixedHeight(8)
        bar.setTextVisible(False)
        box.addWidget(bar)
        return bar

    def _build_ui(self):
        self.headings = {}
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 22, 30, 32)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignTop)
        scroll.setWidget(content)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

        header = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("EditorialTitle")
        header.addWidget(self.title, 1)
        self.btn_goal = QPushButton()
        self.btn_goal.setObjectName("PrimaryBtn")
        self.btn_goal.setIcon(load_svg_icon("sliders", "#FFFFFF"))
        self.btn_goal.clicked.connect(self._edit_goals)
        header.addWidget(self.btn_goal)
        layout.addLayout(header)

        filters = QHBoxLayout()
        self.period = SegmentedControl([(mode, "") for mode in self.PERIODS])
        self.period.set_value(self.mode)
        self.period.changed.connect(self._set_period)
        filters.addWidget(self.period)
        self.cmb_year = ModernComboBox()
        self.cmb_year.currentIndexChanged.connect(self.refresh_stats)
        filters.addWidget(self.cmb_year)
        filters.addStretch()
        layout.addLayout(filters)
        self.date_row = QWidget()
        dates = QHBoxLayout(self.date_row)
        dates.setContentsMargins(0, 0, 0, 0)
        self.start_date = QDateEdit(QDate.currentDate().addDays(-29))
        self.end_date = QDateEdit(QDate.currentDate())
        for edit in (self.start_date, self.end_date):
            edit.setMinimumWidth(142)
            edit.setMinimumHeight(34)
            edit.setCalendarPopup(True)
            edit.setDisplayFormat("dd.MM.yyyy")
            edit.setMaximumDate(QDate.currentDate())
            edit.setKeyboardTracking(False)
            edit.dateChanged.connect(self.refresh_stats)
            dates.addWidget(edit)
        dates.addStretch()
        layout.addWidget(self.date_row)
        self.range_label = self._text(layout, True)
        self.kpi_grid = QGridLayout()
        self.kpi_grid.setSpacing(12)
        self.kpi_cards = (
            _KpiCard("clock", "#60A5FA"), _KpiCard("book-open", "#10B981"),
            _KpiCard("check-circle", "#A78BFA"), _KpiCard("bar-chart", "#F59E0B"),
        )
        layout.addLayout(self.kpi_grid)

        self.charts = QHBoxLayout()
        self.charts.setSpacing(14)
        chart, chart_box = self._card("activity")
        self.metrics = SegmentedControl([("seconds", ""), ("pages", ""), ("finished", "")])
        self.metrics.set_value(self.measure)
        self.metrics.changed.connect(self._change_metric)
        chart_box.addWidget(self.metrics, 0, Qt.AlignLeft)
        self.chart = ActivityChart()
        chart_box.addWidget(self.chart, 1)
        self.charts.addWidget(chart, 5)

        goal, box = self._card("goals")
        self.goal_label = self._text(box)
        self.goal_progress = self._progress(box)
        self.pace_label = self._text(box, True)
        box.addSpacing(8)
        self.daily_label = self._text(box)
        self.daily_progress = self._progress(box)
        self.daily_note = self._text(box, True)
        box.addStretch()
        self.charts.addWidget(goal, 3)
        layout.addLayout(self.charts)

        heat, box = self._card("calendar")
        self.calendar_year = ModernComboBox()
        self.calendar_year.currentIndexChanged.connect(self._update_calendar)
        box.addWidget(self.calendar_year, 0, Qt.AlignLeft)
        self.calendar = ReadingCalendar()
        self.calendar.selected.connect(self._show_day)
        box.addWidget(self.calendar)
        self.calendar_hint = self._text(box, True)
        layout.addWidget(heat)

        self.details = QHBoxLayout()
        self.details.setSpacing(14)
        habits, hb = self._card("habits")
        self.habits = self._text(hb)
        self.sources = self._text(hb, True)
        hb.addStretch()
        ranks, rb = self._card("leaders")
        self.leaders = self._text(rb)
        rb.addStretch()
        self.details.addWidget(habits, 1)
        self.details.addWidget(ranks, 1)
        layout.addLayout(self.details)
        formats, fb = self._card("formats")
        self.format_details = self._text(fb)
        layout.addWidget(formats)

        self.archive_title = QLabel()
        self.archive_title.setObjectName("SettingsSectionTitle")
        layout.addWidget(self.archive_title)
        self.breakdown = QHBoxLayout()
        self.breakdown.setSpacing(14)
        for name in ("format", "status"):
            card, box = self._card(name)
            chart = DonutChartWidget()
            setattr(self, "donut_" + name, chart)
            box.addWidget(chart)
            self.breakdown.addWidget(card, 1)
        layout.addLayout(self.breakdown)
        lists, box = self._card("lists")
        self.lists_container = QVBoxLayout()
        box.addLayout(self.lists_container)
        layout.addWidget(lists)
        self._reflow()

    def _reflow(self):
        compact = self.width() < 1030
        if compact == self._compact:
            return
        self._compact = compact
        columns = 2 if compact else 4
        for i, card in enumerate(self.kpi_cards):
            self.kpi_grid.removeWidget(card)
            self.kpi_grid.addWidget(card, *divmod(i, columns))
        for box in (self.charts, self.details, self.breakdown):
            box.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def _set_period(self, mode):
        self.mode = mode
        self.refresh_stats()

    def _change_metric(self, metric):
        self.measure = metric
        self.chart.populate(self.report.series(self.start, self.end, metric), metric)

    def _years(self, combo, first, last):
        preferred = combo.currentData()
        with QSignalBlocker(combo):
            combo.clear()
            for year in range(last, first - 1, -1):
                combo.addItem(str(year), year)
            combo.setCurrentIndex(max(0, combo.findData(preferred)))

    def refresh_stats(self):
        today = date.today()
        books = self._collect_unified_books()
        for book in books:
            raw = book["finished_date"]
            try:
                book["finished"] = date.fromisoformat(raw)
            except ValueError:
                book["finished"] = self.settings.parse_display_date(raw)
        self.report = ReadingReport(books, self.settings.get("reading_logs", []), today)
        self._years(self.cmb_year, min(today.year, self.report.earliest.year), today.year)
        self.cmb_year.setVisible(self.mode == "year")
        self.date_row.setVisible(self.mode == "custom")
        self.start, self.end = period_bounds(
            self.mode, today, year=self.cmb_year.currentData(), earliest=self.report.earliest,
            custom=(self.start_date.date().toPython(), self.end_date.date().toPython()),
        )
        self.range_label.setText(span(self.start, self.end))
        total, active, streak, best, authors = self.report.summarize(self.start, self.end)
        previous = previous_bounds(self.mode, self.start, self.end)
        prior = self.report.summarize(*previous)[0] if previous else None

        def comparison(field):
            if prior is None:
                return t("stats.all_time")
            delta = getattr(total, field) - getattr(prior, field)
            amount = duration(abs(delta)) if field == "seconds" else str(abs(delta))
            sign = "+" if delta > 0 else "−" if delta < 0 else ""
            return t("ins.compare", value=sign + amount)

        for card, key, value in zip(self.kpi_cards, ("seconds", "pages", "finished"),
                                    (duration(total.seconds), str(total.pages), str(total.finished))):
            card.set_content(t("ins." + key), value, comparison(key))
            card.setToolTip(span(*previous) if previous else "")
        self.kpi_cards[3].set_content(t("ins.streak"), t("stats.kpi.streak_val", days=streak),
            t("stats.kpi.streak_sub", best=best, active_days=active))
        self._change_metric(self.measure)
        self._update_targets()
        self._years(self.calendar_year, self.start.year, self.end.year)
        self.calendar_year.setVisible(self.start.year != self.end.year)
        self._update_calendar()

        length = (self.end - self.start).days + 1
        self.habits.setText(t("ins.averages", active=active, days=length, audio=duration(total.audio),
                              time=duration(total.seconds // length), pages=round(total.pages / max(1, active), 1)))
        notes = [t("ins.manual", count=total.manual)]
        if total.legacy or total.legacy_seconds:
            self.range_label.setText(span(self.start, self.end) + "   ·   " + t("ins.legacy", count=total.legacy, time=duration(total.legacy_seconds)))
        self.sources.setText("\n".join(notes))

        def rank(counter):
            return "\n".join(f"{n}. {name}  ·  {duration(seconds)}"
                             for n, (name, seconds) in enumerate(counter.most_common(3), 1)) or "—"

        titles = Counter()
        for ref, seconds in total.book_times.items():
            titles[f"{self._title(ref)} ({book_format(ref).upper()})"] += seconds
        self.leaders.setText(t("ins.books") + "\n" + rank(titles) + "\n\n" +
                             t("ins.authors") + "\n" + rank(authors))
        self._update_archive(books, total)

    def _update_targets(self):
        year = self.end.year
        start, end = date(year, 1, 1), date(year, 12, 31)
        cutoff = min(end, self.report.today)
        done = self.report.summarize(start, cutoff)[0].finished
        goal = max(1, self.settings.get("yearly_goals", {}).get(str(year), self.settings.get("yearly_goal", 24)))
        self.goal_label.setText(t("ins.annual", year=year, done=done, goal=goal, pct=round(100 * done / goal)))
        self.goal_progress.setValue(min(100, round(100 * done / goal)))
        remaining = goal - done
        if remaining <= 0:
            pace = t("stats.goal.completed_msg", done=done, year=year)
        elif end < self.report.today:
            pace = t("ins.past", remaining=remaining)
        else:
            days_left = (end - cutoff).days + 1
            expected = goal * (cutoff - start).days // ((end - start).days + 1)
            pace = t("ins.pace", remaining=remaining, weekly=round(7 * remaining / days_left, 1),
                     status=t("ins.ahead" if done >= expected else "ins.behind"))
        self.pace_label.setText(pace)
        day = self.report.days.get(self.end)
        seconds = day.seconds if day else 0
        minutes = self.settings.get("daily_minutes_goal", 30)
        self.daily_label.setText(t("ins.daily", day=span(self.end, self.end), time=duration(seconds), goal=minutes))
        self.daily_progress.setValue(min(100, int(100 * seconds / (minutes * 60))))
        self.daily_note.setText(t("ins.daily_note"))

    def _edit_goals(self):
        year = self.end.year
        goals = dict(self.settings.get("yearly_goals", {}))
        goal = goals.get(str(year), self.settings.get("yearly_goal", 24))
        dlg = YearlyGoalDialog(goal, self.settings.get("daily_minutes_goal", 30), year, self)
        if dlg.exec():
            goals[str(year)] = dlg.goal_value
            self.settings.set("yearly_goals", goals, autosave=False)
            self.settings.set("daily_minutes_goal", dlg.daily.value())
            self._update_targets()

    def _update_calendar(self):
        year = self.calendar_year.currentData() or self.end.year
        self.calendar.populate(self.report, max(self.start, date(year, 1, 1)), min(self.end, date(year, 12, 31)))

    def _title(self, ref):
        return self.report.books.get(ref, {}).get("title") or os.path.basename(ref) or "—"

    def _show_day(self, day):
        record = self.report.days.get(day)
        lines = []
        if record:
            lines.append(t("ins.day_detail", time=duration(record.seconds), pages=record.pages,
                           audio=duration(record.audio), books=record.finished))
            for ref in sorted(record.titles | record.completions, key=self._title):
                lines.append(("✓ " if ref in record.completions else "• ") + self._title(ref))
            if record.manual:
                lines.append(t("ins.manual", count=record.manual))
            if record.legacy or record.legacy_seconds:
                lines.append(t("ins.legacy", count=record.legacy, time=duration(record.legacy_seconds)))
        dlg = QDialog(self)
        dlg.setWindowTitle(span(day, day))
        box = QVBoxLayout(dlg)
        details = QTextBrowser()
        details.setPlainText("\n\n".join(lines) if lines else t("ins.empty"))
        box.addWidget(details)
        close = QPushButton(t("appearance.close"))
        close.clicked.connect(dlg.accept)
        box.addWidget(close, 0, Qt.AlignRight)
        dlg.resize(430, 300)
        dlg.exec()
        dlg.deleteLater()

    def _update_archive(self, books, total):
        slices, lines = [], []
        for fmt, label, color in (("pdf", "PDF", "#E05260"), ("epub", "EPUB", "#10B981"),
                                  ("physical", t("stats.format.physical"), "#F59E0B")):
            group = [b for b in books if b["format"] == fmt]
            slices.append((label, len(group), color))
            done = sum(b["ref"] in total.completions for b in group)
            value = duration(total.formats[fmt]) if fmt != "physical" else "—"
            lines.append(t("stats.format.detail", label=label, done=done, duration=value))
        self.format_details.setText("\n".join(lines))
        self.donut_format.set_slices(slices, t("stats.format.center"))
        self.donut_status.set_slices([
            (t("archive.status." + key), sum(b["status"] == key for b in books), color)
            for key, color in (("completed", "#10B981"), ("reading", "#608DF0"), ("unread", "#94A3B8"))
        ], t("stats.status.center"))
        self._rebuild_reading_lists_progress(books)

    def retranslate_ui(self):
        self.title.setText(t("stats.title"))
        self.start_date.setAccessibleName(t("ins.start"))
        self.end_date.setAccessibleName(t("ins.end"))
        self.start_date.setToolTip(t("ins.start"))
        self.end_date.setToolTip(t("ins.end"))
        self.btn_goal.setText(" " + t("ins.edit_goals"))
        self.period.set_labels({key: t("ins." + key) for key in self.PERIODS})
        self.metrics.set_labels({key: t("ins." + key) for key in self.metrics.buttons})
        for key, heading in self.headings.items():
            heading.setText(t("ins." + key))
        self.calendar_hint.setText(t("ins.calendar_hint"))
        self.archive_title.setText(t("stats.breakdown"))
        if self.isVisible():
            self.refresh_stats()

    def _collect_unified_books(self) -> list:
        unified = []

        for meta in self.settings.get_books_for_library("all"):
            fp = meta.get("file_path", "")
            if not fp:
                continue
            st = self.settings.get_book_state(fp)
            res_title, author = BookCard._resolve_title_author(meta)
            title = (st.get("title") or res_title or os.path.basename(fp)).strip()
            total = max(1, int(meta.get("total_pages") or st.get("total_pages") or 1))
            page_0b = int(st.get("page", 0))
            override = st.get("status_override", "")

            if override == "completed" or (page_0b >= total - 1 and total > 1):
                status = "completed"
                cur = total
            elif override == "unread" or (page_0b <= 0 and override != "reading"):
                status = "unread"
                cur = 0
            else:
                status = "reading"
                cur = min(total, page_0b + 1)

            unified.append({
                "ref": fp, "author": st.get("author") or author,
                "book_type": "digital",
                "format": book_format(fp),
                "title": title,
                "status": status,
                "current_page": cur,
                "total_pages": total,
                "reading_list": (st.get("reading_list") or "").strip(),
                "finished_date": (st.get("finished_date") or "").strip(),
            })

        for pb in self.settings.get_physical_books():
            total = max(1, int(pb.get("total_pages", 1)))
            cur = max(0, min(total, int(pb.get("current_page", 0))))
            status = pb.get("status", "unread")
            if status == "completed":
                cur = total
            elif status == "unread" or cur <= 0:
                status = "unread"
                cur = 0

            unified.append({
                "ref": pb["id"], "author": pb.get("author", ""),
                "book_type": "physical",
                "format": "physical",
                "title": (pb.get("title") or "").strip(),
                "status": status,
                "current_page": cur,
                "total_pages": total,
                "reading_list": (pb.get("reading_list") or "").strip(),
                "finished_date": (pb.get("finished_date") or "").strip(),
            })

        return unified

    def _rebuild_reading_lists_progress(self, books: list):
        while self.lists_container.count():
            child = self.lists_container.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

        grouped = {}
        for rl in self.settings.get_reading_lists():
            if rl:
                grouped[rl] = {"total": 0, "done": 0, "pages": 0}

        for b in books:
            rl = b["reading_list"]
            if not rl:
                continue
            if rl not in grouped:
                grouped[rl] = {"total": 0, "done": 0, "pages": 0}
            grouped[rl]["total"] += 1
            grouped[rl]["pages"] += b["current_page"]
            if b["status"] == "completed":
                grouped[rl]["done"] += 1

        non_empty = [(name, info) for name, info in grouped.items() if info["total"] > 0]
        if not non_empty:
            lbl_empty = QLabel(t("stats.lists.empty"))
            set_style(lbl_empty, "color: #64748B; font-size: 12.5px; padding: 8px 0;")
            self.lists_container.addWidget(lbl_empty)
            return

        for name, info in non_empty:
            row_card = QFrame()
            set_style(row_card,
                "background-color: #0E1017; border: 1px solid rgba(255,255,255,0.05); border-radius: 9px;"
            )
            rl_lay = QVBoxLayout(row_card)
            rl_lay.setContentsMargins(14, 10, 14, 11)
            rl_lay.setSpacing(6)

            top = QHBoxLayout()
            lbl_name = QLabel(name)
            lbl_name.setTextFormat(Qt.PlainText)
            lbl_name.setWordWrap(True)
            set_style(lbl_name, "color: #F1F5F9; font-size: 13px; font-weight: 600;")

            pct = int(round((info["done"] / float(info["total"])) * 100))
            lbl_meta = QLabel(
                f"{t('stats.lists.item_meta', done=info['done'], total=info['total'], pages=info['pages'])}  •  %{pct}"
            )
            lbl_meta.setWordWrap(True)
            set_style(lbl_meta, "color: #94A3B8; font-size: 11.5px; font-weight: 600;")

            top.addWidget(lbl_name)
            top.addStretch()
            top.addWidget(lbl_meta)

            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(pct)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            chunk_col = "#34D399" if pct >= 100 else "#3B82F6"
            set_style(bar, f"""
                QProgressBar {{
                    background-color: rgba(255, 255, 255, 0.06);
                    border: none;
                    border-radius: 3px;
                }}
                QProgressBar::chunk {{
                    background-color: {chunk_col};
                    border-radius: 3px;
                }}
            """)

            rl_lay.addLayout(top)
            rl_lay.addWidget(bar)
            self.lists_container.addWidget(row_card)
