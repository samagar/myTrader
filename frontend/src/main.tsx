import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { AppShell } from "./components/AppShell";
import { useLiveState } from "./api/useLiveState";
import "./styles/tokens.css";
import "./styles/app.css";

function App() {
  return <AppShell live={useLiveState()} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
