import os
from datetime import datetime, date, timedelta
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QGridLayout, QDialog, QSpinBox, QProgressBar, QToolTip
)
from PySide6.QtGui import (
    QPainter, QPen, QColor, QFont, QCursor, QLinearGradient
)
from PySide6.QtCore import Qt, Signal, QRectF
from ui.theme import font_family, ink, set_style, set_icon_label
from config.formats import book_format
from config.i18n import t
from ui.components import load_svg_icon, ModernComboBox, SegmentedControl
from ui.book_card import BookCard


class YearlyGoalDialog(QDialog):
    """Edit the annual reading goal."""

    def __init__(self, current_goal: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("stats.goal.dialog_title"))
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

        lbl_title = QLabel(t("stats.goal.dialog_title"))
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
    """Summary card for one lifetime metric."""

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


class GoalGaugeWidget(QWidget):
    """Circular progress indicator for the annual reading goal."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(190, 190)
        self._done = 0
        self._goal = 24
        self._sub_label = ""

    def set_values(self, done: int, goal: int, sub_label: str):
        self._done = max(0, int(done))
        self._goal = max(1, int(goal))
        self._sub_label = sub_label
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        side = min(self.width(), self.height()) - 22
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        rect = QRectF(cx - side / 2.0, cy - side / 2.0, side, side)
        thickness = 13.0

        # Background ring
        track_pen = QPen(QColor(255, 255, 255, 18), thickness, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(track_pen)
        painter.drawEllipse(rect)

        ratio = min(1.0, self._done / float(self._goal))
        if ratio > 0:
            arc_color = ink("#34D399") if ratio >= 1.0 else ink("#3B82F6")
            prog_pen = QPen(arc_color, thickness, Qt.SolidLine, Qt.RoundCap)
            painter.setPen(prog_pen)
            start_angle = 90 * 16
            span_angle = -int(round(ratio * 360 * 16))
            painter.drawArc(rect, start_angle, span_angle)

        # Center labels
        pct = int(round((self._done / float(self._goal)) * 100))
        painter.setPen(ink("#F8FAFC"))
        f_big = QFont(font_family(), 22, QFont.Bold)
        painter.setFont(f_big)
        painter.drawText(
            QRectF(rect.left(), cy - 28, rect.width(), 34),
            Qt.AlignCenter,
            str(self._done),
        )

        painter.setPen(ink("#94A3B8"))
        f_sub = QFont(font_family(), 9, QFont.DemiBold)
        painter.setFont(f_sub)
        painter.drawText(
            QRectF(rect.left(), cy + 6, rect.width(), 20),
            Qt.AlignCenter,
            self._sub_label,
        )

        pill_col = ink("#34D399") if ratio >= 1.0 else ink("#60A5FA")
        painter.setPen(pill_col)
        f_pct = QFont(font_family(), 9, QFont.Bold)
        painter.setFont(f_pct)
        painter.drawText(
            QRectF(rect.left(), cy + 26, rect.width(), 18),
            Qt.AlignCenter,
            f"%{pct}",
        )
        painter.end()


class MonthlyBarChartWidget(QWidget):
    """Interactive monthly chart for pages or books read."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(215)
        self.setMouseTracking(True)
        self._values = [0] * 12
        self._labels = ["Jan"] * 12
        self._year = datetime.now().year
        self._mode = "pages"  # "pages" | "books"
        self._hover_idx = -1
        self._bar_rects = []

    def set_chart_data(self, values: list, labels: list, year: int, mode: str):
        self._values = (list(values) + [0] * 12)[:12]
        self._labels = (list(labels) + [""] * 12)[:12]
        self._year = year
        self._mode = mode
        self._hover_idx = -1
        self.setAccessibleName(t(f"stats.monthly.mode_{mode}"))
        self.setAccessibleDescription("; ".join(
            f"{label}: {value}" for label, value in zip(self._labels, self._values)
        ))
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position()
        hit = -1
        for idx, r in enumerate(self._bar_rects):
            hit_zone = QRectF(r.left() - 4, 16, r.width() + 8, self.height() - 36)
            if hit_zone.contains(pos):
                hit = idx
                break

        if hit != self._hover_idx:
            self._hover_idx = hit
            self.update()

        if hit >= 0:
            m_name = self._labels[hit]
            val = self._values[hit]
            tip_key = "stats.monthly.tooltip_pages" if self._mode == "pages" else "stats.monthly.tooltip_books"
            tip = t(tip_key, month=m_name, year=self._year, val=val)
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        left_pad = 42.0
        right_pad = 12.0
        top_pad = 22.0
        bottom_pad = 28.0

        plot_w = max(80.0, w - left_pad - right_pad)
        plot_h = max(60.0, h - top_pad - bottom_pad)
        max_val = max(self._values) if any(self._values) else 0
        nice_max = max(4, int(max_val * 1.15) if max_val > 0 else (100 if self._mode == "pages" else 5))

        # Horizontal grid lines and vertical-axis labels
        grid_pen = QPen(QColor(255, 255, 255, 14), 1.0, Qt.DashLine)
        lbl_font = QFont(font_family(), 8)
        painter.setFont(lbl_font)

        for step in range(4):
            ratio = step / 3.0
            y = top_pad + plot_h - (ratio * plot_h)
            painter.setPen(grid_pen)
            painter.drawLine(int(left_pad), int(y), int(w - right_pad), int(y))

            y_val = int(round(nice_max * ratio))
            painter.setPen(ink("#64748B"))
            painter.drawText(
                QRectF(0, y - 9, left_pad - 8, 18),
                Qt.AlignRight | Qt.AlignVCenter,
                str(y_val),
            )

        # Columns
        slot_w = plot_w / 12.0
        bar_w = max(10.0, min(30.0, slot_w * 0.56))
        self._bar_rects = []

        for i in range(12):
            val = self._values[i]
            cx = left_pad + slot_w * (i + 0.5)
            bx = cx - bar_w / 2.0

            # Bar track
            bg_rect = QRectF(bx, top_pad, bar_w, plot_h)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 7 if i != self._hover_idx else 15))
            painter.drawRoundedRect(bg_rect, 5.0, 5.0)

            if val > 0:
                bh = max(5.0, (val / float(nice_max)) * plot_h)
                by = top_pad + plot_h - bh
                b_rect = QRectF(bx, by, bar_w, bh)

                grad = QLinearGradient(0, by, 0, top_pad + plot_h)
                if self._mode == "books":
                    grad.setColorAt(0.0, ink("#34D399" if i != self._hover_idx else "#6EE7B7"))
                    grad.setColorAt(1.0, ink("#059669"))
                else:
                    grad.setColorAt(0.0, ink("#60A5FA" if i != self._hover_idx else "#93C5FD"))
                    grad.setColorAt(1.0, ink("#2563EB"))

                painter.setBrush(grad)
                painter.drawRoundedRect(b_rect, 5.0, 5.0)

                # Value label above the bar
                painter.setPen(ink("#E2E8F0" if i == self._hover_idx else "#94A3B8"))
                val_font = QFont(font_family(), 8, QFont.DemiBold)
                painter.setFont(val_font)
                painter.drawText(
                    QRectF(cx - slot_w / 2.0, by - 17, slot_w, 15),
                    Qt.AlignCenter,
                    str(val),
                )
            else:
                b_rect = QRectF(bx, top_pad + plot_h - 2, bar_w, 2)

            self._bar_rects.append(b_rect)

            # Month label on the horizontal axis
            painter.setPen(ink("#F8FAFC" if i == self._hover_idx else "#94A3B8"))
            m_font = QFont(font_family(), 8, QFont.DemiBold if i == self._hover_idx else QFont.Normal)
            painter.setFont(m_font)
            painter.drawText(
                QRectF(cx - slot_w / 2.0, top_pad + plot_h + 6, slot_w, 18),
                Qt.AlignCenter,
                self._labels[i],
            )

        painter.end()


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
    """Reading activity, annual goals, and archive breakdowns."""
    back_to_library = Signal()
    open_archive_requested = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._selected_year = datetime.now().year
        self._monthly_mode = "pages"
        self._cached_monthly_pages = [0] * 12
        self._cached_monthly_books = [0] * 12
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Primary navigation
        self.cmb_year = ModernComboBox()
        self.cmb_year.setFixedWidth(135)
        self.cmb_year.currentIndexChanged.connect(self._on_year_changed)

        self.btn_goal = QPushButton(f" {t('stats.edit_goal')}")
        self.btn_goal.setIcon(load_svg_icon("sliders", "#FFFFFF", 14))
        self.btn_goal.setObjectName("PrimaryBtn")
        self.btn_goal.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_goal.clicked.connect(self._open_goal_dialog)


        # Scrollable content
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setObjectName("LibraryScroll")

        content = QWidget()
        set_style(content, "background: transparent;")
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(32, 24, 32, 38)
        c_layout.setSpacing(20)

        # Heading
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(3)
        self.lbl_title = QLabel(t("stats.title"))
        self.lbl_title.setObjectName("EditorialTitle")
        self.lbl_subtitle = QLabel(t("stats.subtitle"))
        self.lbl_subtitle.setObjectName("PageDescription")
        hdr_col.addWidget(self.lbl_title)
        hdr_col.addWidget(self.lbl_subtitle)
        c_layout.addLayout(hdr_col)

        # 1. Four KPI cards
        kpi_grid = self.kpi_grid = QGridLayout()
        kpi_grid.setSpacing(16)
        self.kpi_books = _KpiCard("check-circle", "#34D399")
        self.kpi_pages = _KpiCard("book-open", "#60A5FA")
        self.kpi_streak = _KpiCard("star-filled", "#FBBF24")
        self.kpi_time = _KpiCard("clock", "#A78BFA")

        self.kpi_cards = (self.kpi_books, self.kpi_pages, self.kpi_streak, self.kpi_time)
        self._compact = None
        self.all_time = QLabel(t("stats.all_time"))
        self.all_time.setObjectName("SettingsSectionTitle")
        c_layout.addWidget(self.all_time)
        c_layout.addLayout(kpi_grid)
        period = QHBoxLayout()
        self.year_section = QLabel(t("stats.year_section"))
        self.year_section.setObjectName("SettingsSectionTitle")
        period.addWidget(self.year_section, 1)
        period.addWidget(self.cmb_year)
        period.addWidget(self.btn_goal)
        c_layout.addLayout(period)
        self.year_summary = QLabel()
        self.year_summary.setObjectName("PageDescription")
        c_layout.addWidget(self.year_summary)

        # 2. Annual goal and 12-month bar chart
        mid_row = self.annual_charts = QHBoxLayout()
        mid_row.setSpacing(16)

        goal_card = QFrame()
        goal_card.setObjectName("SettingsCard")
        goal_card.setMinimumWidth(210)
        gc_layout = QVBoxLayout(goal_card)
        gc_layout.setContentsMargins(20, 18, 20, 18)
        gc_layout.setSpacing(10)

        self.lbl_goal_sec = QLabel("")
        self.lbl_goal_sec.setObjectName("SettingsSectionTitle")
        self.goal_gauge = GoalGaugeWidget()
        self.lbl_goal_msg = QLabel("")
        self.lbl_goal_msg.setWordWrap(True)
        self.lbl_goal_msg.setAlignment(Qt.AlignCenter)
        set_style(self.lbl_goal_msg, "color: #94A3B8; font-size: 12px;")

        gc_layout.addWidget(self.lbl_goal_sec)
        gc_layout.addWidget(self.goal_gauge, 1)
        gc_layout.addWidget(self.lbl_goal_msg)

        monthly_card = QFrame()
        monthly_card.setObjectName("SettingsCard")
        mc_layout = QVBoxLayout(monthly_card)
        mc_layout.setContentsMargins(22, 16, 22, 18)
        mc_layout.setSpacing(12)

        mc_hdr = QHBoxLayout()
        self.lbl_monthly_sec = QLabel("")
        self.lbl_monthly_sec.setObjectName("SettingsSectionTitle")

        self.seg_monthly = SegmentedControl([
            ("pages", t("stats.monthly.mode_pages")),
            ("books", t("stats.monthly.mode_books")),
        ])
        self.seg_monthly.set_value("pages")
        self.seg_monthly.changed.connect(self._on_monthly_mode_changed)

        mc_hdr.addWidget(self.lbl_monthly_sec)
        mc_hdr.addStretch()
        mc_hdr.addWidget(self.seg_monthly)

        self.monthly_chart = MonthlyBarChartWidget()
        mc_layout.addLayout(mc_hdr)
        mc_layout.addWidget(self.monthly_chart, 1)

        mid_row.addWidget(goal_card)
        mid_row.addWidget(monthly_card, 1)
        c_layout.addLayout(mid_row)

        # 3. Format and status breakdowns
        donut_row = self.breakdown_charts = QHBoxLayout()
        donut_row.setSpacing(16)

        fmt_card = QFrame()
        fmt_card.setObjectName("SettingsCard")
        fc_lay = QVBoxLayout(fmt_card)
        fc_lay.setContentsMargins(22, 18, 22, 18)
        fc_lay.setSpacing(8)
        self.lbl_fmt_sec = QLabel(t("stats.format.section"))
        self.lbl_fmt_sec.setObjectName("SettingsSectionTitle")
        self.donut_format = DonutChartWidget()
        fc_lay.addWidget(self.lbl_fmt_sec)
        fc_lay.addWidget(self.donut_format, 1)
        self.format_details = QLabel()
        self.format_details.setObjectName("PageDescription")
        self.format_details.setWordWrap(True)
        fc_lay.addWidget(self.format_details)

        st_card = QFrame()
        st_card.setObjectName("SettingsCard")
        sc_lay = QVBoxLayout(st_card)
        sc_lay.setContentsMargins(22, 18, 22, 18)
        sc_lay.setSpacing(8)
        self.lbl_st_sec = QLabel(t("stats.status.section"))
        self.lbl_st_sec.setObjectName("SettingsSectionTitle")
        self.donut_status = DonutChartWidget()
        sc_lay.addWidget(self.lbl_st_sec)
        sc_lay.addWidget(self.donut_status, 1)

        donut_row.addWidget(fmt_card, 1)
        donut_row.addWidget(st_card, 1)
        self.breakdown = QLabel(t("stats.breakdown"))
        self.breakdown.setObjectName("SettingsSectionTitle")
        c_layout.addWidget(self.breakdown)
        c_layout.addLayout(donut_row)

        # 4. Reading lists and progress
        lists_card = QFrame()
        lists_card.setObjectName("SettingsCard")
        lc_lay = QVBoxLayout(lists_card)
        lc_lay.setContentsMargins(22, 18, 22, 20)
        lc_lay.setSpacing(12)

        self.lbl_lists_sec = QLabel(t("stats.lists.section"))
        self.lbl_lists_sec.setObjectName("SettingsSectionTitle")
        lc_lay.addWidget(self.lbl_lists_sec)

        self.lists_container = QVBoxLayout()
        self.lists_container.setSpacing(10)
        lc_lay.addLayout(self.lists_container)

        c_layout.addWidget(lists_card)
        c_layout.addStretch()

        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        self._reflow()

    def _reflow(self):
        compact = self.width() < 1040
        if self._compact == compact:
            return
        self._compact = compact
        columns = 2 if compact else 4
        for index, card in enumerate(self.kpi_cards):
            self.kpi_grid.removeWidget(card)
            row, column = divmod(index, columns)
            self.kpi_grid.addWidget(card, row, column)
        direction = QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight
        self.annual_charts.setDirection(direction)
        self.breakdown_charts.setDirection(direction)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    # =========================================================================
    # Data aggregation
    # =========================================================================
    @staticmethod
    def _parse_finished_year_month(date_str: str):
        cleaned = (date_str or "").strip()
        if not cleaned:
            return None
        parts = cleaned.replace("/", ".").replace("-", ".").split(".")
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            p0, p1, p2 = int(parts[0]), int(parts[1]), int(parts[2])
            if p0 > 1900 and 1 <= p1 <= 12:
                return (p0, p1)
            if p2 > 1900 and 1 <= p1 <= 12:
                return (p2, p1)
        return None

    def _collect_unified_books(self) -> list:
        unified = []

        for meta in self.settings.get_books_for_library("all"):
            fp = meta.get("file_path", "")
            if not fp:
                continue
            st = self.settings.get_book_state(fp)
            res_title, _ = BookCard._resolve_title_author(meta)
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

    @staticmethod
    def _compute_streaks(active_iso_dates: set) -> tuple[int, int]:
        if not active_iso_dates:
            return 0, 0

        parsed = sorted(
            datetime.strptime(d, "%Y-%m-%d").date()
            for d in active_iso_dates
            if len(d) == 10
        )
        if not parsed:
            return 0, 0

        best = 1
        cur_run = 1
        for i in range(1, len(parsed)):
            if (parsed[i] - parsed[i - 1]).days == 1:
                cur_run += 1
                best = max(best, cur_run)
            elif parsed[i] != parsed[i - 1]:
                cur_run = 1

        date_set = set(parsed)
        today = date.today()
        anchor = today if today in date_set else (today - timedelta(days=1))
        active_streak = 0
        while anchor in date_set:
            active_streak += 1
            anchor -= timedelta(days=1)

        return active_streak, best

    def _sync_year_combo(self, available_years: set):
        cur_y = datetime.now().year
        years = sorted(available_years | {cur_y}, reverse=True)
        if self._selected_year not in years:
            self._selected_year = cur_y

        self.cmb_year.blockSignals(True)
        self.cmb_year.clear()
        for y in years:
            self.cmb_year.addItem(t("stats.year_label", year=y), y)
        idx = self.cmb_year.findData(self._selected_year)
        self.cmb_year.setCurrentIndex(max(0, idx))
        self.cmb_year.blockSignals(False)

    def refresh_stats(self):
        books = self._collect_unified_books()
        logs = self.settings.get("reading_logs", [])

        available_years = {datetime.now().year}
        for b in books:
            ym = self._parse_finished_year_month(b["finished_date"])
            if ym:
                available_years.add(ym[0])
        for lg in logs:
            d_str = lg.get("date", "")
            if len(d_str) >= 4 and d_str[:4].isdigit():
                available_years.add(int(d_str[:4]))

        self._sync_year_combo(available_years)
        yr = self._selected_year

        # Lifetime archive metrics
        total_books = len(books)
        format_seconds = {"pdf": 0, "epub": 0, "physical": 0}

        completed_cnt = sum(1 for b in books if b["status"] == "completed")
        reading_cnt = sum(1 for b in books if b["status"] == "reading")
        unread_cnt = sum(1 for b in books if b["status"] == "unread")

        total_pages_catalog = sum(b["total_pages"] for b in books)
        total_pages_read = sum(b["current_page"] for b in books)
        pages_pct = int(round((total_pages_read / float(total_pages_catalog)) * 100)) if total_pages_catalog > 0 else 0

        # Logs, streaks, and reading time
        all_active_days = set()
        year_active_days = set()
        total_seconds = 0
        total_logged_pages = 0
        monthly_pages = [0] * 12

        for lg in logs:
            d_str = lg.get("date", "")
            pg = max(0, int(lg.get("pages", 0)))
            sc = max(0, int(lg.get("seconds", 0)))
            total_seconds += sc
            fmt = "physical" if lg.get("book_type") == "physical" else book_format(lg.get("book_ref", ""))
            format_seconds[fmt] += sc
            total_logged_pages += pg
            if pg > 0 or sc >= 30:
                all_active_days.add(d_str)
                if d_str.startswith(f"{yr}-"):
                    year_active_days.add(d_str)
            if d_str.startswith(f"{yr}-") and len(d_str) >= 7:
                try:
                    m_idx = int(d_str[5:7]) - 1
                    if 0 <= m_idx < 12:
                        monthly_pages[m_idx] += pg
                except ValueError:
                    pass

        active_streak, best_streak = self._compute_streaks(all_active_days)

        # Books completed in the selected year, based on their completion dates.
        monthly_books = [0] * 12
        completed_in_year = 0
        for b in books:
            if b["status"] == "completed":
                ym = self._parse_finished_year_month(b["finished_date"])
                if ym and ym[0] == yr:
                    completed_in_year += 1
                    monthly_books[ym[1] - 1] += 1

        self._cached_monthly_pages = monthly_pages
        self._cached_monthly_books = monthly_books

        # 1. Refresh the KPI cards.
        self.kpi_books.set_content(
            t("stats.kpi.books_title"),
            str(completed_cnt),
            t("stats.kpi.books_sub", total=total_books, reading=reading_cnt),
        )
        self.kpi_pages.set_content(
            t("stats.kpi.pages_title"),
            f"{total_pages_read:,}".replace(",", "."),
            t("stats.kpi.pages_sub", total_pages=f"{total_pages_catalog:,}".replace(",", "."), percent=pages_pct),
        )
        self.kpi_streak.set_content(
            t("stats.kpi.streak_title"),
            t("stats.kpi.streak_val", days=active_streak),
            t("stats.kpi.streak_sub", best=best_streak, active_days=len(all_active_days)),
        )

        tot_mins = total_seconds // 60
        hrs, mins = divmod(tot_mins, 60)
        time_val = t("stats.kpi.time_hm", hours=hrs, mins=mins) if hrs > 0 else t("stats.kpi.time_m", mins=mins)
        self.kpi_time.set_content(
            t("stats.kpi.time_title"),
            time_val,
            t("stats.kpi.time_sub", pages=total_logged_pages),
        )
        self.year_summary.setText(t("stats.year_summary", active_days=len(year_active_days), pages=sum(monthly_pages)))

        # 2. Annual goal gauge
        goal = max(1, int(self.settings.get("yearly_goal", 24)))
        self.lbl_goal_sec.setText(t("stats.goal.section", year=yr))
        self.goal_gauge.set_values(completed_in_year, goal, t("stats.goal.center_sub", goal=goal))
        if completed_in_year >= goal:
            self.lbl_goal_msg.setText(t("stats.goal.completed_msg", done=completed_in_year, year=yr))
            set_style(self.lbl_goal_msg, "color: #34D399; font-size: 12px; font-weight: 600;")
        else:
            self.lbl_goal_msg.setText(t("stats.goal.remaining_msg", rem=goal - completed_in_year, year=yr))
            set_style(self.lbl_goal_msg, "color: #94A3B8; font-size: 12px;")

        # 3. Monthly bar chart
        self.lbl_monthly_sec.setText(t("stats.monthly.section", year=yr))
        self._refresh_monthly_chart_only()

        # 4. Donut charts
        slices, details = [], []
        for fmt, label, color in (("pdf", "PDF", "#E05260"), ("epub", "EPUB", "#10B981"),
                                  ("physical", t("stats.format.physical"), "#F59E0B")):
            group = [b for b in books if b["format"] == fmt]
            slices.append((label, len(group), color))
            done = sum(b["status"] == "completed" for b in group)
            hours, minutes = divmod(format_seconds[fmt] // 60, 60)
            duration = t("stats.kpi.time_hm", hours=hours, mins=minutes)
            details.append(t("stats.format.detail", label=label, done=done, duration=duration))
        self.format_details.setText("\n".join(details))
        self.donut_format.set_slices(slices, t("stats.format.center"))
        self.donut_status.set_slices(
            [
                (t("archive.status.completed"), completed_cnt, "#10B981"),
                (t("archive.status.reading"), reading_cnt, "#3B82F6"),
                (t("archive.status.unread"), unread_cnt, "#64748B"),
            ],
            t("stats.status.center"),
        )

        # 5. Reading list progress
        self._rebuild_reading_lists_progress(books)

    def _refresh_monthly_chart_only(self):
        month_labels = [m.strip() for m in t("stats.months_short").split(",")]
        vals = self._cached_monthly_pages if self._monthly_mode == "pages" else self._cached_monthly_books
        self.monthly_chart.set_chart_data(vals, month_labels, self._selected_year, self._monthly_mode)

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
            set_style(lbl_name, "color: #F1F5F9; font-size: 13px; font-weight: 600;")

            pct = int(round((info["done"] / float(info["total"])) * 100))
            lbl_meta = QLabel(
                f"{t('stats.lists.item_meta', done=info['done'], total=info['total'], pages=info['pages'])}  •  %{pct}"
            )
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

    # =========================================================================
    # Interactions and localization
    # =========================================================================
    def _on_year_changed(self):
        data = self.cmb_year.currentData()
        if isinstance(data, int) and data != self._selected_year:
            self._selected_year = data
            self.refresh_stats()

    def _on_monthly_mode_changed(self, mode_key: str):
        self._monthly_mode = mode_key
        self._refresh_monthly_chart_only()

    def _open_goal_dialog(self):
        cur = int(self.settings.get("yearly_goal", 24))
        dlg = YearlyGoalDialog(cur, self)
        if dlg.exec():
            self.settings.set("yearly_goal", dlg.goal_value)
            self.refresh_stats()

    def retranslate_ui(self):
        self.all_time.setText(t("stats.all_time"))
        self.year_section.setText(t("stats.year_section"))
        self.breakdown.setText(t("stats.breakdown"))
        self.btn_goal.setText(f" {t('stats.edit_goal')}")
        self.lbl_title.setText(t("stats.title"))
        self.lbl_subtitle.setText(t("stats.subtitle"))
        self.seg_monthly.set_labels({
            "pages": t("stats.monthly.mode_pages"),
            "books": t("stats.monthly.mode_books"),
        })
        self.lbl_fmt_sec.setText(t("stats.format.section"))
        self.lbl_st_sec.setText(t("stats.status.section"))
        self.lbl_lists_sec.setText(t("stats.lists.section"))
        self.refresh_stats()
