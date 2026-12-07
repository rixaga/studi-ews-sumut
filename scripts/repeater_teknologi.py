#!/usr/bin/env python3
"""Rekomendasi repeater untuk skenario LoRa 920 dan PtMP 5,8 GHz, dengan
algoritme yang sama persis seperti repeater VHF (scripts/repeater_radio.py):
paling banyak 2 repeater per kabupaten/kota di dalam poligonnya, hop ke BPBD
atau ke repeater pertama harus Baik, sirine terlayani bila link ke repeater
Baik, dan link yang hampir LOS dicoba dulu dengan menaikkan antena.

Yang diganti hanya anggaran daya, frekuensi, sensitivitas, ambang status dan
kuantil redaman ITM, sesuai asumsi masing-masing analisis:
  lora  data/v2/radio/link_lora.json -> data/v2/radio/repeater_lora.json
        uplink 20 dBm EIRP + 6 dBi - 2 dB, SF12 -137 dBm, Baik >= 20 dB,
        ITM 90%, lintasan terhalang paling tinggi Marginal (sama dengan VHF).
        Repeater = relay LoRaWAN atau gateway tambahan; bila gateway
        tambahan punya backhaul sendiri (4G/fiber), hop ke BPBD tidak perlu.
  ptmp  data/v2/radio/link_ptmp.json -> data/v2/radio/repeater_ptmp.json
        uplink 36 dBm EIRP + 17 dBi - 1 dB, BPSK 1/2 -90 dBm, Baik >= 15 dB,
        ITM median + fade margin, non-LOS paling tinggi Lemah.
        Repeater = menara relay dengan link backhaul ke BPBD dan AP sektor
        untuk sirine; anggaran hop backhaul disamakan dengan AP-CPE
        (konservatif, dish di kedua sisi memberi margin lebih).

Jalankan: python scripts/repeater_teknologi.py lora|ptmp /path/ke/DEM_Copernicus
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analisis_radio as ar  # noqa: E402
import analisis_lora as al  # noqa: E402
import analisis_ptmp as ap  # noqa: E402
import repeater_radio as rr  # noqa: E402

ROOT = ar.ROOT


def siapkan(tek: str):
    if tek == "lora":
        a = al.ASUMSI_LORA
        anggaran = a["eirp_node_dbm"] + a["gain_gateway_dbi"] - a["rugi_kabel_db"]
        ar.ASUMSI.update(
            frekuensi_mhz=a["frekuensi_mhz"],
            sensitivitas_dbm=al.SF[12][0],
            margin_baik_db=a["margin_baik_db"],
            margin_cukup_db=a["margin_cukup_db"],
            keandalan=a["keandalan"],
        )
        ar.status_dari = al.status_lora
        aturan = ("Algoritme sama dengan repeater VHF. Hop BPBD–repeater dan repeater–sirine harus Baik pada LoRa 922 MHz "
                  "(LOS dan margin ≥ 20 dB pada SF12, ITM 90%). Repeater = relay LoRaWAN atau gateway tambahan; gateway "
                  "tambahan dengan backhaul sendiri (4G/fiber) tidak butuh hop LoRa ke BPBD.")
    elif tek == "ptmp":
        a = ap.ASUMSI_PTMP
        anggaran = a["eirp_cpe_dbm"] + a["gain_ap_dbi"] - a["rugi_kabel_db"]
        ar.ASUMSI.update(
            frekuensi_mhz=a["frekuensi_mhz"],
            sensitivitas_dbm=ap.MODULASI[0][1],
            margin_baik_db=a["margin_baik_db"],
            margin_cukup_db=a["margin_cukup_db"],
            keandalan=0.5,  # redaman median + fade margin, sama dengan analisis_ptmp
        )
        ar.status_dari = ap.status_ptmp
        aturan = ("Algoritme sama dengan repeater VHF. Hop BPBD–repeater dan repeater–sirine harus Baik pada 5,8 GHz "
                  "(≥ 60% zona Fresnel bebas dan fade margin ≥ 15 dB, ITM median). Repeater = menara relay dengan "
                  "backhaul ke BPBD dan AP sektor untuk sirine.")
    else:
        sys.exit(__doc__)
    rr.anggaran = lambda: anggaran
    rr.LINK = ROOT / f"data/v2/radio/link_{tek}.json"
    rr.KELUARAN = ROOT / f"data/v2/radio/repeater_{tek}.json"
    return aturan


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    tek = sys.argv[1]
    aturan = siapkan(tek)
    sys.argv = [sys.argv[0], sys.argv[2]]
    rr.main()
    out = json.loads(rr.KELUARAN.read_text())
    out["teknologi"] = tek
    out["aturan"] = aturan
    rr.KELUARAN.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
