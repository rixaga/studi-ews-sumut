#!/usr/bin/env python3
"""Bangun data Usulan Studi khusus v2.

- Titik Tahap I: disalin apa adanya dari data/sirine.geojson (sumber studi lama
  SEBARAN_SENSOR_DAN_SIREN.xlsx). data/sirine.geojson tidak ditulis ulang (v1 tetap).
- Titik Tahap II lama dibuang. Diganti baris Alternatif 1/2/3 pada lembar
  'Lokasi Tahap II' berkas Excel terbaru (kolom G/H). Baris tanpa X/Y sah dilewati.
- Radius 1 km: buffer Tahap I disalin dari data/sirine_buffer_1km.geojson;
  buffer Tahap II dihitung di UTM 47N (EPSG:32647), resolution=24.

Keluaran:
  data/v2/sirine.geojson
  data/v2/sirine_buffer_1km.geojson
  data/v2/sirine_tahap_ii_skipped.json
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

from openpyxl import load_workbook
from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
SIRINE_LAMA = ROOT / "data/sirine.geojson"
BUFFER_LAMA = ROOT / "data/sirine_buffer_1km.geojson"
SUMBER = ROOT / "data/v2/sumber/Titik_Penempatan_Sirine_PD_Banjir_koordinat.xlsx"
KELUARAN_TITIK = ROOT / "data/v2/sirine.geojson"
KELUARAN_BUFFER = ROOT / "data/v2/sirine_buffer_1km.geojson"
KELUARAN_SKIP = ROOT / "data/v2/sirine_tahap_ii_skipped.json"

LAT_MIN, LAT_MAX = -0.5, 4.5
LON_MIN, LON_MAX = 97.0, 100.5

TAHAP_I_KAB = {
    "Kota Medan",
    "Deli Serdang",
    "Kota Binjai",
    "Langkat",
    "Kota Tebing Tinggi",
    "Serdang Bedagai",
}

NAMA_TAMPIL = {
    "Kota Padang Sidempuan": "Kota Padangsidimpuan",
    "Kota Padangsidimpuan": "Kota Padangsidimpuan",
}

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


def parse_pasangan(x, y):
    lon, sumber_lon = dms_ke_dd(x)
    lat, sumber_lat = dms_ke_dd(y)
    if lon is None or lat is None:
        return None, None, f"koordinat tidak lengkap (X: {sumber_lon}, Y: {sumber_lat})", False
    ditukar = False
    if di_sumut(lat, lon):
        pass
    elif di_sumut(lon, lat):
        lat, lon = lon, lat
        ditukar = True
    else:
        return None, None, f"di luar bbox Sumatera Utara (lat={lat}, lon={lon})", False
    return lat, lon, None, ditukar


def lingkaran(lon: float, lat: float):
    ke_utm = Transformer.from_crs(4326, 32647, always_xy=True).transform
    ke_wgs = Transformer.from_crs(32647, 4326, always_xy=True).transform
    titik = transform(ke_utm, shape({"type": "Point", "coordinates": [lon, lat]}))
    return transform(ke_wgs, titik.buffer(1000, resolution=24))


def normalisasi_alt(nilai: str) -> str:
    n = re.sub(r"\s+", " ", (nilai or "").strip())
    if re.search(r"alternatif\s*1\b", n, re.I) or n == "1":
        return "Alternatif 1"
    if re.search(r"alternatif\s*2\b", n, re.I) or n == "2":
        return "Alternatif 2"
    if re.search(r"alternatif\s*3\b", n, re.I) or n == "3":
        return "Alternatif 3"
    return n


def nama_tampil(kab: str) -> str:
    return NAMA_TAMPIL.get(kab, kab)


def muat_tahap_ii(jalur: Path):
    wb = load_workbook(jalur, data_only=True)
    if "Lokasi Tahap II" not in wb.sheetnames:
        raise SystemExit("Lembar 'Lokasi Tahap II' tidak ada")
    ws = wb["Lokasi Tahap II"]
    kab = kec = desa = ket = ""
    sah = []
    lewati = []
    for baris in range(2, (ws.max_row or 1) + 1):
        nilai = [ws.cell(baris, kolom).value for kolom in range(1, 12)]
        if all(item in (None, "") for item in nilai):
            continue
        a, b, c, d, e, f, g, h, _i, _j, _k = nilai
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
        alt_mentah = teks(e)
        if not alt_mentah and g in (None, "") and h in (None, "") and f in (None, ""):
            continue
        alt = normalisasi_alt(alt_mentah)
        nama = teks(f)
        rekaman = {
            "baris_excel": baris,
            "wadmkk": kab,
            "wadmkk_tampil": nama_tampil(kab),
            "wadmkc": kec,
            "wadmkd": desa,
            "keterangan": ket or "Titik Penempatan Sirine Peringatan",
            "alternatif": alt,
            "remark": nama,
            "x_dms": teks(g) or None,
            "y_dms": teks(h) or None,
        }
        lat, lon, alasan, ditukar = parse_pasangan(g, h)
        if lat is None:
            rekaman["alasan"] = alasan
            lewati.append(rekaman)
            continue
        rekaman["lat"] = lat
        rekaman["lon"] = lon
        if ditukar:
            rekaman["koordinat_ditukar"] = True
        sah.append(rekaman)
    return sah, lewati


def main() -> int:
    if not SIRINE_LAMA.exists() or not BUFFER_LAMA.exists():
        print("Berkas usulan studi v1 hilang", file=sys.stderr)
        return 1
    if not SUMBER.exists():
        print(f"Berkas sumber hilang: {SUMBER}", file=sys.stderr)
        return 1

    lama = json.loads(SIRINE_LAMA.read_text(encoding="utf-8"))
    buffer_lama = json.loads(BUFFER_LAMA.read_text(encoding="utf-8"))
    buffer_lama_map = {str(f["properties"]["id"]): f for f in buffer_lama["features"]}

    tahap_i = []
    dibuang_lama = []
    for fitur in lama["features"]:
        kab = fitur["properties"].get("wadmkk") or ""
        if kab in TAHAP_I_KAB:
            salin = deepcopy(fitur)
            salin["properties"]["tahap"] = "Tahap I"
            tahap_i.append(salin)
        else:
            dibuang_lama.append(
                {
                    "id": fitur["properties"].get("id"),
                    "wadmkk": kab,
                    "wadmkc": fitur["properties"].get("wadmkc"),
                    "wadmkd": fitur["properties"].get("wadmkd"),
                    "alternatif": fitur["properties"].get("alternatif"),
                    "remark": fitur["properties"].get("remark"),
                }
            )

    sah, lewati = muat_tahap_ii(SUMBER)
    tahap_ii = []
    buffer_baru = []
    for indeks, item in enumerate(sah, start=1):
        identitas = f"SRN-T2-{indeks:03d}"
        properti = {
            "id": identitas,
            "jenis": "sirine",
            "wadmkk": item["wadmkk"],
            "wadmkk_tampil": item["wadmkk_tampil"],
            "wadmkc": item["wadmkc"],
            "wadmkd": item["wadmkd"],
            "keterangan": item["keterangan"],
            "alternatif": item["alternatif"],
            "remark": item["remark"],
            "x_dms": item["x_dms"] or "",
            "y_dms": item["y_dms"] or "",
            "baris_excel": item["baris_excel"],
            "status": "usulan_studi",
            "status_sumber": str(SUMBER.relative_to(ROOT)),
            "tahap": "Tahap II",
        }
        if item.get("koordinat_ditukar"):
            properti["koordinat_ditukar"] = True
        tahap_ii.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": properti,
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(item["lon"], 8), round(item["lat"], 8)],
                },
            }
        )
        buffer_baru.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": {"id": identitas, "radius_m": 1000},
                "geometry": mapping(lingkaran(item["lon"], item["lat"])),
            }
        )

    buffer_i = []
    hilang_buffer = []
    for fitur in tahap_i:
        identitas = str(fitur["properties"]["id"])
        if identitas in buffer_lama_map:
            buffer_i.append(deepcopy(buffer_lama_map[identitas]))
        else:
            lon, lat = fitur["geometry"]["coordinates"]
            buffer_i.append(
                {
                    "type": "Feature",
                    "id": identitas,
                    "properties": {"id": identitas, "radius_m": 1000},
                    "geometry": mapping(lingkaran(lon, lat)),
                }
            )
            hilang_buffer.append(identitas)

    semua = tahap_i + tahap_ii
    KELUARAN_TITIK.parent.mkdir(parents=True, exist_ok=True)
    KELUARAN_TITIK.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "name": "sirine",
                "catatan": (
                    "Usulan studi v2: Titik Tahap I disalin dari data/sirine.geojson (studi lama). "
                    "Titik Tahap II lama dibuang dan diganti dari lembar Lokasi Tahap II. "
                    "Berkas ini hanya untuk v2; v1 tetap memakai data/sirine.geojson."
                ),
                "features": semua,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    KELUARAN_BUFFER.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "name": "Radius sirine 1 km",
                "features": buffer_i + buffer_baru,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def hitung(fitur, kunci="wadmkk"):
        per = {}
        for f in fitur:
            kab = f["properties"].get(kunci) or "—"
            alt = f["properties"].get("alternatif") or "(kosong)"
            per.setdefault(kab, Counter())[alt] += 1
        return {k: dict(v) for k, v in per.items()}

    laporan = {
        "sumber_excel": str(SUMBER.relative_to(ROOT)),
        "sumber_tahap_i": str(SIRINE_LAMA.relative_to(ROOT)),
        "tahap_i_disalin": len(tahap_i),
        "tahap_i_per_kabupaten": dict(Counter(f["properties"]["wadmkk"] for f in tahap_i)),
        "tahap_i_per_alternatif": dict(Counter(f["properties"].get("alternatif") or "(kosong)" for f in tahap_i)),
        "tahap_ii_lama_dibuang": len(dibuang_lama),
        "tahap_ii_lama_per_kabupaten": dict(Counter(item["wadmkk"] for item in dibuang_lama)),
        "tahap_ii_baru": len(tahap_ii),
        "tahap_ii_baru_per_kabupaten": hitung(tahap_ii),
        "tahap_ii_baru_per_alternatif": dict(Counter(f["properties"]["alternatif"] for f in tahap_ii)),
        "tahap_ii_dilewati": lewati,
        "buffer_tahap_i_tidak_ketemu": hilang_buffer,
        "total_v2": len(semua),
    }
    KELUARAN_SKIP.write_text(json.dumps(laporan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Tahap I disalin: {len(tahap_i)}")
    print("  per kab:", laporan["tahap_i_per_kabupaten"])
    print("  per alt:", laporan["tahap_i_per_alternatif"])
    print(f"Tahap II lama dibuang: {len(dibuang_lama)}")
    print("  per kab:", laporan["tahap_ii_lama_per_kabupaten"])
    print(f"Tahap II baru: {len(tahap_ii)}")
    print("  per kab/alt:", laporan["tahap_ii_baru_per_kabupaten"])
    print("  per alt:", laporan["tahap_ii_baru_per_alternatif"])
    print(f"Tahap II dilewati: {len(lewati)}")
    for item in lewati:
        print(
            f"  skip baris {item['baris_excel']}: {item['wadmkk']}/{item['wadmkc']}/{item['wadmkd'] or '—'} "
            f"{item['alternatif']!r} {item['remark']!r} — {item['alasan']}"
        )
    print(f"total v2: {len(semua)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
