import "../../web/src/services/abortSignal";
import { configure } from "../../web/src/tv/runtime";
import { register } from "./platform";
import { samsung } from "./samsung";

register();
configure(samsung);
void import("../../web/src/main");
