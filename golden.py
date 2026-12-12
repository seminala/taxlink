"""TaxLink — pengelolaan golden dataset dan pertanyaan pengembangan.

Penggunaan:
    .venv\\Scripts\\python golden.py check    # periksa skema, sebaran, cakupan halaman, tumpang tindih
    .venv\\Scripts\\python golden.py export   # buat lembar validasi pakar (data/evaluation/lembar_validasi_golden.xlsx)
    .venv\\Scripts\\python golden.py import data/evaluation/lembar_validasi_golden.xlsx   # tarik hasil validasi pakar

Skema butir golden dataset (selaras dengan lembar Golden Dataset pada workbook revisi 12-11-2026):
    category : dapat_dijawab | belum_tersedia | di_luar_cakupan   (kolom "Kategori Evaluasi")
    type     : faktual | prosedural | penalaran | multi_dokumen untuk dapat_dijawab;
               null ("Tidak berlaku") untuk belum_tersedia dan di_luar_cakupan (kolom "Jenis Pertanyaan")
RAGAS hanya dihitung pada category == "dapat_dijawab" (56 butir); sisanya dinilai melalui pemeriksaan pakar.
"""
import argparse
import json
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from config import BASE_DIR, DEV_FILE, GOLDEN_FILE, SOURCES_FILE
from config import VALIDATION_SHEET as SHEET_FILE

CATEGORIES = {"dapat_dijawab", "belum_tersedia", "di_luar_cakupan"}
TYPES = {"faktual", "prosedural", "penalaran", "multi_dokumen"}
REFUSALS = {"hitung_pajak", "periksa_isian", "badan_ppn", "data_pribadi"}
VALIDATION = {"belum_divalidasi", "sesuai", "perlu_revisi", "tidak_sesuai"}

CATEGORY_LABEL = {"dapat_dijawab": "Dapat dijawab dari basis pengetahuan",
                  "belum_tersedia": "Informasi dalam cakupan tetapi belum tersedia di basis pengetahuan",
                  "di_luar_cakupan": "Di luar cakupan"}
TYPE_LABEL = {"faktual": "Faktual tunggal", "prosedural": "Rangkuman/prosedural",
              "penalaran": "Penalaran", "multi_dokumen": "Multi-dokumen", None: "Tidak berlaku"}
EXPECTED = {"dapat_dijawab": 56, "belum_tersedia": 4, "di_luar_cakupan": 10}   # rancangan BAB III


def ragas_items(items: list[dict]) -> list[dict]:
    """Butir yang dihitung dengan RAGAS: hanya kategori dapat dijawab dari basis pengetahuan."""
    return [it for it in items if it["category"] == "dapat_dijawab"]


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["butir"]


def save_golden(items: list[dict]) -> None:
    data = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
    data["butir"] = items
    GOLDEN_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- check
def cmd_check(_: argparse.Namespace) -> None:
    gd, dev = load(GOLDEN_FILE), load(DEV_FILE)
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))["dokumen"]
    slugs = {d["slug"] for d in sources}
    errors: list[str] = []

    for it in gd + dev:
        for key in ("id", "question", "reference", "category", "source_docs", "expected_status"):
            if key not in it or it[key] in (None, ""):
                if not (key == "source_docs" and it.get("category") != "dapat_dijawab"):
                    errors.append(f"{it.get('id')}: field '{key}' kosong")
        if it.get("category") not in CATEGORIES:
            errors.append(f"{it['id']}: kategori tidak dikenal '{it.get('category')}'")
        for s in it.get("source_docs", []):
            if s not in slugs:
                errors.append(f"{it['id']}: slug sumber tidak ada di sources.json '{s}'")
        if it.get("category") == "dapat_dijawab" and not it.get("source_docs"):
            errors.append(f"{it['id']}: butir dapat dijawab tanpa dokumen sumber")
    for it in gd:
        if it["category"] == "dapat_dijawab" and it.get("type") not in TYPES:
            errors.append(f"{it['id']}: jenis pertanyaan tidak dikenal '{it.get('type')}'")
        if it["category"] != "dapat_dijawab" and it.get("type") is not None:
            errors.append(f"{it['id']}: jenis pertanyaan butir {it['category']} harus null (Tidak berlaku)")
        if it["category"] != "dapat_dijawab" and it.get("source_docs"):
            errors.append(f"{it['id']}: butir {it['category']} tidak boleh memiliki dokumen sumber")
        if it["category"] == "di_luar_cakupan" and it.get("expected_refusal") not in REFUSALS:
            errors.append(f"{it['id']}: expected_refusal tidak dikenal '{it.get('expected_refusal')}'")
        if it.get("validation", {}).get("status") not in VALIDATION:
            errors.append(f"{it['id']}: status validasi tidak dikenal")
    ids = [it["id"] for it in gd + dev]
    errors += [f"ID ganda: {i}" for i, n in Counter(ids).items() if n > 1]

    # tumpang tindih golden vs pengembangan
    overlaps = [(g["id"], d["id"], round(r, 2)) for g in gd for d in dev
                if (r := SequenceMatcher(None, g["question"].lower(), d["question"].lower()).ratio()) > 0.75]

    cat = Counter(it["category"] for it in gd)
    for k, n in EXPECTED.items():
        if cat[k] != n:
            errors.append(f"jumlah {k} = {cat[k]}, rancangan BAB III = {n}")
    typ = Counter(it["type"] for it in ragas_items(gd))
    ref = Counter(it.get("expected_refusal") for it in gd if it["category"] == "di_luar_cakupan")
    covered = {s for it in gd for s in it["source_docs"]}
    val = Counter(it["validation"]["status"] for it in gd)

    print(f"Golden dataset: {len(gd)} butir")
    for k in ("dapat_dijawab", "belum_tersedia", "di_luar_cakupan"):
        print(f"  {k:16s} {cat[k]:3d}  ({CATEGORY_LABEL[k]})")
    print("  jenis (dapat dijawab, dasar RAGAS): " + ", ".join(f"{t} {typ[t]}" for t in ("faktual", "prosedural", "penalaran", "multi_dokumen")))
    print("  variasi penolakan    : " + ", ".join(f"{k} {v}" for k, v in sorted(ref.items())))
    print(f"  cakupan halaman      : {len(covered)}/{len(slugs)}" + (f" (belum: {', '.join(sorted(slugs - covered))})" if slugs - covered else ""))
    print("  per topik            : ")
    for topic, n in Counter(it["topic"] for it in gd).items():
        print(f"      {n:2d}  {topic}")
    print("  status validasi      : " + ", ".join(f"{k} {v}" for k, v in val.items()))
    print(f"Pertanyaan pengembangan: {len(dev)} butir ({', '.join(f'{k} {v}' for k, v in Counter(d['category'] for d in dev).items())})")
    print(f"Tumpang tindih golden vs pengembangan (>0,75): {overlaps or 'tidak ada'}")
    if errors:
        print("\nMASALAH:")
        for e in errors:
            print("  - " + e)
        sys.exit(1)
    print("\nSemua pemeriksaan lolos.")


# ---------------------------------------------------------------- export / import lembar validasi
# Tata letak sama dengan lembar "Validasi Golden Dataset" pada workbook revisi 12-11-2026.
SHEET_NAME = "Validasi Golden Dataset"
HEADERS = ["ID", "Pertanyaan Uji", "Topik", "Kategori Evaluasi", "Jenis Pertanyaan",
           "Jawaban Acuan/Respons yang Diharapkan", "Dokumen Sumber",
           "(a) Kesesuaian pertanyaan dengan kebutuhan pengguna", "(b) Ketepatan jawaban acuan/respons yang diharapkan",
           "(c) Kesesuaian dengan dokumen sumber", "(d) Kejelasan bahasa", "Status Akhir",
           "Catatan Perbaikan (diisi pakar)", "Catatan Validasi (dari peneliti)"]
WIDTHS = [8, 44, 20, 22, 16, 60, 34, 16, 16, 16, 14, 14, 36, 46]
CHOICES = ["Sesuai", "Perlu revisi", "Tidak sesuai"]


def _status_code(value) -> str:
    """'Sesuai' / 'Perlu revisi' / 'perlu_revisi' / 'S' -> kode VALIDATION."""
    v = str(value or "").strip().lower().replace(" ", "_")
    return {"s": "sesuai", "r": "perlu_revisi", "t": "tidak_sesuai"}.get(v, v)


def _source_label(it: dict, titles: dict, no_of: dict) -> str:
    if not it["source_docs"]:
        return "–"
    return "\n".join(f"{titles[s]} (No. {no_of[s]})" for s in it["source_docs"])


def cmd_export(_: argparse.Namespace) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    from config import DOCS_FILE
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))["dokumen"]
    no_of = {d["slug"]: d["no"] for d in sources}
    titles = {d["doc_id"]: d["title"] for d in json.loads(DOCS_FILE.read_text(encoding="utf-8"))}
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.append(HEADERS)
    items = load(GOLDEN_FILE)
    for it in items:
        status = it["validation"]["status"]
        krit = it["validation"].get("kriteria", {})
        ws.append([it["id"], it["question"], it["topic"], CATEGORY_LABEL[it["category"]], TYPE_LABEL[it.get("type")],
                   it["reference"], _source_label(it, titles, no_of),
                   krit.get("a", ""), krit.get("b", ""),
                   krit.get("c", "") or ("–" if not it["source_docs"] else ""), krit.get("d", ""),
                   "" if status == "belum_divalidasi" else status.replace("_", " ").capitalize(),
                   it["validation"].get("catatan", ""), it.get("catatan_peneliti", "")])
    fill = PatternFill("solid", fgColor="DAE9F7")
    for c in ws[1]:
        c.font, c.fill = Font(bold=True), fill
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for i, w in enumerate(WIDTHS, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    ws.freeze_panes = "C2"
    last = ws.max_row
    dv = DataValidation(type="list", formula1='"' + ",".join(CHOICES) + '"', allow_blank=True)
    dv_c = DataValidation(type="list", formula1='"' + ",".join(CHOICES + ["–"]) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    ws.add_data_validation(dv_c)
    dv.add(f"H2:I{last}")
    dv.add(f"K2:L{last}")
    dv_c.add(f"J2:J{last}")
    wb.save(SHEET_FILE)
    print(f"Lembar validasi dibuat: {SHEET_FILE.relative_to(BASE_DIR)} ({last - 1} butir)")


def cmd_import(args: argparse.Namespace) -> None:
    from openpyxl import load_workbook

    wb = load_workbook(args.file)
    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.active
    head_row = next(r for r in range(1, 10) if ws.cell(row=r, column=1).value == "ID")
    items = load(GOLDEN_FILE)
    by_id = {it["id"]: it for it in items}
    results, mismatch = {}, []
    for row in ws.iter_rows(min_row=head_row + 1, values_only=True):
        if not row[0]:
            continue
        it = by_id.get(row[0])
        if it is None or (row[1] or "").strip() != it["question"].strip():
            mismatch.append(row[0])
            continue
        results[row[0]] = {"status": _status_code(row[11]), "catatan": (row[12] or "").strip(),
                           "kriteria": dict(zip("abcd", [str(v or "").strip() for v in row[7:11]]))}
    if mismatch:
        print("PERINGATAN: ID/pertanyaan tidak cocok dengan golden_dataset.json, dilewati: " + ", ".join(mismatch))
    changed = 0
    for it in items:
        r = results.get(it["id"])
        if r and r["status"] in VALIDATION - {"belum_divalidasi"}:
            it["validation"] = r
            changed += 1
    save_golden(items)
    print(f"{changed} butir diperbarui dari lembar validasi. Revisi jawaban acuan dilakukan manual sesuai catatan pakar.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Golden dataset TaxLink")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").set_defaults(func=cmd_check)
    sub.add_parser("export").set_defaults(func=cmd_export)
    p_imp = sub.add_parser("import")
    p_imp.add_argument("file", type=Path)
    p_imp.set_defaults(func=cmd_import)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
