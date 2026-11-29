#!/usr/bin/env python3
"""Bangun GeoJSON Titik Hasil Survei (kolom ditetapkan) plus radius 1 km.

Sumber: data/v2/sumber/Titik_Penempatan_Sirine_PD_Banjir_koordinat.xlsx
Lembar: Lokasi Tahap I dan Lokasi Tahap II (skema kolom sama).

Lapisan peta memakai hanya 'Titik yang Ditetapkan untuk Rencana Penempatan Sirine'
(kolom I/J/K) yang koordinatnya sah di bbox Sumatera Utara. Baris tanpa koordinat
atau di luar bbox tidak ditebak; tercatat di data/v2/titik_hasil_survei_skipped.json.

Radius 1 km dihitung di UTM zona 47N (EPSG:32647), sama seperti scripts/cakupan_sirine.py.
Butuh openpyxl, shapely, dan pyproj.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
SUMBER = ROOT / "data/v2/sumber/Titik_Penempatan_Sirine_PD_Banjir_koordinat.xlsx"
KELUARAN_TITIK = ROOT / "data/v2/titik_hasil_survei.geojson"
KELUARAN_RADIUS = ROOT / "data/v2/titik_hasil_survei_buffer_1km.geojson"
KELUARAN_SKIP = ROOT / "data/v2/titik_hasil_survei_skipped.json"

LAT_MIN, LAT_MAX = -0.5, 4.5
LON_MIN, LON_MAX = 97.0, 100.5

DMS = re.compile(
    r"""^\s*(-)?\s*(\d+(?:[.,]\d+)?)\s*[°º]\s*
        (\d+(?:[.,]\d+)?)?\s*['’′]?\s*
        (\d+(?:[.,]\d+)?)?\s*["”″]?\s*
        ([NSEW])?\s*$""",
    re.I | re.X,
)
DMS_SPASI = re.compile(
    r"^\s*(-)?\s*(\d+(?:[.,]\d+)?)\s+(\d+(?:[.,]\d+)?)\s+(\d+(?:[.,]\d+)?)\s*([NSEW])?\s*$",
    re.I,
)


def teks(nilai) -> str:
    if nilai is None:
        return ""
    return str(nilai).strip()


def dms_ke_dd(nilai):
    if nilai is None:
        return None, "kosong"
    if isinstance(nilai, (int, float)):
        return float(nilai), "angka"
    mentah = teks(nilai)
    if not mentah:
        return None, "kosong"
    try:
        return float(mentah.replace(",", ".")), "desimal"
    except ValueError:
        pass
    cocok = DMS.match(mentah) or DMS_SPASI.match(mentah)
    if not cocok:
        return None, f"tidak terbaca: {mentah}"
    tanda, derajat, menit, detik, hemisfer = cocok.groups()
    angka = float(derajat.replace(",", "."))
    angka += (float(menit.replace(",", ".")) if menit else 0.0) / 60.0
    angka += (float(detik.replace(",", ".")) if detik else 0.0) / 3600.0
    if tanda:
        angka = -angka
    if hemisfer:
        huruf = hemisfer.upper()
        if huruf in ("S", "W"):
            angka = -abs(angka)
        elif huruf in ("N", "E"):
            angka = abs(angka)
    return angka, "dms"


def di_sumut(lat: float, lon: float) -> bool:
    return LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX


def nama_tahap(lembar: str) -> str:
    if "II" in lembar.upper().replace(" ", ""):
        return "Tahap II"
    if "I" in lembar.upper():
        return "Tahap I"
    return lembar


def lingkaran(lon: float, lat: float):
    ke_utm = Transformer.from_crs(4326, 32647, always_xy=True).transform
    ke_wgs = Transformer.from_crs(32647, 4326, always_xy=True).transform
    titik = transform(ke_utm, shape({"type": "Point", "coordinates": [lon, lat]}))
    return transform(ke_wgs, titik.buffer(1000, resolution=24))


def muat_ditetapkan(jalur: Path):
    wb = load_workbook(jalur, data_only=True)
    sah = []
    lewati = []
    grup = []
    for ws in wb.worksheets:
        kab = kec = desa = ket = ""
        grup_kini = None
        for baris in range(2, (ws.max_row or 1) + 1):
            nilai = [ws.cell(baris, kolom).value for kolom in range(1, 12)]
            if all(item in (None, "") for item in nilai):
                continue
            a, b, c, d, _e, _f, _g, _h, i, j, k = nilai
            if teks(a):
                kab = teks(a)
            if teks(b):
                kec = teks(b)
                if not teks(c):
                    desa = ""
            if teks(c):
                desa = teks(c)
            if teks(d):
                ket = teks(d)
                grup_kini = {
                    "lembar": ws.title,
                    "tahap": nama_tahap(ws.title),
                    "baris_awal": baris,
                    "kab_kota": kab,
                    "kecamatan": kec,
                    "desa": desa,
                    "keterangan": ket,
                    "punya_ditetapkan": False,
                }
                grup.append(grup_kini)
            if not (teks(i) or j not in (None, "") or k not in (None, "")):
                continue
            if grup_kini is not None:
                grup_kini["punya_ditetapkan"] = True
            nama = teks(i)
            lon, sumber_lon = dms_ke_dd(j)
            lat, sumber_lat = dms_ke_dd(k)
            rekaman = {
                "lembar": ws.title,
                "tahap": nama_tahap(ws.title),
                "baris_sumber": baris,
                "kab_kota": kab,
                "kecamatan": kec,
                "desa": desa,
                "keterangan": ket,
                "nama": nama,
                "x_dms": teks(j) or None,
                "y_dms": teks(k) or None,
            }
            if lon is None or lat is None:
                rekaman["alasan"] = f"koordinat tidak lengkap (X: {sumber_lon}, Y: {sumber_lat})"
                lewati.append(rekaman)
                continue
            if di_sumut(lat, lon):
                pass
            elif di_sumut(lon, lat):
                lat, lon = lon, lat
                rekaman["koordinat_ditukar"] = True
            else:
                rekaman["alasan"] = f"di luar bbox Sumatera Utara (lat={lat}, lon={lon})"
                lewati.append(rekaman)
                continue
            rekaman["lat"] = round(lat, 7)
            rekaman["lon"] = round(lon, 7)
            sah.append(rekaman)
    tanpa_ditetapkan = [item for item in grup if not item["punya_ditetapkan"]]
    return sah, lewati, tanpa_ditetapkan, [ws.title for ws in wb.worksheets]


def main() -> int:
    if not SUMBER.exists():
        print(f"Berkas sumber hilang: {SUMBER}", file=sys.stderr)
        return 1
    sah, lewati, tanpa_ditetapkan, lembar = muat_ditetapkan(SUMBER)
    fitur = []
    radius = []
    for indeks, item in enumerate(sah, start=1):
        identitas = f"THS-{indeks:03d}"
        properti = {
            "id": identitas,
            "nama": item["nama"],
            "kab_kota": item["kab_kota"],
            "kecamatan": item["kecamatan"],
            "desa": item["desa"],
            "keterangan": item["keterangan"],
            "tahap": item["tahap"],
            "lembar": item["lembar"],
            "x_dms": item["x_dms"],
            "y_dms": item["y_dms"],
            "baris_sumber": item["baris_sumber"],
            "jenis": "titik_hasil_survei",
        }
        if item.get("koordinat_ditukar"):
            properti["koordinat_ditukar"] = True
        fitur.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": properti,
                "geometry": {"type": "Point", "coordinates": [item["lon"], item["lat"]]},
            }
        )
        poligon = lingkaran(item["lon"], item["lat"])
        radius.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": {"id": identitas, "radius_m": 1000},
                "geometry": mapping(poligon),
            }
        )

    KELUARAN_TITIK.parent.mkdir(parents=True, exist_ok=True)
    titik = {
        "type": "FeatureCollection",
        "name": "Titik Hasil Survei",
        "sumber": str(SUMBER.relative_to(ROOT)),
        "catatan": (
            "Titik dari kolom 'Titik yang Ditetapkan untuk Rencana Penempatan Sirine' "
            "(I/J/K). Koordinat diubah dari DMS ke WGS84. Baris tanpa koordinat sah tidak disertakan."
        ),
        "features": fitur,
    }
    KELUARAN_TITIK.write_text(json.dumps(titik, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    buffer_fc = {
        "type": "FeatureCollection",
        "name": "Radius Titik Hasil Survei 1 km",
        "features": radius,
    }
    KELUARAN_RADIUS.write_text(json.dumps(buffer_fc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    laporan = {
        "sumber": str(SUMBER.relative_to(ROOT)),
        "lembar": lembar,
        "ditetapkan_sah": len(sah),
        "ditetapkan_per_lembar": dict(Counter(item["lembar"] for item in sah)),
        "ditetapkan_per_kabupaten": dict(Counter(item["kab_kota"] for item in sah)),
        "ditetapkan_dilewati": lewati,
        "lokasi_tanpa_titik_ditetapkan": tanpa_ditetapkan,
    }
    KELUARAN_SKIP.write_text(json.dumps(laporan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"titik sah: {len(sah)}")
    print("per lembar:", laporan["ditetapkan_per_lembar"])
    print("per kab/kota:", laporan["ditetapkan_per_kabupaten"])
    print(f"ditetapkan dilewati: {len(lewati)}")
    print(f"lokasi tanpa kolom ditetapkan: {len(tanpa_ditetapkan)}")
    for item in lewati:
        print(
            f"  skip {item['lembar']} baris {item['baris_sumber']}: "
            f"{item['kab_kota']}/{item['kecamatan']}/{item['desa']} "
            f"{item['nama']!r} — {item['alasan']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
