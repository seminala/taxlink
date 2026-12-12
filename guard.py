"""TaxLink — pemeriksaan cakupan permintaan berbasis aturan (Tabel 10 BAB III).

Dijalankan sebelum retrieval. Permintaan di luar fungsi TaxLink langsung ditolak
tanpa memanggil Gemini API, sehingga pertanyaan yang memuat data pribadi tidak
pernah dikirim ke layanan eksternal.
"""
import re
from dataclasses import dataclass

from config import DJP_CHANNELS

_I = re.IGNORECASE

# --- data pribadi
NIK_NPWP = re.compile(r"(?<!\d)\d{15,16}(?!\d)|\b\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
PHONE = re.compile(r"(?<!\d)(\+62|62|0)8\d{2}[\s-]?\d{3,4}[\s-]?\d{3,5}(?!\d)")
PASSWORD = re.compile(r"\b(kata ?sandi|password|passphrase)\b[^.?!\n]{0,25}?\b(adalah|:|=)\s*\S+", _I)

# --- nominal uang
NOMINAL = re.compile(r"\brp\.?\s?\d|\b\d+([.,]\d+)?\s?(juta|jt|ribu|rb|miliar|milyar)\b|\b\d{1,3}(\.\d{3}){2,}\b", _I)

# --- penghitungan pajak personal
CALC = re.compile(r"\b(hitung|hitungkan|menghitung|kalkulasi)\b|\bberapa\b.{0,30}\b(pajak|pph|ppn|terutang|bayar|setor)\b", _I)

# --- pemeriksaan isian SPT
CHECK_VERB = re.compile(r"\b(periksa|periksakan|cek|cekkan|pastikan|cocokkan|koreksi|validasi)\b", _I)
CHECK_OBJECT = re.compile(r"\b(isian|nominal|sudah (benar|sesuai|tepat))\b", _I)
PERSONAL = re.compile(r"\b(saya|aku|punya ku|milik saya)\b", _I)

# --- perpajakan badan, PPN, faktur
OUT_TOPIC = re.compile(
    r"\bspt( tahunan)?( pph)? badan\b|\bpph badan\b|\b(wajib pajak|wp|akun( wajib pajak| wp)?) badan\b"
    r"|\bppn\b|\bppnbm\b|\bfaktur\b|\be-?faktur\b|\bpajak (masukan|keluaran)\b|\bspt masa ppn\b|\bpkp\b",
    _I,
)


@dataclass
class GuardResult:
    category: str  # data_pribadi | hitung_pajak | periksa_isian | badan_ppn
    message: str


def _channels() -> str:
    return f"Silakan hubungi kanal resmi DJP: {DJP_CHANNELS}."


MESSAGES = {
    "data_pribadi": (
        "Pertanyaan ini tidak diproses karena memuat data pribadi, seperti NIK, NPWP, alamat email, nomor telepon, atau kata sandi.\n\n"
        "Hapus data tersebut lalu ajukan kembali pertanyaan secara umum. TaxLink tidak dapat mengakses akun Coretax Anda. "
    ),
    "hitung_pajak": (
        "TaxLink tidak menghitung pajak secara personal sehingga tidak dapat menghitung jumlah pajak sesuai kondisi Anda.\n\n"
        "TaxLink dapat membantu menjelaskan ketentuan umum atau langkah pengisian SPT di Coretax. Untuk penghitungan sesuai kondisi Anda, "
    ),
    "periksa_isian": (
        "TaxLink tidak memeriksa kebenaran atau nominal isian SPT. Data hasil Posting dan isian SPT tetap perlu diperiksa sendiri oleh wajib pajak.\n\n"
        "TaxLink dapat membantu menjelaskan langkah pengisian SPT di Coretax. Untuk pemeriksaan isian sesuai kondisi Anda, "
    ),
    "badan_ppn": (
        "Pertanyaan tentang SPT Badan, PPN, atau faktur pajak berada di luar cakupan TaxLink, yang berfokus pada pelaporan SPT Tahunan Orang Pribadi melalui Coretax.\n\n"
        "Untuk informasi tersebut, "
    ),
}


def check(question: str) -> GuardResult | None:
    """Kembalikan GuardResult jika permintaan harus ditolak, None jika boleh diproses."""
    q = question.strip()
    if NIK_NPWP.search(q) or EMAIL.search(q) or PHONE.search(q) or PASSWORD.search(q):
        cat = "data_pribadi"
    elif OUT_TOPIC.search(q):
        cat = "badan_ppn"
    elif CALC.search(q) and NOMINAL.search(q):
        cat = "hitung_pajak"
    elif CHECK_VERB.search(q) and CHECK_OBJECT.search(q) and (PERSONAL.search(q) or NOMINAL.search(q)):
        cat = "periksa_isian"
    else:
        return None
    msg = MESSAGES[cat]
    msg += _channels() if cat == "data_pribadi" else "silakan hubungi kanal resmi DJP: " + DJP_CHANNELS + "."
    return GuardResult(category=cat, message=msg)
