// Menu "PtMP 5,8 GHz" pada dasbor v2: prakiraan link broadband nirkabel
// point-to-multipoint dari AP sektor di kantor BPBD ke CPE di titik sirine,
// dibandingkan dengan hasil VHF dan LoRa 920.
// Data dihitung luring oleh scripts/analisis_ptmp.py; peramban hanya menampilkan.
import maplibregl from "maplibre-gl";
import { asset, escapeHtml } from "./model";
import {
  aturLapisRepeater,
  gambarBandingRepeater,
  gambarTabelRepeater,
  geojsonRepeater,
  muatRepeater,
  pasangLapisRepeater,
  teksSolusi,
  type BerkasRepeater,
} from "./repeater-tek";

type Status = "baik" | "marginal" | "lemah" | "gagal" | "satu_lokasi";

interface LinkPtmp {
  id: string;
  tahap: string;
  kab_kota: string;
  kecamatan: string | null;
  desa: string | null;
  nama: string | null;
  lon: number;
  lat: number;
  bpbd_id: string;
  jarak_km: number;
  vhf_status: Status;
  vhf_margin_db: number | null;
  lora_status: Status;
  lora_margin_db: number | null;
  status: Status;
  azimut_derajat?: number;
  fresnel_min?: number;
  lintasan?: "los_bersih" | "los_sebagian" | "terhalang";
  penghalang_km?: number;
  penghalang_elev_m?: number;
  redaman_ruang_bebas_db?: number;
  redaman_median_db?: number;
  redaman_andal_db?: number;
  terima_uplink_dbm?: number;
  terima_downlink_dbm?: number;
  margin_db?: number;
  modulasi?: string | null;
  laju_mbps?: number | null;
  profil: [number, number][];
}

interface Bpbd {
  id: string;
  nama: string;
  kab_kota: string;
  lon: number;
  lat: number;
}

interface BerkasPtmp {
  dibuat: string;
  sumber_titik: string;
  dem: string;
  model: string;
  asumsi: {
    frekuensi_mhz: number;
    lebar_kanal_mhz: number;
    eirp_ap_dbm: number;
    eirp_cpe_dbm: number;
    gain_ap_dbi: number;
    lebar_sektor_derajat: number;
    gain_cpe_dbi: number;
    rugi_kabel_db: number;
    tinggi_sirine_m: number;
    tinggi_bpbd_m: number;
    margin_baik_db: number;
    margin_cukup_db: number;
    faktor_k: number;
    keandalan: number;
  };
  modulasi: { nama: string; sensitivitas_dbm: number; laju_mbps: number }[];
  sektor: { bpbd_id: string; nama: string; kab_kota: string; link_total: number; link_ok: number; sektor_120: number }[];
  anggaran_uplink_dbm: number;
  anggaran_downlink_dbm: number;
  bpbd: Bpbd[];
  link: LinkPtmp[];
  tanpa_koordinat: { kab_kota: string }[];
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
  gagal: "Gagal",
  satu_lokasi: "Satu lokasi",
};

const LABEL_LINTASAN: Record<string, string> = {
  los_bersih: "LOS bersih (≥ 60% zona Fresnel)",
  los_sebagian: "LOS, zona Fresnel terhalang sebagian",
  terhalang: "Terhalang medan (non-LOS)",
};

const LABEL_LINTASAN_PENDEK: Record<string, string> = {
  los_bersih: "LOS bersih",
  los_sebagian: "LOS sebagian",
  terhalang: "Terhalang",
};

const URUT: Status[] = ["baik", "marginal", "lemah", "gagal"];

const angka = (v: number | null | undefined, digit = 1) =>
  v == null || Number.isNaN(v)
    ? "—"
    : new Intl.NumberFormat("id-ID", { minimumFractionDigits: digit, maximumFractionDigits: digit }).format(v);

const el = <T extends HTMLElement>(sel: string) => document.querySelector<T>(sel);
const pil = (s: Status) => `<span class="pil" style="background:${WARNA[s]}22;color:${WARNA[s]}">${LABEL[s]}</span>`;

let data: BerkasPtmp | null = null;
let peta: maplibregl.Map | null = null;
let petaSiap = false;
let terpilih: string | null = null;
let rep: BerkasRepeater | null = null;
let tampilRpt = true;

async function muat() {
  if (data) return;
  const res = await fetch(asset("data/v2/radio/link_ptmp.json"), { cache: "no-cache" });
  if (!res.ok) throw new Error(`Gagal memuat data PtMP (${res.status})`);
  data = (await res.json()) as BerkasPtmp;
  rep = await muatRepeater("ptmp").catch(() => null);
  const kab = el<HTMLSelectElement>("#ptmp-kab");
  if (kab) {
    const nama = [...new Set(data.link.map((l) => l.kab_kota))].sort((a, b) => a.localeCompare(b, "id"));
    kab.insertAdjacentHTML("beforeend", nama.map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join(""));
  }
  gambarAsumsi();
  segarkan(false);
  const contoh = data.link.filter((l) => l.status === "baik").sort((a, b) => b.jarak_km - a.jarak_km)[0];
  if (contoh) pilih(contoh.id, false);
}

function saringan(): LinkPtmp[] {
  if (!data) return [];
  const kab = el<HTMLSelectElement>("#ptmp-kab")?.value ?? "";
  const st = el<HTMLSelectElement>("#ptmp-status")?.value ?? "";
  return data.link.filter(
    (l) => (!kab || l.kab_kota === kab) && (!st || (st === "turun" ? turun(l) : l.status === st)),
  );
}

/** Link yang statusnya turun kalau VHF diganti PtMP. */
function turun(l: LinkPtmp) {
  return URUT.indexOf(l.status) > URUT.indexOf(l.vhf_status) && l.status !== "satu_lokasi";
}

function gambarAsumsi() {
  if (!data) return;
  const a = data.asumsi;
  const node = el<HTMLElement>("#ptmp-asumsi");
  if (node)
    node.innerHTML =
      `<strong>Asumsi:</strong> ${angka(a.frekuensi_mhz / 1000, 1)} GHz (pita 5.725–5.825 MHz, tanpa izin stasiun radio, perangkat wajib bersertifikat SDPPI), kanal ${a.lebar_kanal_mhz} MHz · ` +
      `EIRP AP dan CPE dibatasi ${angka(a.eirp_ap_dbm, 0)} dBm · AP sektor ${a.lebar_sektor_derajat}° ${angka(a.gain_ap_dbi, 0)} dBi pada ${angka(a.tinggi_bpbd_m, 0)} m di BPBD, ` +
      `CPE dish ${angka(a.gain_cpe_dbi, 0)} dBi pada ${angka(a.tinggi_sirine_m, 0)} m di tiang sirine · rugi kabel ${angka(a.rugi_kabel_db, 0)} dB per sisi. ` +
      `Yang dihitung uplink (CPE → AP) karena gain AP lebih kecil. Daya terima dari redaman ITM median ditambah fade margin (praktik desain gelombang mikro; redaman 90% tidak dipakai agar variabilitas tidak dihitung dua kali). ` +
      `Status memakai modulasi terendah ${escapeHtml(data.modulasi[0].nama)} (${angka(data.modulasi[0].sensitivitas_dbm, 0)} dBm): Baik ≥ ${angka(a.margin_baik_db, 0)} dB dan ≥ 60% zona Fresnel bebas, ` +
      `Marginal ${angka(a.margin_cukup_db, 0)}–${angka(a.margin_baik_db, 0)} dB atau Fresnel terhalang sebagian, Lemah 0–${angka(a.margin_cukup_db, 0)} dB atau garis pandang terpotong medan (5,8 GHz praktis butuh LOS), Gagal &lt; 0 dB.`;
  const sumber = el<HTMLElement>("#ptmp-sumber");
  if (sumber)
    sumber.textContent =
      `Titik dan pasangan BPBD–sirine sama dengan menu Radio (VHF). DEM: ${data.dem}. Model: ${data.model}. ` +
      `Dihitung ${data.dibuat} dengan scripts/analisis_ptmp.py. DEM adalah model permukaan (DSM), jadi tajuk pohon dan bangunan ikut terhitung. EIRP 36 dBm adalah angka tipikal; cek batas final pita 5,8 GHz di lampiran Permenkominfo 2/2023 (diubah Permenkomdigi 2/2025). Sensitivitas modulasi tipikal radio 2×2 (airMAX/ePMP); laju adalah laju PHY, throughput nyata ±50–60%.`;
}

function gambarRingkas(list: LinkPtmp[]) {
  const node = el<HTMLElement>("#ptmp-ringkas");
  if (!node || !data) return;
  const hit = (s: Status, k: "status" | "vhf_status" | "lora_status") => list.filter((l) => l[k] === s).length;
  const baris = URUT.map(
    (s) =>
      `<tr><td>${pil(s)}</td><td class="num">${hit(s, "vhf_status")}</td><td class="num">${hit(s, "lora_status")}</td><td class="num"><strong>${hit(s, "status")}</strong></td></tr>`,
  ).join("");
  const nTurun = list.filter(turun).length;
  const nonLos = list.filter((l) => l.lintasan === "terhalang").length;
  const cepat = list.filter((l) => (l.laju_mbps ?? 0) >= 52).length;
  const ok = list.filter((l) => l.status === "baik" || l.status === "marginal");
  const maks = ok.length ? Math.max(...ok.map((l) => l.jarak_km)) : null;
  const kab = new Set(list.map((l) => l.bpbd_id));
  const sektor = data.sektor.filter((s) => kab.has(s.bpbd_id) && s.link_total > 0);
  const nSektor = sektor.reduce((t, s) => t + s.sektor_120, 0);
  const barisSektor = sektor
    .map(
      (s) =>
        `<tr><td>${escapeHtml(s.kab_kota)}</td><td class="num">${s.link_ok} / ${s.link_total}</td><td class="num">${s.sektor_120 || "—"}</td></tr>`,
    )
    .join("");
  node.innerHTML = `
    <div>
      <table class="info-tabel lora-banding">
        <thead><tr><th>Status link langsung ke BPBD</th><th class="num">VHF 171 MHz</th><th class="num">LoRa 922 MHz</th><th class="num">PtMP 5,8 GHz</th></tr></thead>
        <tbody>${baris}</tbody>
      </table>
      <table class="info-tabel lora-banding ptmp-sektor">
        <thead><tr><th>BPBD</th><th class="num">Link Baik/Marginal</th><th class="num">AP sektor 120°</th></tr></thead>
        <tbody>${barisSektor}</tbody>
        <tfoot><tr><td>Jumlah</td><td class="num">${ok.length} / ${list.filter((l) => l.status !== "satu_lokasi").length}</td><td class="num">${nSektor}</td></tr></tfoot>
      </table>
    </div>
    <ul class="lora-poin">
      <li><strong>${nonLos}</strong> dari ${list.filter((l) => l.status !== "satu_lokasi").length} lintasan garis pandangnya terpotong medan atau tajuk/bangunan (DSM). Di 5,8 GHz link seperti ini praktis tidak jalan tanpa titik relay.</li>
      <li><strong>${nTurun}</strong> link statusnya turun bila VHF diganti PtMP langsung ke BPBD.</li>
      ${
        ok.length
          ? `<li>Link PtMP terjauh yang masih Baik/Marginal: <strong>${angka(maks, 1)} km</strong>. ${cepat} link masih ≥ 16QAM (≥ 52 Mbps PHY), cukup untuk suara, rekaman pengumuman, dan CCTV.</li>`
          : `<li>Tidak ada link PtMP yang Baik atau Marginal di pilihan ini.</li>`
      }
      <li>PtMP cocok sebagai jalur data lebar di sekitar BPBD (kota, jarak &lt; ±10–15 km dengan LOS); untuk titik jauh atau terhalang perlu relay di titik tinggi, atau tetap VHF.</li>
    </ul>`;
}

function gambarTabel(list: LinkPtmp[]) {
  const isi = el<HTMLElement>("#ptmp-tabel-isi");
  if (!isi) return;
  const urut = [...list].sort((a, b) => (a.margin_db ?? 999) - (b.margin_db ?? 999));
  isi.innerHTML = urut
    .map(
      (l) => `<tr data-id="${l.id}" class="${l.id === terpilih ? "terpilih" : ""}">
        <td>${escapeHtml(l.id)}</td>
        <td>${escapeHtml(l.kab_kota)}</td>
        <td>${escapeHtml(l.desa ?? "—")}</td>
        <td>${escapeHtml(l.nama ?? "—")}</td>
        <td class="num">${angka(l.jarak_km, 1)}</td>
        <td>${pil(l.vhf_status)}</td>
        <td>${pil(l.lora_status)}</td>
        <td>${pil(l.status)}</td>
        <td class="num">${angka(l.margin_db, 1)}</td>
        <td>${l.lintasan ? LABEL_LINTASAN_PENDEK[l.lintasan] : "—"}</td>
        <td class="num">${l.modulasi ? `${escapeHtml(l.modulasi)} · ${l.laju_mbps}` : "—"}</td>
        <td>${escapeHtml(teksSolusi(rep, l, data!.asumsi.tinggi_bpbd_m))}</td>
      </tr>`,
    )
    .join("");
  const meta = el<HTMLElement>("#ptmp-tabel-meta");
  if (meta) meta.textContent = `${list.length} link, diurutkan dari margin PtMP terkecil`;
}

function geojson(list: LinkPtmp[]) {
  const bmap = new Map(data!.bpbd.map((b) => [b.id, b]));
  return {
    garis: {
      type: "FeatureCollection" as const,
      features: list.map((l) => {
        const b = bmap.get(l.bpbd_id)!;
        return {
          type: "Feature" as const,
          properties: { id: l.id, warna: WARNA[l.status], gagal: l.status === "gagal" ? 1 : 0 },
          geometry: { type: "LineString" as const, coordinates: [[b.lon, b.lat], [l.lon, l.lat]] },
        };
      }),
    },
    titik: {
      type: "FeatureCollection" as const,
      features: list.map((l) => ({
        type: "Feature" as const,
        properties: { id: l.id, warna: WARNA[l.status] },
        geometry: { type: "Point" as const, coordinates: [l.lon, l.lat] },
      })),
    },
    bpbd: {
      type: "FeatureCollection" as const,
      features: data!.bpbd.map((b) => ({
        type: "Feature" as const,
        properties: { nama: b.nama },
        geometry: { type: "Point" as const, coordinates: [b.lon, b.lat] },
      })),
    },
  };
}

function buatPeta() {
  const wadah = el<HTMLElement>("#ptmp-map");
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
    const gj = geojson(saringan());
    m.addSource("ptmp-garis", { type: "geojson", data: gj.garis });
    m.addSource("ptmp-titik", { type: "geojson", data: gj.titik });
    m.addSource("ptmp-bpbd", { type: "geojson", data: gj.bpbd });
    m.addLayer({
      id: "ptmp-terpilih",
      type: "line",
      source: "ptmp-garis",
      filter: ["==", ["get", "id"], ""],
      paint: { "line-color": "#1c1c1f", "line-width": 7, "line-opacity": 0.35 },
    });
    m.addLayer({
      id: "ptmp-garis-utuh",
      type: "line",
      source: "ptmp-garis",
      filter: ["==", ["get", "gagal"], 0],
      paint: { "line-color": ["get", "warna"], "line-width": 2.4, "line-opacity": 0.9 },
    });
    m.addLayer({
      id: "ptmp-garis-gagal",
      type: "line",
      source: "ptmp-garis",
      filter: ["==", ["get", "gagal"], 1],
      paint: { "line-color": ["get", "warna"], "line-width": 2.4, "line-dasharray": [2, 1.5] },
    });
    pasangLapisRepeater(m, "ptmp");
    m.addLayer({
      id: "ptmp-titik",
      type: "circle",
      source: "ptmp-titik",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 4, 12, 8],
        "circle-color": ["get", "warna"],
        "circle-stroke-color": "#fff",
        "circle-stroke-width": 1.5,
      },
    });
    m.addLayer({
      id: "ptmp-bpbd",
      type: "circle",
      source: "ptmp-bpbd",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 6, 12, 11],
        "circle-color": "#0D47A1",
        "circle-stroke-color": "#fff",
        "circle-stroke-width": 2,
      },
    });
    m.addLayer({
      id: "ptmp-bpbd-label",
      type: "symbol",
      source: "ptmp-bpbd",
      minzoom: 8,
      layout: { "text-field": ["get", "nama"], "text-size": 11, "text-offset": [0, 1.3], "text-anchor": "top" },
      paint: { "text-color": "#0D47A1", "text-halo-color": "#fff", "text-halo-width": 1.5 },
    });
    for (const lapis of ["ptmp-titik", "ptmp-garis-utuh", "ptmp-garis-gagal"]) {
      m.on("click", lapis, (e) => {
        const id = e.features?.[0]?.properties?.id as string | undefined;
        if (id) pilih(id, false);
      });
      m.on("mouseenter", lapis, () => (m.getCanvas().style.cursor = "pointer"));
      m.on("mouseleave", lapis, () => (m.getCanvas().style.cursor = ""));
    }
    petaSiap = true;
    perbaruiPeta(saringan(), true);
  });
}

function perbaruiPeta(list: LinkPtmp[], paskan: boolean) {
  if (!peta || !petaSiap || !data) return;
  const gj = geojson(list);
  (peta.getSource("ptmp-garis") as maplibregl.GeoJSONSource).setData(gj.garis);
  (peta.getSource("ptmp-titik") as maplibregl.GeoJSONSource).setData(gj.titik);
  peta.setFilter("ptmp-terpilih", ["==", ["get", "id"], terpilih ?? ""]);
  if (rep) aturLapisRepeater(peta, "ptmp", tampilRpt, geojsonRepeater(rep, data.bpbd, data.link, kabTerpilih()));
  if (paskan && list.length) {
    const bmap = new Map(data.bpbd.map((b) => [b.id, b]));
    const b = new maplibregl.LngLatBounds();
    for (const l of list) {
      b.extend([l.lon, l.lat]);
      const k = bmap.get(l.bpbd_id)!;
      b.extend([k.lon, k.lat]);
    }
    peta.fitBounds(b, { padding: 48, maxZoom: 12, duration: 600 });
  }
}

function gambarProfil(l: LinkPtmp) {
  const node = el<HTMLElement>("#ptmp-profil");
  if (!node || !data) return;
  const a = data.asumsi;
  const D = l.jarak_km * 1000;
  const lam = 299.792458 / a.frekuensi_mhz;
  const Re = 6371000 * a.faktor_k;
  const elevA = l.profil[0][1];
  const elevB = l.profil[l.profil.length - 1][1];
  const z1 = elevA + a.tinggi_bpbd_m;
  const z2 = elevB + a.tinggi_sirine_m;
  const medan = l.profil.map(([dk, z]) => {
    const d = dk * 1000;
    return [dk, z + (d * (D - d)) / (2 * Re)] as [number, number];
  });
  const fres = l.profil.map(([dk]) => {
    const d = dk * 1000;
    const los = z1 + ((z2 - z1) * d) / Math.max(D, 1);
    const r = Math.sqrt(Math.max((lam * d * (D - d)) / Math.max(D, 1), 0));
    return [dk, los - 0.6 * r] as [number, number];
  });
  const W = 760;
  const H = 260;
  const P = { l: 52, r: 14, t: 14, b: 34 };
  const ys = [...medan.map((p) => p[1]), z1, z2, ...fres.map((p) => p[1])];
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
  const garisF = fres.map(([x, y], i) => `${i ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join(" ");
  const gridY = Array.from({ length: 6 }, (_, i) => yMin + ((yMax - yMin) * i) / 5);
  const ticksX = Array.from({ length: 6 }, (_, i) => (xMax * i) / 5);
  const warna = WARNA[l.status];
  const hal =
    l.penghalang_km != null && (l.fresnel_min ?? 1) < 0.6
      ? (() => {
          const d = l.penghalang_km! * 1000;
          const y = l.penghalang_elev_m! + (d * (D - d)) / (2 * Re);
          return `<circle cx="${sx(l.penghalang_km!)}" cy="${sy(y)}" r="5" fill="#C62828" stroke="#fff" stroke-width="1.5"><title>Penghalang terbesar: km ${angka(l.penghalang_km, 2)}, ${angka(l.penghalang_elev_m, 0)} m</title></circle>`;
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
    <line x1="${sx(0)}" y1="${sy(elevA)}" x2="${sx(0)}" y2="${sy(z1)}" stroke="#0D47A1" stroke-width="3"/>
    <line x1="${sx(xMax)}" y1="${sy(elevB)}" x2="${sx(xMax)}" y2="${sy(z2)}" stroke="#1c1c1f" stroke-width="3"/>
    ${hal}
  </svg>
  <p class="hint">Cokelat: permukaan DSM ditambah lengkung bumi (k = ${angka(a.faktor_k, 2)}). Garis tegas: garis pandang. Garis putus: batas 60% zona Fresnel pertama pada ${angka(a.frekuensi_mhz / 1000, 1)} GHz. Titik merah: penghalang terbesar.</p>`;

  const judul = el<HTMLElement>("#ptmp-profil-judul");
  const sub = el<HTMLElement>("#ptmp-profil-sub");
  const dl = el<HTMLElement>("#ptmp-detail");
  const b = data.bpbd.find((x) => x.id === l.bpbd_id);
  if (judul) judul.textContent = `${l.id} · ${b?.nama ?? "BPBD"} → ${l.nama ?? l.desa ?? ""}`;
  if (sub) sub.innerHTML = `VHF ${pil(l.vhf_status)} · LoRa ${pil(l.lora_status)} · PtMP ${pil(l.status)}`;
  if (dl) {
    const baris: [string, string][] = [
      ["Kab/Kota · Kecamatan · Desa", `${l.kab_kota} · ${l.kecamatan ?? "—"} · ${l.desa ?? "—"}`],
      ["Jarak", `${angka(l.jarak_km, 2)} km`],
      ["Lintasan pada 5,8 GHz", l.lintasan ? LABEL_LINTASAN[l.lintasan] : "—"],
      ["Azimut dari BPBD", `${angka(l.azimut_derajat, 0)}°`],
      ["Rasio Fresnel minimum", angka(l.fresnel_min, 2)],
      ["Redaman ruang bebas", `${angka(l.redaman_ruang_bebas_db)} dB`],
      ["Redaman ITM median (dipakai) / 90%", `${angka(l.redaman_median_db)} / ${angka(l.redaman_andal_db)} dB`],
      ["Daya terima uplink / downlink", `${angka(l.terima_uplink_dbm)} / ${angka(l.terima_downlink_dbm)} dBm`],
      ["Fade margin uplink (modulasi terendah)", `${angka(l.margin_db)} dB`],
      ["Modulasi tercepat (margin ≥ 10 dB)", l.modulasi ? `${l.modulasi}, ±${l.laju_mbps} Mbps PHY` : "Tidak ada"],
      ["Margin VHF / LoRa (pembanding)", `${angka(l.vhf_margin_db)} / ${angka(l.lora_margin_db)} dB`],
    ];
    baris.push(["Solusi rekomendasi", teksSolusi(rep, l, a.tinggi_bpbd_m)]);
    dl.innerHTML = baris.map(([k, v]) => `<div><dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd></div>`).join("");
  }
}

function pilih(id: string, terbang: boolean) {
  const l = data?.link.find((x) => x.id === id);
  if (!l || !data) return;
  terpilih = id;
  if (l.status !== "satu_lokasi") gambarProfil(l);
  gambarTabel(saringan());
  if (peta && petaSiap) {
    peta.setFilter("ptmp-terpilih", ["==", ["get", "id"], id]);
    if (terbang) {
      const b = data.bpbd.find((x) => x.id === l.bpbd_id)!;
      peta.fitBounds(new maplibregl.LngLatBounds([b.lon, b.lat], [b.lon, b.lat]).extend([l.lon, l.lat]), {
        padding: 60,
        maxZoom: 13,
        duration: 600,
      });
    }
  }
}

function kabTerpilih() {
  return el<HTMLSelectElement>("#ptmp-kab")?.value ?? "";
}

function segarkan(paskan: boolean) {
  const list = saringan();
  gambarRingkas(list);
  gambarTabel(list);
  if (rep) gambarTabelRepeater("ptmp", rep, kabTerpilih());
  void gambarBandingRepeater("#ptmp-banding-rpt", kabTerpilih());
  perbaruiPeta(list, paskan);
}

export function pasangPtmp() {
  const tab = el<HTMLButtonElement>("#tab-ptmp");
  const panel = el<HTMLElement>("#panel-ptmp");
  const lain = ["#tab-peta", "#tab-radio", "#tab-lora", "#tab-info"].map((s) => el<HTMLButtonElement>(s));
  const panelLain = ["#panel-peta", "#panel-radio", "#panel-lora", "#panel-info"].map((s) => el<HTMLElement>(s));
  if (!tab || !panel) return;

  const tutup = () => {
    panel.hidden = true;
    tab.setAttribute("aria-selected", "false");
  };
  for (const t of lain) t?.addEventListener("click", tutup);

  tab.addEventListener("click", async () => {
    for (const p of panelLain) if (p) p.hidden = true;
    for (const t of lain) t?.setAttribute("aria-selected", "false");
    panel.hidden = false;
    tab.setAttribute("aria-selected", "true");
    try {
      await muat();
      buatPeta();
      peta?.resize();
    } catch (err) {
      const r = el<HTMLElement>("#ptmp-ringkas");
      if (r) r.innerHTML = `<p class="banner">${escapeHtml((err as Error).message)}</p>`;
    }
  });

  el<HTMLSelectElement>("#ptmp-kab")?.addEventListener("change", () => segarkan(true));
  el<HTMLSelectElement>("#ptmp-status")?.addEventListener("change", () => segarkan(true));
  el<HTMLInputElement>("#ptmp-tog-rpt")?.addEventListener("change", (e) => {
    tampilRpt = (e.target as HTMLInputElement).checked;
    perbaruiPeta(saringan(), false);
  });
  el<HTMLElement>("#ptmp-tabel-isi")?.addEventListener("click", (e) => {
    const tr = (e.target as HTMLElement).closest<HTMLTableRowElement>("tr[data-id]");
    if (tr?.dataset.id) pilih(tr.dataset.id, true);
  });
}
