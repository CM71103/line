import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./styles.css";
import "./pages.css";
import "./steps.css";

// Some Android WebViews resolve vh/dvh to 0; the real window height is always right.
const fit = () => document.documentElement.style.setProperty("--app-h", `${window.innerHeight}px`);
fit();
addEventListener("resize", fit);

createRoot(document.getElementById("root")).render(<App />);
