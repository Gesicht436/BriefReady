import { useEffect, useState } from "react";
import BriefEditor from "./features/brief/BriefEditor";
import ClientChoicePage from "./pages/ClientChoicePage";
import PastePage from "./pages/PastePage";
import ReviewPage from "./pages/ReviewPage";
import { getBrief } from "./lib/api";
import type { Brief, CreateBriefResponse } from "../../contracts/types";

export default function App() {
  const clientToken = new URLSearchParams(window.location.hash.slice(1)).get("client");
  const [brief, setBrief] = useState<Brief | null>(null);
  const [ownerToken, setOwnerToken] = useState("");
  const [screen, setScreen] = useState<"paste" | "review" | "edit">("paste");
  const [restoring, setRestoring] = useState(true);

  useEffect(() => {
    const savedId = sessionStorage.getItem("briefready.id");
    const savedToken = sessionStorage.getItem("briefready.ownerToken");
    if (!savedId || !savedToken || clientToken) {
      setRestoring(false);
      return;
    }

    getBrief(savedId, savedToken)
      .then((savedBrief) => {
        setBrief(savedBrief);
        setOwnerToken(savedToken);
        setScreen("review");
      })
      .catch(() => {
        sessionStorage.removeItem("briefready.id");
        sessionStorage.removeItem("briefready.ownerToken");
      })
      .finally(() => setRestoring(false));
  }, [clientToken]);

  if (clientToken) return <ClientChoicePage clientToken={clientToken} />;

  function handleCreated(result: CreateBriefResponse) {
    setBrief(result.brief);
    setOwnerToken(result.owner_token);
    setScreen("review");
    sessionStorage.setItem("briefready.id", result.brief.id);
    sessionStorage.setItem("briefready.ownerToken", result.owner_token);
  }

  function startOver() {
    sessionStorage.removeItem("briefready.id");
    sessionStorage.removeItem("briefready.ownerToken");
    setBrief(null);
    setOwnerToken("");
    setScreen("paste");
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="wordmark" href="/" aria-label="BriefReady home">
          <span className="wordmark-mark">B</span> BriefReady
        </a>
        <div className="topbar-meta"><span className="status-dot" /> Private workspace</div>
      </header>

      <main className="main-content">
        <section className="page-heading">
          <div>
            <p className="eyebrow">PROJECT CLARITY, BEFORE THE WORK</p>
            <h1>Make the brief<br /><em>mean the same thing.</em></h1>
          </div>
          {brief && <button className="text-button" onClick={startOver}>Start a new brief</button>}
        </section>

        <nav className="step-track" aria-label="Brief workflow">
          <span className={screen === "paste" ? "step active" : "step complete"}>01 <b>Paste</b></span>
          <span className={screen === "review" ? "step active" : screen === "edit" ? "step complete" : "step"}>02 <b>Review</b></span>
          <span className={screen === "edit" ? "step active" : "step"}>03 <b>Prepare</b></span>
        </nav>

        {restoring ? (
          <p className="loading-line" role="status">Restoring your brief…</p>
        ) : screen === "paste" || !brief ? (
          <PastePage onCreated={handleCreated} />
        ) : screen === "review" ? (
          <ReviewPage brief={brief} ownerToken={ownerToken} onBriefChange={setBrief} onContinue={() => setScreen("edit")} />
        ) : (
          <BriefEditor brief={brief} ownerToken={ownerToken} onBriefChange={setBrief} onBack={() => setScreen("review")} />
        )}
      </main>
      <footer className="site-footer">
        <span>BriefReady</span>
        <span>A draft for agreement, not a substitute for it.</span>
      </footer>
    </div>
  );
}
