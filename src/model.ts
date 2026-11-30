export type StatusTitik = "usulan_studi" | "usulan_bpbd" | "hasil_survei" | "belum_ditentukan";

export type TitikProps = {
  id: string;
  jenis: "sirine" | "sensor";
  wadmkk: string;
  wadmkk_tampil: string;
  wadmkc: string;
  wadmkd: string;
  keterangan: string;
  alternatif?: string;
  remark: string;
  nama?: string;
  x_dms: string;
  y_dms: string;
  baris_excel: number;
  tahap?: string;
  status: StatusTitik;
  status_sumber: string;
  sumber?: string;
  lokasi?: string;
  confidence?: string;
  sumber_koordinat?: string;
  catatan?: string;
  override_hdx?: boolean;
  cek_wilayah?: string;
  cek_adm2_name?: string;
  cek_adm3_name?: string;
  cek_adm4_name?: string;
  cek_adm4_pcode?: string;
  das_nama?: string;
  sumber_geocode?: string;
  tanda?: "dihapus";
  dihapus?: boolean;
  dihapus_oleh?: string;
  dihapus_waktu?: string;
  tanda_id?: string;
  spider?: [number, number];
  cakupan_tercover?: number;
  cakupan_tinggi?: number;
  cakupan_sedang?: number;
  cakupan_rendah?: number;
  cakupan_total?: number;
};

export type Titik = {
  type: "Feature";
  id?: string;
  properties: TitikProps;
  geometry: { type: "Point"; coordinates: [number, number] };
};

export type KoleksiTitik = {
  type: "FeatureCollection";
  features: Titik[];
};

export type DesaTerpapar = {
  kab_kota: string | null;
  kecamatan: string | null;
  desa: string | null;
  penduduk_terpapar: number | null;
  kolom_e_tanpa_judul: number | null;
};

export type BerkasTerpapar = {
  jumlah_baris: number;
  jumlah_kab_kota: number;
  baris: DesaTerpapar[];
};

export type BarisAlternatif = {
  kab_kota: string | null;
  kecamatan: string | null;
  desa: string | null;
  nilai: number | null;
  alt_sirine: number | null;
  sensor_di_desa: string | null;
  nama_desa_sensor: string | null;
  sensor_beda_desa: string | null;
};

export type BerkasAlternatif = {
  catatan: string;
  baris: BarisAlternatif[];
};

export type BatasProvinsi = {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    properties: { nama_tampil?: string };
    geometry: { type: "Polygon" | "MultiPolygon"; coordinates: number[][][] | number[][][][] };
  }>;
};

export const STATUS_LABEL: Record<string, string> = {
  usulan_studi: "Usulan studi",
  hasil_survei: "Hasil survei",
  belum_ditentukan: "Belum ditentukan",
};

export const STATUS_WARNA: Record<string, string> = {
  usulan_studi: "#7B1FA2",
  hasil_survei: "#2E7D32",
};

export function asset(path: string): string {
  const bersih = path.replace(/^\//, "");
  return `${import.meta.env.BASE_URL}${bersih}`;
}

export function escapeHtml(value: unknown): string {
  return String(value ?? "—")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function formatBulat(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat("id-ID").format(Math.round(value));
}

export function formatDerajat(value: number): string {
  return value.toFixed(6);
}

export function labelStatusSumber(sumber: string): string {
  if (sumber === "status_override.csv") return "data/status_override.csv";
  if (sumber === "bawaan_usulan_studi") return "bawaan usulan studi (ID tidak ada di CSV)";
  return sumber;
}
