#!/usr/bin/env python3
"""Rekomendasi lokasi repeater VHF per kabupaten/kota untuk link BPBD -> sirine
yang belum berstatus Baik pada data/v2/radio/link_radio.json.

Aturan
  - Paling banyak 2 repeater per kabupaten/kota, di dalam poligon
    kabupaten/kota itu (data/wilayah/adm2_kab.geojson).
  - Repeater harus punya link Baik ke kantor BPBD (repeater pertama) atau ke
    repeater pertama (repeater kedua, dua lompatan).
  - Sirine dianggap terlayani bila link sirine -> repeater Baik:
    LOS (rasio Fresnel >= 0) dan margin >= 20 dB pada keandalan 90% (ITM).
  - Kandidat: puncak lokal DEM (jendela ±1,5 km) ditambah grid 1,5 km di dalam
    poligon. Pemilihan serakah: kandidat yang melayani sirine bermasalah
    terbanyak dikurangi penalti elevasi (puncak tinggi sulit dijangkau, listrik
    dan pemeliharaan lebih berat); boleh lewat satu repeater perantara.
  - Penyaringan cepat memakai garis pandang + zona Fresnel; kandidat terpilih
    diverifikasi ulang dengan ITM.

Jalankan setelah scripts/analisis_radio.py:
  python scripts/repeater_radio.py /path/ke/DEM_Copernicus
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates, maximum_filter
from shapely.geometry import Point, shape
from shapely.prepared import prep

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analisis_radio as ar  # noqa: E402

ROOT = ar.ROOT
LINK = ROOT / "data/v2/radio/link_radio.json"
ADM2 = ROOT / "data/wilayah/adm2_kab.geojson"
KELUARAN = ROOT / "data/v2/radio/repeater_radio.json"

TINGGI_REPEATER_M = 20.0
MAKS_REPEATER = 2
PENALTI_ELEV_M = 400.0   # tiap 400 m elevasi "senilai" satu sirine
MAKS_BPBD_M = 20         # batas wajar menara triangle BPBD bila ditinggikan
MAKS_SIRINE_M = 25       # batas wajar tiang sirine bila ditinggikan
PENALTI_JARAK_KM = 25.0
VERIFIKASI_TERATAS = 40   # kombinasi teratas yang diverifikasi ITM  # tiap 25 km lompatan ke induk "senilai" satu sirine
STEP_CEPAT_M = 60.0


class Dem:
    def __init__(self, folder: str):
        self.z, self.inv = ar.muat_dem(folder)
        z = self.z.copy()
        z[np.isnan(z)] = 0.0
        self.zf = z

    def rc(self, lat, lon):
        lat = np.asarray(lat, dtype=float)
        lon = np.asarray(lon, dtype=float)
        a = self.inv
        c = a.a * lon + a.b * lat + a.c - 0.5
        r = a.d * lon + a.e * lat + a.f - 0.5
        return r, c

    def elev(self, lat, lon):
        r, c = self.rc(lat, lon)
        return map_coordinates(self.zf, [np.atleast_1d(r), np.atleast_1d(c)], order=1, mode="nearest")


def fresnel_cepat(dem: Dem, a, b, ha, hb):
    """Rasio Fresnel minimum dan jarak (m) dengan profil vektor."""
    dist = ar.jarak_m(a[0], a[1], b[0], b[1])
    n = max(10, int(dist / STEP_CEPAT_M))
    t = np.linspace(0, 1, n + 1)
    zs = dem.elev(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    d = t * dist
    lam = 299.792458 / ar.ASUMSI["frekuensi_mhz"]
    z1, z2 = zs[0] + ha, zs[-1] + hb
    los = z1 + (z2 - z1) * t
    medan = zs + d * (dist - d) / (2 * 6371000.0 * ar.ASUMSI["faktor_k"])
    f1 = np.sqrt(np.maximum(lam * d * (dist - d) / max(dist, 1), 1e-9))
    rasio = ((los - medan)[1:n] / f1[1:n]).min()
    return float(rasio), dist


def anggaran():
    a = ar.ASUMSI
    return 10 * math.log10(a["daya_w"] * 1000) + a["gain_sirine_dbi"] + a["gain_bpbd_dbi"] - 2 * a["rugi_kabel_db"]


def margin_ruang_bebas(dist):
    fs = 32.45 + 20 * math.log10(ar.ASUMSI["frekuensi_mhz"]) + 20 * math.log10(max(dist, 1) / 1000)
    return anggaran() - fs - ar.ASUMSI["sensitivitas_dbm"]


def lolos_cepat(dem, a, b, ha, hb):
    rasio, dist = fresnel_cepat(dem, a, b, ha, hb)
    # ITM pada lintasan LOS biasanya beberapa dB di atas ruang bebas; sisakan 8 dB.
    return rasio >= 0.05 and margin_ruang_bebas(dist) - 8 >= ar.ASUMSI["margin_baik_db"], rasio


def verifikasi_itm(dem: Dem, a, b, ha, hb):
    """Hitung satu lompatan dengan metode yang sama seperti analisis_radio."""
    dist, n, zs = ar.profil(dem.z, dem.inv, a[0], a[1], b[0], b[1])
    rasio, d_hal, z_hal = ar.fresnel(dist, n, zs, ha, hb, ar.ASUMSI["frekuensi_mhz"], ar.ASUMSI["faktor_k"])
    red = ar.redaman_itm(dist, n, zs, ha, hb, ar.ASUMSI["frekuensi_mhz"], ar.ASUMSI["keandalan"])
    prx = anggaran() - red["andal"]
    margin = prx - ar.ASUMSI["sensitivitas_dbm"]
    d_m = np.linspace(0, dist, n + 1)
    return {
        "jarak_km": round(dist / 1000, 2),
        "fresnel_min": round(rasio, 2),
        "lintasan": "los_bersih" if rasio >= 0.6 else ("los_sebagian" if rasio >= 0 else "terhalang"),
        "redaman_andal_db": round(red["andal"], 1),
        "daya_terima_dbm": round(prx, 1),
        "margin_db": round(margin, 1),
        "status": ar.status_dari(margin, rasio),
        "elevasi_a_m": round(float(zs[0]), 1),
        "elevasi_b_m": round(float(zs[-1]), 1),
        "profil": ar.ringkas_profil(d_m, zs),
    }


def kandidat(dem: Dem, poligon):
    minx, miny, maxx, maxy = poligon.bounds
    r0, c0 = dem.rc(maxy, minx)
    r1, c1 = dem.rc(miny, maxx)
    r0, r1 = int(max(0, np.floor(min(r0, r1)))), int(min(dem.zf.shape[0] - 1, np.ceil(max(r0, r1))))
    c0, c1 = int(max(0, np.floor(min(c0, c1)))), int(min(dem.zf.shape[1] - 1, np.ceil(max(c0, c1))))
    blok = dem.zf[r0:r1 + 1, c0:c1 + 1]
    # Puncak lokal pada grid 3 piksel (~90 m), jendela ±1,5 km.
    kasar = blok[::3, ::3]
    puncak = (kasar == maximum_filter(kasar, size=33)) & (kasar > 5)
    rr, cc = np.nonzero(puncak)
    pts = set(zip((rr * 3 + r0).tolist(), (cc * 3 + c0).tolist()))
    # Grid 1,5 km supaya dataran rendah juga punya kandidat.
    for r in range(r0, r1 + 1, 50):
        for c in range(c0, c1 + 1, 50):
            pts.add((r, c))
    fwd = ~dem.inv
    pp = prep(poligon)
    out = []
    for r, c in pts:
        lon, lat = fwd * (c + 0.5, r + 0.5)
        z = float(dem.zf[r, c])
        # Lewati laut, tambak, dan rawa pesisir (DSM < 5 m).
        if z >= 5 and pp.contains(Point(lon, lat)):
            out.append((lat, lon, z))
    return out


def pilih_repeater(dem, bpbd, sirine, poligon):
    """sirine: daftar (id, lat, lon). Kembalikan daftar repeater dan sirine sisa.

    Semua kombinasi satu atau dua repeater dari kandidat terbaik dinilai:
      urutan: sirine terlayani terbanyak, lalu penalti terkecil
      (jumlah elevasi / PENALTI_ELEV_M + panjang lompatan / PENALTI_JARAK_KM)
    Repeater tersambung ke BPBD, atau ke repeater lainnya (dua lompatan). Satu
    repeater boleh berperan hanya sebagai perantara bila itu satu-satunya jalan.
    """
    kand = kandidat(dem, poligon)
    hb = ar.ASUMSI["tinggi_bpbd_m"]
    hr = TINGGI_REPEATER_M
    hs = ar.ASUMSI["tinggi_sirine_m"]
    bpos = (bpbd["lat"], bpbd["lon"])
    info = []
    for lat, lon, z in kand:
        cak = frozenset(sid for sid, slat, slon in sirine
                        if lolos_cepat(dem, (lat, lon), (slat, slon), hr, hs)[0])
        ok_b = lolos_cepat(dem, bpos, (lat, lon), hb, hr)[0]
        if cak or ok_b:
            info.append({"pos": (lat, lon), "z": z, "cak": cak, "ok_b": ok_b,
                         "d_b": ar.jarak_m(bpos[0], bpos[1], lat, lon) / 1000})
    # Batasi kandidat: yang melayani sirine (terbaik per jumlah layanan/elevasi)
    # dan perantara rendah yang tersambung ke BPBD.
    pelayan = sorted([c for c in info if c["cak"]], key=lambda c: (-len(c["cak"]), c["z"]))[:120]
    perantara = sorted([c for c in info if c["ok_b"]], key=lambda c: c["z"])[:60]

    def skor(cov, zs, km):
        # Jumlah sirine terlayani didahulukan; elevasi dan jarak hanya pemecah seri.
        return (len(cov), -(sum(zs) / PENALTI_ELEV_M + km / PENALTI_JARAK_KM))

    semua = []  # (skor, rencana)
    for a in pelayan:
        if a["ok_b"]:
            semua.append((skor(a["cak"], [a["z"]], a["d_b"]), [(a, "BPBD")]))
    pool = list({id(c): c for c in pelayan + perantara}.values())
    for i, a in enumerate(pool):
        for b in pool[i + 1:]:
            cov = a["cak"] | b["cak"]
            if not cov:
                continue
            ab = None
            for x, y in ((a, b), (b, a)):
                if not x["ok_b"]:
                    continue
                if y["ok_b"]:
                    rencana, km = [(x, "BPBD"), (y, "BPBD")], x["d_b"] + y["d_b"]
                else:
                    if not lolos_cepat(dem, x["pos"], y["pos"], hr, hr)[0]:
                        continue
                    rencana, km = [(x, "BPBD"), (y, 0)], x["d_b"] + ar.jarak_m(*x["pos"], *y["pos"]) / 1000
                sk = skor(cov, [x["z"], y["z"]], km)
                if not ab or sk > ab[0]:
                    ab = (sk, rencana)
            if ab:
                semua.append(ab)
    semua.sort(key=lambda x: x[0], reverse=True)

    def wujudkan(rencana):
        hasil, sisa = [], {s[0] for s in sirine}
        for no, (c, induk) in enumerate(rencana, start=1):
            if induk == "BPBD":
                hop = verifikasi_itm(dem, bpos, c["pos"], hb, hr)
                nama_induk = "BPBD"
            else:
                hop = verifikasi_itm(dem, rencana[induk][0]["pos"], c["pos"], hr, hr)
                nama_induk = 1
                if hasil and hasil[0]["hop_induk"]["status"] != "baik":
                    hop = dict(hop, status="gagal")
            dilayani = {}
            if hop["status"] == "baik":
                for sid, slat, slon in sirine:
                    if sid in c["cak"] and sid in sisa:
                        v = verifikasi_itm(dem, c["pos"], (slat, slon), hr, hs)
                        if v["status"] == "baik":
                            dilayani[sid] = v
            sisa -= set(dilayani)
            hasil.append({"no": no, "lat": round(c["pos"][0], 6), "lon": round(c["pos"][1], 6),
                          "elevasi_m": round(c["z"], 1), "induk": nama_induk, "hop_induk": hop,
                          "sirine": dilayani, "peran": "melayani sirine" if dilayani else "perantara"})
        # Buang repeater yang tidak berguna (tidak melayani dan bukan induk repeater lain).
        dipakai = {r["induk"] for r in hasil}
        if hasil and not hasil[0]["sirine"] and 1 not in dipakai or (len(hasil) == 2 and not hasil[1]["sirine"]):
            hasil = [r for r in hasil if r["sirine"]]
            for r in hasil:
                r["no"] = 1
        if len(hasil) == 2 and not hasil[1]["sirine"]:
            hasil = hasil[:1]
        n = len({s[0] for s in sirine}) - len(sisa)
        return n, hasil, sisa

    terbaik = None
    for sk, rencana in semua[:VERIFIKASI_TERATAS]:
        n, hasil, sisa = wujudkan(rencana)
        kunci = (n, sk[1])
        if n and (not terbaik or kunci > terbaik[0]):
            terbaik = (kunci, hasil, sisa)
        if terbaik and terbaik[0][0] == len(sirine):
            break
    if not terbaik:
        return [], {s[0] for s in sirine}
    return terbaik[1], terbaik[2]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    dem = Dem(sys.argv[1])
    data = json.loads(LINK.read_text())
    adm = {f["properties"]["adm2_name"]: shape(f["geometry"]) for f in json.loads(ADM2.read_text())["features"]}
    bpbd = {b["id"]: b for b in data["bpbd"]}
    per_kab = {}
    naik = []
    hb0, hs0 = ar.ASUMSI["tinggi_bpbd_m"], ar.ASUMSI["tinggi_sirine_m"]
    for l in data["link"]:
        if l["status"] in ("baik", "satu_lokasi"):
            continue
        b = bpbd[l["bpbd_id"]]
        # Hampir LOS: coba tinggikan antena dulu sebelum mencari repeater.
        solusi = None
        if (l.get("fresnel_min") or -9) >= -0.5 and (l.get("margin_db") or 0) >= ar.ASUMSI["margin_baik_db"]:
            for hb_baru, hs_baru in [(h, hs0) for h in range(int(hb0) + 1, MAKS_BPBD_M + 1)] + \
                                    [(hb0, h) for h in range(int(hs0) + 1, MAKS_SIRINE_M + 1)]:
                ok, _ = lolos_cepat(dem, (b["lat"], b["lon"]), (l["lat"], l["lon"]), hb_baru, hs_baru)
                if ok:
                    v = verifikasi_itm(dem, (b["lat"], b["lon"]), (l["lat"], l["lon"]), hb_baru, hs_baru)
                    if v["status"] == "baik":
                        solusi = {"id": l["id"], "kab_kota": l["kab_kota"], "tinggi_bpbd_m": hb_baru,
                                  "tinggi_sirine_m": hs_baru, "margin_db": v["margin_db"],
                                  "fresnel_min": v["fresnel_min"]}
                        break
        if solusi:
            naik.append(solusi)
            continue
        per_kab.setdefault(l["kab_kota"], []).append(l)
    for n in naik:
        print("naikkan antena:", n)

    keluaran = []
    for kab, links in sorted(per_kab.items()):
        b = bpbd[links[0]["bpbd_id"]]
        sir = [(l["id"], l["lat"], l["lon"]) for l in links]
        rep, sisa = pilih_repeater(dem, b, sir, adm[kab])
        kode = "".join(w[0] for w in kab.replace("Kota ", "K ").split())[:3].upper()
        for r in rep:
            r["id"] = f"RPT-{kode}-{r['no']}"
            if r["induk"] == "BPBD":
                r["induk"] = b["id"]
            else:
                r["induk"] = f"RPT-{kode}-{r['induk']}"
            del r["no"]
        keluaran.append({
            "kab_kota": kab,
            "bpbd_id": b["id"],
            "link_bermasalah": [l["id"] for l in links],
            "repeater": rep,
            "belum_terlayani": sorted(sisa),
        })
        print(f"{kab:24s} bermasalah {len(links):2d}  repeater {len(rep)}  terlayani {len(links)-len(sisa):2d}  sisa {sorted(sisa)}")
        for r in rep:
            print(f"   {r['id']} {r['lat']:.5f},{r['lon']:.5f} z={r['elevasi_m']:.0f} induk={r['induk']} "
                  f"hop={r['hop_induk']['jarak_km']}km m={r['hop_induk']['margin_db']} -> {sorted(r['sirine'])}")

    KELUARAN.write_text(json.dumps({
        "dibuat": data["dibuat"],
        "tinggi_repeater_m": TINGGI_REPEATER_M,
        "maks_repeater_per_kab": MAKS_REPEATER,
        "aturan": "Repeater di dalam poligon kab/kota, link ke BPBD atau repeater pertama harus Baik, "
                  "sirine terlayani bila link sirine–repeater Baik (LOS dan margin ≥ 20 dB, ITM 90%).",
        "naikkan_antena": naik,
        "kabupaten": keluaran,
    }, ensure_ascii=False, separators=(",", ":")))
    print(f"Ditulis {KELUARAN.relative_to(ROOT)} ({KELUARAN.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
