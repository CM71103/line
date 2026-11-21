// CopilotKit runtime: the thin bridge between the React app and our Python backend.
// React (CopilotKit) -> this runtime (:4000) -> FastAPI AG-UI endpoint (/api/v1/agui), which runs Unequal's own
// router/supervisor and streams agent progress, approvals and replies back as AG-UI events.
import { createServer } from "node:http";
import { HttpAgent } from "@ag-ui/client";
import { CopilotRuntime, ExperimentalEmptyAdapter, copilotRuntimeNodeHttpEndpoint } from "@copilotkit/runtime";

const BACKEND = (process.env.BACKEND_URL || "http://127.0.0.1:8080").replace(/\/$/, "");
const PORT = Number(process.env.COPILOT_PORT || 4000);
const TOKEN = process.env.APP_TOKEN || "";

const runtime = new CopilotRuntime({
  agents: {
    unequal: new HttpAgent({
      url: `${BACKEND}/api/v1/agui`,
      headers: TOKEN ? { "X-Equal-Token": TOKEN, "X-Equal-Surface": "web", "X-Equal-Device": "desktop" }
                     : { "X-Equal-Surface": "web", "X-Equal-Device": "desktop" },
    }),
  },
});

const handler = copilotRuntimeNodeHttpEndpoint({
  endpoint: "/copilotkit",
  runtime,
  serviceAdapter: new ExperimentalEmptyAdapter(),   // no direct LLM here: all reasoning happens in our backend
});

createServer((req, res) => {
  res.setHeader("Access-Control-Allow-Origin", req.headers.origin || "*");
  res.setHeader("Access-Control-Allow-Headers", "*");
  res.setHeader("Access-Control-Allow-Methods", "GET,POST,OPTIONS");
  if (req.method === "OPTIONS") { res.writeHead(204); return res.end(); }
  return handler(req, res);
}).listen(PORT, "127.0.0.1", () => console.log(`CopilotKit runtime on http://127.0.0.1:${PORT}/copilotkit -> ${BACKEND}`));
