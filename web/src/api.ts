import { createClient } from "@supabase/supabase-js";
const base = import.meta.env.VITE_API_URL || "http://127.0.0.1:8001";
export const connect = async () => {
  const r = await fetch(base + "/config", {signal: AbortSignal.timeout(10000)});
  if (!r.ok) throw Error("API configuration unavailable");
  const { url, key } = await r.json();
  return createClient(url, key, { auth: { storage: sessionStorage } });
};
export async function request(
  path: string,
  token: string,
  method = "GET",
  body?: unknown,
) {
  const r = await fetch(base + path, {
    method,
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(65000),
  });
  const data = await r.json();
  if (!r.ok) throw Error(data.detail || "Request failed");
  return data;
}
