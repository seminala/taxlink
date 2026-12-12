# TaxLink

Chatbot berbasis Retrieval-Augmented Generation (RAG) untuk asistensi pelaporan SPT Tahunan Orang Pribadi melalui Coretax, dengan sumber Coretaxpedia DJP.

## Struktur

```
taxlink/
├── main.py              # backend FastAPI: /api/chat (Tanya → rag.py, Kamus → glossary.py)
├── config.py            # model, parameter pipeline (Tabel 11), semua lokasi berkas, pembacaan .env
│
├── ingest.py            # scrape: scraping + pembersihan | index: chunking + embedding + ChromaDB
├── embeddings.py        # gemini-embedding-001 (768 dimensi, dinormalisasi)
├── db.py                # koleksi ChromaDB (cosine)
├── guard.py             # pemeriksaan cakupan berbasis aturan (Tabel 10)
├── rag.py               # retrieval + ambang kemiripan + generasi Gemini (mode Tanya)
├── glossary.py          # Kamus Istilah tanpa AI
├── golden.py            # cek/ekspor/impor golden dataset dan lembar validasi pakar
│
├── data/
│   ├── knowledge/                   # BASIS PENGETAHUAN
│   │   ├── sources.json             #   input: daftar 41 halaman + topik (Tabel 2 BAB III)
│   │   ├── raw/*.html               #   hasil scrape: HTML asli (untuk --from-cache)
│   │   ├── tax_docs.json            #   hasil scrape: 41 dokumen bersih (skema Tabel 3 BAB III)
│   │   ├── scrape_report.json       #   hasil scrape: panjang teks, gambar yang tidak terambil
│   │   └── chunks.json              #   hasil index: 55 chunk yang di-embed
│   └── evaluation/                  # EVALUASI
│       ├── golden_dataset.json      #   70 butir data uji akhir: 56 dapat dijawab, 4 belum tersedia, 10 di luar cakupan (jangan dipakai menyetel sistem)
│       ├── dev_questions.json       #   20 pertanyaan pengembangan (hanya untuk kalibrasi/penyetelan; tidak dihitung di evaluasi utama)
│       └── lembar_validasi_golden.xlsx  # lembar untuk pakar
├── chroma_db/           # vector database persisten (hasil `ingest.py index`)
│
├── static/              # antarmuka web
│   ├── index.html
│   ├── css/style.css    # tema putih–biru–kuning, font Inter
│   ├── js/app.js        # riwayat sesi, mode Tanya/Kamus, FAQ
│   ├── img/logo-mark.svg
│   └── data/istilah.json  # isi Kamus Istilah (32 istilah)
│
├── .env                 # API key (tidak dibagikan); contoh di .env.example
└── requirements.txt
```

## Menjalankan

```powershell
cd D:\UNY\SKRIPSI\taxlink
.venv\Scripts\python -m pip install -r requirements.txt     # sekali saja
.venv\Scripts\python -m uvicorn main:app --reload
```

Buka http://127.0.0.1:8000 (dokumentasi API: http://127.0.0.1:8000/docs).

## Membangun ulang basis pengetahuan

```powershell
.venv\Scripts\python ingest.py scrape               # unduh 41 halaman (jeda 1 detik/halaman)
.venv\Scripts\python ingest.py scrape --from-cache  # olah ulang dari data/knowledge/raw tanpa mengunduh
.venv\Scripts\python ingest.py index                # 41 dokumen -> 55 chunk -> ChromaDB
.venv\Scripts\python rag.py Bagaimana cara mendapatkan kode otorisasi DJP?
```

## Golden dataset

```powershell
.venv\Scripts\python golden.py check
.venv\Scripts\python golden.py export
.venv\Scripts\python golden.py import data\evaluation\lembar_validasi_golden.xlsx
```

Sumber isi: `Revisi/Golden Dataset TaxLink - Revisi 17112026.xlsx` (lembar Golden Dataset). Setiap butir memiliki
`category` (kolom Kategori Evaluasi: `dapat_dijawab`, `belum_tersedia`, `di_luar_cakupan`) dan `type` (kolom Jenis
Pertanyaan: `faktual`, `prosedural`, `penalaran`, `multi_dokumen`; `null` = "Tidak berlaku" untuk butir belum tersedia dan di luar cakupan). RAGAS hanya dihitung
pada `category == "dapat_dijawab"` (fungsi `golden.ragas_items`). `import` juga dapat membaca workbook revisi tersebut
(lembar "Validasi Golden Dataset"). Versi lama 50 butir diarsipkan di `data/evaluation/_arsip/`.

## Tahap berikutnya

- Kalibrasi ambang kemiripan dan penyetelan guard/prompt dengan `dev_questions.json`
- `evaluate.py`: evaluasi RAGAS (judge Claude Sonnet 5.5) pada 56 butir `dapat_dijawab` di `golden_dataset.json`; 14 butir lain untuk pemeriksaan pakar
