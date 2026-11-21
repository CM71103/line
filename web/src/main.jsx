import React from "react";
import { createRoot } from "react-dom/client";
import { CopilotKitProvider } from "@copilotkit/react-core/v2";
import App from "./App.jsx";
import { RUNTIME, headers } from "./api.js";
import "./styles.css";
import "./pages.css";

createRoot(document.getElementById("root")).render(
  <CopilotKitProvider runtimeUrl={RUNTIME} headers={headers()} showDevConsole={false}>
    <App />
  </CopilotKitProvider>,
);
