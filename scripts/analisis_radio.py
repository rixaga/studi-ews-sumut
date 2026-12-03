#!/usr/bin/env python3
"""Prakiraan link radio VHF dari kantor BPBD kabupaten/kota ke titik sirine di
dalam kabupaten/kota yang sama.

Masukan
  data/v2/radio/titik_sirine_radio.json   titik sirine (lihat kunci "aturan")
  data/kantor_bpbd.geojson                12 kantor BPBD
  DEM GeoTIFF (argumen pertama)           folder berisi petak Copernicus GLO-30
                                          (Copernicus_DSM_COG_10_*_DEM.tif).
                                          DEM tidak disimpan di repositori.
Keluaran
  data/v2/radio/link_radio.json

Metode
  - Profil medan diambil tiap ~30 m sepanjang garis lurus BPBD -> sirine,
    interpolasi bilinear pada DSM (pohon dan bangunan ikut terhitung).
  - Redaman lintasan: Longley-Rice / ITM v1.2.2 mode titik-ke-titik
    (paket itmlogic), iklim khatulistiwa, N0 = 360, tanah rata-rata
    (eps 15, sigma 0,005 S/m), polarisasi vertikal.
  - Fresnel: rasio jarak bebas terhadap jari-jari zona Fresnel pertama dengan
    faktor bumi k = 4/3. >= 0,6 dianggap bersih.
  - Status dari margin terhadap sensitivitas penerima pada keandalan 90%
    waktu / 90% situasi: Baik >= 20 dB, Marginal 10-20, Lemah 0-10,
    Gagal < 0.

Butuh: numpy, rasterio, itmlogic.
Jalankan: python scripts/analisis_radio.py /path/ke/DEM_Copernicus
"""

from __future__ import annotations

import datetime as dt
import glob
import json
import math
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.merge import merge
from itmlogic.misc.qerfi import qerfi
from itmlogic.preparatory_subroutines.qlrpfl import qlrpfl
from itmlogic.preparatory_subroutines.qlrps import qlrps
from itmlogic.statistics.avar import avar

ROOT = Path(__file__).resolve().parents[1]
TITIK = ROOT / "data/v2/radio/titik_sirine_radio.json"
KANTOR = ROOT / "data/kantor_bpbd.geojson"
FINAL = ROOT / "data/v2/titik_hasil_survei.geojson"   # Tahap I final, sama dengan peta utama
KELUARAN = ROOT / "data/v2/radio/link_radio.json"

# Asumsi perangkat. Ganti di sini lalu jalankan ulang.
ASUMSI = {
    "frekuensi_mhz": 171.3,     # kanal VHF BNPB/BPBD; kanal sirine perlu ISR sendiri
    "daya_w": 25.0,
    "gain_sirine_dbi": 9.0,     # Yagi diarahkan ke BPBD
    "gain_bpbd_dbi": 6.0,       # omni collinear
    "rugi_kabel_db": 3.0,       # per sisi
    "tinggi_sirine_m": 20.0,    # tiang sirine tipikal, di atas permukaan DSM
    "tinggi_bpbd_m": 12.0,      # menara triangle BPBD 12-15 m, diambil batas bawah
    "sensitivitas_dbm": -113.0,
    "margin_baik_db": 20.0,
    "margin_cukup_db": 10.0,
    "faktor_k": 4 / 3,
    "keandalan": 0.9,
}

# Nama kab/kota pada lembar sumber yang berbeda ejaan dengan kantor_bpbd.geojson.
ALIAS = {"Kota Padang Sidempuan": "Kota Padangsidimpuan"}

STEP_M = 30.0
MAKS_TITIK_PROFIL = 220


def muat_dem(folder: str):
    berkas = sorted(glob.glob(str(Path(folder) / "*.tif")))
    if not berkas:
        sys.exit(f"Tidak ada GeoTIFF di {folder}")
    sumber = [rasterio.open(f) for f in berkas]
    mosaik, tr = merge(sumber)
    dem = mosaik[0].astype("float32")
    if sumber[0].nodata is not None:
        dem[dem == sumber[0].nodata] = np.nan
    return dem, ~tr


def elevasi(dem, inv, lat, lon):
    c, r = inv * (lon, lat)
    c -= 0.5
    r -= 0.5
    c0, r0 = int(math.floor(c)), int(math.floor(r))
    h, w = dem.shape
    if r0 < 0 or c0 < 0 or r0 + 1 >= h or c0 + 1 >= w:
        return float("nan")
    dc, dr = c - c0, r - r0
    z = dem[r0:r0 + 2, c0:c0 + 2]
    return float(z[0, 0] * (1 - dc) * (1 - dr) + z[0, 1] * dc * (1 - dr) + z[1, 0] * (1 - dc) * dr + z[1, 1] * dc * dr)


def jarak_m(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * 6371000.0 * math.asin(math.sqrt(x))


def profil(dem, inv, a, b, c, d):
    dist = jarak_m(a, b, c, d)
    n = max(10, int(dist / STEP_M))
    zs = np.array([elevasi(dem, inv, a + (c - a) * i / n, b + (d - b) * i / n) for i in range(n + 1)])
    if np.isnan(zs).any():
        idx = np.arange(len(zs))
        ok = ~np.isnan(zs)
        zs = np.interp(idx, idx[ok], zs[ok])
    return dist, n, zs


def redaman_itm(dist, n, zs, h1, h2, f, keandalan):
    prop = {"hg": [h1, h2], "pfl": [n, dist / n] + list(zs)}
    prop["wn"], prop["gme"], prop["ens"], prop["zgnd"] = qlrps(f, float(np.mean(zs)), 360.0, 1, 15.0, 0.005)
    prop.update(klim=1, klimx=0, mdvarx=11, lvar=5, kwx=0, mdp=-1)
    prop = qlrpfl(prop)
    ruang_bebas = 32.45 + 20 * math.log10(f) + 20 * math.log10(dist / 1000)
    hasil = {"ruang_bebas": ruang_bebas}
    for nama, q in (("median", 0.5), ("andal", keandalan)):
        z = qerfi([q])[0]
        a, prop = avar(z, 0, z, prop)
        hasil[nama] = ruang_bebas + a
    return hasil


def fresnel(dist, n, zs, h1, h2, f, k):
    lam = 299.792458 / f
    d = np.linspace(0, dist, n + 1)
    z1, z2 = zs[0] + h1, zs[-1] + h2
    los = z1 + (z2 - z1) * d / dist
    medan = zs + d * (dist - d) / (2 * 6371000.0 * k)
    f1 = np.sqrt(np.maximum(lam * d * (dist - d) / dist, 1e-9))
    rasio = (los - medan)[1:n] / f1[1:n]
    i = int(np.argmin(rasio)) + 1
    return float(rasio.min()), float(d[i]), float(zs[i])


def ringkas_profil(d_m, zs):
    """Kurangi titik profil tanpa membuang puncak penghalang."""
    n = len(zs)
    if n <= MAKS_TITIK_PROFIL:
        idx = list(range(n))
    else:
        tepi = np.linspace(0, n - 1, MAKS_TITIK_PROFIL // 2 + 1).astype(int)
        idx = {0, n - 1}
        for a, b in zip(tepi[:-1], tepi[1:]):
            seg = zs[a:b + 1]
            idx.add(a + int(np.argmax(seg)))
            idx.add(a + int(np.argmin(seg)))
        idx = sorted(idx)
    return [[round(d_m[i] / 1000, 3), round(float(zs[i]), 1)] for i in idx]


def status_dari(margin, rasio_fresnel):
    """Lintasan terhalang medan (rasio Fresnel < 0) paling tinggi Marginal,
    karena prakiraan difraksi tidak pasti dan wajib dicek di lapangan."""
    if margin < 0:
        return "gagal"
    if margin < ASUMSI["margin_cukup_db"]:
        return "lemah"
    if rasio_fresnel < 0 or margin < ASUMSI["margin_baik_db"]:
        return "marginal"
    return "baik"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    dem, inv = muat_dem(sys.argv[1])
    titik = json.loads(TITIK.read_text())
    # Tahap I memakai titik final peta utama (titik_hasil_survei) supaya selalu sama.
    final = {
        (f["properties"]["kab_kota"].strip().lower(), (f["properties"]["desa"] or "").strip().lower()): f
        for f in json.loads(FINAL.read_text())["features"]
    }
    for t in titik["titik"]:
        if t["tahap"] != "Tahap I":
            continue
        f = final.get((t["kab_kota"].strip().lower(), (t["desa"] or "").strip().lower()))
        if f is None:
            sys.exit(f"Titik Tahap I {t['id']} {t['kab_kota']}/{t['desa']} tidak ada di {FINAL.name}")
        t["lon"], t["lat"] = f["geometry"]["coordinates"]
        t["nama"] = f["properties"]["nama"] or t["nama"]
        t["asal_titik"] = f"Final Tahap I, peta utama {f['properties']['id']}"
    kantor = {
        f["properties"]["kabkota"]: f for f in json.loads(KANTOR.read_text())["features"]
    }
    a = ASUMSI
    eirp = 10 * math.log10(a["daya_w"] * 1000)
    anggaran = eirp + a["gain_sirine_dbi"] + a["gain_bpbd_dbi"] - 2 * a["rugi_kabel_db"]

    bpbd_out = {}
    link, tanpa = [], []
    for t in titik["titik"]:
        kab = ALIAS.get(t["kab_kota"], t["kab_kota"])
        k = kantor[kab]
        klon, klat = k["geometry"]["coordinates"]
        bpbd_out[k["properties"]["id"]] = {
            "id": k["properties"]["id"], "nama": k["properties"]["nama"], "kab_kota": kab,
            "lon": klon, "lat": klat, "elevasi_m": round(elevasi(dem, inv, klat, klon), 1),
        }
        dasar = {key: t[key] for key in ("id", "tahap", "kecamatan", "desa", "nama", "lon", "lat", "asal_titik", "catatan")}
        dasar["kab_kota"] = kab
        dasar["bpbd_id"] = k["properties"]["id"]
        if t["lat"] is None:
            tanpa.append(dasar)
            continue
        dist, n, zs = profil(dem, inv, klat, klon, t["lat"], t["lon"])
        d_m = np.linspace(0, dist, n + 1)
        rec = dict(dasar, jarak_km=round(dist / 1000, 2),
                   elevasi_bpbd_m=round(float(zs[0]), 1), elevasi_sirine_m=round(float(zs[-1]), 1))
        if dist < 300:
            rec.update(status="satu_lokasi", fresnel_min=None, profil=ringkas_profil(d_m, zs))
            link.append(rec)
            continue
        rasio, d_hal, z_hal = fresnel(dist, n, zs, a["tinggi_bpbd_m"], a["tinggi_sirine_m"], a["frekuensi_mhz"], a["faktor_k"])
        red = redaman_itm(dist, n, zs, a["tinggi_bpbd_m"], a["tinggi_sirine_m"], a["frekuensi_mhz"], a["keandalan"])
        prx = anggaran - red["andal"]
        margin = prx - a["sensitivitas_dbm"]
        rec.update(
            fresnel_min=round(rasio, 2),
            lintasan="los_bersih" if rasio >= 0.6 else ("los_sebagian" if rasio >= 0 else "terhalang"),
            penghalang_km=round(d_hal / 1000, 2), penghalang_elev_m=round(z_hal, 1),
            redaman_ruang_bebas_db=round(red["ruang_bebas"], 1),
            redaman_median_db=round(red["median"], 1), redaman_andal_db=round(red["andal"], 1),
            daya_terima_dbm=round(prx, 1), margin_db=round(margin, 1), status=status_dari(margin, rasio),
            profil=ringkas_profil(d_m, zs),
        )
        link.append(rec)

    keluaran = {
        "dibuat": dt.date.today().isoformat(),
        "sumber_titik": titik["sumber"],
        "aturan_titik": titik["aturan"],
        "dem": "Copernicus DEM GLO-30 (DSM, ±30 m), © DLR/Airbus, ESA; 7 petak N01–N04 E098–E099",
        "model": "Longley-Rice / ITM v1.2.2 titik-ke-titik (itmlogic), iklim khatulistiwa",
        "asumsi": ASUMSI,
        "anggaran_dbm": round(anggaran, 1),
        "bpbd": sorted(bpbd_out.values(), key=lambda x: x["id"]),
        "link": link,
        "tanpa_koordinat": tanpa,
    }
    KELUARAN.write_text(json.dumps(keluaran, ensure_ascii=False, separators=(",", ":")))
    from collections import Counter
    print(Counter(l["status"] for l in link), "tanpa koordinat:", len(tanpa))
    print(f"Ditulis {KELUARAN.relative_to(ROOT)} ({KELUARAN.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
