// Frontend client for the standalone RifAccess RAG service on port 8001.
// This file only consumes the public HTTP/SSE API; the RAG implementation is untouched.
import { CONFIG } from "./config";

export type AssistantMode = "deterministic" | "llm" | "context" | "fallback";

export interface AssistantSource {
  type: string;
  name: string;
  filter?: string | null;
}

export interface AssistantMapFocus {
  action?: "highlight_and_fly" | "fly";
  douar_codes?: string[];
  commune_codes?: string[];
  facility_ids?: string[];
  site_ids?: string[];
  bbox?: number[] | null;
}

export interface AssistantAnswer {
  answer: string;
  sources: AssistantSource[];
  tool_calls: string[];
  facts: Record<string, unknown>;
  map_focus: AssistantMapFocus | null;
  session_id: string;
  mode: AssistantMode;
  llm_used: boolean;
  suggestions: string[];
}

export interface AssistantHealth {
  status: string;
  database: Record<string, unknown> & { status?: string; tables?: Record<string, number> };
  llm: Record<string, unknown> & { available?: boolean; model?: string; model_present?: boolean };
  index: Record<string, unknown> & { loaded?: boolean; entities?: Record<string, number> };
  model: string;
  port: number;
  sessions: number;
}

export interface AssistantQuestion {
  id: string;
  question: string;
  intent: string;
  check: string;
  tools: string[];
  mode: string;
}

export interface StreamHandlers {
  onMeta?: (meta: Partial<AssistantAnswer>) => void;
  onToken?: (text: string) => void;
  onReplace?: (text: string) => void;
  onDone?: (answer: AssistantAnswer) => void;
}

const BASE = CONFIG.assistant.base.replace(/\/$/, "");

async function errorMessage(res: Response): Promise<string> {
  const text = await res.text().catch(() => "");
  try {
    const body = JSON.parse(text) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
    if (body.detail) return JSON.stringify(body.detail);
  } catch { /* not JSON */ }
  return text || `L'assistant a répondu ${res.status}.`;
}

export async function getAssistantHealth(): Promise<AssistantHealth> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), CONFIG.assistant.healthTimeoutMs);
  try {
    const res = await fetch(`${BASE}/health`, { signal: ctl.signal, cache: "no-store" });
    if (!res.ok) throw new Error(await errorMessage(res));
    return (await res.json()) as AssistantHealth;
  } finally {
    clearTimeout(timer);
  }
}

export async function getAssistantQuestions(): Promise<AssistantQuestion[]> {
  const res = await fetch(`${BASE}/rag/questions`, { cache: "no-store" });
  if (!res.ok) throw new Error(await errorMessage(res));
  return (await res.json()) as AssistantQuestion[];
}

export async function resetAssistantSession(sessionId: string): Promise<void> {
  await fetch(`${BASE}/rag/sessions/${encodeURIComponent(sessionId)}`, { method: "DELETE", cache: "no-store" });
}

/** POST /chat/stream and parse the SSE event sequence. */
export async function streamAssistant(
  message: string,
  sessionId: string | null,
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<AssistantAnswer | null> {
  const res = await fetch(`${BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ message, session_id: sessionId }),
    signal,
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await errorMessage(res));
  if (!res.body) throw new Error("La réponse de l'assistant n'est pas lisible.");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let final: AssistantAnswer | null = null;

  const handleBlock = (block: string) => {
    let event = "message";
    let data = "";
    for (const raw of block.split("\n")) {
      const line = raw.replace(/\r$/, "");
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data += (data ? "\n" : "") + line.slice(5).trimStart();
    }
    if (!data) return;
    let payload: Record<string, unknown>;
    try {
      payload = JSON.parse(data) as Record<string, unknown>;
    } catch {
      throw new Error("Réponse SSE invalide reçue de l'assistant local.");
    }
    if (event === "meta") handlers.onMeta?.(payload as Partial<AssistantAnswer>);
    else if (event === "token") handlers.onToken?.(String(payload.text ?? ""));
    else if (event === "replace") handlers.onReplace?.(String(payload.text ?? ""));
    else if (event === "done") {
      final = payload as unknown as AssistantAnswer;
      handlers.onDone?.(final);
    } else if (event === "error") {
      throw new Error(String(payload.detail ?? "Erreur de l'assistant."));
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        handleBlock(block);
        boundary = buffer.indexOf("\n\n");
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) handleBlock(buffer);
  } finally {
    reader.releaseLock();
  }

  if (!final && !signal.aborted) throw new Error("La réponse de l'assistant s'est interrompue.");
  return final;
}

export const FALLBACK_QUESTIONS = [
  "Bonjour, que peux-tu faire ?",
  "Combien de personnes sont au-delà de 60 min d'un centre de santé en hiver ?",
  "Quels sont les 5 douars les plus isolés selon l'EARI ?",
  "Donne-moi le profil de Tassift.",
  "Quel est le plan 8M/60 équilibré pour la santé ?",
  "Le plan 8M/60 est-il validé sur le terrain ?",
];

const PREFERRED = ["q21", "q04", "q06", "q07", "q10", "q22"];

/** Use the evaluation questions as prompts, in a deliberate order. */
export function pickQuestions(items: AssistantQuestion[], limit = 6): string[] {
  const byId = new Map(items.map((q) => [q.id, q.question]));
  const picked = PREFERRED.map((id) => byId.get(id)).filter((q): q is string => !!q);
  for (const item of items) {
    if (picked.length >= limit) break;
    if (!picked.includes(item.question)) picked.push(item.question);
  }
  return picked.slice(0, limit);
}
