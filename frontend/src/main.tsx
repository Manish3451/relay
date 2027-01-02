import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import { prewake } from "./lib/prewake";
import "./styles/index.css";

prewake(); // start waking the speech GPU now: it is warm by the time the visitor logs in and calls

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
