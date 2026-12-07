#!/usr/bin/env python3
"""Prakiraan link LoRa 920 MHz (AS923-2) dari gateway di kantor BPBD ke titik
sirine, memakai titik, lintasan, DEM dan model yang sama dengan analisis VHF
(scripts/analisis_radio.py), supaya keduanya bisa dibandingkan langsung.

Masukan
  data/v2/radio/link_radio.json   hasil VHF (titik dan pasangan BPBD-sirine)
  DEM GeoTIFF (argumen pertama)   folder petak Copernicus GLO-30
Keluaran
  data/v2/radio/link_lora.json

Asumsi (lihat ASUMSI_LORA)
  - Pita 920-923 MHz (rencana AS923-2 Indonesia), dihitung pada 922 MHz.
  - Batas daya rancangan Kominfo: end node <= 100 mW EIRP (20 dBm),
    gateway <= 400 mW EIRP (26 dBm).
  - Gateway di menara BPBD 12 m, antena omni 6 dBi, rugi kabel 2 dB.
  - End node di tiang sirine 20 m, antena Yagi 6 dBi diarahkan ke BPBD,
    rugi kabel 2 dB. Daya pancar node diturunkan supaya EIRP tetap 20 dBm.
  - Sensitivitas per spreading factor (BW 125 kHz, setara SX1276):
    SF7 -123 ... SF12 -137 dBm.
  - Uplink (sirine -> gateway) yang membatasi karena EIRP node lebih kecil.
    Status dan margin di bawah memakai uplink pada SF12 (jangkauan terjauh).
  - Aturan status sama dengan VHF: Baik >= 20 dB dan lintasan tidak terhalang,
    Marginal 10-20 dB atau terhalang, Lemah 0-10 dB, Gagal < 0 dB.
  - SF tercepat: SF terkecil yang uplink-nya masih punya margin >= 10 dB.

Jalankan: python scripts/analisis_lora.py /path/ke/DEM_Copernicus
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analisis_radio as ar  # noqa: E402

ROOT = ar.ROOT
VHF = ROOT / "data/v2/radio/link_radio.json"
KELUARAN = ROOT / "data/v2/radio/link_lora.json"

ASUMSI_LORA = {
    "frekuensi_mhz": 922.0,
    "eirp_node_dbm": 20.0,        # <= 100 mW EIRP
    "eirp_gateway_dbm": 26.0,     # <= 400 mW EIRP
    "gain_node_dbi": 6.0,
    "gain_gateway_dbi": 6.0,
    "rugi_kabel_db": 2.0,
    "tinggi_sirine_m": ar.ASUMSI["tinggi_sirine_m"],
    "tinggi_bpbd_m": ar.ASUMSI["tinggi_bpbd_m"],
    "bandwidth_khz": 125,
    "margin_baik_db": 20.0,
    "margin_cukup_db": 10.0,
    "faktor_k": ar.ASUMSI["faktor_k"],
    "keandalan": ar.ASUMSI["keandalan"],
}

# Sensitivitas (dBm) dan laju data (kbps) pada BW 125 kHz.
SF = {
    7: (-123.0, 5.47),
    8: (-126.0, 3.13),
    9: (-129.0, 1.76),
    10: (-132.0, 0.98),
    11: (-134.5, 0.54),
    12: (-137.0, 0.29),
}


def status_lora(margin, rasio):
    a = ASUMSI_LORA
    if margin < 0:
        return "gagal"
    if margin < a["margin_cukup_db"]:
        return "lemah"
    if rasio < 0 or margin < a["margin_baik_db"]:
        return "marginal"
    return "baik"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    a = ASUMSI_LORA
    dem, inv = ar.muat_dem(sys.argv[1])
    vhf = json.loads(VHF.read_text())
    bpbd = {b["id"]: b for b in vhf["bpbd"]}

    # Anggaran daya tanpa redaman lintasan (dBm di penerima = anggaran - redaman).
    ang_up = a["eirp_node_dbm"] + a["gain_gateway_dbi"] - a["rugi_kabel_db"]
    ang_down = a["eirp_gateway_dbm"] + a["gain_node_dbi"] - a["rugi_kabel_db"]

    link = []
    for v in vhf["link"]:
        rec = {k: v[k] for k in ("id", "tahap", "kab_kota", "kecamatan", "desa", "nama", "lon", "lat", "bpbd_id", "jarak_km")}
        rec["vhf_status"] = v["status"]
        rec["vhf_margin_db"] = v.get("margin_db")
        b = bpbd[v["bpbd_id"]]
        if v["status"] == "satu_lokasi":
            rec.update(status="satu_lokasi", profil=v["profil"])
            link.append(rec)
            continue
        dist, n, zs = ar.profil(dem, inv, b["lat"], b["lon"], v["lat"], v["lon"])
        rasio, d_hal, z_hal = ar.fresnel(dist, n, zs, a["tinggi_bpbd_m"], a["tinggi_sirine_m"], a["frekuensi_mhz"], a["faktor_k"])
        red = ar.redaman_itm(dist, n, zs, a["tinggi_bpbd_m"], a["tinggi_sirine_m"], a["frekuensi_mhz"], a["keandalan"])
        up = ang_up - red["andal"]
        down = ang_down - red["andal"]
        margin = up - SF[12][0]
        sf_cepat = next((sf for sf in sorted(SF) if up - SF[sf][0] >= a["margin_cukup_db"]), None)
        rec.update(
            fresnel_min=round(rasio, 2),
            lintasan="los_bersih" if rasio >= 0.6 else ("los_sebagian" if rasio >= 0 else "terhalang"),
            penghalang_km=round(d_hal / 1000, 2), penghalang_elev_m=round(z_hal, 1),
            redaman_ruang_bebas_db=round(red["ruang_bebas"], 1),
            redaman_median_db=round(red["median"], 1), redaman_andal_db=round(red["andal"], 1),
            terima_uplink_dbm=round(up, 1), terima_downlink_dbm=round(down, 1),
            margin_db=round(margin, 1),
            sf_tercepat=sf_cepat,
            laju_kbps=SF[sf_cepat][1] if sf_cepat else None,
            status=status_lora(margin, rasio),
            profil=v["profil"],
        )
        link.append(rec)

    keluaran = {
        "dibuat": dt.date.today().isoformat(),
        "sumber_titik": vhf["sumber_titik"],
        "dem": vhf["dem"],
        "model": vhf["model"],
        "asumsi": ASUMSI_LORA,
        "sf": {str(k): {"sensitivitas_dbm": s, "laju_kbps": r} for k, (s, r) in SF.items()},
        "anggaran_uplink_dbm": ang_up,
        "anggaran_downlink_dbm": ang_down,
        "bpbd": vhf["bpbd"],
        "link": link,
        "tanpa_koordinat": vhf["tanpa_koordinat"],
    }
    KELUARAN.write_text(json.dumps(keluaran, ensure_ascii=False, separators=(",", ":")))
    print("LoRa:", Counter(l["status"] for l in link))
    print("VHF :", Counter(l["vhf_status"] for l in link))
    print("SF  :", Counter(l.get("sf_tercepat") for l in link if l["status"] != "satu_lokasi"))
    d = np.array([l["jarak_km"] for l in link if l["status"] in ("baik", "marginal")])
    if d.size:
        print(f"jarak link LoRa baik/marginal: maks {d.max():.1f} km, median {np.median(d):.1f} km")
    print(f"Ditulis {KELUARAN.relative_to(ROOT)} ({KELUARAN.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
