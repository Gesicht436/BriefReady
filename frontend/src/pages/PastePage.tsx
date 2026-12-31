import { useState, type FormEvent } from "react";
import { createBrief } from "../lib/api";
import type { CreateBriefResponse } from "../../../contracts/types";

const MAX_REQUEST_LENGTH = 12_000;
const SAMPLE_REQUEST =
  "We need a modern website for our bakery. It should let customers browse the menu and send an order enquiry. We will provide the photos. We'd like it ASAP.";

interface PastePageProps {
  onCreated: (result: CreateBriefResponse) => void;
}

export default function PastePage({ onCreated }: PastePageProps) {
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!text.trim()) {
      setError("Paste a project request to begin.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      onCreated(await createBrief(text.trim()));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not review this request.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="paste-layout" aria-labelledby="paste-title">
      <div className="paste-intro">
        <span className="section-index">01 / THE REQUEST</span>
        <h2 id="paste-title">Start with<br />their words.</h2>
        <p>Keep the original wording intact. BriefReady separates what is stated from what still needs the client’s answer.</p>
        <div className="privacy-note"><span aria-hidden="true">●</span> Private by link. No account required.</div>
      </div>

      <form className="request-form" onSubmit={handleSubmit}>
        <label htmlFor="project-request">Client request</label>
        <textarea
          id="project-request"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Paste the message or project request here…"
          maxLength={MAX_REQUEST_LENGTH}
          rows={10}
          required
        />
        <div className="form-meta">
          <span>{text.length.toLocaleString()} / {MAX_REQUEST_LENGTH.toLocaleString()}</span>
          <button className="text-button sample-button" type="button" onClick={() => setText(SAMPLE_REQUEST)}>Load sample</button>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="form-actions">
          <span className="form-hint">Only the request is sent for review.</span>
          <button className="primary-button" type="submit" disabled={loading || !text.trim()}>
            {loading ? "Reviewing…" : "Review request"}<span aria-hidden="true">→</span>
          </button>
        </div>
      </form>
    </section>
  );
}
