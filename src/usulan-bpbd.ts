import { STATUS_LABEL, STATUS_WARNA } from "./model";
import type { OpsiPetaUsulan } from "./map";

export const BERKAS_TITIK_USULAN_BPBD = "data/usulan_bpbd.geojson";
export const BERKAS_BUFFER_USULAN_BPBD = "data/usulan_bpbd_buffer_1km.geojson";
export const STATUS_USULAN_BPBD = "usulan_bpbd";

STATUS_LABEL[STATUS_USULAN_BPBD] = "Usulan BPBD";
STATUS_WARNA[STATUS_USULAN_BPBD] = "#EF6C00";

export const opsiPetaUsulanBpbd: OpsiPetaUsulan = {
  sumberTitik: BERKAS_TITIK_USULAN_BPBD,
  buffer: BERKAS_BUFFER_USULAN_BPBD,
  status: STATUS_USULAN_BPBD,
  label: "Usulan BPBD",
  warna: "#EF6C00",
  ikon: [
    ["sirene-usulan-bpbd", "sirene_usulan_bpbd.png"],
    ["sensor-usulan-bpbd", "sensor_banjir_usulan_bpbd.png"],
  ],
  ikonSirene: "sirene-usulan-bpbd",
  ikonSensor: "sensor-usulan-bpbd",
};
