#!/usr/bin/env python3
"""Peta cakupan (coverage) VHF dari tiap kantor BPBD dan repeater rekomendasi,
mirip fitur "Radio Coverage" di Radio Mobile.

Pertanyaan yang dijawab tiap sel peta (±280 m): bila sebuah sirine dipasang di
sini (tiang 20 m, Yagi diarahkan ke pemancar), apakah link ke BPBD/repeater itu
Baik, Marginal, Lemah, atau tidak terjangkau?

Model cepat (dikalibrasi terhadap ITM pada link nyata):
  redaman = ruang bebas + difraksi tepi tajam (penghalang dominan, ITU-R P.526)
            + koreksi kalibrasi
Status mengikuti aturan menu Radio: Baik = LOS (rasio Fresnel >= 0) dan
margin >= 20 dB; Marginal = margin 10-20 dB atau terhalang; Lemah 0-10 dB.

Keluaran (data/v2/radio/cakupan/):
  gabungan.png          status terbaik per sel, hanya dari pemancar milik
                        kabupaten/kota tempat sel itu berada
  <ID>.png              cakupan satu pemancar (radius RADIUS_KM)
  cakupan.json          daftar gambar, batas koordinat, kalibrasi

Jalankan setelah analisis_radio.py dan repeater_radio.py:
  python scripts/cakupan_radio.py /path/ke/DEM_Copernicus
"""

from __future__ import annotations

import io
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from shapely import contains_xy
from shapely.geometry import shape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analisis_radio as ar  # noqa: E402
from repeater_radio import Dem  # noqa: E402

ROOT = ar.ROOT
KELUARAN = ROOT / "data/v2/radio/cakupan"
SEL_DERAJAT = 0.0025          # ±280 m
RADIUS_KM = 40.0
SAMPEL = 400                   # titik profil per lintasan (±100 m pada 40 km)
BLOK = 3000                    # sel per potongan perhitungan

# Kode warna status (RGBA)
WARNA = {
    3: (46, 125, 50, 150),     # baik
    2: (249, 168, 37, 140),    # marginal
    1: (239, 108, 0, 120),     # lemah
}


def j_nu(nu):
    """Redaman difraksi tepi tajam ITU-R P.526 (dB)."""
    nu = np.asarray(nu, dtype=float)
    out = 6.9 + 20 * np.log10(np.sqrt((nu - 0.1) ** 2 + 1) + nu - 0.1)
    return np.where(nu > -0.78, out, 0.0)


def anggaran():
    a = ar.ASUMSI
    return 10 * math.log10(a["daya_w"] * 1000) + a["gain_sirine_dbi"] + a["gain_bpbd_dbi"] - 2 * a["rugi_kabel_db"]


def model_cepat(dem: Dem, tx, h_tx, lat, lon, h_rx):
    """Margin (dB) dan rasio Fresnel minimum dari tx ke banyak titik sekaligus."""
    a = ar.ASUMSI
    lam = 299.792458 / a["frekuensi_mhz"]
    re = 6371000.0 * a["faktor_k"]
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    p1, p2 = math.radians(tx[0]), np.radians(lat)
    x = np.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(np.radians(lon - tx[1]) / 2) ** 2
    D = np.maximum(2 * 6371000.0 * np.arcsin(np.sqrt(x)), 50.0)
    t = np.linspace(0, 1, SAMPEL + 1)[None, :]
    lats = tx[0] + (lat[:, None] - tx[0]) * t
    lons = tx[1] + (lon[:, None] - tx[1]) * t
    r, c = dem.rc(lats.ravel(), lons.ravel())
    from scipy.ndimage import map_coordinates
    z = map_coordinates(dem.zf, [r, c], order=1, mode="nearest").reshape(lats.shape)
    d = t * D[:, None]
    z1 = z[:, :1] + h_tx
    z2 = z[:, -1:] + h_rx
    los = z1 + (z2 - z1) * t
    medan = z + d * (D[:, None] - d) / (2 * re)
    jarak_bebas = los - medan
    d1 = d[:, 1:-1]
    d2 = D[:, None] - d1
    f1 = np.sqrt(lam * d1 * d2 / D[:, None])
    rasio = (jarak_bebas[:, 1:-1] / f1).min(axis=1)
    nu = (-jarak_bebas[:, 1:-1] * np.sqrt(2 * D[:, None] / (lam * d1 * d2))).max(axis=1)
    fs = 32.45 + 20 * np.log10(a["frekuensi_mhz"]) + 20 * np.log10(D / 1000)
    return fs + j_nu(nu), rasio, D


def status_dari(margin, rasio):
    a = ar.ASUMSI
    s = np.zeros(margin.shape, dtype=np.uint8)
    s[margin >= 0] = 1
    s[margin >= a["margin_cukup_db"]] = 2
    s[(margin >= a["margin_baik_db"]) & (rasio >= 0)] = 3
    return s


def kalibrasi(dem, data, rep):
    """Selisih rata-rata ITM (andal) terhadap model cepat pada link nyata."""
    a = ar.ASUMSI
    pasangan = []
    bp = {b["id"]: b for b in data["bpbd"]}
    for l in data["link"]:
        if l.get("redaman_andal_db") is None:
            continue
        b = bp[l["bpbd_id"]]
        pasangan.append(((b["lat"], b["lon"]), a["tinggi_bpbd_m"], l["lat"], l["lon"], a["tinggi_sirine_m"],
                         l["redaman_andal_db"], l["lintasan"]))
    for k in rep["kabupaten"]:
        for r in k["repeater"]:
            for sid, h in r["sirine"].items():
                l = next(x for x in data["link"] if x["id"] == sid)
                pasangan.append(((r["lat"], r["lon"]), rep["tinggi_repeater_m"], l["lat"], l["lon"],
                                 a["tinggi_sirine_m"], h["redaman_andal_db"], h["lintasan"]))
    selisih_los, selisih_nlos, cepat_list = [], [], []
    for tx, htx, lat, lon, hrx, itm, lint in pasangan:
        cepat, rasio, _ = model_cepat(dem, tx, htx, [lat], [lon], hrx)
        cepat_list.append((float(cepat[0]), float(rasio[0]), itm))
        (selisih_nlos if lint == "terhalang" else selisih_los).append(itm - float(cepat[0]))
    los, nlos = np.array(selisih_los), np.array(selisih_nlos)
    k_los, k_nlos = float(np.median(los)), float(np.median(nlos)) if len(nlos) else 0.0
    budget = anggaran() - ar.ASUMSI["sensitivitas_dbm"]
    sama = 0
    for c, r, itm in cepat_list:
        s_cepat = status_dari(np.array([budget - c - (k_los if r >= 0 else k_nlos)]), np.array([r]))[0]
        s_itm = status_dari(np.array([budget - itm]), np.array([r]))[0]
        sama += int(s_cepat == s_itm)
    return {
        "link_uji": len(cepat_list),
        "persen_status_sama": round(100 * sama / max(1, len(cepat_list))),
        "koreksi_los_db": round(float(np.median(los)), 1),
        "koreksi_terhalang_db": round(float(np.median(nlos)), 1) if len(nlos) else 0.0,
        "n_los": int(len(los)), "n_terhalang": int(len(nlos)),
        "sebaran_los_db": round(float(np.percentile(np.abs(los - np.median(los)), 80)), 1),
        "sebaran_terhalang_db": round(float(np.percentile(np.abs(nlos - np.median(nlos)), 80)), 1) if len(nlos) else None,
    }


def simpan_png(arr_status, path):
    h, w = arr_status.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for k, v in WARNA.items():
        rgba[arr_status == k] = v
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG", optimize=True)
    path.write_bytes(buf.getvalue())
    return buf.tell()


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    dem = Dem(sys.argv[1])
    data = json.loads((ROOT / "data/v2/radio/link_radio.json").read_text())
    rep = json.loads((ROOT / "data/v2/radio/repeater_radio.json").read_text())
    adm = {f["properties"]["adm2_name"]: shape(f["geometry"])
           for f in json.loads((ROOT / "data/wilayah/adm2_kab.geojson").read_text())["features"]}
    kal = kalibrasi(dem, data, rep)
    print("kalibrasi:", kal)

    a = ar.ASUMSI
    tinggi_rx = a["tinggi_sirine_m"]
    budget = anggaran() - a["sensitivitas_dbm"]

    pemancar = []
    for b in data["bpbd"]:
        pemancar.append({"id": b["id"], "jenis": "bpbd", "nama": b["nama"], "kab_kota": b["kab_kota"],
                         "lat": b["lat"], "lon": b["lon"], "tinggi_m": a["tinggi_bpbd_m"]})
    for k in rep["kabupaten"]:
        for r in k["repeater"]:
            pemancar.append({"id": r["id"], "jenis": "repeater", "nama": r["id"], "kab_kota": k["kab_kota"],
                             "lat": r["lat"], "lon": r["lon"], "tinggi_m": rep["tinggi_repeater_m"]})

    # Grid gabungan menutup seluruh DEM.
    lon0, lat0, lon1, lat1 = 98.0, 1.0, 100.0, 5.0
    nx = int(round((lon1 - lon0) / SEL_DERAJAT))
    ny = int(round((lat1 - lat0) / SEL_DERAJAT))
    lons = lon0 + (np.arange(nx) + 0.5) * SEL_DERAJAT
    lats = lat1 - (np.arange(ny) + 0.5) * SEL_DERAJAT
    LON, LAT = np.meshgrid(lons, lats)
    kab_grid = np.full((ny, nx), -1, dtype=np.int16)
    nama_kab = sorted({p["kab_kota"] for p in pemancar})
    for i, nk in enumerate(nama_kab):
        kab_grid[contains_xy(adm[nk], LON, LAT)] = i
    gabungan = np.zeros((ny, nx), dtype=np.uint8)

    if KELUARAN.exists():
        for f in KELUARAN.glob("*"):
            f.unlink()
    KELUARAN.mkdir(parents=True, exist_ok=True)
    daftar = []
    for p in pemancar:
        dlat = RADIUS_KM / 111.32
        dlon = RADIUS_KM / (111.32 * math.cos(math.radians(p["lat"])))
        ix0 = max(0, int((p["lon"] - dlon - lon0) / SEL_DERAJAT))
        ix1 = min(nx, int((p["lon"] + dlon - lon0) / SEL_DERAJAT) + 1)
        iy0 = max(0, int((lat1 - (p["lat"] + dlat)) / SEL_DERAJAT))
        iy1 = min(ny, int((lat1 - (p["lat"] - dlat)) / SEL_DERAJAT) + 1)
        sub_lat = LAT[iy0:iy1, ix0:ix1]
        sub_lon = LON[iy0:iy1, ix0:ix1]
        st = np.zeros(sub_lat.shape, dtype=np.uint8)
        flat_lat, flat_lon = sub_lat.ravel(), sub_lon.ravel()
        st_flat = st.ravel()
        for s in range(0, flat_lat.size, BLOK):
            la, lo = flat_lat[s:s + BLOK], flat_lon[s:s + BLOK]
            loss, rasio, D = model_cepat(dem, (p["lat"], p["lon"]), p["tinggi_m"], la, lo, tinggi_rx)
            loss = loss + np.where(rasio >= 0, kal["koreksi_los_db"], kal["koreksi_terhalang_db"])
            margin = budget - loss
            hasil = status_dari(margin, rasio)
            hasil[D > RADIUS_KM * 1000] = 0
            st_flat[s:s + BLOK] = hasil
        st = st_flat.reshape(sub_lat.shape)
        # Gabungan: hanya sel di kabupaten/kota pemancar itu.
        milik = kab_grid[iy0:iy1, ix0:ix1] == nama_kab.index(p["kab_kota"])
        blok_g = gabungan[iy0:iy1, ix0:ix1]
        np.maximum(blok_g, np.where(milik, st, 0), out=blok_g)
        berkas = f"{p['id']}.png"
        ukuran = simpan_png(st, KELUARAN / berkas)
        sel = st.size
        daftar.append(dict(p, gambar=berkas, ukuran_kb=round(ukuran / 1024, 1),
                           batas=[round(lon0 + ix0 * SEL_DERAJAT, 5), round(lat1 - iy1 * SEL_DERAJAT, 5),
                                  round(lon0 + ix1 * SEL_DERAJAT, 5), round(lat1 - iy0 * SEL_DERAJAT, 5)],
                           persen_baik=round(100 * float((st == 3).sum()) / sel, 1)))
        print(f"{p['id']:12s} {p['kab_kota']:22s} {ukuran/1024:6.1f} KB  baik {daftar[-1]['persen_baik']}%")

    ukuran = simpan_png(gabungan, KELUARAN / "gabungan.png")
    print(f"gabungan.png {ukuran/1024:.0f} KB")
    (KELUARAN / "cakupan.json").write_text(json.dumps({
        "dibuat": data["dibuat"],
        "metode": "Ruang bebas + difraksi tepi tajam dominan (ITU-R P.526), dikoreksi median selisih terhadap ITM "
                  "pada link nyata. Penerima: sirine tiang 20 m, Yagi diarahkan ke pemancar.",
        "sel_derajat": SEL_DERAJAT,
        "radius_km": RADIUS_KM,
        "kalibrasi": kal,
        "gabungan": {"gambar": "gabungan.png", "batas": [lon0, lat0, lon1, lat1]},
        "pemancar": daftar,
    }, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
