import os
import re
import csv
from copy import deepcopy
from datetime import datetime, date
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from config.i18n import t
from config.formats import book_format
from config.text_search import search_key


IMPORT_FIELDS = [
    "title",
    "author",
    "publisher",
    "status",
    "current_page",
    "total_pages",
    "reading_list",
    "finished_date",
]

MAPPING_FIELDS = [*IMPORT_FIELDS, "format"]

HEADER_SYNONYMS = {
    "format": {"format", "book format", "kitap formatı", "biçim"},
    "title": {
        "title", "book title", "book", "name", "book name",
        "kitap", "kitap adı", "kitap adi", "kitap ismi", "eser", "eser adı", "başlık", "baslik",
    },
    "author": {
        "author", "authors", "writer", "book author", "author l-f",
        "yazar", "yazar adı", "yazar adi", "yazarı", "yazarlar",
    },
    "publisher": {
        "publisher", "publishing house", "imprint", "press",
        "yayınevi", "yayinevi", "yayımcı", "yayimci", "yayın",
    },
    "status": {
        "status", "reading status", "state", "exclusive shelf", "shelf",
        "durum", "okuma durumu", "statü", "statu",
    },
    "current_page": {
        "current page", "page", "read pages", "pages read", "progress",
        "güncel sayfa", "guncel sayfa", "okunan sayfa", "sayfa", "ilerleme", "kalınan sayfa",
    },
    "total_pages": {
        "total pages", "pages", "number of pages", "page count", "length",
        "toplam sayfa", "sayfa sayısı", "sayfa sayisi",
    },
    "reading_list": {
        "reading list", "list", "bookshelves", "collection", "goal", "tag", "category",
        "okuma listesi", "liste", "raf", "koleksiyon", "hedef", "kategori",
    },
    "finished_date": {
        "finished date", "date read", "completed date", "finish date", "end date", "date finished",
        "bitirme tarihi", "bitiş tarihi", "bitis tarihi", "okunma tarihi", "tamamlanma tarihi", "tarih",
    },
}


def _resolve_meta_title_author(meta: dict) -> tuple[str, str]:
    title = (meta.get("title") or "").strip()
    author = (meta.get("author") or "").strip()
    if not author and title and not meta.get("edited"):
        parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
        if len(parts) == 2:
            cand_author, cand_title = parts[0].strip(), parts[1].strip()
            if len(cand_author) >= 2 and len(cand_title) >= 2 and not cand_author.isdigit():
                author = cand_author
                title = cand_title
    return title, author


def clean_cell_text(val: str) -> str:
    """Collapse whitespace and remove invisible line breaks."""
    return re.sub(r"\s+", " ", (val or "")).strip()


def normalize_status_value(raw_status: str, cur_page: int = 0, total_pages: int = 0) -> str:
    s = clean_cell_text(raw_status).lower()
    completed_tokens = {
        "completed", "finished", "read", "done",
        "tamamlandı", "tamamlandi", "bitti", "okundu", "bitirildi",
    }
    reading_tokens = {
        "reading", "currently-reading", "currently reading", "in progress", "started",
        "okunuyor", "devam ediyor", "okumakta",
    }
    unread_tokens = {
        "unread", "to-read", "to read", "want to read", "new", "not started",
        "okunmadı", "okunmadi", "başlanmadı", "baslanmadi", "okunacak", "yeni",
    }

    if s in completed_tokens:
        return "completed"
    if s in reading_tokens:
        return "reading"
    if s in unread_tokens:
        return "unread"

    if total_pages > 1 and cur_page >= total_pages:
        return "completed"
    if cur_page > 0:
        return "reading"
    return "unread"


def normalize_imported_date_str(raw_val: str) -> str:
    """Convert recognized spreadsheet dates to DD.MM.YYYY; keep unrecognized text."""
    cleaned = clean_cell_text(raw_val)
    if not cleaned or cleaned in {"—", "-", "None", "nan", "NaT"}:
        return ""

    # Strip the time component from incoming date values.
    cleaned = cleaned.split(" ")[0].split("T")[0].strip()

    # ISO and Goodreads dates may use hyphens, slashes, or periods.
    m_iso = re.match(r"^(\d{4})[./-](\d{1,2})[./-](\d{1,2})$", cleaned)
    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        return f"{d:02d}.{m:02d}.{y:04d}"

    # GG.AA.YYYY / GG/AA/YYYY / GG-AA-YYYY
    m_dmy = re.match(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$", cleaned)
    if m_dmy:
        d, m, y = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        return f"{d:02d}.{m:02d}.{y:04d}"

    return cleaned


def parse_positive_int(raw_val: str, default: int = 0) -> int:
    cleaned = clean_cell_text(str(raw_val or ""))
    if not cleaned:
        return default
    # Extract the first integer from values such as "p. 120 (40%)" or "320.0".
    if re.match(r"^\d+(\.0+)?$", cleaned):
        return max(0, int(float(cleaned)))
    m = re.search(r"\d+", cleaned)
    if m:
        return max(0, int(m.group(0)))
    return default


# =========================================================================
# Excel and CSV export
# =========================================================================
def export_archive_rows(file_path: str, rows: list[dict]):
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".csv":
        _export_to_csv(file_path, rows)
    else:
        _export_to_xlsx(file_path, rows)


def _build_export_headers_and_records(rows: list[dict]) -> tuple[list[str], list[list]]:
    headers = [
        t("archive.export.col.type"),
        t("archive.col.title"),
        t("archive.col.author"),
        t("archive.col.publisher"),
        t("archive.col.status"),
        t("archive.export.col.current_page"),
        t("archive.col.total_pages"),
        t("archive.col.reading_list"),
        t("archive.col.finished_date"),
    ]
    records = []
    for r in rows:
        fmt_label = (book_format(r.get("file_path", "")).upper() if r.get("book_type") == "digital"
                     else t("archive.badge.physical"))
        st_key = r.get("status", "unread")
        st_label = t(f"archive.status.{st_key}")
        records.append([
            fmt_label,
            r.get("title", ""),
            r.get("author", ""),
            r.get("publisher", ""),
            st_label,
            int(r.get("current_page", 0)),
            int(r.get("total_pages", 1)),
            r.get("reading_list", ""),
            r.get("finished_date", ""),
        ])
    return headers, records


def _export_to_csv(file_path: str, rows: list[dict]):
    headers, records = _build_export_headers_and_records(rows)
    with open(file_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(records)


def _export_to_xlsx(file_path: str, rows: list[dict]):
    headers, records = _build_export_headers_and_records(rows)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = t("archive.title")[:31]

    hdr_fill = PatternFill(start_color="131620", end_color="131620", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    hdr_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Segoe UI", size=10, color="1E293B")
    thin_side = Side(style="thin", color="E2E8F0")
    cell_border = Border(bottom=thin_side, left=thin_side, right=thin_side, top=thin_side)

    ws.append(headers)
    ws.row_dimensions[1].height = 26
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center" if col_idx in (1, 5, 6, 7, 9) else "left", vertical="center")

    for r_idx, rec in enumerate(records, start=2):
        ws.append(rec)
        ws.row_dimensions[r_idx].height = 22
        is_even = (r_idx % 2 == 0)
        for col_idx in range(1, len(rec) + 1):
            c = ws.cell(row=r_idx, column=col_idx)
            c.font = body_font
            c.border = cell_border
            if is_even:
                c.fill = zebra_fill
            if col_idx in (1, 5, 6, 7, 9):
                c.alignment = Alignment(horizontal="center", vertical="center")
            else:
                c.alignment = Alignment(horizontal="left", vertical="center")

    ws.freeze_panes = "A2"
    if records:
        last_col = get_column_letter(len(headers))
        ws.auto_filter.ref = f"A1:{last_col}{len(records) + 1}"

    min_widths = [12, 34, 24, 22, 15, 14, 14, 24, 16]
    for col_idx, min_w in enumerate(min_widths, start=1):
        col_letter = get_column_letter(col_idx)
        max_len = len(str(headers[col_idx - 1]))
        for rec in records[:300]:
            val_len = len(str(rec[col_idx - 1] or ""))
            if val_len > max_len:
                max_len = val_len
        ws.column_dimensions[col_letter].width = min(52, max(min_w, max_len + 4))

    wb.save(file_path)


# =========================================================================
# Spreadsheet reading, column mapping, and validation
# =========================================================================
def _cell_to_str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, (datetime, date)):
        return val.strftime("%d.%m.%Y")
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def read_raw_spreadsheet(file_path: str) -> tuple[list[str], list[list[str]]]:
    """Read XLSX or CSV headers and convert worksheet cells to text rows."""
    ext = os.path.splitext(file_path)[1].lower()
    matrix: list[list[str]] = []

    if ext == ".csv":
        with open(file_path, "rb") as source:
            raw_bytes = source.read()
        text = None
        for enc in ("utf-8-sig", "utf-8", "cp1254", "iso-8859-9", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw_bytes.decode("utf-8", errors="replace")

        sample = "\n".join(text.splitlines()[:15])
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            reader = csv.reader(text.splitlines(), dialect)
        except Exception:
            delim = ";" if sample.count(";") > sample.count(",") else ","
            reader = csv.reader(text.splitlines(), delimiter=delim)

        for row in reader:
            cleaned_row = [_cell_to_str(c) for c in row]
            if any(cleaned_row):
                matrix.append(cleaned_row)
    else:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            ws = wb.active
            for row in ws.iter_rows(values_only=True):
                cleaned_row = [_cell_to_str(c) for c in row]
                if any(cleaned_row):
                    matrix.append(cleaned_row)
        finally:
            wb.close()

    if not matrix:
        return [], []

    max_cols = max(len(r) for r in matrix)
    raw_headers = matrix[0] + [""] * (max_cols - len(matrix[0]))
    headers = [
        clean_cell_text(h) if clean_cell_text(h) else f"Column {i + 1}"
        for i, h in enumerate(raw_headers)
    ]

    data_rows = []
    for r in matrix[1:]:
        padded = r + [""] * (max_cols - len(r))
        if any(clean_cell_text(x) for x in padded):
            data_rows.append(padded[:max_cols])

    return headers, data_rows


def guess_column_mapping(headers: list[str]) -> dict[str, int]:
    """Match spreadsheet headers to Lumina fields; use -1 for an unmatched field."""
    mapping = {field: -1 for field in MAPPING_FIELDS}
    used_indices = set()

    norm_headers = [re.sub(r"[\s_\-]+", " ", h.strip().lower()).strip(" *:") for h in headers]

    # 1. Match exact words first.
    for field in MAPPING_FIELDS:
        synonyms = HEADER_SYNONYMS[field]
        for idx, nh in enumerate(norm_headers):
            if idx in used_indices:
                continue
            if nh in synonyms:
                mapping[field] = idx
                used_indices.add(idx)
                break

    # 2. Try partial word matches.
    for field in MAPPING_FIELDS:
        if mapping[field] >= 0:
            continue
        synonyms = HEADER_SYNONYMS[field]
        for idx, nh in enumerate(norm_headers):
            if idx in used_indices or not nh:
                continue
            if any(syn in nh for syn in synonyms if len(syn) >= 4):
                mapping[field] = idx
                used_indices.add(idx)
                break

    return mapping


def build_existing_book_index(settings) -> dict:
    by_title = {}
    for meta in settings.get_books_for_library("all"):
        fp = meta.get("file_path", "")
        if not fp:
            continue
        st = settings.get_book_state(fp)
        res_t, res_a = _resolve_meta_title_author(meta)
        title = clean_cell_text(st.get("title") or res_t or os.path.basename(fp))
        author = clean_cell_text(st.get("author") or res_a)
        total = max(1, int(meta.get("total_pages") or st.get("total_pages") or 1))
        if title:
            page = int(st.get("page", 0))
            override = st.get("status_override")
            complete = override == "completed" or (total > 1 and page >= total - 1)
            reading = override == "reading" or (page > 0 and override != "unread")
            status = "completed" if complete else "reading" if reading else "unread"
            by_title.setdefault(search_key(title), []).append({
                **st, "publisher": st.get("publisher") or meta.get("publisher", ""),
                "ref": fp, "kind": "digital", "format": book_format(fp), "title": title, "author": author,
                "total_pages": total, "status": status,
                "current_page": total if complete else min(total, page + 1) if reading else 0,
            })
    for pb in settings.get_physical_books():
        bid = pb.get("id", "")
        title = clean_cell_text(pb.get("title", ""))
        author = clean_cell_text(pb.get("author", ""))
        if bid and title:
            by_title.setdefault(search_key(title), []).append({
                **pb, "ref": bid, "kind": "physical", "format": "physical", "title": title, "author": author,
            })
    return by_title


def validate_preview_row(row_dict: dict, existing_index: dict, settings) -> dict:
    """Resolve the target record, normalize the values, and report validation errors."""
    title = clean_cell_text(row_dict.get("title", ""))
    author = clean_cell_text(row_dict.get("author", ""))
    fmt = row_dict.get("format", "")
    candidates = [
        entry for entry in existing_index.get(search_key(title), [])
        if (not author or search_key(entry["author"]) == search_key(author))
        and (not fmt or entry["format"] == fmt)
    ]
    choice = row_dict.get("target_choice")
    target = next((entry for entry in candidates if (entry["kind"], entry["ref"]) == choice), None)
    if choice is None and len(candidates) == 1:
        target = candidates[0]
    unresolved = choice != "new" and target is None and (len(candidates) > 1 or choice is not None)
    row_dict["target_candidates"] = candidates
    row_dict["target_record"] = target
    row_dict["target_type"] = target["kind"] if target else "new_physical"
    row_dict["target_ref"] = target["ref"] if target else ""
    entered_total = row_dict.setdefault("entered_total_pages", row_dict.get("total_pages"))
    row_dict["total_pages"] = target["total_pages"] if target and target["kind"] == "digital" else entered_total

    tot = max(1, int(row_dict.get("total_pages") or 1))
    cur = max(0, min(tot, int(row_dict.get("current_page") or 0)))
    status = row_dict.get("status", "unread")
    if status not in ("unread", "reading", "completed"):
        status = normalize_status_value(status, cur, tot)

    if status == "completed":
        cur = tot
    elif status == "unread":
        cur = 0
    else:
        if cur <= 0:
            cur = 1
        elif cur >= tot and tot > 1:
            status = "completed"

    row_dict["total_pages"] = tot
    row_dict["current_page"] = cur
    row_dict["status"] = status

    # Validation
    raw_date = normalize_imported_date_str(row_dict.get("finished_date", ""))
    is_date_ok, date_err_code, norm_date = settings.validate_finished_date(raw_date)
    if is_date_ok:
        row_dict["finished_date"] = norm_date

    if not title:
        row_dict["action_state"] = "error"
        row_dict["error_msg"] = t("import.preview.err.no_title")
    elif fmt in ("epub", "pdf") and not candidates:
        row_dict["action_state"] = "error"
        row_dict["error_msg"] = t("import.preview.err.missing_book", fmt=fmt.upper())
    elif unresolved:
        row_dict["action_state"] = "error"
        row_dict["error_msg"] = t("import.preview.err.choose_target")
    elif not is_date_ok:
        row_dict["action_state"] = "error"
        row_dict["error_msg"] = (
            t("import.preview.err.future_date")
            if date_err_code == "future"
            else t("import.preview.err.bad_date")
        )
    else:
        row_dict["error_msg"] = ""
        if target and target["kind"] == "digital":
            row_dict["action_state"] = "update_dig"
        elif target:
            row_dict["action_state"] = "update_phy"
        else:
            row_dict["action_state"] = "new"

    return row_dict


def preview_changes(row, settings):
    target = row.get("target_record")
    if not target:
        return []
    proposed = {field: row[field] for field in IMPORT_FIELDS}
    if proposed["status"] == "unread":
        proposed["finished_date"] = ""
    elif proposed["status"] == "completed":
        proposed["finished_date"] = (
            proposed["finished_date"] or target.get("finished_date") or settings.today_display_str()
        )
    return [(field, target.get(field, ""), proposed[field]) for field in IMPORT_FIELDS
            if target.get(field, "") != proposed[field]]


def transform_raw_rows(
    raw_rows: list[list[str]],
    mapping: dict[str, int],
    existing_index: dict,
    settings,
) -> list[dict]:
    """Build editable preview rows from data using the selected column mapping."""
    def _pick(raw_r: list[str], field: str) -> str:
        idx = mapping.get(field, -1)
        if 0 <= idx < len(raw_r):
            return raw_r[idx]
        return ""

    preview_rows = []
    for raw_r in raw_rows:
        title = clean_cell_text(_pick(raw_r, "title"))
        author = clean_cell_text(_pick(raw_r, "author"))
        publisher = clean_cell_text(_pick(raw_r, "publisher"))
        tot = max(1, parse_positive_int(_pick(raw_r, "total_pages"), default=250))
        cur = parse_positive_int(_pick(raw_r, "current_page"), default=0)
        raw_status = _pick(raw_r, "status")
        status = normalize_status_value(raw_status, cur, tot)

        rlist = clean_cell_text(_pick(raw_r, "reading_list"))
        if "," in rlist:
            # Use the first shelf from Goodreads' comma-separated shelf list.
            rlist = clean_cell_text(rlist.split(",")[0])

        fdate = normalize_imported_date_str(_pick(raw_r, "finished_date"))

        fmt = clean_cell_text(_pick(raw_r, "format")).lower()
        if fmt in ("physical", "fiziksel"):
            fmt = "physical"
        elif fmt not in ("epub", "pdf"):
            fmt = ""
        item = {
            "format": fmt,
            "include": True,
            "title": title,
            "author": author,
            "publisher": publisher,
            "status": status,
            "current_page": cur,
            "total_pages": tot,
            "reading_list": rlist,
            "finished_date": fdate,
            "target_type": "new_physical",
            "target_ref": "",
            "action_state": "new",
            "error_msg": "",
        }
        validate_preview_row(item, existing_index, settings)
        if item["action_state"] == "error":
            item["include"] = False
        preview_rows.append(item)

    return preview_rows


def commit_import_rows(settings, preview_rows: list[dict], *, write_pdf=False) -> dict[str, int]:
    """Persist approved preview rows as a single archive update."""
    original_data = settings.data
    settings.data = deepcopy(original_data)
    committed = False
    try:
        edits = {}
        result = _apply_import_rows(settings, preview_rows, edits)
        if result["added"] or result["updated"]:
            settings.save_with_pdf_edits(edits if write_pdf else {}, notify=False)
            committed = True
        return result
    finally:
        if not committed:
            settings.data = original_data


def _apply_import_rows(settings, preview_rows: list[dict], edits) -> dict[str, int]:
    added = 0
    updated = 0
    skipped = 0

    existing_index = build_existing_book_index(settings)

    for preview_row in preview_rows:
        row = preview_row.copy()
        validate_preview_row(row, existing_index, settings)
        if not row.get("include") or row.get("action_state") == "error":
            skipped += 1
            continue
        if ("target_candidates" in preview_row
                and (row["target_type"], row["target_ref"])
                != (preview_row["target_type"], preview_row["target_ref"])):
            # Never turn an approved insert into an unapproved update, or change its target.
            skipped += 1
            continue

        state = row["action_state"]
        if state == "update_dig" and row.get("target_ref"):
            changed = settings.update_digital_book_archive_meta(
                file_path=row["target_ref"],
                title=row["title"],
                author=row["author"],
                publisher=row["publisher"],
                status=row["status"],
                current_page_1based=row["current_page"],
                total_pages=row["total_pages"],
                reading_list=row["reading_list"],
                finished_date=row["finished_date"],
                autosave=False,
            )
            if changed:
                edits.setdefault(row["target_ref"], {}).update(changed)
            updated += 1
        elif state == "update_phy" and row.get("target_ref"):
            settings.update_physical_book(
                book_id=row["target_ref"],
                title=row["title"],
                author=row["author"],
                publisher=row["publisher"],
                status=row["status"],
                current_page=row["current_page"],
                total_pages=row["total_pages"],
                reading_list=row["reading_list"],
                finished_date=row["finished_date"],
                autosave=False,
            )
            updated += 1
        else:
            new_item = settings.add_physical_book(
                title=row["title"],
                author=row["author"],
                publisher=row["publisher"],
                status=row["status"],
                current_page=row["current_page"],
                total_pages=row["total_pages"],
                reading_list=row["reading_list"],
                finished_date=row["finished_date"],
                autosave=False,
            )
            # Index inserts to prevent duplicate rows from accidentally overwriting an existing entry.
            existing_index.setdefault(search_key(row["title"]), []).append({
                **new_item, "kind": "physical", "format": "physical", "ref": new_item["id"],
            })
            added += 1

    return {"added": added, "updated": updated, "skipped": skipped}
