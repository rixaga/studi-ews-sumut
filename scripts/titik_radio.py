#!/usr/bin/env python3
"""Susun data/v2/radio/titik_sirine_radio.json dari lapisan peta utama.

- Tahap I: semua titik Hasil survei (data/v2/titik_hasil_survei.geojson), final.
- Tahap II: titik Alternatif 1 pada data/v2/sirine.geojson (termasuk tambahan
  Rakor Tapanuli Utara dan koordinat dari pengguna). Alternatif 1 yang belum
  berkoordinat diambil dari data/v2/sirine_tahap_ii_skipped.json dan dicatat
  sebagai titik tanpa koordinat.

Jalankan setelah build_titik_hasil_survei.py dan build_usulan_studi_v2.py.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HASIL = ROOT / "data/v2/titik_hasil_survei.geojson"
SIRINE = ROOT / "data/v2/sirine.geojson"
SKIP = ROOT / "data/v2/sirine_tahap_ii_skipped.json"
KELUARAN = ROOT / "data/v2/radio/titik_sirine_radio.json"


def main():
    titik = []
    for f in json.loads(HASIL.read_text())["features"]:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        titik.append({
            "tahap": "Tahap I", "kab_kota": p["kab_kota"], "kecamatan": p["kecamatan"], "desa": p["desa"],
            "nama": p["nama"], "lon": lon, "lat": lat,
            "asal_titik": f"Final Tahap I, peta utama {p['id']}", "catatan": p.get("catatan") or "",
        })
    alt1 = [f for f in json.loads(SIRINE.read_text())["features"]
            if f["properties"]["tahap"] == "Tahap II" and f["properties"]["alternatif"] == "Alternatif 1"]
    alt1.sort(key=lambda f: (f["properties"].get("baris_excel") or 9999, f["properties"]["id"]))
    for f in alt1:
        p = f["properties"]
        lon, lat = f["geometry"]["coordinates"]
        asal = f"Tahap II Alternatif 1, peta utama {p['id']}"
        if p.get("sumber"):
            asal += f" ({p['sumber']})"
        titik.append({
            "tahap": "Tahap II", "kab_kota": p["wadmkk"], "kecamatan": p.get("wadmkc"), "desa": p.get("wadmkd"),
            "nama": p.get("remark"), "lon": lon, "lat": lat, "asal_titik": asal, "catatan": p.get("catatan") or "",
        })
    skip = json.loads(SKIP.read_text())
    lewat = next(v for v in skip.values() if isinstance(v, list))
    for x in lewat:
        if x.get("alternatif") != "Alternatif 1":
            continue
        titik.append({
            "tahap": "Tahap II", "kab_kota": x["wadmkk"], "kecamatan": x.get("wadmkc"), "desa": x.get("wadmkd"),
            "nama": x.get("remark"), "lon": None, "lat": None,
            "asal_titik": f"Tahap II Alternatif 1 baris {x.get('baris_excel')}, belum berkoordinat", "catatan": "",
        })
    for i, t in enumerate(titik, start=1):
        t["id"] = f"RAD-{i:03d}"
    KELUARAN.write_text(json.dumps({
        "sumber": "Peta utama v2: titik_hasil_survei.geojson (Tahap I) dan sirine.geojson Alternatif 1 (Tahap II); "
                  "lembar Titik Penempatan Sirine PD Banjir koordinat.xlsx versi Drive 3 Des 2026 20.40 WIB",
        "aturan": "Tahap I (final): titik Hasil survei peta utama. Tahap II (belum final): Alternatif 1 tiap desa, "
                  "termasuk tambahan Rakor Tapanuli Utara.",
        "titik": titik,
    }, ensure_ascii=False, indent=1))
    from collections import Counter
    print(len(titik), Counter((t["tahap"], t["lat"] is not None) for t in titik))


if __name__ == "__main__":
    main()
