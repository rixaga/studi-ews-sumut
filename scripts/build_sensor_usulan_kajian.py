#!/usr/bin/env python3
"""Cocokkan sensor usulan kajian (lembar SENSOR, LOKASI SIRINE DAN SENSOR.xlsx,
folder Rakor 11 Des 2026, versi Drive 17 Des 2026) dengan koordinat yang ada.

- "Rencana Sensor yang Diusulkan": dicocokkan ke data/sensor.geojson
  (keterangan Rencana) menurut kabupaten/kota dan remark. Koordinat diambil dari sana.
- "PDA usulan 2027": lembar tidak memuat koordinat dan tidak ada sumber lain di repo.
- Usulan sensor baru Buku Studi Kelayakan Serdang Bedagai R3 (23 Des 2026, Tabel 3.20):
  baru berupa ruas, lokasi definitif menunggu survei sensor.

Koordinat tidak ditebak. Keluaran: data/v2/sensor_usulan_kajian.json.
Butuh openpyxl.
"""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
SUMBER = ROOT / "data/v2/sumber/LOKASI_SIRINE_DAN_SENSOR.xlsx"
SENSOR = ROOT / "data/sensor.geojson"
KELUARAN = ROOT / "data/v2/sensor_usulan_kajian.json"

JENIS_USULAN = {"Rencana Sensor yang Diusulkan", "PDA usulan 2027"}

SERGAI_BUKU = [
    {"kode": "S-1", "ruas": "Sungai Belutu di hulu Desa Tegal Sari, Kecamatan Dolok Masihul",
     "jenis": "AWLR radar dan ARR", "desa_terlindungi": "Tegal Sari, Sei Rampah, Pekan Tanjung Beringin"},
    {"kode": "S-2", "ruas": "Saluran irigasi sekunder PTPN II Kebun Melati menuju Sungai Tontong",
     "jenis": "AWLR radar", "desa_terlindungi": "Melati II"},
    {"kode": "S-3", "ruas": "Saluran irigasi sekunder PTPN II Tanah Raja",
     "jenis": "AWLR radar", "desa_terlindungi": "Sei Buluh"},
]


def norm(s) -> str:
    return " ".join(str(s or "").lower().split())


def main():
    wb = load_workbook(SUMBER, data_only=True)
    ws = wb["SENSOR"]
    kab = jenis = None
    baris = []
    for i, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if r[1]:
            kab = str(r[1]).strip()
        if r[2]:
            jenis = str(r[2]).strip()
        if r[3] and jenis in JENIS_USULAN:
            baris.append({"baris_sumber": i, "kab_kota": kab, "jenis": jenis, "nama": str(r[3]).strip()})

    rencana = [f for f in json.loads(SENSOR.read_text(encoding="utf-8"))["features"]
               if f["properties"].get("keterangan") == "Rencana"]
    indeks = {}
    for f in rencana:
        p = f["properties"]
        indeks.setdefault((norm(p["wadmkk"]), norm(p["remark"])), []).append(f)

    berkoordinat, tanpa = [], []
    for b in baris:
        cocok = indeks.get((norm(b["kab_kota"]), norm(b["nama"])), [])
        if b["jenis"] == "Rencana Sensor yang Diusulkan" and len(cocok) == 1:
            p = cocok[0]["properties"]
            lon, lat = cocok[0]["geometry"]["coordinates"]
            berkoordinat.append({**b, "id_peta": p["id"], "kecamatan": p["wadmkc"], "desa": p["wadmkd"],
                                 "lat": lat, "lon": lon, "x_dms": p["x_dms"], "y_dms": p["y_dms"],
                                 "asal_koordinat": "data/sensor.geojson (desk study, SEBARAN_SENSOR_DAN_SIREN.xlsx)"})
        else:
            alasan = ("lembar tidak memuat koordinat; tidak ada sumber koordinat lain"
                      if b["jenis"] == "PDA usulan 2027" else f"cocok {len(cocok)} titik di sensor.geojson")
            tanpa.append({**b, "alasan": alasan})
    for s in SERGAI_BUKU:
        tanpa.append({"kab_kota": "Serdang Bedagai", "jenis": "Usulan sensor baru (Buku Studi Kelayakan R3)",
                      "nama": f"{s['kode']} {s['ruas']}", "perangkat": s["jenis"],
                      "ruas": s["ruas"], "desa_terlindungi": s["desa_terlindungi"],
                      "alasan": "baru berupa ruas; lokasi definitif menunggu survei sensor (Tabel 3.20)"})

    KELUARAN.write_text(json.dumps({
        "sumber": "LOKASI SIRINE DAN SENSOR.xlsx lembar SENSOR (folder 20261211_Rakor Pembahasan Titik Sirine & "
                  "Sensor Eksisting, versi Drive 17 Des 2026); Buku Studi Kelayakan EWS Serdang Bedagai R3 23 Des 2026",
        "jumlah_berkoordinat": len(berkoordinat),
        "jumlah_tanpa_koordinat": len(tanpa),
        "berkoordinat": berkoordinat,
        "tanpa_koordinat": tanpa,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("berkoordinat", len(berkoordinat), "tanpa koordinat", len(tanpa))
    for t in tanpa:
        print("  -", t["kab_kota"], "|", t["jenis"], "|", t["nama"])


if __name__ == "__main__":
    main()
