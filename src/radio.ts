// Menu "Radio" pada dasbor v2: prakiraan link VHF dari kantor BPBD ke titik
// sirine di kabupaten/kota yang sama. Data dihitung luring oleh
// scripts/analisis_radio.py; peramban hanya menampilkan.
import maplibregl from "maplibre-gl";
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

let data: BerkasRadio | null = null;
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
  node.innerHTML =
    (["baik", "marginal", "lemah", "gagal"] as Status[]).map(kartu).join("") +
    `<div class="radio-angka" style="--w:#9e9e9e"><p class="v3-angka v3-angka-kecil">${tanpa}</p><p class="v3-angka-catatan">Belum ada koordinat</p></div>`;
}

function gambarTabel(list: Link[]) {
  const isi = el<HTMLElement>("#radio-tabel-isi");
  if (!isi) return;
  const urut = [...list].sort((a, b) => (a.margin_db ?? 999) - (b.margin_db ?? 999));
  isi.innerHTML = urut
    .map(
      (l) => `<tr data-id="${l.id}" class="${l.id === terpilih ? "terpilih" : ""}">
        <td>${escapeHtml(l.id)}</td>
        <td>${escapeHtml(l.kab_kota)}</td>
        <td>${escapeHtml(l.desa ?? "—")}</td>
        <td>${escapeHtml(l.nama)}</td>
        <td class="num">${angka(l.jarak_km, 1)}</td>
        <td class="num">${l.fresnel_min == null ? "—" : angka(l.fresnel_min, 2)}</td>
        <td class="num">${angka(l.margin_db, 1)}</td>
        <td><span class="pil" style="background:${WARNA[l.status]}22;color:${WARNA[l.status]}">${LABEL[l.status]}</span></td>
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
          properties: { id: l.id, status: l.status, warna: WARNA[l.status], gagal: l.status === "gagal" ? 1 : 0 },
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

function buatPeta() {
  const wadah = el<HTMLElement>("#radio-map");
  if (!wadah || peta || !data) return;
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
    perbaruiPeta(saringan(), true);
  });
}

/** Profil medan dengan garis pandang dan batas 60% zona Fresnel pertama. */
function gambarProfil(l: Link) {
  const node = el<HTMLElement>("#radio-profil");
  if (!node || !data) return;
  const a = data.asumsi;
  const D = l.jarak_km * 1000;
  const lam = 299.792458 / a.frekuensi_mhz;
  const Re = 6371000 * a.faktor_k;
  const z1 = l.elevasi_bpbd_m + a.tinggi_bpbd_m;
  const z2 = l.elevasi_sirine_m + a.tinggi_sirine_m;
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
  node.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="radio-svg" role="img" aria-label="Profil medan ${escapeHtml(l.id)}">
    ${gridY.map((y) => `<line x1="${P.l}" x2="${W - P.r}" y1="${sy(y)}" y2="${sy(y)}" stroke="#eceef3"/><text x="${P.l - 6}" y="${sy(y) + 4}" text-anchor="end" class="ax">${Math.round(y)}</text>`).join("")}
    ${ticksX.map((x) => `<text x="${sx(x)}" y="${H - P.b + 16}" text-anchor="middle" class="ax">${angka(x, x < 10 ? 1 : 0)}</text>`).join("")}
    <text x="${(W + P.l) / 2}" y="${H - 4}" text-anchor="middle" class="ax">jarak dari BPBD (km)</text>
    <text x="12" y="${(H - P.b) / 2}" transform="rotate(-90 12 ${(H - P.b) / 2})" text-anchor="middle" class="ax">elevasi (m)</text>
    <path d="${area}" fill="#a1887f" fill-opacity="0.55" stroke="#6d4c41" stroke-width="1"/>
    <path d="${garisF}" fill="none" stroke="${warna}" stroke-width="1.2" stroke-dasharray="4 3"/>
    <line x1="${sx(0)}" y1="${sy(z1)}" x2="${sx(xMax)}" y2="${sy(z2)}" stroke="${warna}" stroke-width="2"/>
    <line x1="${sx(0)}" y1="${sy(l.elevasi_bpbd_m)}" x2="${sx(0)}" y2="${sy(z1)}" stroke="#0D47A1" stroke-width="3"/>
    <line x1="${sx(xMax)}" y1="${sy(l.elevasi_sirine_m)}" x2="${sx(xMax)}" y2="${sy(z2)}" stroke="#1c1c1f" stroke-width="3"/>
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
  if (l.catatan) baris.push(["Catatan data", l.catatan]);
  dl.innerHTML = baris.map(([k, v]) => `<div><dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd></div>`).join("");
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
  perbaruiPeta(list, paskan);
}

async function muat() {
  if (data) return;
  const r = await fetch(asset("data/v2/radio/link_radio.json"));
  if (!r.ok) throw new Error(`Gagal memuat analisis radio (${r.status})`);
  data = (await r.json()) as BerkasRadio;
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
      buatPeta();
      peta?.resize();
    } catch (err) {
      const r = el<HTMLElement>("#radio-ringkas");
      if (r) r.innerHTML = `<p class="banner">${escapeHtml((err as Error).message)}</p>`;
    }
  });

  el<HTMLSelectElement>("#radio-kab")?.addEventListener("change", () => segarkan(true));
  el<HTMLSelectElement>("#radio-status")?.addEventListener("change", () => segarkan(true));
  el<HTMLElement>("#radio-tabel-isi")?.addEventListener("click", (e) => {
    const tr = (e.target as HTMLElement).closest<HTMLTableRowElement>("tr[data-id]");
    if (tr?.dataset.id) pilih(tr.dataset.id, true);
  });
}
