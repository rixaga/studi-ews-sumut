#!/usr/bin/env python3
"""Bangun data Usulan Studi khusus v2.

- Titik Tahap I: disalin apa adanya dari data/sirine.geojson (sumber studi lama
  SEBARAN_SENSOR_DAN_SIREN.xlsx). data/sirine.geojson tidak ditulis ulang (v1 tetap).
- Titik Tahap II lama dibuang. Diganti baris Alternatif 1/2/3 pada lembar
  'Lokasi Tahap II' berkas Excel terbaru (kolom G/H). Baris tanpa X/Y sah dilewati,
  kecuali ada koordinat dari pengguna di data/v2/sumber/koordinat_dari_pengguna.json.
- Radius 1 km: buffer Tahap I disalin dari data/sirine_buffer_1km.geojson;
  buffer Tahap II dihitung di UTM 47N (EPSG:32647), resolution=24.
- Tambahan Tapanuli Utara dari Paparan Rakor 13 calon desa: hanya desa yang
  tidak ada sama sekali di lembar Lokasi Tahap II, di kantor kepala desa/lurah
  yang koordinatnya bersumber (bukan sentroid) dan lolos cek poligon HDX, atau override_hdx yang disetujui secara eksplisit.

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
from shapely.geometry import Point, mapping, shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
SIRINE_LAMA = ROOT / "data/sirine.geojson"
BUFFER_LAMA = ROOT / "data/sirine_buffer_1km.geojson"
SUMBER = ROOT / "data/v2/sumber/Titik_Penempatan_Sirine_PD_Banjir_koordinat.xlsx"
KELUARAN_TITIK = ROOT / "data/v2/sirine.geojson"
KELUARAN_BUFFER = ROOT / "data/v2/sirine_buffer_1km.geojson"
KELUARAN_SKIP = ROOT / "data/v2/sirine_tahap_ii_skipped.json"
SUMBER_RAKOR = ROOT / "data/v2/sumber/rakor_tapanuli_utara_13_calon_desa.json"
SUMBER_PENGGUNA = ROOT / "data/v2/sumber/koordinat_dari_pengguna.json"
ADM4 = ROOT / "data/wilayah/adm4_desa.geojson"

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


def rapikan_koordinat(mentah: str) -> str:
    """Seragamkan penulisan koordinat dari lembar: LU/LS/BT/BB, koma desimal,
    tanda baca sisa di ujung, dan salah ketik seperti 03. 0. "N."""
    s = mentah.replace("\u2032", "'").replace("\u2033", '"').replace("\u2019", "'").replace("\u201d", '"')
    s = re.sub(r"(\d+)\.\s*0\.\s*", r"\1.0", s)
    s = re.sub(r"\bLU\b", "N", s, flags=re.I)
    s = re.sub(r"\bLS\b", "S", s, flags=re.I)
    s = re.sub(r"\bBT\b", "E", s, flags=re.I)
    s = re.sub(r"\bBB\b", "W", s, flags=re.I)
    s = re.sub(r'(\d),(\d)', r"\1.\2", s)
    s = re.sub(r'"\s*([NSEW])', r'" \1', s)
    return s.strip().rstrip(";,. ").strip()


def dms_ke_dd(nilai):
    if nilai is None:
        return None, "kosong"
    if isinstance(nilai, (int, float)):
        return float(nilai), "angka"
    mentah = rapikan_koordinat(teks(nilai))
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


def dd_ke_dms(nilai: float, hemi_pos: str, hemi_neg: str) -> str:
    hemi = hemi_pos if nilai >= 0 else hemi_neg
    v = abs(nilai)
    derajat = int(v)
    sisa = (v - derajat) * 60
    menit = int(sisa)
    detik = (sisa - menit) * 60
    return f'{derajat}° {menit}\' {detik:.3f}" {hemi}'


def poligon_hdx(adm: dict, kab: str, kec: str, desa: str):
    for fitur in adm["features"]:
        properti = fitur["properties"]
        if (
            properti.get("adm2_name") == kab
            and properti.get("adm3_name") == kec
            and properti.get("adm4_name") == desa
        ):
            return shape(fitur["geometry"]), properti
    return None, None


def muat_rakor(jalur: Path, adm: dict, id_awal: int):
    data = json.loads(jalur.read_text(encoding="utf-8"))
    titik = []
    for offset, item in enumerate(data.get("ditambahkan") or []):
        lat = float(item["lat"])
        lon = float(item["lon"])
        if not di_sumut(lat, lon):
            raise SystemExit(f"Titik rakor di luar bbox Sumut: {item}")
        geom, _properti_hdx = poligon_hdx(
            adm, item["wadmkk"], item["hdx_adm3"], item["hdx_adm4"]
        )
        if geom is None:
            raise SystemExit(
                f"Poligon HDX tidak ketemu: {item['wadmkk']}/{item['hdx_adm3']}/{item['hdx_adm4']}"
            )
        di_dalam = geom.contains(Point(lon, lat))
        if not di_dalam and not item.get("override_hdx"):
            raise SystemExit(
                f"Titik rakor di luar poligon HDX {item['hdx_adm3']}/{item['hdx_adm4']}: {lat},{lon}"
            )
        if not di_dalam and item.get("override_hdx") and not item.get("catatan"):
            raise SystemExit(
                f"Override HDX tanpa catatan: {item['wadmkc']}/{item['wadmkd']}"
            )
        if not item.get("remark"):
            raise SystemExit(
                f"Titik rakor tanpa remark spesifik: {item.get('wadmkc')}/{item.get('wadmkd')}"
            )
        identitas = f"SRN-T2-{id_awal + offset:03d}"
        properti = {
            "id": identitas,
            "jenis": "sirine",
            "wadmkk": item["wadmkk"],
            "wadmkk_tampil": nama_tampil(item["wadmkk"]),
            "wadmkc": item["wadmkc"],
            "wadmkd": item["wadmkd"],
            "keterangan": "Titik Penempatan Sirine Peringatan",
            "alternatif": item.get("alternatif") or "Alternatif 1",
            "remark": item["remark"],
            "lokasi": item.get("lokasi") or item["remark"],
            "x_dms": dd_ke_dms(lon, "E", "W"),
            "y_dms": dd_ke_dms(lat, "N", "S"),
            "status": "usulan_studi",
            "status_sumber": item.get("sumber") or "Paparan Rakor 13 calon desa",
            "sumber": item.get("sumber") or "Paparan Rakor 13 calon desa",
            "confidence": item.get("confidence") or "",
            "sumber_koordinat": item.get("sumber_koordinat") or "",
            "tahap": "Tahap II",
        }
        if item.get("catatan"):
            properti["catatan"] = item["catatan"]
        if item.get("override_hdx"):
            properti["override_hdx"] = True
        titik.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": properti,
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lon, 8), round(lat, 8)],
                },
            }
        )
    return titik, data


def desa_hdx_yang_memuat(adm: dict, kab: str, lon: float, lat: float):
    titik = Point(lon, lat)
    for fitur in adm["features"]:
        properti = fitur["properties"]
        if properti.get("adm2_name") != kab:
            continue
        if shape(fitur["geometry"]).contains(titik):
            return properti
    return None


def muat_koordinat_pengguna(jalur: Path, sah: list, lewati: list, adm: dict, id_awal: int):
    data = json.loads(jalur.read_text(encoding="utf-8"))
    titik = []
    laporan = []
    sisa = list(lewati)
    for offset, item in enumerate(data.get("ditambahkan") or []):
        baris = item.get("baris_excel")
        sudah_sah = next((r for r in sah if r.get("baris_excel") == baris), None)
        if sudah_sah:
            laporan.append(
                {
                    "baris_excel": baris,
                    "status": "diabaikan_excel_sudah_punya_xy",
                    "wadmkc": item.get("wadmkc"),
                    "wadmkd": item.get("wadmkd"),
                }
            )
            continue
        cocok = next((r for r in sisa if r.get("baris_excel") == baris), None)
        if cocok is None:
            raise SystemExit(
                f"Koordinat pengguna baris {baris} tidak ketemu di baris Excel yang dilewati"
            )
        for kunci in ("wadmkk", "wadmkc", "wadmkd", "alternatif"):
            if item.get(kunci) and item[kunci] != cocok.get(kunci):
                raise SystemExit(
                    f"Koordinat pengguna baris {baris} tidak cocok kolom {kunci}: "
                    f"{item.get(kunci)!r} vs {cocok.get(kunci)!r}"
                )
        lat = float(item["lat"])
        lon = float(item["lon"])
        if not di_sumut(lat, lon):
            raise SystemExit(f"Koordinat pengguna di luar bbox Sumut: {item}")
        if not item.get("remark"):
            raise SystemExit(f"Koordinat pengguna tanpa remark spesifik: baris {baris}")
        geom, _ = poligon_hdx(
            adm,
            item.get("wadmkk") or cocok["wadmkk"],
            item.get("hdx_adm3") or cocok["wadmkc"],
            item.get("hdx_adm4") or cocok["wadmkd"],
        )
        di_dalam = bool(geom and geom.contains(Point(lon, lat)))
        aktual = desa_hdx_yang_memuat(adm, cocok["wadmkk"], lon, lat)
        if not di_dalam and not item.get("tetap_jika_luar_poligon"):
            raise SystemExit(
                f"Koordinat pengguna di luar poligon HDX {item.get('hdx_adm3')}/{item.get('hdx_adm4')}: {lat},{lon}"
            )
        catatan = item.get("catatan") or ""
        if not di_dalam:
            if aktual:
                nama = f"{aktual.get('adm4_name')}, Kec. {aktual.get('adm3_name')}"
            else:
                nama = "desa HDX tidak teridentifikasi"
            otomatis = (
                f"Di luar poligon HDX {item.get('hdx_adm4') or cocok['wadmkd']} "
                f"(jatuh di {nama}); koordinat dari Putra tetap dipakai."
            )
            catatan = catatan or otomatis
        identitas = f"SRN-T2-{id_awal + offset:03d}"
        properti = {
            "id": identitas,
            "jenis": "sirine",
            "wadmkk": cocok["wadmkk"],
            "wadmkk_tampil": cocok["wadmkk_tampil"],
            "wadmkc": cocok["wadmkc"],
            "wadmkd": cocok["wadmkd"],
            "keterangan": cocok.get("keterangan") or "Titik Penempatan Sirine Peringatan",
            "alternatif": cocok["alternatif"],
            "remark": item["remark"],
            "lokasi": item.get("lokasi") or item["remark"],
            "x_dms": dd_ke_dms(lon, "E", "W"),
            "y_dms": dd_ke_dms(lat, "N", "S"),
            "baris_excel": baris,
            "status": "usulan_studi",
            "status_sumber": str(SUMBER.relative_to(ROOT)),
            "sumber": item.get("sumber") or "Lembar Lokasi Tahap II, koordinat dari Putra",
            "sumber_koordinat": item.get("sumber_koordinat") or "",
            "confidence": item.get("confidence") or "",
            "tahap": "Tahap II",
            "koordinat_dari_pengguna": True,
        }
        if catatan:
            properti["catatan"] = catatan
        if not di_dalam:
            properti["override_hdx"] = True
            if aktual:
                properti["cek_adm3_name"] = aktual.get("adm3_name")
                properti["cek_adm4_name"] = aktual.get("adm4_name")
                if aktual.get("adm4_pcode"):
                    properti["cek_adm4_pcode"] = aktual.get("adm4_pcode")
        titik.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": properti,
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lon, 8), round(lat, 8)],
                },
            }
        )
        sisa = [r for r in sisa if r.get("baris_excel") != baris]
        laporan.append(
            {
                "id": identitas,
                "baris_excel": baris,
                "wadmkc": cocok["wadmkc"],
                "wadmkd": cocok["wadmkd"],
                "alternatif": cocok["alternatif"],
                "lat": lat,
                "lon": lon,
                "di_dalam_poligon_hdx": di_dalam,
                "hdx_aktual": (
                    f"{aktual.get('adm3_name')}/{aktual.get('adm4_name')}" if aktual else None
                ),
                "confidence": properti.get("confidence"),
            }
        )
    return titik, sisa, data, laporan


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

    if not SUMBER_RAKOR.exists():
        print(f"Berkas rakor hilang: {SUMBER_RAKOR}", file=sys.stderr)
        return 1
    if not ADM4.exists():
        print(f"Berkas adm4 hilang: {ADM4}", file=sys.stderr)
        return 1
    adm4 = json.loads(ADM4.read_text(encoding="utf-8"))
    id_awal_rakor = max(
        (int(f["properties"]["id"].split("-")[-1]) for f in tahap_ii),
        default=0,
    ) + 1
    rakor, data_rakor = muat_rakor(SUMBER_RAKOR, adm4, id_awal_rakor)
    # Desa rakor yang kini sudah tercantum di lembar Excel tidak ditambahkan lagi.
    def _n(x):
        return re.sub(r"[^a-z0-9]", "", (x or "").lower())
    di_excel = {(_n(r["wadmkc"]), _n(r["wadmkd"])) for r in sah + lewati}
    rakor_dobel = [f for f in rakor if (_n(f["properties"]["wadmkc"]), _n(f["properties"]["wadmkd"])) in di_excel]
    for f in rakor_dobel:
        print(f"  rakor dilewati, sudah ada di Excel: {f['properties']['wadmkc']}/{f['properties']['wadmkd']}")
    rakor = [f for f in rakor if f not in rakor_dobel]
    if not SUMBER_PENGGUNA.exists():
        print(f"Berkas koordinat pengguna hilang: {SUMBER_PENGGUNA}", file=sys.stderr)
        return 1
    id_awal_pengguna = max(
        [
            int(f["properties"]["id"].split("-")[-1])
            for f in tahap_ii + rakor
        ],
        default=0,
    ) + 1
    pengguna, lewati, data_pengguna, laporan_pengguna = muat_koordinat_pengguna(
        SUMBER_PENGGUNA, sah, lewati, adm4, id_awal_pengguna
    )
    buffer_rakor = []
    for fitur in rakor:
        identitas = fitur["properties"]["id"]
        lon, lat = fitur["geometry"]["coordinates"]
        buffer_rakor.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": {"id": identitas, "radius_m": 1000},
                "geometry": mapping(lingkaran(lon, lat)),
            }
        )

    buffer_pengguna = []
    for fitur in pengguna:
        identitas = fitur["properties"]["id"]
        lon, lat = fitur["geometry"]["coordinates"]
        buffer_pengguna.append(
            {
                "type": "Feature",
                "id": identitas,
                "properties": {"id": identitas, "radius_m": 1000},
                "geometry": mapping(lingkaran(lon, lat)),
            }
        )

    semua = tahap_i + tahap_ii + rakor + pengguna
    KELUARAN_TITIK.parent.mkdir(parents=True, exist_ok=True)
    KELUARAN_TITIK.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "name": "sirine",
                "catatan": (
                    "Usulan studi v2: Titik Tahap I disalin dari data/sirine.geojson (studi lama). "
                    "Titik Tahap II lama dibuang dan diganti dari lembar Lokasi Tahap II. "
                    "Ditambah titik Paparan Rakor 13 calon desa untuk desa Tapanuli Utara "
                    "yang tidak ada di Excel, di kantor kepala desa/lurah bersumber. "
                    "Baris Excel tanpa X/Y dapat dilengkapi koordinat dari pengguna. "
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
                "features": buffer_i + buffer_baru + buffer_rakor + buffer_pengguna,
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
        "rakor_sumber": str(SUMBER_RAKOR.relative_to(ROOT)),
        "rakor_ditambahkan": [
            {
                "id": f["properties"]["id"],
                "wadmkc": f["properties"]["wadmkc"],
                "wadmkd": f["properties"]["wadmkd"],
                "lat": f["geometry"]["coordinates"][1],
                "lon": f["geometry"]["coordinates"][0],
                "confidence": f["properties"].get("confidence"),
            }
            for f in rakor
        ],
        "rakor_dilewati": data_rakor.get("dilewati") or [],
        "rakor_excel_tanpa_xy_tidak_ditambah": data_rakor.get("excel_tanpa_xy_tidak_ditambah") or [],
        "koordinat_pengguna_sumber": str(SUMBER_PENGGUNA.relative_to(ROOT)),
        "koordinat_pengguna_ditambahkan": laporan_pengguna,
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
    print(f"Rakor ditambahkan: {len(rakor)}")
    for fitur in rakor:
        lon, lat = fitur["geometry"]["coordinates"]
        print(
            f"  {fitur['properties']['id']} {fitur['properties']['wadmkc']}/"
            f"{fitur['properties']['wadmkd']} {lat},{lon} "
            f"confidence={fitur['properties'].get('confidence')}"
        )
    print(f"Rakor dilewati: {len(data_rakor.get('dilewati') or [])}")
    for item in data_rakor.get("dilewati") or []:
        print(f"  skip {item.get('wadmkc')}/{item.get('wadmkd')} — {item.get('alasan')}")
    print(f"Koordinat pengguna ditambahkan: {len(pengguna)}")
    for item in laporan_pengguna:
        print(
            f"  {item.get('id')} baris {item.get('baris_excel')} "
            f"{item.get('wadmkc')}/{item.get('wadmkd')} {item.get('alternatif')} "
            f"{item.get('lat')},{item.get('lon')} "
            f"hdx_dalam={item.get('di_dalam_poligon_hdx')} "
            f"hdx_aktual={item.get('hdx_aktual')}"
        )
    print(f"total v2: {len(semua)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
