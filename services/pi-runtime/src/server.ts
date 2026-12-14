import http from "node:http";
import { createHmac, timingSafeEqual } from "node:crypto";
import { collect, publicErrors, type Context, type RunEvent } from "./agent.ts";

function authorized(auth: string, runId: string) {
  if (!auth.startsWith("Bearer ")) return false;
  const [body, signature, extra] = auth.slice(7).split(".");
  if (!body || !signature || extra || !/^[a-f0-9]{64}$/.test(signature)) return false;
  const expected = createHmac("sha256", process.env.AUDIT_RUN_SECRET!).update(body).digest();
  if (!timingSafeEqual(expected, Buffer.from(signature, "hex"))) return false;
  try {
    const claims = JSON.parse(Buffer.from(body, "base64url").toString());
    return claims.run_id === runId && Number.isInteger(claims.exp) && claims.exp * 1000 > Date.now();
  } catch {
    return false;
  }
}

const server = http.createServer(async (request, response) => {
  const route = /^\/internal\/runs\/([a-f0-9]{32})\/collect$/.exec(request.url ?? "");
  const auth = request.headers.authorization ?? "";
  if (request.method !== "POST" || route === null) {
    response.writeHead(404).end();
    return;
  }
  if (!authorized(auth, route[1])) {
    response.writeHead(401).end();
    return;
  }
  const controller = new AbortController();
  response.once("close", () => controller.abort());
  const deadline = setTimeout(() => controller.abort(), 120_000);
  const emit = (event: RunEvent) => {
    if (!response.destroyed) response.write(JSON.stringify(event) + "\n");
  };
  try {
    let raw = "";
    for await (const chunk of request) {
      raw += chunk;
      if (raw.length > 32_768) {
        response.writeHead(413).end();
        return;
      }
    }
    const body = JSON.parse(raw) as Context;
    if (body.run_id !== route[1] || !Array.isArray(body.materials) || !["3.0", "3.1"].includes(body.rule_version)) {
      response.writeHead(422).end();
      return;
    }
    if ((body.model_mode ?? "scripted") !== (process.env.AUDIT_MODEL_MODE || "scripted")) {
      response.writeHead(200, { "Content-Type": "application/x-ndjson" });
      emit({type:"run_error",code:"model_profile_changed"});
      return;
    }
    response.writeHead(200, { "Content-Type": "application/x-ndjson", "Cache-Control": "no-store" });
    await collect(body, auth.slice(7), emit, controller.signal);
  } catch (error) {
    if (!response.headersSent) response.writeHead(422, { "Content-Type": "application/x-ndjson" });
    const code = error instanceof Error ? error.message : "";
    emit({ type: "run_error", code: publicErrors.has(code) ? code : "pi_runtime_failed" });
  } finally {
    clearTimeout(deadline);
    response.end();
  }
});

server.listen(Number(process.env.AUDIT_PI_PORT ?? 8001), "127.0.0.1", () => console.log("Pi runtime listening"));
