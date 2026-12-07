#!/usr/bin/env python3
"""Susun data/v2/radio/titik_sirine_radio.json dari lapisan peta utama.

Tahap I dan Tahap II: semua titik Hasil survei (data/v2/titik_hasil_survei.geojson),
yaitu kolom "Titik yang Ditetapkan untuk Rencana Penempatan Sirine" di lembar.
Tahap I final sejak 3 Des 2026, Tahap II sejak lembar 7 Des 2026.

Jalankan setelah build_titik_hasil_survei.py.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HASIL = ROOT / "data/v2/titik_hasil_survei.geojson"
KELUARAN = ROOT / "data/v2/radio/titik_sirine_radio.json"


def main():
    fitur = json.loads(HASIL.read_text())["features"]
    fitur.sort(key=lambda f: (f["properties"]["tahap"] != "Tahap I", f["properties"]["id"]))
    titik = []
    for f in fitur:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        titik.append({
            "tahap": p["tahap"], "kab_kota": p["kab_kota"], "kecamatan": p["kecamatan"], "desa": p["desa"],
            "nama": p["nama"], "lon": lon, "lat": lat,
            "asal_titik": f"Hasil survei {p['tahap']}, peta utama {p['id']}", "catatan": p.get("catatan") or "",
        })
    for i, t in enumerate(titik, start=1):
        t["id"] = f"RAD-{i:03d}"
    KELUARAN.write_text(json.dumps({
        "sumber": "Peta utama v2: titik_hasil_survei.geojson; lembar Titik Penempatan Sirine & Checklist "
                  "Proposal Daerah PD Banjir koordinat.xlsx versi Drive 7 Des 2026 09.56 WIB",
        "aturan": "Tahap I dan Tahap II: titik Hasil survei (kolom Titik yang Ditetapkan) di peta utama.",
        "titik": titik,
    }, ensure_ascii=False, indent=1))
    print(len(titik), Counter((t["tahap"], t["lat"] is not None) for t in titik))


if __name__ == "__main__":
    main()
