#!/usr/bin/env python3
"""Bangun GeoJSON Titik Hasil Survei (kolom ditetapkan) dan
Titik Usulan Tahap II Alternatif 1, plus radius 1 km.

Sumber: data/v2/sumber/Titik_Penempatan_Sirine_PD_Banjir_koordinat.xlsx
Lembar: Lokasi Tahap I dan Lokasi Tahap II (skema kolom sama).

Titik Hasil Survei: hanya kolom I/J/K yang koordinatnya sah di bbox Sumatera Utara.
Pengecualian eksplisit: desa Badak Bejuang (Kota Tebing Tinggi) — jika koordinat
ditetapkan mengarah ke Jl. Orangutan, diganti perkiraan IPAL/pasar
(lat 3.333083, lon 99.162371). Baris tanpa koordinat sah tidak ditebak.

Titik Usulan Tahap II: Alternatif 1 untuk grup yang belum punya titik ditetapkan.
Koordinat lembar dipakai jika sah; jika kosong, kantor lurah/desa/camat dari
sumber terbuka yang tercatat di KANTOR_DICARI. Koordinat tidak diada-adakan;
sentroid poligon tidak dipakai sebagai pengganti kantor.

Radius 1 km dihitung di UTM zona 47N (EPSG:32647), sama seperti scripts/cakupan_sirine.py.
Butuh openpyxl, shapely, dan pyproj.
"""

from __future__ import annotations

import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from pyproj import Transformer
from shapely.geometry import Point, mapping, shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
TAHAP_FINAL = {"Tahap I", "Tahap II"}  # Tahap II final per lembar 7 Des 2026
SUMBER = ROOT / "data/v2/sumber/Titik_Penempatan_Sirine_PD_Banjir_koordinat.xlsx"
KOORDINAT_PENGGUNA = ROOT / "data/v2/sumber/koordinat_dari_pengguna.json"
KOORDINAT_TAMBAHAN = (
    json.loads(KOORDINAT_PENGGUNA.read_text(encoding="utf-8")).get("ditambahkan", [])
    if KOORDINAT_PENGGUNA.exists() else []
)
ADM4 = ROOT / "data/wilayah/adm4_desa.geojson"
KELUARAN_TITIK = ROOT / "data/v2/titik_hasil_survei.geojson"
KELUARAN_RADIUS = ROOT / "data/v2/titik_hasil_survei_buffer_1km.geojson"
KELUARAN_SKIP = ROOT / "data/v2/titik_hasil_survei_skipped.json"
KELUARAN_TAHAP_II = ROOT / "data/v2/titik_usulan_tahap_ii.geojson"
KELUARAN_TAHAP_II_RADIUS = ROOT / "data/v2/titik_usulan_tahap_ii_buffer_1km.geojson"
KELUARAN_TAHAP_II_SKIP = ROOT / "data/v2/titik_usulan_tahap_ii_skipped.json"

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

# IPAL Badak Bejuang / area Pasar Inpres, Jl. Gurami (perkiraan yang sudah dipakai sebelumnya).
OVERRIDE_BADAK_BEJUANG = {
    "lat": 3.333083,
    "lon": 99.162371,
    "nama": "IPAL Badak Bejuang (Pasar Inpres / Jl. Gurami)",
    "kepercayaan": "sedang",
    "catatan": "override per Putra 30 Nov; lokasi IPAL/pasar, perkiraan",
}
# Koordinat Alternatif 1 lembar untuk Jl. Orangutan No. 1 (bukan lokasi yang diminta).
ORANGUTAN_BADAK_BEJUANG = {
    "lat": 3.331388888888889,
    "lon": 99.16222222222223,
    "x_dms": '99° 9\' 44.000" E',
    "y_dms": '3° 19\' 53.000" N',
    "nama": "Jl. Orangutan No. 1",
}
ORANGUTAN_JARAK_M = 120.0

# Kantor yang dicari dari sumber terbuka, hanya jika Alternatif 1 tidak punya koordinat sah
# atau koordinat lembar terbukti salah (Sipange = duplikat Kantor Camat Badiri).
KANTOR_DICARI = {
    ("kota padang sidempuan", "padang sidempuan batunadua", "batunadua julu"): {
        "nama": "Kantor Kelurahan Batunadua Julu",
        "lat": 1.427511,
        "lon": 99.292713,
        "sumber": "Google Maps / Exa place (plus code C7HV+234, Batunadua Julu)",
        "kepercayaan": "tinggi",
    },
    ("kota padang sidempuan", "padang sidempuan tenggara", "manunggang jae"): {
        "nama": "Kantor Camat Padangsidimpuan Tenggara",
        "lat": 1.325743,
        "lon": 99.316692,
        "sumber": "Google Maps / Exa (Jl. Jati Raya Kelurahan No.1, Pijarkoling)",
        "kepercayaan": "tinggi",
        "catatan": "A1 adalah kantor camat; titik berada di kelurahan Pijor Koling, di luar poligon Manunggang Jae",
    },
    ("tapanuli utara", "pahae jae", "setia"): {
        "nama": "Kantor Desa Setia",
        "lat": 1.776255,
        "lon": 99.127347,
        "sumber": "Google Maps / Exa (Jl. Tarutung–Sipirok No.75, listing KANTOR DESA SETIA KECAMATAN PAHAE JAE)",
        "kepercayaan": "sedang",
        "catatan": "listing bernama Kantor Desa Setia, tetapi titik jatuh di poligon Parsaoran Nainggolan (desa tetangga)",
    },
    ("tapanuli utara", "tarutung", "hutatoruan vi"): {
        "nama": "Kantor Kelurahan Hutatoruan VI",
        "lat": 2.024894,
        "lon": 98.956779,
        "sumber": "Google Maps / Exa (plus code 2XF4+XP2)",
        "kepercayaan": "sedang",
        "catatan": "listing bernama Kantor Kelurahan Hutatoruan VI; alamat/poligon HDX menunjuk Hutagalung Siwaluompu",
    },
    ("tapanuli tengah", "pandan", "sibuluan nauli"): {
        "nama": "Kantor Lurah Sibuluan Nauli",
        "lat": 1.716936,
        "lon": 98.823904,
        "sumber": "Google Maps / Exa (plus code PR8F+QHC, Jl. Kapt. Tandean, Sibuluan Nauli)",
        "kepercayaan": "tinggi",
    },
}

# Koreksi koordinat lembar Alternatif 1 yang terbukti salah.
KOREKSI_KANTOR = {
    ("tapanuli tengah", "tukka", "sipange"): {
        "nama": "Kantor Kelurahan Sipange",
        "lat": 1.666412,
        "lon": 98.87024,
        "sumber": "Google Maps / Exa (plus code MV8C+H39, Sipange, Tukka); mengganti koordinat lembar yang identik dengan Kantor Camat Badiri di Lopian",
        "kepercayaan": "tinggi",
        "catatan": "koordinat Alternatif 1 pada lembar (1.605772, 98.852014 / 98° 51' 7.250\" E, 1° 36' 20.779\" N) sama dengan Kantor Camat Badiri (Lopian); diganti dengan kantor kelurahan di dalam poligon Sipange",
        "lat_lembar": 1.6057719444444445,
        "lon_lembar": 98.85201388888888,
    },
}

KAB_ALIAS = {
    "kota padang sidempuan": "kota padangsidimpuan",
    "padang sidempuan": "kota padangsidimpuan",
    "kota padangsidimpuan": "kota padangsidimpuan",
}
KEC_ALIAS = {
    "bahorok": "bohorok",
    "padang sidempuan batunadua": "padangsidimpuan batunadua",
    "padang sidempuan tenggara": "padangsidimpuan tenggara",
    "muara batangtoru": "muara batang toru",
    "baktiraja": "bakti raja",
    "pijarkoling": "pijor koling",
}
DESA_ALIAS = {
    "titipapan": "titi papan",
    "dalu x a": "dalu 10 a",
    "dalu xa": "dalu 10 a",
    "seliitur tasik": "sei litur tasik",
    "hutatoruan vi": "huta toruan vi",
    "hutatoruan vii": "huta toruan vii",
    "aek ristop hutatoruan vii": "huta toruan vii",
    "aek siansimun": "aek sian simun",
    "kelurahan tualang": "tualang",
    "simare mare": "simare mare",
    "sarulla": "pasar sarulla",
    "klambir lima kebun": "klambir lima kebon",
    "tanjung garbus i": "tanjung garbus satu",
    "tanjung garbus 1": "tanjung garbus satu",
}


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


def normalisasi(nilai: str) -> str:
    teks_n = (nilai or "").lower().strip()
    teks_n = unicodedata.normalize("NFKD", teks_n)
    teks_n = re.sub(r"[^a-z0-9]+", " ", teks_n)
    return re.sub(r"\s+", " ", teks_n).strip()


def padat(nilai: str) -> str:
    return normalisasi(nilai).replace(" ", "")


def kab_norm(nilai: str) -> str:
    n = normalisasi(nilai)
    return KAB_ALIAS.get(n, n)


def kec_norm(nilai: str) -> str:
    n = normalisasi(nilai)
    return KEC_ALIAS.get(n, n)


def desa_norm(nilai: str) -> str:
    n = normalisasi(nilai)
    n = re.sub(r"^(kelurahan|desa)\s+", "", n)
    return DESA_ALIAS.get(n, n)


def kunci_grup(kab: str, kec: str, desa: str) -> tuple[str, str, str]:
    return (normalisasi(kab), normalisasi(kec), normalisasi(desa))


def jarak_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def adalah_badak_bejuang(kab: str, desa: str) -> bool:
    return "badak bejuang" in normalisasi(desa) and "tebing tinggi" in normalisasi(kab)


def koordinat_orangutan(lat: float, lon: float, nama: str) -> bool:
    if "orangutan" in normalisasi(nama):
        return True
    return jarak_m(lat, lon, ORANGUTAN_BADAK_BEJUANG["lat"], ORANGUTAN_BADAK_BEJUANG["lon"]) <= ORANGUTAN_JARAK_M


def pakai_override_badak(item: dict) -> dict:
    """Jika ditetapkan Badak Bejuang mengarah ke Jl. Orangutan, ganti ke IPAL/pasar."""
    if not adalah_badak_bejuang(item.get("kab_kota", ""), item.get("desa", "")):
        return item
    lat, lon = item.get("lat"), item.get("lon")
    if lat is None or lon is None:
        return item
    if not koordinat_orangutan(lat, lon, item.get("nama") or ""):
        return item
    hasil = dict(item)
    hasil["lat_lembar"] = lat
    hasil["lon_lembar"] = lon
    hasil["nama_lembar"] = item.get("nama")
    hasil["x_dms_lembar"] = item.get("x_dms")
    hasil["y_dms_lembar"] = item.get("y_dms")
    hasil["lat"] = OVERRIDE_BADAK_BEJUANG["lat"]
    hasil["lon"] = OVERRIDE_BADAK_BEJUANG["lon"]
    hasil["nama"] = OVERRIDE_BADAK_BEJUANG["nama"]
    hasil["kepercayaan"] = OVERRIDE_BADAK_BEJUANG["kepercayaan"]
    hasil["catatan"] = OVERRIDE_BADAK_BEJUANG["catatan"]
    hasil["sumber"] = "override per Putra 30 Nov (IPAL Badak Bejuang / Pasar Inpres, Jl. Gurami)"
    hasil["override"] = "badak_bejuang_ipal"
    return hasil


def muat_adm4(jalur: Path):
    if not jalur.exists():
        return []
    data = json.loads(jalur.read_text(encoding="utf-8"))
    hasil = []
    for ft in data.get("features") or []:
        properti = ft.get("properties") or {}
        geometri = shape(ft["geometry"])
        hasil.append(
            {
                "adm2": properti.get("adm2_name") or "",
                "adm3": properti.get("adm3_name") or "",
                "adm4": properti.get("adm4_name") or "",
                "n2": kab_norm(properti.get("adm2_name") or ""),
                "n3": kec_norm(properti.get("adm3_name") or ""),
                "n4": desa_norm(properti.get("adm4_name") or ""),
                "p2": padat(kab_norm(properti.get("adm2_name") or "")),
                "p3": padat(kec_norm(properti.get("adm3_name") or "")),
                "p4": padat(desa_norm(properti.get("adm4_name") or "")),
                "g": geometri,
            }
        )
    return hasil


def kab_cocok(n_sheet: str, fitur: dict) -> bool:
    k = kab_norm(n_sheet)
    pk = padat(k)
    return fitur["n2"] == k or fitur["p2"] == pk or fitur["p2"].endswith(pk) or pk.endswith(fitur["p2"])


def kec_cocok(n_sheet: str, fitur: dict) -> bool:
    c = kec_norm(n_sheet)
    if not c:
        return False
    pc = padat(c)
    return fitur["n3"] == c or fitur["p3"] == pc or c in fitur["n3"] or fitur["n3"] in c


def cocokkan_poligon(adm: list, kab: str, kec: str, desa: str):
    d = desa_norm(desa)
    if not d:
        return None, "desa kosong"
    pd = padat(d)
    dalam_kab = [f for f in adm if kab_cocok(kab, f)]
    if not dalam_kab:
        return None, f"kabupaten tidak ketemu ({kab_norm(kab)})"

    def pilih(kandidat, cara):
        if not kandidat:
            return None, cara
        if len(kandidat) == 1:
            return kandidat[0], cara
        kec_m = [f for f in kandidat if kec_cocok(kec, f)]
        if len(kec_m) == 1:
            return kec_m[0], cara + "+kec"
        if kec_m:
            return kec_m[0], f"{cara}+kec ambiguous {len(kec_m)}"
        return kandidat[0], f"{cara} ambiguous {len(kandidat)}"

    exact = [f for f in dalam_kab if f["n4"] == d or f["p4"] == pd]
    if exact:
        return pilih(exact, "exact")
    token = [f for f in dalam_kab if set(f["n4"].split()) == set(d.split())]
    if token:
        return pilih(token, "tokens")
    return None, "desa tidak ketemu"


def poligon_berisi(adm: list, lat: float, lon: float):
    titik = Point(lon, lat)
    hits = [f for f in adm if f["g"].covers(titik) or f["g"].intersects(titik)]
    return hits


def periksa_poligon(adm: list, kab: str, kec: str, desa: str, lat: float, lon: float):
    match, cara = cocokkan_poligon(adm, kab, kec, desa)
    hits = poligon_berisi(adm, lat, lon)
    actual = ", ".join(f"{h['adm2']}/{h['adm3']}/{h['adm4']}" for h in hits) or None
    if match is None:
        return {
            "dalam_poligon": None,
            "poligon_desa": None,
            "cara_cocok": cara,
            "poligon_aktual": actual,
        }
    di_dalam = bool(match["g"].covers(Point(lon, lat)) or match["g"].intersects(Point(lon, lat)))
    return {
        "dalam_poligon": di_dalam,
        "poligon_desa": f"{match['adm2']}/{match['adm3']}/{match['adm4']}",
        "cara_cocok": cara,
        "poligon_aktual": actual,
    }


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


def muat_lembar(jalur: Path):
    wb = load_workbook(jalur, data_only=True)
    ditetapkan = []
    lewati_ditetapkan = []
    grup = []
    for ws in wb.worksheets:
        kab = kec = desa = ket = ""
        grup_kini = None
        for baris in range(2, (ws.max_row or 1) + 1):
            nilai = [ws.cell(baris, kolom).value for kolom in range(1, 12)]
            if all(item in (None, "") for item in nilai):
                continue
            a, b, c, d, e, f, g, h, i, j, k = nilai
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
                    "alternatif": [],
                }
                grup.append(grup_kini)
            alt = {
                "baris": baris,
                "alternatif": teks(e),
                "nama": teks(f),
                "x_dms": teks(g) or None,
                "y_dms": teks(h) or None,
            }
            lat, lon, alasan, ditukar = parse_pasangan(g, h)
            if lat is not None:
                alt["lat"] = lat
                alt["lon"] = lon
                if ditukar:
                    alt["koordinat_ditukar"] = True
            elif teks(g) or teks(h):
                alt["alasan"] = alasan
            if grup_kini is not None and teks(e):
                grup_kini["alternatif"].append(alt)

            if not (teks(i) or j not in (None, "") or k not in (None, "")):
                continue
            if grup_kini is not None:
                grup_kini["punya_ditetapkan"] = True
            nama = teks(i)
            lat_i, lon_i, alasan_i, ditukar_i = parse_pasangan(j, k)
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
            if lat_i is None:
                rekaman["alasan"] = alasan_i
                rekaman["_grup"] = grup_kini
                lewati_ditetapkan.append(rekaman)
                continue
            if ditukar_i:
                rekaman["koordinat_ditukar"] = True
            rekaman["lat"] = lat_i
            rekaman["lon"] = lon_i
            ditetapkan.append(rekaman)
    # Tahap I sudah final: titik ditetapkan tanpa koordinat memakai koordinat
    # alternatif di grup yang sama bila namanya identik (mis. Berngam,
    # "Bundaran Perumahan" = Alternatif 1). Tahap II tetap tidak ditebak.
    sisa = []
    for rek in lewati_ditetapkan:
        g = rek.pop("_grup", None)
        cocok = None
        if g and rek.get("nama"):
            cocok = next((a for a in g["alternatif"] if a.get("lat") is not None
                          and padat(a.get("nama") or "") == padat(rek["nama"])), None)
        tambahan = None
        if not cocok:
            tambahan = next((e for e in KOORDINAT_TAMBAHAN if e.get("baris_excel") == rek["baris_sumber"]
                             and rek["lembar"] == "Lokasi Tahap II"), None)
        if tambahan:
            rek.update(lat=float(tambahan["lat"]), lon=float(tambahan["lon"]), x_dms=None, y_dms=None,
                       sumber=f"lembar {rek['lembar']} baris {rek['baris_sumber']}: kolom ditetapkan tanpa koordinat, "
                              f"koordinat dari {KOORDINAT_PENGGUNA.relative_to(ROOT)} ({tambahan.get('sumber_koordinat', '')})",
                       kepercayaan=tambahan.get("confidence") or "sedang")
            if tambahan.get("catatan"):
                rek["catatan"] = tambahan["catatan"]
            rek.pop("alasan", None)
            ditetapkan.append(rek)
            continue
        if cocok:
            rek.update(lat=cocok["lat"], lon=cocok["lon"], x_dms=cocok["x_dms"], y_dms=cocok["y_dms"],
                       sumber=f"lembar {rek['lembar']} baris {rek['baris_sumber']}: kolom ditetapkan tanpa koordinat, "
                              f"koordinat dari {cocok['alternatif']} bernama sama (baris {cocok['baris']})")
            rek.pop("alasan", None)
            ditetapkan.append(rek)
        else:
            sisa.append(rek)
    # Tahap I final sejak 3 Des 2026, Tahap II sejak lembar 7 Des 2026.
    for rek in [r for r in ditetapkan if r["tahap"] not in TAHAP_FINAL]:
        ditetapkan.remove(rek)
        sisa.append(dict(rek, alasan="Tahap II belum dinyatakan final"))
    # Baris ditetapkan tanpa nama di desa yang juga punya baris ditetapkan bernama
    # adalah pecahan baris yang sama (mis. Huta Lombang: koordinat di baris
    # Alternatif 1, nama di baris Alternatif 2). Yang tanpa nama dibuang.
    bernama = {(r["lembar"], r["kab_kota"], r["kecamatan"], r["desa"]) for r in ditetapkan if r.get("nama")}
    for rek in [r for r in ditetapkan if not r.get("nama")
                and (r["lembar"], r["kab_kota"], r["kecamatan"], r["desa"]) in bernama]:
        ditetapkan.remove(rek)
        sisa.append(dict(rek, alasan="baris ditetapkan tanpa nama; desa ini sudah punya titik ditetapkan bernama"))
    ditetapkan.sort(key=lambda r: (r["lembar"], r["baris_sumber"]))
    return ditetapkan, sisa, grup, [ws.title for ws in wb.worksheets]


def kepercayaan_dari_poligon(info: dict, dasar: str) -> str:
    if info.get("dalam_poligon") is True:
        return dasar
    if info.get("dalam_poligon") is False:
        aktual = info.get("poligon_aktual") or ""
        # beda kabupaten → rendah
        if aktual and info.get("poligon_desa"):
            kab_cocok_nama = info["poligon_desa"].split("/")[0]
            kab_aktual = aktual.split("/")[0]
            if kab_cocok_nama and kab_aktual and kab_cocok_nama != kab_aktual:
                return "rendah"
        return "sedang"
    return "sedang"


def feature_point(identitas: str, lon: float, lat: float, properti: dict) -> dict:
    return {
        "type": "Feature",
        "id": identitas,
        "properties": {"id": identitas, **properti},
        "geometry": {"type": "Point", "coordinates": [round(lon, 7), round(lat, 7)]},
    }


def feature_buffer(identitas: str, lon: float, lat: float, tahap: str | None = None) -> dict:
    properti = {"id": identitas, "radius_m": 1000}
    if tahap:
        properti["tahap"] = tahap
    return {
        "type": "Feature",
        "id": identitas,
        "properties": properti,
        "geometry": mapping(lingkaran(lon, lat)),
    }


def bangun_hasil_survei(sah_mentah: list, lewati: list, grup: list, adm: list):
    override_diterapkan = []
    sah = []
    for item in sah_mentah:
        baru = pakai_override_badak(item)
        if baru.get("override"):
            override_diterapkan.append(
                {
                    "desa": baru["desa"],
                    "kab_kota": baru["kab_kota"],
                    "baris_sumber": baru["baris_sumber"],
                    "nama_lembar": baru.get("nama_lembar"),
                    "lat_lembar": baru.get("lat_lembar"),
                    "lon_lembar": baru.get("lon_lembar"),
                    "x_dms_lembar": baru.get("x_dms_lembar"),
                    "y_dms_lembar": baru.get("y_dms_lembar"),
                    "nama_override": baru["nama"],
                    "lat_override": baru["lat"],
                    "lon_override": baru["lon"],
                    "catatan": baru["catatan"],
                }
            )
        sah.append(baru)

    fitur = []
    radius = []
    diluar = []
    for indeks, item in enumerate(sah, start=1):
        identitas = f"THS-{indeks:03d}"
        info = periksa_poligon(adm, item["kab_kota"], item["kecamatan"], item["desa"], item["lat"], item["lon"])
        kepercayaan = item.get("kepercayaan") or kepercayaan_dari_poligon(info, "tinggi")
        sumber = item.get("sumber") or (
            f"lembar {item['lembar']} kolom I/J/K baris {item['baris_sumber']}"
        )
        catatan = item.get("catatan")
        if info["dalam_poligon"] is False:
            catatan = (catatan + "; " if catatan else "") + (
                f"koordinat di luar poligon {info['poligon_desa']}"
                + (f"; aktual {info['poligon_aktual']}" if info["poligon_aktual"] else "")
            )
            diluar.append(
                {
                    "id": identitas,
                    "kab_kota": item["kab_kota"],
                    "kecamatan": item["kecamatan"],
                    "desa": item["desa"],
                    "nama": item["nama"],
                    "lat": item["lat"],
                    "lon": item["lon"],
                    "poligon_desa": info["poligon_desa"],
                    "poligon_aktual": info["poligon_aktual"],
                }
            )
        properti = {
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
            "kepercayaan": kepercayaan,
            "sumber": sumber,
            "dalam_poligon": info["dalam_poligon"],
            "poligon_desa": info["poligon_desa"],
        }
        if catatan:
            properti["catatan"] = catatan
        if item.get("koordinat_ditukar"):
            properti["koordinat_ditukar"] = True
        if item.get("override"):
            properti["override"] = item["override"]
            properti["lat_lembar"] = item.get("lat_lembar")
            properti["lon_lembar"] = item.get("lon_lembar")
        fitur.append(feature_point(identitas, item["lon"], item["lat"], properti))
        radius.append(feature_buffer(identitas, item["lon"], item["lat"], item.get("tahap")))

    tanpa = [g for g in grup if not g["punya_ditetapkan"]]
    laporan = {
        "sumber": str(SUMBER.relative_to(ROOT)),
        "lembar": sorted({g["lembar"] for g in grup}),
        "ditetapkan_sah": len(sah),
        "ditetapkan_per_lembar": dict(Counter(item["tahap"] if False else item["lembar"] for item in sah)),
        "ditetapkan_per_kabupaten": dict(Counter(item["kab_kota"] for item in sah)),
        "ditetapkan_dilewati": lewati,
        "lokasi_tanpa_titik_ditetapkan": [
            {k: g[k] for k in ("lembar", "tahap", "baris_awal", "kab_kota", "kecamatan", "desa", "keterangan")}
            for g in tanpa
        ],
        "di_luar_poligon": diluar,
        "override_badak_bejuang": {
            "aturan": (
                "Jika kolom ditetapkan desa Badak Bejuang (Kota Tebing Tinggi) mengarah ke "
                "Jl. Orangutan, koordinat diganti ke perkiraan IPAL/pasar."
            ),
            "koordinat_orangutan_lembar_alternatif_1": ORANGUTAN_BADAK_BEJUANG,
            "koordinat_override_ipal": {
                "lat": OVERRIDE_BADAK_BEJUANG["lat"],
                "lon": OVERRIDE_BADAK_BEJUANG["lon"],
                "nama": OVERRIDE_BADAK_BEJUANG["nama"],
                "kepercayaan": OVERRIDE_BADAK_BEJUANG["kepercayaan"],
                "catatan": OVERRIDE_BADAK_BEJUANG["catatan"],
            },
            "diterapkan_pada_fitur": override_diterapkan,
            "catatan": (
                "Pada berkas sumber saat skrip ini dijalankan, kolom I/J/K Badak Bejuang kosong, "
                "jadi override belum merubah fitur Titik Hasil Survei. Alternatif 1 lembar adalah "
                "Jl. Orangutan No. 1 pada koordinat yang tercatat di atas."
            ),
        },
    }
    return fitur, radius, laporan


def alternatif_1(grup: dict) -> dict | None:
    for alt in grup.get("alternatif") or []:
        if normalisasi(alt.get("alternatif") or "").replace(" ", "") in {"alternatif1", "1"}:
            return alt
        if (alt.get("alternatif") or "").strip().lower() == "alternatif 1":
            return alt
    return None


def bangun_tahap_ii(grup: list, adm: list):
    kandidat = [g for g in grup if g["tahap"] == "Tahap II" and not g["punya_ditetapkan"]]
    fitur = []
    radius = []
    unresolved = []
    dari_lembar = 0
    dari_cari = 0
    diluar = []
    rendah = []
    per_kab = Counter()
    indeks = 0

    for g in kandidat:
        a1 = alternatif_1(g) or {}
        nama_a1 = a1.get("nama") or ""
        kunci = kunci_grup(g["kab_kota"], g["kecamatan"], g["desa"])
        lat = lon = None
        sumber = None
        kepercayaan = None
        catatan = None
        asal = None
        nama = nama_a1 or "Alternatif 1"
        x_dms, y_dms = a1.get("x_dms"), a1.get("y_dms")
        ditukar = bool(a1.get("koordinat_ditukar"))
        baris = a1.get("baris") or g["baris_awal"]

        koreksi = KOREKSI_KANTOR.get(kunci)
        cari = KANTOR_DICARI.get(kunci)

        if koreksi:
            lat, lon = koreksi["lat"], koreksi["lon"]
            nama = koreksi["nama"]
            sumber = koreksi["sumber"]
            kepercayaan = koreksi["kepercayaan"]
            catatan = koreksi.get("catatan")
            asal = "koreksi_pencarian"
            dari_cari += 1
        elif a1.get("lat") is not None and a1.get("lon") is not None:
            lat, lon = a1["lat"], a1["lon"]
            sumber = f"lembar {g['lembar']} Alternatif 1 baris {baris}"
            asal = "lembar"
            dari_lembar += 1
        elif cari:
            lat, lon = cari["lat"], cari["lon"]
            nama = cari["nama"]
            sumber = cari["sumber"]
            kepercayaan = cari["kepercayaan"]
            catatan = cari.get("catatan")
            asal = "pencarian"
            dari_cari += 1
        else:
            alasan = "koordinat Alternatif 1 tidak lengkap atau kosong; kantor lurah/desa tidak ditemukan di sumber terbuka"
            if a1.get("alasan"):
                alasan = a1["alasan"] + "; kantor lurah/desa tidak ditemukan di sumber terbuka"
            unresolved.append(
                {
                    "lembar": g["lembar"],
                    "baris_awal": g["baris_awal"],
                    "kab_kota": g["kab_kota"],
                    "kecamatan": g["kecamatan"],
                    "desa": g["desa"] or None,
                    "nama_alternatif_1": nama_a1 or None,
                    "x_dms": x_dms,
                    "y_dms": y_dms,
                    "alasan": alasan,
                    "desa_bernama": bool(g["desa"]),
                }
            )
            continue

        info = periksa_poligon(adm, g["kab_kota"], g["kecamatan"], g["desa"], lat, lon)
        if kepercayaan is None:
            kepercayaan = kepercayaan_dari_poligon(info, "tinggi" if asal == "lembar" else "sedang")
        if info["dalam_poligon"] is False:
            tambahan = (
                f"koordinat di luar poligon {info['poligon_desa']}"
                + (f"; aktual {info['poligon_aktual']}" if info["poligon_aktual"] else "")
            )
            catatan = (catatan + "; " if catatan else "") + tambahan
            diluar.append(
                {
                    "kab_kota": g["kab_kota"],
                    "kecamatan": g["kecamatan"],
                    "desa": g["desa"],
                    "nama": nama,
                    "lat": lat,
                    "lon": lon,
                    "asal": asal,
                    "poligon_desa": info["poligon_desa"],
                    "poligon_aktual": info["poligon_aktual"],
                }
            )
        if kepercayaan == "rendah":
            rendah.append(
                {
                    "kab_kota": g["kab_kota"],
                    "kecamatan": g["kecamatan"],
                    "desa": g["desa"],
                    "nama": nama,
                    "lat": lat,
                    "lon": lon,
                    "catatan": catatan,
                }
            )

        indeks += 1
        identitas = f"T2A1-{indeks:03d}"
        per_kab[g["kab_kota"]] += 1
        properti = {
            "nama": nama,
            "kab_kota": g["kab_kota"],
            "kecamatan": g["kecamatan"],
            "desa": g["desa"],
            "keterangan": g["keterangan"],
            "tahap": "Tahap II",
            "lembar": g["lembar"],
            "alternatif": "Alternatif 1",
            "x_dms": x_dms,
            "y_dms": y_dms,
            "baris_sumber": baris,
            "jenis": "titik_usulan_tahap_ii",
            "status_penetapan": "belum_ditetapkan",
            "kepercayaan": kepercayaan,
            "sumber": sumber,
            "asal_koordinat": asal,
            "dalam_poligon": info["dalam_poligon"],
            "poligon_desa": info["poligon_desa"],
        }
        if catatan:
            properti["catatan"] = catatan
        if ditukar and asal == "lembar":
            properti["koordinat_ditukar"] = True
        fitur.append(feature_point(identitas, lon, lat, properti))
        radius.append(feature_buffer(identitas, lon, lat))

    named = [g for g in kandidat if g["desa"]]
    unnamed = [g for g in kandidat if not g["desa"]]
    laporan = {
        "sumber": str(SUMBER.relative_to(ROOT)),
        "grup_tahap_ii_tanpa_ditetapkan": len(kandidat),
        "desa_bernama": len(named),
        "baris_kecamatan_tanpa_nama_desa": len(unnamed),
        "digambar": len(fitur),
        "digambar_per_kabupaten": dict(per_kab),
        "dari_koordinat_lembar": dari_lembar,
        "dari_pencarian": dari_cari,
        "tidak_terselesaikan": unresolved,
        "di_luar_poligon": diluar,
        "kepercayaan_rendah": rendah,
        "baris_kecamatan_tanpa_nama_desa_rinci": [
            {
                "baris_awal": g["baris_awal"],
                "kab_kota": g["kab_kota"],
                "kecamatan": g["kecamatan"],
                "nama_alternatif_1": (alternatif_1(g) or {}).get("nama"),
                "punya_koordinat": (alternatif_1(g) or {}).get("lat") is not None,
            }
            for g in unnamed
        ],
    }
    return fitur, radius, laporan


def tulis_fc(jalur: Path, nama: str, fitur: list, extra: dict | None = None):
    data = {"type": "FeatureCollection", "name": nama, "features": fitur}
    if extra:
        data.update(extra)
    jalur.parent.mkdir(parents=True, exist_ok=True)
    jalur.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    if not SUMBER.exists():
        print(f"Berkas sumber hilang: {SUMBER}", file=sys.stderr)
        return 1
    ditetapkan, lewati, grup, lembar = muat_lembar(SUMBER)
    adm = muat_adm4(ADM4)

    fitur, radius, laporan = bangun_hasil_survei(ditetapkan, lewati, grup, adm)
    laporan["lembar"] = lembar
    tulis_fc(
        KELUARAN_TITIK,
        "Titik Hasil Survei",
        fitur,
        {
            "sumber": str(SUMBER.relative_to(ROOT)),
            "catatan": (
                "Titik dari kolom 'Titik yang Ditetapkan untuk Rencana Penempatan Sirine' "
                "(I/J/K). Koordinat diubah dari DMS ke WGS84. Baris tanpa koordinat sah tidak disertakan. "
                "Override eksplisit: Badak Bejuang / Jl. Orangutan → IPAL/pasar (lihat skipped)."
            ),
        },
    )
    tulis_fc(KELUARAN_RADIUS, "Radius Titik Hasil Survei 1 km", radius)
    KELUARAN_SKIP.write_text(json.dumps(laporan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    fitur2, radius2, laporan2 = bangun_tahap_ii(grup, adm)
    tulis_fc(
        KELUARAN_TAHAP_II,
        "Titik Usulan Tahap II (Alternatif 1, belum ditetapkan)",
        fitur2,
        {
            "sumber": str(SUMBER.relative_to(ROOT)),
            "catatan": (
                "Alternatif 1 untuk lokasi Tahap II yang belum punya titik ditetapkan. "
                "Koordinat lembar dipakai jika sah; jika kosong, kantor lurah/desa/camat dari sumber terbuka. "
                "Koordinat tidak diada-adakan."
            ),
        },
    )
    tulis_fc(KELUARAN_TAHAP_II_RADIUS, "Radius Titik Usulan Tahap II 1 km", radius2)
    KELUARAN_TAHAP_II_SKIP.write_text(json.dumps(laporan2, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"titik sah ditetapkan: {len(fitur)}")
    print("per lembar:", laporan["ditetapkan_per_lembar"])
    print("per kab/kota:", laporan["ditetapkan_per_kabupaten"])
    print(f"ditetapkan dilewati: {len(lewati)}")
    print(f"lokasi tanpa kolom ditetapkan: {len(laporan['lokasi_tanpa_titik_ditetapkan'])}")
    print(f"ditetapkan di luar poligon: {len(laporan['di_luar_poligon'])}")
    print(f"override Badak Bejuang diterapkan: {len(laporan['override_badak_bejuang']['diterapkan_pada_fitur'])}")
    for item in lewati:
        print(
            f"  skip {item['lembar']} baris {item['baris_sumber']}: "
            f"{item['kab_kota']}/{item['kecamatan']}/{item['desa']} "
            f"{item['nama']!r} — {item['alasan']}"
        )
    print(f"titik usulan tahap II: {len(fitur2)}")
    print("tahap II per kab:", laporan2["digambar_per_kabupaten"])
    print(f"  dari lembar: {laporan2['dari_koordinat_lembar']}, dari pencarian: {laporan2['dari_pencarian']}")
    print(f"  tidak terselesaikan: {len(laporan2['tidak_terselesaikan'])}")
    for item in laporan2["tidak_terselesaikan"]:
        print(
            f"  unresolved {item['kab_kota']}/{item['kecamatan']}/{item['desa'] or '—'} "
            f"A1={item['nama_alternatif_1']!r} — {item['alasan']}"
        )
    pk = next((f for f in fitur if (f["properties"].get("desa") or "") == "Pekan Kuala"), None)
    if pk:
        print(
            f"Pekan Kuala ADA: {pk['properties']['id']} "
            f"{pk['geometry']['coordinates'][1]}, {pk['geometry']['coordinates'][0]} "
            f"nama={pk['properties']['nama']!r} dalam_poligon={pk['properties']['dalam_poligon']}"
        )
    else:
        print("Pekan Kuala TIDAK ADA pada Titik Hasil Survei")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
