#!/usr/bin/env python3
"""Ubah petak Copernicus GLO-30 menjadi ubin ketinggian Terrarium (PNG z/x/y)
untuk lapisan kontur dan hillshade di menu Radio v2.

Keluaran: data/v2/dem/{z}/{x}/{y}.png (256 px, Web Mercator) dan
data/v2/dem/meta.json. Ketinggian dibulatkan ke 1 m supaya PNG kecil.
Encoding Terrarium: tinggi = (R*256 + G + B/256) - 32768.

Jalankan: python scripts/dem_tiles.py /path/ke/DEM_Copernicus [zmin] [zmax]
"""

from __future__ import annotations

import glob
import io
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.merge import merge
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

ROOT = Path(__file__).resolve().parents[1]
KELUARAN = ROOT / "data/v2/dem"
R = 6378137.0


def lonlat_ke_tile(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def batas_tile_merc(x, y, z):
    n = 2 ** z
    ukuran = 2 * math.pi * R / n
    minx = -math.pi * R + x * ukuran
    maxy = math.pi * R - y * ukuran
    return minx, maxy - ukuran, minx + ukuran, maxy


def main():
    folder = sys.argv[1]
    zmin = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    zmax = int(sys.argv[3]) if len(sys.argv) > 3 else 12
    sumber = [rasterio.open(f) for f in sorted(glob.glob(str(Path(folder) / "*.tif")))]
    mosaik, tr = merge(sumber)
    dem = mosaik[0].astype("float32")
    nod = sumber[0].nodata
    if nod is not None:
        dem[dem == nod] = np.nan
    crs = sumber[0].crs
    h, w = dem.shape
    lon0, lat1 = tr * (0, 0)
    lon1, lat0 = tr * (w, h)

    if KELUARAN.exists():
        shutil.rmtree(KELUARAN)
    total, jumlah = 0, 0
    for z in range(zmin, zmax + 1):
        x0, y0 = lonlat_ke_tile(lon0, lat1, z)
        x1, y1 = lonlat_ke_tile(lon1 - 1e-9, lat0 + 1e-9, z)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                b = batas_tile_merc(x, y, z)
                out = np.full((256, 256), np.nan, dtype="float32")
                reproject(
                    dem, out, src_transform=tr, src_crs=crs, src_nodata=np.nan,
                    dst_transform=from_bounds(*b, 256, 256), dst_crs="EPSG:3857", dst_nodata=np.nan,
                    resampling=Resampling.average if z < 11 else Resampling.bilinear,
                )
                if np.isnan(out).all():
                    continue
                v = np.round(np.nan_to_num(out, nan=0.0)) + 32768
                v = np.clip(v, 0, 65535).astype(np.uint32)
                rgb = np.stack([(v // 256).astype(np.uint8), (v % 256).astype(np.uint8), np.zeros_like(v, dtype=np.uint8)], -1)
                p = KELUARAN / str(z) / str(x)
                p.mkdir(parents=True, exist_ok=True)
                buf = io.BytesIO()
                Image.fromarray(rgb, "RGB").save(buf, "PNG", optimize=True)
                (p / f"{y}.png").write_bytes(buf.getvalue())
                total += buf.tell()
                jumlah += 1
        print(f"z{z}: kumulatif {jumlah} ubin, {total/1e6:.1f} MB")
    (KELUARAN / "meta.json").write_text(json.dumps({
        "encoding": "terrarium", "tileSize": 256, "minzoom": zmin, "maxzoom": zmax,
        "bounds": [round(lon0, 4), round(lat0, 4), round(lon1, 4), round(lat1, 4)],
        "atribusi": "Copernicus DEM GLO-30 © DLR e.V. 2010-2014 dan © Airbus Defence and Space GmbH 2014-2018, "
                    "disediakan di bawah COPERNICUS oleh Uni Eropa dan ESA",
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
