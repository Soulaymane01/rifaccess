// Round facility icons drawn on a canvas (no external sprite): white glyph on the type colour.
import { CONFIG } from "./config";

export interface FacilityIcon { data: ImageData; url: string }
const cache: Record<string, FacilityIcon> = {};

export function facilityIcon(type: string): FacilityIcon | null {
  if (cache[type]) return cache[type];
  const t = CONFIG.facilityTypes[type];
  if (!t || typeof document === "undefined") return null;
  const S = type === "hospital" ? 56 : type === "health_centre" ? 48 : 40;
  const cv = document.createElement("canvas");
  cv.width = cv.height = S;
  const g = cv.getContext("2d");
  if (!g) return null;
  const c = S / 2, u = S / 48;
  g.fillStyle = "#ffffff"; g.beginPath(); g.arc(c, c, c - 1, 0, 2 * Math.PI); g.fill();
  g.fillStyle = t.color; g.beginPath(); g.arc(c, c, c - 4, 0, 2 * Math.PI); g.fill();
  g.fillStyle = "#ffffff"; g.strokeStyle = "#ffffff"; g.lineCap = "round"; g.lineJoin = "round";
  if (type === "health_centre") {
    g.fillRect(c - 4 * u, c - 12 * u, 8 * u, 24 * u); g.fillRect(c - 12 * u, c - 4 * u, 24 * u, 8 * u);
  } else if (type === "hospital") {
    g.font = `800 ${24 * u}px Inter, Arial, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText("H", c, c + u);
  } else if (type === "primary_school") {
    g.beginPath(); g.moveTo(c - 14 * u, c - 3 * u); g.lineTo(c, c - 10 * u); g.lineTo(c + 14 * u, c - 3 * u); g.lineTo(c, c + 4 * u); g.closePath(); g.fill();
    g.lineWidth = 3 * u; g.beginPath(); g.moveTo(c - 8 * u, c + u); g.lineTo(c - 8 * u, c + 8 * u);
    g.quadraticCurveTo(c, c + 13 * u, c + 8 * u, c + 8 * u); g.lineTo(c + 8 * u, c + u); g.stroke();
  } else {
    g.lineWidth = 2.6 * u; g.strokeRect(c - 11 * u, c - 9 * u, 22 * u, 18 * u);
    g.beginPath(); g.moveTo(c, c - 9 * u); g.lineTo(c, c + 9 * u); g.stroke();
  }
  return (cache[type] = { data: g.getImageData(0, 0, S, S), url: cv.toDataURL() });
}
