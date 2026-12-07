#!/usr/bin/env python3
"""Prakiraan link PtMP 5,8 GHz (broadband nirkabel point-to-multipoint) dari
access point sektor di kantor BPBD ke CPE di titik sirine, memakai titik,
lintasan, DEM dan model yang sama dengan analisis VHF (scripts/analisis_radio.py)
dan LoRa (scripts/analisis_lora.py), supaya ketiganya bisa dibandingkan langsung.

Masukan
  data/v2/radio/link_radio.json   hasil VHF (titik dan pasangan BPBD-sirine)
  data/v2/radio/link_lora.json    hasil LoRa 920 (pembanding)
  DEM GeoTIFF (argumen pertama)   folder petak Copernicus GLO-30
Keluaran
  data/v2/radio/link_ptmp.json

Asumsi (lihat ASUMSI_PTMP)
  - Pita 5.725-5.825 MHz (tanpa izin stasiun radio, perangkat wajib
    bersertifikat SDPPI), dihitung pada 5.800 MHz, kanal 20 MHz.
  - EIRP dibatasi 36 dBm di kedua sisi (angka tipikal; cek batas final di
    lampiran Permenkominfo 2/2023 yang berlaku).
  - AP sektor 120 derajat, 17 dBi, di menara BPBD 12 m; CPE antena dish 25 dBi
    di tiang sirine 20 m, diarahkan ke BPBD. Rugi kabel/konektor 1 dB per sisi.
  - Uplink (CPE -> AP) yang membatasi karena gain antena AP lebih kecil.
  - Sensitivitas per modulasi (2x2 MIMO, 20 MHz, tipikal radio airMAX/ePMP):
    BPSK 1/2 -90 dBm ... 256QAM 3/4 -66 dBm. Status memakai modulasi terendah.
  - Daya terima dari redaman ITM median (bukan 90% seperti VHF/LoRa), karena
    link gelombang mikro dirancang dengan fade margin; fade margin itu yang
    menanggung variabilitas, supaya tidak dihitung dua kali.
  - Status: Baik >= 15 dB fade margin dan >= 60% zona Fresnel bebas;
    Marginal 10-15 dB, atau zona Fresnel terhalang sebagian (LOS masih ada);
    Lemah 0-10 dB, atau garis pandang terpotong medan (non-LOS) walau
    marginnya besar, karena 5,8 GHz praktis butuh LOS; Gagal < 0 dB.
  - Modulasi tercepat: modulasi tertinggi yang margin-nya masih >= 10 dB.
  - Jumlah sektor: banyaknya AP sektor 120 derajat yang dibutuhkan tiap BPBD
    untuk melayani semua link Baik/Marginal-nya.

Jalankan: python scripts/analisis_ptmp.py /path/ke/DEM_Copernicus
"""

from __future__ import annotations

import datetime as dt
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analisis_radio as ar  # noqa: E402

ROOT = ar.ROOT
VHF = ROOT / "data/v2/radio/link_radio.json"
LORA = ROOT / "data/v2/radio/link_lora.json"
KELUARAN = ROOT / "data/v2/radio/link_ptmp.json"

ASUMSI_PTMP = {
    "frekuensi_mhz": 5800.0,
    "lebar_kanal_mhz": 20,
    "eirp_ap_dbm": 36.0,
    "eirp_cpe_dbm": 36.0,
    "gain_ap_dbi": 17.0,
    "lebar_sektor_derajat": 120,
    "gain_cpe_dbi": 25.0,
    "rugi_kabel_db": 1.0,
    "tinggi_sirine_m": ar.ASUMSI["tinggi_sirine_m"],
    "tinggi_bpbd_m": ar.ASUMSI["tinggi_bpbd_m"],
    "margin_baik_db": 15.0,
    "margin_cukup_db": 10.0,
    "faktor_k": ar.ASUMSI["faktor_k"],
    "keandalan": ar.ASUMSI["keandalan"],
}

# (nama modulasi, sensitivitas dBm, laju PHY Mbps 2x2 20 MHz); throughput
# nyata kira-kira 50-60% dari laju PHY.
MODULASI = [
    ("BPSK 1/2", -90.0, 13),
    ("QPSK 1/2", -87.0, 26),
    ("QPSK 3/4", -85.0, 39),
    ("16QAM 1/2", -82.0, 52),
    ("16QAM 3/4", -79.0, 78),
    ("64QAM 2/3", -75.0, 104),
    ("64QAM 3/4", -73.0, 117),
    ("64QAM 5/6", -71.0, 130),
    ("256QAM 3/4", -66.0, 156),
]

URUT = ["baik", "marginal", "lemah", "gagal"]


def status_ptmp(margin, rasio):
    a = ASUMSI_PTMP
    if margin < 0:
        return "gagal"
    if margin < a["margin_cukup_db"] or rasio < 0:
        return "lemah"
    if rasio < 0.6 or margin < a["margin_baik_db"]:
        return "marginal"
    return "baik"


def azimut(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def jumlah_sektor(az, lebar):
    """Jumlah minimum busur selebar `lebar` derajat yang menutup semua azimut."""
    if not az:
        return 0
    az = sorted(az)
    terbaik = len(az)
    for mulai in range(len(az)):
        urutan = [(x - az[mulai]) % 360 for x in az]
        urutan.sort()
        n, batas = 0, -1.0
        for x in urutan:
            if x > batas:
                n += 1
                batas = x + lebar
        terbaik = min(terbaik, n)
    return terbaik


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    a = ASUMSI_PTMP
    dem, inv = ar.muat_dem(sys.argv[1])
    vhf = json.loads(VHF.read_text())
    lora = {l["id"]: l for l in json.loads(LORA.read_text())["link"]}
    bpbd = {b["id"]: b for b in vhf["bpbd"]}

    ang_up = a["eirp_cpe_dbm"] + a["gain_ap_dbi"] - a["rugi_kabel_db"]
    ang_down = a["eirp_ap_dbm"] + a["gain_cpe_dbi"] - a["rugi_kabel_db"]
    sens_min = MODULASI[0][1]

    link = []
    for v in vhf["link"]:
        rec = {k: v[k] for k in ("id", "tahap", "kab_kota", "kecamatan", "desa", "nama", "lon", "lat", "bpbd_id", "jarak_km")}
        rec["vhf_status"] = v["status"]
        rec["vhf_margin_db"] = v.get("margin_db")
        lo = lora.get(v["id"], {})
        rec["lora_status"] = lo.get("status", v["status"])
        rec["lora_margin_db"] = lo.get("margin_db")
        b = bpbd[v["bpbd_id"]]
        if v["status"] == "satu_lokasi":
            rec.update(status="satu_lokasi", profil=v["profil"])
            link.append(rec)
            continue
        dist, n, zs = ar.profil(dem, inv, b["lat"], b["lon"], v["lat"], v["lon"])
        rasio, d_hal, z_hal = ar.fresnel(dist, n, zs, a["tinggi_bpbd_m"], a["tinggi_sirine_m"], a["frekuensi_mhz"], a["faktor_k"])
        red = ar.redaman_itm(dist, n, zs, a["tinggi_bpbd_m"], a["tinggi_sirine_m"], a["frekuensi_mhz"], a["keandalan"])
        # Link gelombang mikro titik-ke-titik dirancang dari redaman median
        # ditambah fade margin; memakai redaman 90% lalu menuntut fade margin
        # lagi akan menghitung variabilitas dua kali.
        up = ang_up - red["median"]
        down = ang_down - red["median"]
        margin = up - sens_min
        mod = None
        for m in MODULASI:
            if up - m[1] >= a["margin_cukup_db"]:
                mod = m
        rec.update(
            azimut_derajat=round(azimut(b["lat"], b["lon"], v["lat"], v["lon"]), 1),
            fresnel_min=round(rasio, 2),
            lintasan="los_bersih" if rasio >= 0.6 else ("los_sebagian" if rasio >= 0 else "terhalang"),
            penghalang_km=round(d_hal / 1000, 2), penghalang_elev_m=round(z_hal, 1),
            redaman_ruang_bebas_db=round(red["ruang_bebas"], 1),
            redaman_median_db=round(red["median"], 1), redaman_andal_db=round(red["andal"], 1),
            terima_uplink_dbm=round(up, 1), terima_downlink_dbm=round(down, 1),
            margin_db=round(margin, 1),
            modulasi=mod[0] if mod else None,
            laju_mbps=mod[2] if mod else None,
            status=status_ptmp(margin, rasio),
            profil=v["profil"],
        )
        link.append(rec)

    # Kebutuhan AP sektor per BPBD untuk link Baik/Marginal.
    az_per = defaultdict(list)
    for l in link:
        if l["status"] in ("baik", "marginal"):
            az_per[l["bpbd_id"]].append(l["azimut_derajat"])
    sektor = []
    for bid, b in bpbd.items():
        semua = [l for l in link if l["bpbd_id"] == bid and l["status"] != "satu_lokasi"]
        if not semua:
            continue
        sektor.append({
            "bpbd_id": bid,
            "nama": b["nama"],
            "kab_kota": b["kab_kota"],
            "link_total": len(semua),
            "link_ok": len(az_per[bid]),
            "sektor_120": jumlah_sektor(az_per[bid], a["lebar_sektor_derajat"]),
        })

    keluaran = {
        "dibuat": dt.date.today().isoformat(),
        "sumber_titik": vhf["sumber_titik"],
        "dem": vhf["dem"],
        "model": vhf["model"],
        "asumsi": ASUMSI_PTMP,
        "modulasi": [{"nama": n, "sensitivitas_dbm": s, "laju_mbps": r} for n, s, r in MODULASI],
        "anggaran_uplink_dbm": ang_up,
        "anggaran_downlink_dbm": ang_down,
        "bpbd": vhf["bpbd"],
        "sektor": sektor,
        "link": link,
        "tanpa_koordinat": vhf["tanpa_koordinat"],
    }
    KELUARAN.write_text(json.dumps(keluaran, ensure_ascii=False, separators=(",", ":")))
    print("PtMP:", Counter(l["status"] for l in link))
    print("LoRa:", Counter(l["lora_status"] for l in link))
    print("VHF :", Counter(l["vhf_status"] for l in link))
    print("Lintasan:", Counter(l.get("lintasan") for l in link))
    print("Modulasi:", Counter(l.get("modulasi") for l in link if l["status"] != "satu_lokasi"))
    d = np.array([l["jarak_km"] for l in link if l["status"] in ("baik", "marginal")])
    if d.size:
        print(f"jarak link PtMP baik/marginal: maks {d.max():.1f} km, median {np.median(d):.1f} km")
    for s in sektor:
        print(f"  {s['kab_kota']:<28} ok {s['link_ok']:>2}/{s['link_total']:<2} sektor {s['sektor_120']}")
    print(f"Ditulis {KELUARAN.relative_to(ROOT)} ({KELUARAN.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
