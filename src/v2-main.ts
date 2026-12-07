import { mulaiDashboard } from "./app";
import { pasangRadio } from "./radio";
import { pasangLora } from "./lora";

pasangRadio();
pasangLora();
void mulaiDashboard({
  sirine: "data/v2/sirine.geojson",
  bufferSirine: "data/v2/sirine_buffer_1km.geojson",
});
