// Rekomendasi repeater untuk tiga teknologi (VHF, LoRa 920, PtMP 5,8 GHz) dan
// perbandingan "perlu repeater atau tidak" per kabupaten/kota. Data dihitung
// luring oleh scripts/repeater_radio.py (VHF) dan scripts/repeater_teknologi.py
// (LoRa, PtMP) dengan algoritme yang sama.
import maplibregl from "maplibre-gl";
import { asset, escapeHtml } from "./model";

export type Tek = "radio" | "lora" | "ptmp";
type Status = "baik" | "marginal" | "lemah" | "gagal" | "satu_lokasi";

export interface Hop {
  jarak_km: number;
  fresnel_min: number;
  margin_db: number;
  status: Status;
}

export interface Repeater {
  id: string;
  lat: number;
  lon: number;
  elevasi_m: number;
  induk: string;
  hop_induk: Hop;
  sirine: Record<string, Hop>;
  peran: string;
}

export interface KabRepeater {
  kab_kota: string;
  bpbd_id: string;
  link_bermasalah: string[];
  repeater: Repeater[];
  belum_terlayani: string[];
}

export interface NaikAntena {
  id: string;
  kab_kota: string;
  tinggi_bpbd_m: number;
  tinggi_sirine_m: number;
  margin_db: number;
}

export interface BerkasRepeater {
  tinggi_repeater_m: number;
  maks_repeater_per_kab: number;
  aturan: string;
  naikkan_antena: NaikAntena[];
  kabupaten: KabRepeater[];
}

interface LinkRingkas {
  id: string;
  kab_kota: string;
  bpbd_id: string;
  lat: number;
  lon: number;
  status: Status;
}

interface Bpbd {
  id: string;
  lon: number;
  lat: number;
}

export type Solusi =
  | { jenis: "tidak_perlu" }
  | { jenis: "naik"; naik: NaikAntena }
  | { jenis: "repeater"; rpt: Repeater; hop: Hop }
  | { jenis: "belum" };

const NAMA: Record<Tek, string> = { radio: "VHF 171 MHz", lora: "LoRa 922 MHz", ptmp: "PtMP 5,8 GHz" };

const cache = new Map<string, Promise<unknown>>();
function ambil<T>(path: string): Promise<T> {
  if (!cache.has(path))
    cache.set(
      path,
      fetch(asset(path), { cache: "no-cache" }).then((r) => {
        if (!r.ok) throw new Error(`Gagal memuat ${path} (${r.status})`);
        return r.json();
      }),
    );
  return cache.get(path) as Promise<T>;
}

export const muatRepeater = (tek: Tek) => ambil<BerkasRepeater>(`data/v2/radio/repeater_${tek}.json`);
const muatLink = (tek: Tek) => ambil<{ link: LinkRingkas[]; bpbd: Bpbd[] }>(`data/v2/radio/link_${tek}.json`);

const angka = (v: number | null | undefined, digit = 1) =>
  v == null || Number.isNaN(v)
    ? "—"
    : new Intl.NumberFormat("id-ID", { minimumFractionDigits: digit, maximumFractionDigits: digit }).format(v);

export function solusi(rep: BerkasRepeater | null, l: { id: string; status: Status }): Solusi {
  if (l.status === "baik" || l.status === "satu_lokasi") return { jenis: "tidak_perlu" };
  if (!rep) return { jenis: "belum" };
  const n = rep.naikkan_antena.find((x) => x.id === l.id);
  if (n) return { jenis: "naik", naik: n };
  for (const k of rep.kabupaten)
    for (const r of k.repeater) if (r.sirine[l.id]) return { jenis: "repeater", rpt: r, hop: r.sirine[l.id] };
  return { jenis: "belum" };
}

export function teksSolusi(rep: BerkasRepeater | null, l: { id: string; status: Status }, tinggiBpbd: number): string {
  const s = solusi(rep, l);
  if (s.jenis === "tidak_perlu") return l.status === "satu_lokasi" ? "—" : "Langsung, tanpa repeater";
  if (s.jenis === "naik")
    return s.naik.tinggi_bpbd_m !== tinggiBpbd
      ? `Tinggikan antena BPBD ke ${s.naik.tinggi_bpbd_m} m`
      : `Tinggikan tiang sirine ke ${s.naik.tinggi_sirine_m} m`;
  if (s.jenis === "repeater") return `Lewat ${s.rpt.id} (margin ${angka(s.hop.margin_db)} dB)`;
  return "Belum ada solusi dengan ≤ 2 repeater";
}

function catatan(r: Repeater): string {
  const c: string[] = [];
  if (r.induk.startsWith("KBPBD") && r.hop_induk.jarak_km <= 2)
    c.push("Dekat kantor BPBD: bisa diganti menara lebih tinggi di kompleks BPBD.");
  if (r.elevasi_m >= 1000) c.push("Puncak tinggi: cek akses jalan, listrik, status kawasan hutan.");
  if (r.peran === "perantara") c.push("Hanya perantara ke repeater kedua.");
  if (!r.induk.startsWith("KBPBD")) c.push(`Tersambung lewat ${r.induk}.`);
  return c.join(" ") || "—";
}

/** Isi tabel repeater satu teknologi (tbody) dan catatan di bawahnya. */
export function gambarTabelRepeater(prefix: string, rep: BerkasRepeater, kab: string) {
  const isi = document.querySelector<HTMLElement>(`#${prefix}-rpt-isi`);
  if (isi) {
    const baris = rep.kabupaten.filter((k) => !kab || k.kab_kota === kab);
    const html = baris.flatMap((k) => {
      const tr = k.repeater.map(
        (r) => `<tr data-rpt="${r.id}">
          <td>${escapeHtml(r.id)}</td>
          <td>${escapeHtml(k.kab_kota)}</td>
          <td class="num">${r.lat.toFixed(5)}, ${r.lon.toFixed(5)}</td>
          <td class="num">${angka(r.elevasi_m, 0)}</td>
          <td>${escapeHtml(r.induk)} · ${angka(r.hop_induk.jarak_km, 1)} km · ${angka(r.hop_induk.margin_db)} dB</td>
          <td>${Object.keys(r.sirine).length ? escapeHtml(Object.keys(r.sirine).join(", ")) : "—"}</td>
          <td>${escapeHtml(catatan(r))}</td>
        </tr>`,
      );
      if (k.belum_terlayani.length)
        tr.push(
          `<tr class="radio-sisa"><td colspan="7">${escapeHtml(k.kab_kota)}: belum terlayani dengan ≤ ${rep.maks_repeater_per_kab} repeater — ${escapeHtml(k.belum_terlayani.join(", "))}</td></tr>`,
        );
      return tr;
    });
    isi.innerHTML = html.join("") || `<tr><td colspan="7">Tidak perlu repeater di pilihan ini.</td></tr>`;
  }
  const naik = rep.naikkan_antena.filter((n) => !kab || n.kab_kota === kab);
  const nk = document.querySelector<HTMLElement>(`#${prefix}-naik`);
  if (nk)
    nk.textContent = naik.length
      ? `Cukup menaikkan antena: ${naik.map((n) => `${n.id} (BPBD ${n.tinggi_bpbd_m} m, sirine ${n.tinggi_sirine_m} m, margin ${angka(n.margin_db)} dB)`).join("; ")}.`
      : "";
  const at = document.querySelector<HTMLElement>(`#${prefix}-rpt-aturan`);
  if (at) at.textContent = `Menara repeater ${angka(rep.tinggi_repeater_m, 0)} m, paling banyak ${rep.maks_repeater_per_kab} per kabupaten/kota. ${rep.aturan}`;
}

/** GeoJSON titik repeater dan garis hop (induk → repeater, repeater → sirine). */
export function geojsonRepeater(rep: BerkasRepeater, bpbd: Bpbd[], link: { id: string; lat: number; lon: number }[], kab: string) {
  const posB = new Map(bpbd.map((b) => [b.id, [b.lon, b.lat] as [number, number]]));
  const posL = new Map(link.map((l) => [l.id, [l.lon, l.lat] as [number, number]]));
  const semua = rep.kabupaten.filter((k) => !kab || k.kab_kota === kab).flatMap((k) => k.repeater);
  const posR = new Map(rep.kabupaten.flatMap((k) => k.repeater).map((r) => [r.id, [r.lon, r.lat] as [number, number]]));
  const garis: GeoJSON.Feature[] = [];
  for (const r of semua) {
    const a = posB.get(r.induk) ?? posR.get(r.induk);
    if (a) garis.push({ type: "Feature", properties: { jenis: "induk" }, geometry: { type: "LineString", coordinates: [a, [r.lon, r.lat]] } });
    for (const sid of Object.keys(r.sirine)) {
      const p = posL.get(sid);
      if (p) garis.push({ type: "Feature", properties: { jenis: "sirine" }, geometry: { type: "LineString", coordinates: [[r.lon, r.lat], p] } });
    }
  }
  return {
    titik: {
      type: "FeatureCollection" as const,
      features: semua.map((r) => ({
        type: "Feature" as const,
        properties: { id: r.id },
        geometry: { type: "Point" as const, coordinates: [r.lon, r.lat] },
      })),
    },
    garis: { type: "FeatureCollection" as const, features: garis },
  };
}

/** Tambah lapisan repeater ke peta tab (dipanggil sekali setelah peta 'load'). */
export function pasangLapisRepeater(m: maplibregl.Map, prefix: string) {
  const kosong = { type: "FeatureCollection" as const, features: [] };
  m.addSource(`${prefix}-rpt`, { type: "geojson", data: kosong });
  m.addSource(`${prefix}-rpt-garis`, { type: "geojson", data: kosong });
  m.addLayer({
    id: `${prefix}-rpt-garis`,
    type: "line",
    source: `${prefix}-rpt-garis`,
    paint: {
      "line-color": "#6A1B9A",
      "line-width": ["match", ["get", "jenis"], "induk", 2.6, 1.6],
      "line-dasharray": [1, 1],
      "line-opacity": 0.85,
    },
  });
  m.addLayer({
    id: `${prefix}-rpt`,
    type: "circle",
    source: `${prefix}-rpt`,
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 6, 6, 12, 10],
      "circle-color": "#6A1B9A",
      "circle-stroke-color": "#fff",
      "circle-stroke-width": 2,
    },
  });
  m.addLayer({
    id: `${prefix}-rpt-label`,
    type: "symbol",
    source: `${prefix}-rpt`,
    minzoom: 8,
    layout: { "text-field": ["get", "id"], "text-size": 11, "text-offset": [0, 1.3], "text-anchor": "top" },
    paint: { "text-color": "#6A1B9A", "text-halo-color": "#fff", "text-halo-width": 1.5 },
  });
}

export function aturLapisRepeater(m: maplibregl.Map, prefix: string, tampil: boolean, gj: ReturnType<typeof geojsonRepeater>) {
  (m.getSource(`${prefix}-rpt`) as maplibregl.GeoJSONSource | undefined)?.setData(gj.titik);
  (m.getSource(`${prefix}-rpt-garis`) as maplibregl.GeoJSONSource | undefined)?.setData(gj.garis);
  for (const id of [`${prefix}-rpt`, `${prefix}-rpt-label`, `${prefix}-rpt-garis`])
    if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", tampil ? "visible" : "none");
}

interface Hitung {
  total: number;
  langsung: number;
  naik: number;
  viaRpt: number;
  belum: number;
  repeater: number;
}

function hitung(link: LinkRingkas[], rep: BerkasRepeater, kab: string | null): Hitung {
  const l = link.filter((x) => x.status !== "satu_lokasi" && (!kab || x.kab_kota === kab));
  const h: Hitung = { total: l.length, langsung: 0, naik: 0, viaRpt: 0, belum: 0, repeater: 0 };
  for (const x of l) {
    const s = solusi(rep, x);
    if (s.jenis === "tidak_perlu") h.langsung++;
    else if (s.jenis === "naik") h.naik++;
    else if (s.jenis === "repeater") h.viaRpt++;
    else h.belum++;
  }
  h.repeater = rep.kabupaten.filter((k) => !kab || k.kab_kota === kab).reduce((t, k) => t + k.repeater.length, 0);
  return h;
}

/** Tabel perbandingan kebutuhan repeater VHF, LoRa, PtMP per kabupaten/kota. */
export async function gambarBandingRepeater(wadahSel: string, kab = "") {
  const wadah = document.querySelector<HTMLElement>(wadahSel);
  if (!wadah) return;
  const teks: Tek[] = ["radio", "lora", "ptmp"];
  try {
    const [links, reps] = await Promise.all([Promise.all(teks.map(muatLink)), Promise.all(teks.map(muatRepeater))]);
    const daftarKab = [...new Set(links[0].link.map((l) => l.kab_kota))]
      .filter((k) => !kab || k === kab)
      .sort((a, b) => a.localeCompare(b, "id"));
    const sel = (h: Hitung) =>
      `<td class="num">${h.repeater || "—"}</td><td class="num">${h.langsung}</td><td class="num">${h.naik + h.viaRpt}</td><td class="num${h.belum ? " rpt-belum" : ""}">${h.belum}</td>`;
    const baris = daftarKab
      .map((k) => `<tr><td>${escapeHtml(k)}</td>${teks.map((_t, i) => sel(hitung(links[i].link, reps[i], k))).join("")}</tr>`)
      .join("");
    const tot = teks.map((_t, i) => hitung(links[i].link, reps[i], kab || null));
    const kepala2 = teks.map(() => `<th class="num">Repeater</th><th class="num">Langsung</th><th class="num">Dengan solusi</th><th class="num">Belum</th>`).join("");
    wadah.innerHTML = `
      <div class="v3-kartu-kepala">
        <h3>Perlu repeater atau tidak: VHF vs LoRa vs PtMP</h3>
        <span class="hint">Algoritme sama untuk ketiganya: ≤ ${reps[0].maks_repeater_per_kab} repeater per kab/kota, menara ${angka(reps[0].tinggi_repeater_m, 0)} m, hop harus Baik.</span>
      </div>
      <ul class="lora-poin rpt-poin">
        ${teks
          .map(
            (t, i) =>
              `<li><strong>${NAMA[t]}</strong>: ${tot[i].langsung} dari ${tot[i].total} link langsung Baik tanpa repeater; ${tot[i].repeater} repeater + ${tot[i].naik} kenaikan antena menolong ${tot[i].naik + tot[i].viaRpt} link; <strong>${tot[i].belum}</strong> link belum ada solusi.</li>`,
          )
          .join("")}
      </ul>
      <div class="tabel-bungkus">
        <table class="info-tabel rpt-banding">
          <thead>
            <tr><th rowspan="2">Kab/Kota</th>${teks.map((t) => `<th colspan="4" class="rpt-grup">${NAMA[t]}</th>`).join("")}</tr>
            <tr>${kepala2}</tr>
          </thead>
          <tbody>${baris}</tbody>
          <tfoot><tr><td>Jumlah</td>${tot.map(sel).join("")}</tr></tfoot>
        </table>
      </div>
      <p class="hint">Langsung: link Baik ke BPBD tanpa repeater. Dengan solusi: jadi Baik dengan menaikkan antena atau lewat repeater. Belum: masih belum Baik walau sudah memakai ≤ ${reps[0].maks_repeater_per_kab} repeater, perlu survei lokasi relay lain atau teknologi lain.</p>`;
  } catch (err) {
    wadah.innerHTML = `<p class="banner">${escapeHtml((err as Error).message)}</p>`;
  }
}
