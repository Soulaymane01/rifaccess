import type { Row } from "./types";

/** Minimal RFC 4180 CSV parser (quotes, escaped quotes, CRLF, BOM): raw rows of strings. */
export function parseRows(input: string): string[][] {
  const text = input.replace(/^﻿/, "");
  const rows: string[][] = [];
  let row: string[] = [], field = "", q = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (q) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') q = false;
      else field += c;
    } else if (c === '"') q = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(field); field = "";
      if (row.length > 1 || row[0] !== "") rows.push(row);
      row = [];
    } else field += c;
  }
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  return rows;
}

/** CSV with a header line -> records. */
export function parseCSV(input: string): Row[] {
  const rows = parseRows(input);
  const head = rows.shift() || [];
  return rows.map((r) => Object.fromEntries(head.map((h, i) => [h, r[i]])));
}

// Identifier and text columns that must stay strings (D-002: codes are never numbers).
const STRING_COLS = new Set([
  "douar_code", "douar_name_ar", "commune_code", "commune_name_fr", "province", "geolocation_confidence", "reasons_winter",
  "plan_id", "objective", "selected_site_ids", "selected_communes", "status", "display_name", "site_id",
  "equity_group", "demand_confidence", "protected_area_name_osm", "constraint_status",
  "nearest_primary_school_id", "nearest_primary_school_name",
]);

/** Convert numeric-looking cells to numbers, empty cells to null; keep identifiers and text as strings. */
export function coerce<T extends Row = Row>(rec: Row): T {
  for (const k of Object.keys(rec)) {
    if (STRING_COLS.has(k)) continue;
    const v = rec[k];
    if (v === "" || v == null) { rec[k] = null; continue; }
    const n = Number(v);
    rec[k] = Number.isNaN(n) ? v : n;
  }
  return rec as T;
}
