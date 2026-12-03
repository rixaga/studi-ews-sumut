// Menu "Radio" pada dasbor v2: prakiraan link VHF dari kantor BPBD ke titik
// sirine di kabupaten/kota yang sama. Data dihitung luring oleh
// scripts/analisis_radio.py; peramban hanya menampilkan.
import maplibregl from "maplibre-gl";
import mlcontour from "maplibre-contour";

type DemSource = InstanceType<typeof mlcontour.DemSource>;
import { asset, escapeHtml } from "./model";

type Status = "baik" | "marginal" | "lemah" | "gagal" | "satu_lokasi";

interface Link {
  id: string;
  tahap: string;
  kab_kota: string;
  kecamatan: string | null;
  desa: string | null;
  nama: string | null;
  lon: number;
  lat: number;
  asal_titik: string;
  catatan: string;
  bpbd_id: string;
  jarak_km: number;
  elevasi_bpbd_m: number;
  elevasi_sirine_m: number;
  status: Status;
  fresnel_min: number | null;
  lintasan?: "los_bersih" | "los_sebagian" | "terhalang";
  penghalang_km?: number;
  penghalang_elev_m?: number;
  redaman_ruang_bebas_db?: number;
  redaman_median_db?: number;
  redaman_andal_db?: number;
  daya_terima_dbm?: number;
  margin_db?: number;
  profil: [number, number][];
}

interface Bpbd {
  id: string;
  nama: string;
  kab_kota: string;
  lon: number;
  lat: number;
  elevasi_m: number;
}

interface Asumsi {
  frekuensi_mhz: number;
  daya_w: number;
  gain_sirine_dbi: number;
  gain_bpbd_dbi: number;
  rugi_kabel_db: number;
  tinggi_sirine_m: number;
  tinggi_bpbd_m: number;
  sensitivitas_dbm: number;
  margin_baik_db: number;
  margin_cukup_db: number;
  faktor_k: number;
  keandalan: number;
}

interface BerkasRadio {
  dibuat: string;
  sumber_titik: string;
  aturan_titik: string;
  dem: string;
  model: string;
  asumsi: Asumsi;
  bpbd: Bpbd[];
  link: Link[];
  tanpa_koordinat: Omit<Link, "jarak_km" | "profil" | "status">[];
}

interface Hop {
  jarak_km: number;
  fresnel_min: number;
  lintasan: "los_bersih" | "los_sebagian" | "terhalang";
  redaman_andal_db: number;
  daya_terima_dbm: number;
  margin_db: number;
  status: Status;
  elevasi_a_m: number;
  elevasi_b_m: number;
  profil: [number, number][];
}

interface Repeater {
  id: string;
  lat: number;
  lon: number;
  elevasi_m: number;
  induk: string;
  hop_induk: Hop;
  sirine: Record<string, Hop>;
  peran: string;
}

interface KabRepeater {
  kab_kota: string;
  bpbd_id: string;
  link_bermasalah: string[];
  repeater: Repeater[];
  belum_terlayani: string[];
}

interface NaikAntena {
  id: string;
  kab_kota: string;
  tinggi_bpbd_m: number;
  tinggi_sirine_m: number;
  margin_db: number;
  fresnel_min: number;
}

interface BerkasRepeater {
  tinggi_repeater_m: number;
  maks_repeater_per_kab: number;
  aturan: string;
  naikkan_antena: NaikAntena[];
  kabupaten: KabRepeater[];
}

type Solusi =
  | { jenis: "repeater"; rpt: Repeater; hop: Hop }
  | { jenis: "naik"; naik: NaikAntena }
  | { jenis: "belum" }
  | { jenis: "tidak_perlu" };

const WARNA: Record<Status, string> = {
  baik: "#2E7D32",
  marginal: "#F9A825",
  lemah: "#EF6C00",
  gagal: "#C62828",
  satu_lokasi: "#607D8B",
};

const LABEL: Record<Status, string> = {
  baik: "Baik",
  marginal: "Marginal",
  lemah: "Lemah",
  gagal: "Gagal, perlu repeater",
  satu_lokasi: "Satu lokasi",
};

const LABEL_LINTASAN: Record<string, string> = {
  los_bersih: "LOS bersih (≥ 60% zona Fresnel)",
  los_sebagian: "LOS, zona Fresnel terhalang sebagian",
  terhalang: "Terhalang medan (non-LOS)",
};

const angka = (v: number | null | undefined, digit = 1) =>
  v == null || Number.isNaN(v)
    ? "—"
    : new Intl.NumberFormat("id-ID", { minimumFractionDigits: digit, maximumFractionDigits: digit }).format(v);

function el<T extends HTMLElement>(sel: string): T | null {
  return document.querySelector<T>(sel);
}

function solusi(l: Link): Solusi {
  if (l.status === "baik" || l.status === "satu_lokasi") return { jenis: "tidak_perlu" };
  if (!rep) return { jenis: "belum" };
  const n = rep.naikkan_antena.find((x) => x.id === l.id);
  if (n) return { jenis: "naik", naik: n };
  for (const k of rep.kabupaten)
    for (const r of k.repeater) if (r.sirine[l.id]) return { jenis: "repeater", rpt: r, hop: r.sirine[l.id] };
  return { jenis: "belum" };
}

function semuaRepeater(): Repeater[] {
  return rep ? rep.kabupaten.flatMap((k) => k.repeater) : [];
}

function kabRepeater(r: Repeater): string {
  return rep?.kabupaten.find((k) => k.repeater.includes(r))?.kab_kota ?? "";
}

function teksSolusi(l: Link): string {
  const s = solusi(l);
  if (s.jenis === "tidak_perlu") return "—";
  if (s.jenis === "naik")
    return s.naik.tinggi_bpbd_m !== data?.asumsi.tinggi_bpbd_m
      ? `Tinggikan antena BPBD ke ${s.naik.tinggi_bpbd_m} m`
      : `Tinggikan tiang sirine ke ${s.naik.tinggi_sirine_m} m`;
  if (s.jenis === "repeater") return `Lewat ${s.rpt.id} (margin ${angka(s.hop.margin_db)} dB)`;
  return "Belum ada solusi, perlu survei";
}

let data: BerkasRadio | null = null;
let rep: BerkasRepeater | null = null;
let tampilRepeater = true;
let demSource: DemSource | null = null;

interface Pemancar {
  id: string;
  jenis: "bpbd" | "repeater";
  nama: string;
  kab_kota: string;
  gambar: string;
  batas: [number, number, number, number];
  persen_baik: number;
}

interface BerkasCakupan {
  metode: string;
  radius_km: number;
  kalibrasi: {
    koreksi_los_db: number;
    koreksi_terhalang_db: number;
    sebaran_los_db: number;
    link_uji?: number;
    persen_status_sama?: number;
  };
  gabungan: { gambar: string; batas: [number, number, number, number] };
  pemancar: Pemancar[];
}

let cakupan: BerkasCakupan | null = null;
const DEM_BATAS: [number, number, number, number] = [98, 1, 100, 5];
const DEM_ATRIBUSI =
  'Kontur &amp; relief: <a href="https://spacedata.copernicus.eu/collections/copernicus-digital-elevation-model" target="_blank" rel="noopener">Copernicus DEM GLO-30</a> © DLR e.V. 2010-2014, © Airbus Defence and Space GmbH 2014-2018, disediakan di bawah COPERNICUS oleh Uni Eropa dan ESA';
let peta: maplibregl.Map | null = null;
let petaSiap = false;
let terpilih: string | null = null;

function saringan(): Link[] {
  if (!data) return [];
  const kab = el<HTMLSelectElement>("#radio-kab")?.value ?? "";
  const st = el<HTMLSelectElement>("#radio-status")?.value ?? "";
  return data.link.filter((l) => (!kab || l.kab_kota === kab) && (!st || l.status === st));
}

function gambarAsumsi() {
  if (!data) return;
  const a = data.asumsi;
  const node = el<HTMLElement>("#radio-asumsi");
  if (!node) return;
  node.innerHTML =
    `<strong>Asumsi:</strong> ${angka(a.frekuensi_mhz, 1)} MHz · ${angka(a.daya_w, 0)} W · ` +
    `antena BPBD ${angka(a.gain_bpbd_dbi, 0)} dBi pada ${angka(a.tinggi_bpbd_m, 0)} m · ` +
    `antena sirine ${angka(a.gain_sirine_dbi, 0)} dBi (Yagi) pada ${angka(a.tinggi_sirine_m, 0)} m · ` +
    `rugi kabel ${angka(a.rugi_kabel_db, 0)} dB per sisi · sensitivitas ${angka(a.sensitivitas_dbm, 0)} dBm · ` +
    `keandalan ${Math.round(a.keandalan * 100)}%. ` +
    `Status: Baik ≥ ${angka(a.margin_baik_db, 0)} dB margin, Marginal ${angka(a.margin_cukup_db, 0)}–${angka(a.margin_baik_db, 0)} dB, Lemah 0–${angka(a.margin_cukup_db, 0)} dB, Gagal &lt; 0 dB.`;
  const sumber = el<HTMLElement>("#radio-sumber");
  if (sumber)
    sumber.textContent =
      `Titik: ${data.sumber_titik}. ${data.aturan_titik} Kantor BPBD: data/kantor_bpbd.geojson. ` +
      `DEM: ${data.dem}. Model: ${data.model}. Dihitung ${data.dibuat} dengan scripts/analisis_radio.py.`;
}

function gambarRingkas(list: Link[]) {
  const node = el<HTMLElement>("#radio-ringkas");
  if (!node || !data) return;
  const kab = el<HTMLSelectElement>("#radio-kab")?.value ?? "";
  const hitung = (s: Status) => list.filter((l) => l.status === s).length;
  const tanpa = data.tanpa_koordinat.filter((t) => !kab || t.kab_kota === kab).length;
  const kartu = (s: Status) =>
    `<div class="radio-angka" style="--w:${WARNA[s]}"><p class="v3-angka v3-angka-kecil">${hitung(s)}</p><p class="v3-angka-catatan">${LABEL[s]}</p></div>`;
  const bermasalah = list.filter((l) => !["baik", "satu_lokasi"].includes(l.status));
  const viaRpt = bermasalah.filter((l) => solusi(l).jenis === "repeater").length;
  const viaNaik = bermasalah.filter((l) => solusi(l).jenis === "naik").length;
  const belum = bermasalah.filter((l) => solusi(l).jenis === "belum").length;
  const nRpt = semuaRepeater().filter((r) => !kab || kabRepeater(r) === kab).length;
  node.innerHTML =
    (["baik", "marginal", "lemah", "gagal"] as Status[]).map(kartu).join("") +
    `<div class="radio-angka" style="--w:#9e9e9e"><p class="v3-angka v3-angka-kecil">${tanpa}</p><p class="v3-angka-catatan">Belum ada koordinat</p></div>` +
    (rep
      ? `<p class="radio-setelah"><strong>Dengan rekomendasi:</strong> ${nRpt} repeater melayani ${viaRpt} link, ` +
        `${viaNaik} link cukup dengan menaikkan antena, ${belum} link belum ada solusi. ` +
        `Link yang tadinya Baik tetap langsung ke BPBD.</p>`
      : "");
}

function gambarTabel(list: Link[]) {
  const isi = el<HTMLElement>("#radio-tabel-isi");
  if (!isi) return;
  const urut = [...list].sort((a, b) => (a.margin_db ?? 999) - (b.margin_db ?? 999));
  isi.innerHTML = urut
    .map(
      (l) => `<tr data-id="${l.id}" class="${l.id === terpilih ? "terpilih" : ""}">
        <td>${escapeHtml(l.id)}</td>
        <td>${l.tahap === "Tahap I" ? "I (final)" : "II (Alt 1)"}</td>
        <td>${escapeHtml(l.kab_kota)}</td>
        <td>${escapeHtml(l.desa ?? "—")}</td>
        <td>${escapeHtml(l.nama)}</td>
        <td class="num">${angka(l.jarak_km, 1)}</td>
        <td class="num">${l.fresnel_min == null ? "—" : angka(l.fresnel_min, 2)}</td>
        <td class="num">${angka(l.margin_db, 1)}</td>
        <td><span class="pil" style="background:${WARNA[l.status]}22;color:${WARNA[l.status]}">${LABEL[l.status]}</span></td>
        <td>${escapeHtml(teksSolusi(l))}</td>
      </tr>`,
    )
    .join("");
  const meta = el<HTMLElement>("#radio-tabel-meta");
  if (meta) meta.textContent = `${list.length} link, diurutkan dari margin terkecil`;
  const tanpa = el<HTMLElement>("#radio-tanpa");
  if (tanpa && data) {
    const kab = el<HTMLSelectElement>("#radio-kab")?.value ?? "";
    const t = data.tanpa_koordinat.filter((x) => !kab || x.kab_kota === kab);
    tanpa.textContent = t.length
      ? `Belum dianalisis karena tanpa koordinat: ${t.map((x) => `${x.kab_kota} – ${x.desa ?? x.kecamatan ?? ""}${x.nama ? ` (${x.nama})` : ""}`).join("; ")}.`
      : "";
  }
}

function geojsonLink(list: Link[]) {
  const bmap = new Map(data!.bpbd.map((b) => [b.id, b]));
  return {
    garis: {
      type: "FeatureCollection" as const,
      features: list.map((l) => {
        const b = bmap.get(l.bpbd_id)!;
        return {
          type: "Feature" as const,
          id: l.id,
          properties: {
            id: l.id,
            status: l.status,
            warna: WARNA[l.status],
            gagal: l.status === "gagal" ? 1 : 0,
            via: solusi(l).jenis === "repeater" ? 1 : 0,
          },
          geometry: { type: "LineString" as const, coordinates: [[b.lon, b.lat], [l.lon, l.lat]] },
        };
      }),
    },
    titik: {
      type: "FeatureCollection" as const,
      features: list.map((l) => ({
        type: "Feature" as const,
        properties: { id: l.id, status: l.status, warna: WARNA[l.status], nama: l.nama ?? "", desa: l.desa ?? "" },
        geometry: { type: "Point" as const, coordinates: [l.lon, l.lat] },
      })),
    },
    repeater: (() => {
      const kab = el<HTMLSelectElement>("#radio-kab")?.value ?? "";
      const rs = semuaRepeater().filter((r) => !kab || kabRepeater(r) === kab);
      const posisi = new Map<string, [number, number]>(data!.bpbd.map((b) => [b.id, [b.lon, b.lat]]));
      for (const r of semuaRepeater()) posisi.set(r.id, [r.lon, r.lat]);
      const idTampil = new Set(list.map((l) => l.id));
      return {
        titik: {
          type: "FeatureCollection" as const,
          features: rs.map((r) => ({
            type: "Feature" as const,
            properties: { id: r.id, label: r.id.replace("RPT-", "") },
            geometry: { type: "Point" as const, coordinates: [r.lon, r.lat] },
          })),
        },
        garis: {
          type: "FeatureCollection" as const,
          features: [
            ...rs.map((r) => ({
              type: "Feature" as const,
              properties: { id: r.id, jenis: "tulang" },
              geometry: { type: "LineString" as const, coordinates: [posisi.get(r.induk)!, [r.lon, r.lat]] },
            })),
            ...rs.flatMap((r) =>
              Object.keys(r.sirine)
                .filter((sid) => idTampil.has(sid))
                .map((sid) => {
                  const l = data!.link.find((x) => x.id === sid)!;
                  return {
                    type: "Feature" as const,
                    properties: { id: sid, jenis: "layanan" },
                    geometry: { type: "LineString" as const, coordinates: [[r.lon, r.lat], [l.lon, l.lat]] },
                  };
                }),
            ),
          ],
        },
      };
    })(),
    bpbd: {
      type: "FeatureCollection" as const,
      features: data!.bpbd.map((b) => ({
        type: "Feature" as const,
        properties: { id: b.id, nama: b.nama },
        geometry: { type: "Point" as const, coordinates: [b.lon, b.lat] },
      })),
    },
  };
}

function perbaruiPeta(list: Link[], paskan: boolean) {
  if (!peta || !petaSiap) return;
  const gj = geojsonLink(list);
  (peta.getSource("radio-garis") as maplibregl.GeoJSONSource).setData(gj.garis);
  (peta.getSource("radio-titik") as maplibregl.GeoJSONSource).setData(gj.titik);
  (peta.getSource("radio-rpt") as maplibregl.GeoJSONSource).setData(gj.repeater.titik);
  (peta.getSource("radio-rpt-garis") as maplibregl.GeoJSONSource).setData(gj.repeater.garis);
  aturLapisRepeater();
  peta.setFilter("radio-terpilih", ["==", ["get", "id"], terpilih ?? ""]);
  if (paskan && list.length) {
    const bmap = new Map(data!.bpbd.map((b) => [b.id, b]));
    const b = new maplibregl.LngLatBounds();
    for (const l of list) {
      b.extend([l.lon, l.lat]);
      const k = bmap.get(l.bpbd_id)!;
      b.extend([k.lon, k.lat]);
    }
    peta.fitBounds(b, { padding: 48, maxZoom: 12, duration: 600 });
  }
}

function aturLapisRepeater() {
  if (!peta || !petaSiap) return;
  const tampak = tampilRepeater ? "visible" : "none";
  for (const id of ["radio-rpt", "radio-rpt-label", "radio-rpt-tulang", "radio-rpt-layanan"])
    peta.setLayoutProperty(id, "visibility", tampak);
  // Saat repeater tampil, garis langsung untuk link yang sudah lewat repeater disembunyikan.
  const dasar: maplibregl.FilterSpecification = tampilRepeater ? ["==", ["get", "via"], 0] : ["has", "id"];
  peta.setFilter("radio-garis-utuh", ["all", ["==", ["get", "gagal"], 0], dasar]);
  peta.setFilter("radio-garis-gagal", ["all", ["==", ["get", "gagal"], 1], dasar]);
}

function tambahMedan(m: maplibregl.Map) {
  if (!demSource) return;
  m.addSource("radio-dem", {
    type: "raster-dem",
    encoding: "terrarium",
    tiles: [demSource.sharedDemProtocolUrl],
    tileSize: 256,
    maxzoom: 12,
    bounds: DEM_BATAS,
    attribution: DEM_ATRIBUSI,
  });
  m.addLayer({
    id: "radio-hillshade",
    type: "hillshade",
    source: "radio-dem",
    paint: {
      "hillshade-exaggeration": 0.45,
      "hillshade-shadow-color": "#3e2723",
      "hillshade-highlight-color": "#ffffff",
      "hillshade-accent-color": "#5d4037",
    },
  });
  m.addSource("radio-kontur", {
    type: "vector",
    tiles: [
      demSource.contourProtocolUrl({
        thresholds: { 7: [200, 1000], 9: [100, 500], 11: [50, 250], 12: [25, 100], 14: [10, 50] },
        contourLayer: "kontur",
        elevationKey: "ele",
        levelKey: "level",
      }),
    ],
    maxzoom: 15,
    bounds: DEM_BATAS,
  });
  m.addLayer({
    id: "radio-kontur-garis",
    type: "line",
    source: "radio-kontur",
    "source-layer": "kontur",
    paint: {
      "line-color": "#6d4c41",
      "line-opacity": ["match", ["get", "level"], 1, 0.75, 0.4],
      "line-width": ["match", ["get", "level"], 1, 1.1, 0.5],
    },
  });
  m.addLayer({
    id: "radio-kontur-label",
    type: "symbol",
    source: "radio-kontur",
    "source-layer": "kontur",
    filter: [">", ["get", "level"], 0],
    layout: {
      "symbol-placement": "line",
      "text-size": 10,
      "text-field": ["concat", ["number-format", ["get", "ele"], {}], " m"],
      "text-font": ["Noto Sans Regular"],
    },
    paint: { "text-color": "#5d4037", "text-halo-color": "#fff", "text-halo-width": 1.2 },
  });
}

function sudut(b: [number, number, number, number]): [[number, number], [number, number], [number, number], [number, number]] {
  return [
    [b[0], b[3]],
    [b[2], b[3]],
    [b[2], b[1]],
    [b[0], b[1]],
  ];
}

function aturCakupan() {
  if (!peta || !petaSiap || !cakupan) return;
  const pilihan = el<HTMLSelectElement>("#radio-cakupan")?.value ?? "gabungan";
  const ket = el<HTMLElement>("#radio-cakupan-ket");
  const nyala = el<HTMLInputElement>("#radio-tog-cakupan")?.checked ?? true;
  if (!nyala) {
    if (peta.getLayer("radio-cakupan")) peta.setLayoutProperty("radio-cakupan", "visibility", "none");
    if (ket) ket.textContent = "";
    return;
  }
  const p = cakupan.pemancar.find((x) => x.id === pilihan);
  const gambar = p ? p.gambar : cakupan.gabungan.gambar;
  const batas = p ? p.batas : cakupan.gabungan.batas;
  const url = new URL(asset(`data/v2/radio/cakupan/${gambar}`), location.href).href;
  const src = peta.getSource("radio-cakupan") as maplibregl.ImageSource | undefined;
  if (src) src.updateImage({ url, coordinates: sudut(batas) });
  else {
    peta.addSource("radio-cakupan", { type: "image", url, coordinates: sudut(batas) });
    peta.addLayer(
      { id: "radio-cakupan", type: "raster", source: "radio-cakupan", paint: { "raster-opacity": 0.85, "raster-resampling": "nearest" } },
      "radio-terpilih",
    );
  }
  peta.setLayoutProperty("radio-cakupan", "visibility", "visible");
  if (ket)
    ket.textContent = p
      ? `${p.nama} (${p.kab_kota}): radius ${cakupan.radius_km} km, ${angka(p.persen_baik, 1)}% area kotak berstatus Baik.`
      : "Gabungan: status terbaik dari BPBD dan repeater milik kabupaten/kota tempat lokasi itu berada.";
  if (p && peta) {
    peta.fitBounds(
      new maplibregl.LngLatBounds([p.batas[0], p.batas[1]], [p.batas[2], p.batas[3]]),
      { padding: 30, duration: 500 },
    );
  }
}

async function muatCakupan() {
  if (cakupan) return;
  try {
    const r = await fetch(asset("data/v2/radio/cakupan/cakupan.json"), { cache: "no-cache" });
    if (!r.ok) return;
    cakupan = (await r.json()) as BerkasCakupan;
  } catch {
    return;
  }
  const sel = el<HTMLSelectElement>("#radio-cakupan");
  if (sel) {
    const bpbd = cakupan.pemancar.filter((p) => p.jenis === "bpbd");
    const rpt = cakupan.pemancar.filter((p) => p.jenis === "repeater");
    sel.insertAdjacentHTML(
      "beforeend",
      `<optgroup label="Kantor BPBD">${bpbd.map((p) => `<option value="${p.id}">${escapeHtml(p.nama)}</option>`).join("")}</optgroup>` +
        `<optgroup label="Repeater rekomendasi">${rpt.map((p) => `<option value="${p.id}">${escapeHtml(p.id)} · ${escapeHtml(p.kab_kota)}</option>`).join("")}</optgroup>`,
    );
  }
  const met = el<HTMLElement>("#radio-cakupan-metode");
  if (met)
    met.textContent =
      `Peta cakupan: ${cakupan.metode} Koreksi ${angka(cakupan.kalibrasi.koreksi_los_db)} dB (LOS) dan ` +
      `${angka(cakupan.kalibrasi.koreksi_terhalang_db)} dB (terhalang); status cocok ${cakupan.kalibrasi.persen_status_sama ?? "—"}% dengan ITM pada ${cakupan.kalibrasi.link_uji ?? "—"} link nyata. ` +
      `Sel ±280 m, jadi gunakan untuk penyaringan awal, bukan pengganti profil per titik.`;
}

function aturLapisMedan() {
  if (!peta || !petaSiap || !peta.getLayer("radio-hillshade")) return;
  const relief = el<HTMLInputElement>("#radio-tog-relief")?.checked ?? true;
  const kontur = el<HTMLInputElement>("#radio-tog-kontur")?.checked ?? true;
  peta.setLayoutProperty("radio-hillshade", "visibility", relief ? "visible" : "none");
  for (const id of ["radio-kontur-garis", "radio-kontur-label"])
    peta.setLayoutProperty(id, "visibility", kontur ? "visible" : "none");
}

function buatPeta() {
  const wadah = el<HTMLElement>("#radio-map");
  if (!wadah || peta || !data) return;
  if (!demSource) {
    const dasar = new URL(asset("data/v2/dem/"), location.href).href;
    demSource = new mlcontour.DemSource({
      url: `${dasar}{z}/{x}/{y}.png`,
      encoding: "terrarium",
      maxzoom: 12,
      worker: true,
      cacheSize: 100,
    });
    demSource.setupMaplibre(maplibregl);
  }
  peta = new maplibregl.Map({
    container: wadah,
    style: "https://tiles.openfreemap.org/styles/liberty",
    center: [98.9, 2.6],
    zoom: 6.4,
    minZoom: 4,
    maxZoom: 17,
    renderWorldCopies: false,
    attributionControl: { compact: true },
  });
  peta.dragRotate.disable();
  peta.touchZoomRotate.disableRotation();
  peta.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  peta.on("load", () => {
    const m = peta!;
    tambahMedan(m);
    const gj = geojsonLink(saringan());
    m.addSource("radio-garis", { type: "geojson", data: gj.garis });
    m.addSource("radio-titik", { type: "geojson", data: gj.titik });
    m.addSource("radio-bpbd", { type: "geojson", data: gj.bpbd });
    m.addLayer({
      id: "radio-terpilih",
      type: "line",
      source: "radio-garis",
      filter: ["==", ["get", "id"], ""],
      paint: { "line-color": "#1c1c1f", "line-width": 7, "line-opacity": 0.35 },
    });
    m.addLayer({
      id: "radio-garis-utuh",
      type: "line",
      source: "radio-garis",
      filter: ["==", ["get", "gagal"], 0],
      paint: { "line-color": ["get", "warna"], "line-width": 2.4, "line-opacity": 0.9 },
    });
    m.addLayer({
      id: "radio-garis-gagal",
      type: "line",
      source: "radio-garis",
      filter: ["==", ["get", "gagal"], 1],
      paint: { "line-color": ["get", "warna"], "line-width": 2.4, "line-dasharray": [2, 1.5] },
    });
    m.addSource("radio-rpt", { type: "geojson", data: gj.repeater.titik });
    m.addSource("radio-rpt-garis", { type: "geojson", data: gj.repeater.garis });
    m.addLayer({
      id: "radio-rpt-tulang",
      type: "line",
      source: "radio-rpt-garis",
      filter: ["==", ["get", "jenis"], "tulang"],
      paint: { "line-color": "#6A1B9A", "line-width": 3.2, "line-opacity": 0.9 },
    });
    m.addLayer({
      id: "radio-rpt-layanan",
      type: "line",
      source: "radio-rpt-garis",
      filter: ["==", ["get", "jenis"], "layanan"],
      paint: { "line-color": "#2E7D32", "line-width": 2, "line-dasharray": [1, 1.2] },
    });
    m.addLayer({
      id: "radio-titik",
      type: "circle",
      source: "radio-titik",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 4, 12, 8],
        "circle-color": ["get", "warna"],
        "circle-stroke-color": "#fff",
        "circle-stroke-width": 1.5,
      },
    });
    m.addLayer({
      id: "radio-bpbd",
      type: "circle",
      source: "radio-bpbd",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 6, 12, 11],
        "circle-color": "#0D47A1",
        "circle-stroke-color": "#fff",
        "circle-stroke-width": 2,
      },
    });
    m.addLayer({
      id: "radio-rpt",
      type: "circle",
      source: "radio-rpt",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 6, 12, 10],
        "circle-color": "#6A1B9A",
        "circle-stroke-color": "#fff",
        "circle-stroke-width": 2,
      },
    });
    m.addLayer({
      id: "radio-rpt-label",
      type: "symbol",
      source: "radio-rpt",
      minzoom: 7,
      layout: { "text-field": ["get", "label"], "text-size": 11, "text-offset": [0, 1.2], "text-anchor": "top" },
      paint: { "text-color": "#6A1B9A", "text-halo-color": "#fff", "text-halo-width": 1.5 },
    });
    m.on("click", "radio-rpt", (e) => {
      const id = e.features?.[0]?.properties?.id as string | undefined;
      if (id) pilihRepeater(id, false);
    });
    m.on("mouseenter", "radio-rpt", () => (m.getCanvas().style.cursor = "pointer"));
    m.on("mouseleave", "radio-rpt", () => (m.getCanvas().style.cursor = ""));
    m.addLayer({
      id: "radio-bpbd-label",
      type: "symbol",
      source: "radio-bpbd",
      minzoom: 8,
      layout: { "text-field": ["get", "nama"], "text-size": 11, "text-offset": [0, 1.3], "text-anchor": "top" },
      paint: { "text-color": "#0D47A1", "text-halo-color": "#fff", "text-halo-width": 1.5 },
    });
    for (const lapis of ["radio-titik", "radio-garis-utuh", "radio-garis-gagal"]) {
      m.on("click", lapis, (e) => {
        const id = e.features?.[0]?.properties?.id as string | undefined;
        if (id) pilih(id, false);
      });
      m.on("mouseenter", lapis, () => (m.getCanvas().style.cursor = "pointer"));
      m.on("mouseleave", lapis, () => (m.getCanvas().style.cursor = ""));
    }
    m.on("click", "radio-bpbd", (e) => {
      const f = e.features?.[0];
      if (!f) return;
      new maplibregl.Popup({ offset: 10 })
        .setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
        .setHTML(`<strong>${escapeHtml(f.properties?.nama)}</strong>`)
        .addTo(m);
    });
    petaSiap = true;
    aturLapisMedan();
    aturCakupan();
    perbaruiPeta(saringan(), true);
  });
}

/** Profil medan dengan garis pandang dan batas 60% zona Fresnel pertama. */
interface ProfilMasuk {
  label: string;
  jarak_km: number;
  profil: [number, number][];
  elev_a: number;
  elev_b: number;
  h_a: number;
  h_b: number;
  status: Status;
  fresnel_min: number | null;
  penghalang_km?: number;
  penghalang_elev_m?: number;
  warna_a: string;
  warna_b: string;
  nama_a: string;
}

function gambarProfil(l: Link) {
  if (!data) return;
  gambarProfilUmum({
    label: l.id,
    jarak_km: l.jarak_km,
    profil: l.profil,
    elev_a: l.elevasi_bpbd_m,
    elev_b: l.elevasi_sirine_m,
    h_a: data.asumsi.tinggi_bpbd_m,
    h_b: data.asumsi.tinggi_sirine_m,
    status: l.status,
    fresnel_min: l.fresnel_min,
    penghalang_km: l.penghalang_km,
    penghalang_elev_m: l.penghalang_elev_m,
    warna_a: "#0D47A1",
    warna_b: "#1c1c1f",
    nama_a: "BPBD",
  });
}

function gambarProfilUmum(l: ProfilMasuk) {
  const node = el<HTMLElement>("#radio-profil");
  if (!node || !data) return;
  const a = data.asumsi;
  const D = l.jarak_km * 1000;
  const lam = 299.792458 / a.frekuensi_mhz;
  const Re = 6371000 * a.faktor_k;
  const z1 = l.elev_a + l.h_a;
  const z2 = l.elev_b + l.h_b;
  // Lengkung bumi dimasukkan ke medan supaya garis pandang tetap lurus.
  const medan = l.profil.map(([dk, z]) => {
    const d = dk * 1000;
    return [dk, z + (d * (D - d)) / (2 * Re)] as [number, number];
  });
  const fres = l.profil.map(([dk]) => {
    const d = dk * 1000;
    const los = z1 + ((z2 - z1) * d) / Math.max(D, 1);
    const r = Math.sqrt(Math.max((lam * d * (D - d)) / Math.max(D, 1), 0));
    return [dk, los, los - 0.6 * r] as [number, number, number];
  });
  const W = 760;
  const H = 260;
  const P = { l: 52, r: 14, t: 14, b: 34 };
  const ys = [...medan.map((p) => p[1]), z1, z2, ...fres.map((p) => p[2])];
  let yMin = Math.min(...ys);
  let yMax = Math.max(...ys);
  const pad = (yMax - yMin) * 0.08 || 10;
  yMin = Math.floor((yMin - pad) / 10) * 10;
  yMax = Math.ceil((yMax + pad) / 10) * 10;
  const xMax = Math.max(l.jarak_km, 0.001);
  const sx = (x: number) => P.l + (x / xMax) * (W - P.l - P.r);
  const sy = (y: number) => H - P.b - ((y - yMin) / (yMax - yMin)) * (H - P.t - P.b);
  const area =
    `M${sx(0)},${sy(yMin)} ` + medan.map(([x, y]) => `L${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join(" ") + ` L${sx(xMax)},${sy(yMin)} Z`;
  const garisF = fres.map(([x, , y], i) => `${i ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join(" ");
  const ticksY = 5;
  const gridY = Array.from({ length: ticksY + 1 }, (_, i) => yMin + ((yMax - yMin) * i) / ticksY);
  const ticksX = Array.from({ length: 6 }, (_, i) => (xMax * i) / 5);
  const warna = WARNA[l.status];
  const hal =
    l.penghalang_km != null && (l.fresnel_min ?? 1) < 0.6
      ? (() => {
          const d = l.penghalang_km! * 1000;
          const y = l.penghalang_elev_m! + (d * (D - d)) / (2 * Re);
          return `<circle cx="${sx(l.penghalang_km!)}" cy="${sy(y)}" r="5" fill="#C62828" stroke="#fff" stroke-width="1.5"><title>Titik paling menghalangi: km ${angka(l.penghalang_km, 2)}, ${angka(l.penghalang_elev_m, 0)} m</title></circle>`;
        })()
      : "";
  node.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="radio-svg" role="img" aria-label="Profil medan ${escapeHtml(l.label)}">
    ${gridY.map((y) => `<line x1="${P.l}" x2="${W - P.r}" y1="${sy(y)}" y2="${sy(y)}" stroke="#eceef3"/><text x="${P.l - 6}" y="${sy(y) + 4}" text-anchor="end" class="ax">${Math.round(y)}</text>`).join("")}
    ${ticksX.map((x) => `<text x="${sx(x)}" y="${H - P.b + 16}" text-anchor="middle" class="ax">${angka(x, x < 10 ? 1 : 0)}</text>`).join("")}
    <text x="${(W + P.l) / 2}" y="${H - 4}" text-anchor="middle" class="ax">jarak dari ${escapeHtml(l.nama_a)} (km)</text>
    <text x="12" y="${(H - P.b) / 2}" transform="rotate(-90 12 ${(H - P.b) / 2})" text-anchor="middle" class="ax">elevasi (m)</text>
    <path d="${area}" fill="#a1887f" fill-opacity="0.55" stroke="#6d4c41" stroke-width="1"/>
    <path d="${garisF}" fill="none" stroke="${warna}" stroke-width="1.2" stroke-dasharray="4 3"/>
    <line x1="${sx(0)}" y1="${sy(z1)}" x2="${sx(xMax)}" y2="${sy(z2)}" stroke="${warna}" stroke-width="2"/>
    <line x1="${sx(0)}" y1="${sy(l.elev_a)}" x2="${sx(0)}" y2="${sy(z1)}" stroke="${l.warna_a}" stroke-width="3"/>
    <line x1="${sx(xMax)}" y1="${sy(l.elev_b)}" x2="${sx(xMax)}" y2="${sy(z2)}" stroke="${l.warna_b}" stroke-width="3"/>
    ${hal}
  </svg>
  <p class="hint">Cokelat: permukaan DSM ditambah lengkung bumi (k = ${angka(a.faktor_k, 2)}). Garis tegas: garis pandang antena ke antena. Garis putus: batas bawah 60% zona Fresnel pertama. Titik merah: penghalang terbesar.</p>`;
}

function gambarDetail(l: Link) {
  const judul = el<HTMLElement>("#radio-profil-judul");
  const sub = el<HTMLElement>("#radio-profil-sub");
  const dl = el<HTMLElement>("#radio-detail");
  if (!data || !judul || !sub || !dl) return;
  const b = data.bpbd.find((x) => x.id === l.bpbd_id);
  judul.textContent = `${l.id} · ${b?.nama ?? "BPBD"} → ${l.nama ?? l.desa ?? ""}`;
  sub.innerHTML = `<span class="pil" style="background:${WARNA[l.status]}22;color:${WARNA[l.status]}">${LABEL[l.status]}</span>`;
  const baris: [string, string][] = [
    ["Kab/Kota · Kecamatan · Desa", `${l.kab_kota} · ${l.kecamatan ?? "—"} · ${l.desa ?? "—"}`],
    ["Jarak", `${angka(l.jarak_km, 2)} km`],
    ["Elevasi BPBD / sirine", `${angka(l.elevasi_bpbd_m, 0)} m / ${angka(l.elevasi_sirine_m, 0)} m (DSM)`],
    ["Lintasan", l.lintasan ? LABEL_LINTASAN[l.lintasan] : "—"],
    ["Rasio Fresnel minimum", l.fresnel_min == null ? "—" : angka(l.fresnel_min, 2)],
    ["Redaman ruang bebas", `${angka(l.redaman_ruang_bebas_db)} dB`],
    ["Redaman ITM median / andal", `${angka(l.redaman_median_db)} / ${angka(l.redaman_andal_db)} dB`],
    ["Daya terima (andal)", `${angka(l.daya_terima_dbm)} dBm`],
    ["Margin terhadap sensitivitas", `${angka(l.margin_db)} dB`],
    ["Asal titik", l.asal_titik],
  ];
  baris.push(["Solusi rekomendasi", teksSolusi(l)]);
  if (l.catatan) baris.push(["Catatan data", l.catatan]);
  dl.innerHTML = baris.map(([k, v]) => `<div><dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd></div>`).join("");
}

function catatanRepeater(r: Repeater): string {
  const c: string[] = [];
  if (r.induk.startsWith("KBPBD") && r.hop_induk.jarak_km <= 2)
    c.push("Dekat kantor BPBD: bisa diganti menara lebih tinggi di kompleks BPBD.");
  if (r.elevasi_m >= 1000) c.push("Puncak tinggi: cek akses jalan, listrik, status kawasan hutan.");
  if (r.peran === "perantara") c.push("Hanya perantara ke repeater kedua.");
  if (!r.induk.startsWith("KBPBD")) c.push(`Tersambung lewat ${r.induk}.`);
  return c.join(" ") || "—";
}

function gambarTabelRepeater() {
  const isi = el<HTMLElement>("#radio-rpt-isi");
  if (!isi || !rep) return;
  const kab = el<HTMLSelectElement>("#radio-kab")?.value ?? "";
  const baris = rep.kabupaten.filter((k) => !kab || k.kab_kota === kab);
  isi.innerHTML = baris
    .flatMap((k) => {
      const tr = k.repeater.map(
        (r) => `<tr data-rpt="${r.id}">
          <td>${escapeHtml(r.id)}</td>
          <td>${escapeHtml(k.kab_kota)}</td>
          <td class="num">${r.lat.toFixed(5)}, ${r.lon.toFixed(5)}</td>
          <td class="num">${angka(r.elevasi_m, 0)}</td>
          <td>${escapeHtml(r.induk)} · ${angka(r.hop_induk.jarak_km, 1)} km · ${angka(r.hop_induk.margin_db)} dB</td>
          <td>${Object.keys(r.sirine).length ? escapeHtml(Object.keys(r.sirine).join(", ")) : "—"}</td>
          <td>${escapeHtml(catatanRepeater(r))}</td>
        </tr>`,
      );
      if (k.belum_terlayani.length)
        tr.push(`<tr class="radio-sisa"><td colspan="7">${escapeHtml(k.kab_kota)}: belum terlayani dengan ≤ ${rep!.maks_repeater_per_kab} repeater — ${escapeHtml(k.belum_terlayani.join(", "))}</td></tr>`);
      return tr;
    })
    .join("");
  const naik = rep.naikkan_antena.filter((n) => !kab || n.kab_kota === kab);
  const nk = el<HTMLElement>("#radio-naik");
  if (nk)
    nk.textContent = naik.length
      ? `Cukup menaikkan antena: ${naik.map((n) => `${n.id} (BPBD ${n.tinggi_bpbd_m} m, sirine ${n.tinggi_sirine_m} m, margin ${angka(n.margin_db)} dB)`).join("; ")}.`
      : "";
  const at = el<HTMLElement>("#radio-rpt-aturan");
  if (at) at.textContent = `Menara repeater ${angka(rep.tinggi_repeater_m, 0)} m, antena omni. ${rep.aturan}`;
}

function pilihRepeater(id: string, terbang: boolean) {
  if (!data || !rep) return;
  const r = semuaRepeater().find((x) => x.id === id);
  if (!r) return;
  const induk = data.bpbd.find((b) => b.id === r.induk);
  const indukR = semuaRepeater().find((x) => x.id === r.induk);
  const tinggiR = rep.tinggi_repeater_m;
  gambarProfilUmum({
    label: r.id,
    jarak_km: r.hop_induk.jarak_km,
    profil: r.hop_induk.profil,
    elev_a: r.hop_induk.elevasi_a_m,
    elev_b: r.hop_induk.elevasi_b_m,
    h_a: induk ? data.asumsi.tinggi_bpbd_m : tinggiR,
    h_b: tinggiR,
    status: r.hop_induk.status,
    fresnel_min: r.hop_induk.fresnel_min,
    warna_a: induk ? "#0D47A1" : "#6A1B9A",
    warna_b: "#6A1B9A",
    nama_a: induk ? "BPBD" : r.induk,
  });
  const judul = el<HTMLElement>("#radio-profil-judul");
  const sub = el<HTMLElement>("#radio-profil-sub");
  const dl = el<HTMLElement>("#radio-detail");
  if (judul) judul.textContent = `${r.id} · ${induk?.nama ?? indukR?.id ?? r.induk} → repeater`;
  if (sub) sub.innerHTML = `<span class="pil" style="background:#6A1B9A22;color:#6A1B9A">Repeater</span>`;
  if (dl) {
    const baris: [string, string][] = [
      ["Kab/Kota", kabRepeater(r)],
      ["Koordinat", `${r.lat.toFixed(6)}, ${r.lon.toFixed(6)}`],
      ["Elevasi tanah (DSM)", `${angka(r.elevasi_m, 0)} m, menara ${angka(tinggiR, 0)} m`],
      ["Lompatan ke induk", `${angka(r.hop_induk.jarak_km, 2)} km · Fresnel ${angka(r.hop_induk.fresnel_min, 2)} · margin ${angka(r.hop_induk.margin_db)} dB`],
      ["Sirine dilayani", Object.entries(r.sirine).map(([k, h]) => `${k} (${angka(h.jarak_km, 1)} km, ${angka(h.margin_db)} dB)`).join("; ") || "—"],
      ["Catatan", catatanRepeater(r)],
    ];
    dl.innerHTML = baris.map(([k, v]) => `<div><dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd></div>`).join("");
  }
  if (peta && petaSiap && terbang) peta.flyTo({ center: [r.lon, r.lat], zoom: Math.max(peta.getZoom(), 10) });
  el<HTMLElement>(".radio-profil-kartu")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function pilih(id: string, terbang: boolean) {
  if (!data) return;
  const l = data.link.find((x) => x.id === id);
  if (!l) return;
  terpilih = id;
  gambarProfil(l);
  gambarDetail(l);
  for (const tr of document.querySelectorAll<HTMLTableRowElement>("#radio-tabel-isi tr")) {
    tr.classList.toggle("terpilih", tr.dataset.id === id);
  }
  if (peta && petaSiap) {
    peta.setFilter("radio-terpilih", ["==", ["get", "id"], id]);
    if (terbang) {
      const b = data.bpbd.find((x) => x.id === l.bpbd_id)!;
      peta.fitBounds(
        new maplibregl.LngLatBounds([Math.min(b.lon, l.lon), Math.min(b.lat, l.lat)], [Math.max(b.lon, l.lon), Math.max(b.lat, l.lat)]),
        { padding: 70, maxZoom: 13, duration: 500 },
      );
    }
  }
  el<HTMLElement>(".radio-profil-kartu")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function segarkan(paskan: boolean) {
  const list = saringan();
  gambarRingkas(list);
  gambarTabel(list);
  gambarTabelRepeater();
  perbaruiPeta(list, paskan);
}

async function muat() {
  if (data) return;
  const r = await fetch(asset("data/v2/radio/link_radio.json"), { cache: "no-cache" });
  if (!r.ok) throw new Error(`Gagal memuat analisis radio (${r.status})`);
  data = (await r.json()) as BerkasRadio;
  try {
    const rr = await fetch(asset("data/v2/radio/repeater_radio.json"), { cache: "no-cache" });
    if (rr.ok) rep = (await rr.json()) as BerkasRepeater;
  } catch {
    rep = null;
  }
  const kab = el<HTMLSelectElement>("#radio-kab");
  if (kab) {
    const nama = [...new Set(data.link.map((l) => l.kab_kota).concat(data.tanpa_koordinat.map((t) => t.kab_kota)))].sort();
    kab.insertAdjacentHTML("beforeend", nama.map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join(""));
  }
  gambarAsumsi();
  segarkan(false);
  const terburuk = [...data.link].filter((l) => l.margin_db != null).sort((a, b) => a.margin_db! - b.margin_db!)[0];
  if (terburuk) {
    terpilih = terburuk.id;
    gambarProfil(terburuk);
    gambarDetail(terburuk);
  }
}

export function pasangRadio() {
  const tabRadio = el<HTMLButtonElement>("#tab-radio");
  const panelRadio = el<HTMLElement>("#panel-radio");
  const tabPeta = el<HTMLButtonElement>("#tab-peta");
  const tabInfo = el<HTMLButtonElement>("#tab-info");
  const panelPeta = el<HTMLElement>("#panel-peta");
  const panelInfo = el<HTMLElement>("#panel-info");
  if (!tabRadio || !panelRadio || !tabPeta || !tabInfo || !panelPeta || !panelInfo) return;

  const tutupRadio = () => {
    panelRadio.hidden = true;
    tabRadio.setAttribute("aria-selected", "false");
  };
  tabPeta.addEventListener("click", tutupRadio);
  tabInfo.addEventListener("click", tutupRadio);

  tabRadio.addEventListener("click", async () => {
    panelPeta.hidden = true;
    panelInfo.hidden = true;
    panelRadio.hidden = false;
    tabPeta.setAttribute("aria-selected", "false");
    tabInfo.setAttribute("aria-selected", "false");
    tabRadio.setAttribute("aria-selected", "true");
    try {
      await muat();
      await muatCakupan();
      buatPeta();
      peta?.resize();
    } catch (err) {
      const r = el<HTMLElement>("#radio-ringkas");
      if (r) r.innerHTML = `<p class="banner">${escapeHtml((err as Error).message)}</p>`;
    }
  });

  el<HTMLSelectElement>("#radio-kab")?.addEventListener("change", () => segarkan(true));
  el<HTMLSelectElement>("#radio-status")?.addEventListener("change", () => segarkan(true));
  el<HTMLSelectElement>("#radio-cakupan")?.addEventListener("change", () => {
    const tog = el<HTMLInputElement>("#radio-tog-cakupan");
    if (tog) tog.checked = true;
    aturCakupan();
  });
  el<HTMLInputElement>("#radio-tog-cakupan")?.addEventListener("change", aturCakupan);
  el<HTMLInputElement>("#radio-tog-kontur")?.addEventListener("change", aturLapisMedan);
  el<HTMLInputElement>("#radio-tog-relief")?.addEventListener("change", aturLapisMedan);
  el<HTMLInputElement>("#radio-tog-rpt")?.addEventListener("change", (e) => {
    tampilRepeater = (e.target as HTMLInputElement).checked;
    aturLapisRepeater();
  });
  el<HTMLElement>("#radio-rpt-isi")?.addEventListener("click", (e) => {
    const tr = (e.target as HTMLElement).closest<HTMLTableRowElement>("tr[data-rpt]");
    if (tr?.dataset.rpt) pilihRepeater(tr.dataset.rpt, true);
  });
  el<HTMLElement>("#radio-tabel-isi")?.addEventListener("click", (e) => {
    const tr = (e.target as HTMLElement).closest<HTMLTableRowElement>("tr[data-id]");
    if (tr?.dataset.id) pilih(tr.dataset.id, true);
  });
}
