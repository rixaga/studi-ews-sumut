import { mulaiDashboard } from "./app";
import { pasangRadio } from "./radio";
import { pasangLora } from "./lora";
import { pasangPtmp } from "./ptmp";
import { gambarBandingRepeater } from "./repeater-tek";

pasangRadio();
pasangLora();
pasangPtmp();
const kabRadio = () => document.querySelector<HTMLSelectElement>("#radio-kab")?.value ?? "";
document.querySelector("#tab-radio")?.addEventListener("click", () => void gambarBandingRepeater("#radio-banding-rpt", kabRadio()));
document.querySelector("#radio-kab")?.addEventListener("change", () => void gambarBandingRepeater("#radio-banding-rpt", kabRadio()));
void mulaiDashboard({
  sirine: "data/v2/sirine.geojson",
  bufferSirine: "data/v2/sirine_buffer_1km.geojson",
});
