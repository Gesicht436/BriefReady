import { useEffect, useState } from "react";
import type { Brief } from "../../../../contracts/types";
import { getBrief } from "../../lib/api";

interface BriefEditorProps {
  brief: Brief;
  ownerToken: string;
  onBriefChange: (brief: Brief) => void;
  onBack: () => void;
}

function makeDraft(brief: Brief): string {
  const confirmed = brief.points.filter((point) => point.status === "confirmed");
  const unresolved = brief.points.filter((point) => point.status !== "confirmed");
  const answers = Object.entries(brief.answers).map(([cardId, answer]) => {
    const card = brief.cards.find((item) => item.id === cardId);
    return `- ${card?.question ?? "Client choice"}: ${answer}`;
  });
  return [
    "PROJECT BRIEF",
    "",
    "CONFIRMED DETAILS",
    ...(confirmed.length
      ? confirmed.map((point) => `- ${point.text} [Source: ${JSON.stringify(point.quote)}]`)
      : ["- To be confirmed"]),
    "",
    "CLIENT CHOICES",
    ...(answers.length ? answers : ["- To be confirmed"]),
    "",
    "OPEN DECISIONS",
    ...(unresolved.length ? unresolved.map((point) => `- To be confirmed: ${point.text}`) : ["- To be confirmed: review scope, timing, and responsibilities with the client"]),
  ].join("\n");
}

function makeQuestions(brief: Brief): string[] {
  const unresolved = brief.points.filter((point) => point.status !== "confirmed");
  const questions = unresolved.map((point) => {
    if (point.category === "date") return `What exact date or timeframe should replace “${point.text}”?`;
    if (point.category === "responsibility") return `Who is responsible for ${point.text.toLowerCase()}?`;
    if (point.category === "deliverable") return `Can you confirm the scope for ${point.text.toLowerCase()}?`;
    if (point.category === "feature") return `What should “${point.text}” do in practice?`;
    return `What specific constraint should replace “${point.text}”?`;
  });
  if (!questions.some((question) => /deadline|date|timeframe/i.test(question))) questions.push("What is the target delivery date?");
  if (!questions.some((question) => /responsible|provide|content/i.test(question))) questions.push("Who will provide the final content and assets?");
  if (!questions.some((question) => /scope|deliverable|pages/i.test(question))) questions.push("Which pages or deliverables are in scope?");
  return questions.slice(0, 5);
}

export default function BriefEditor({ brief, ownerToken, onBriefChange, onBack }: BriefEditorProps) {
  const [draft, setDraft] = useState(() => makeDraft(brief));
  const [copied, setCopied] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const questions = makeQuestions(brief);
  const confirmed = brief.points.filter((point) => point.status === "confirmed");
  const confirmedDeliverables = confirmed.filter(
    (point) => point.category === "deliverable" || point.category === "feature",
  );

  useEffect(() => {
    setDraft(makeDraft(brief));
    setAgreed(false);
  }, [brief]);

  async function refreshAnswers() {
    setRefreshing(true);
    setError("");
    try {
      onBriefChange(await getBrief(brief.id, ownerToken));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not refresh the brief.");
    } finally {
      setRefreshing(false);
    }
  }

  async function copyDraft() {
    try {
      await navigator.clipboard.writeText(draft);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError("Clipboard access is unavailable. Select and copy the brief text instead.");
    }
  }

  async function copyQuestions() {
    try {
      await navigator.clipboard.writeText(questions.map((question, index) => `${index + 1}. ${question}`).join("\n"));
    } catch {
      setError("Clipboard access is unavailable. Select and copy the questions instead.");
    }
  }

  return (
    <section className="editor-view" aria-labelledby="editor-title">
      <div className="review-heading">
        <div><span className="section-index">03 / WORKING DRAFT</span><h2 id="editor-title">A brief built<br />from what’s known.</h2></div>
        <button className="text-button" onClick={onBack}>← Back to evidence</button>
      </div>

      <div className="editor-grid">
        <div className="editor-main">
          <div className="editor-toolbar"><label htmlFor="brief-draft">Editable brief</label><button className="secondary-button" onClick={() => void copyDraft()}>{copied ? "Copied" : "Copy brief"}</button></div>
          <textarea id="brief-draft" className="draft-textarea" value={draft} onChange={(event) => { setDraft(event.target.value); setAgreed(false); }} rows={20} />
          <p className="editor-note">Edits here are working copy only. They do not inherit evidence from the original points.</p>

          <section className="checklist-section">
            <div className="subsection-heading"><h3>Deliverables checklist</h3><span>Confirmed details only</span></div>
            {confirmedDeliverables.length ? (
              <ul className="deliverable-list">{confirmedDeliverables.map((point) => <li key={point.id}><label><input type="checkbox" /><span>{point.text}</span></label><small className="checklist-receipt">Source: “{point.quote}”</small></li>)}</ul>
            ) : <p className="muted-copy">No confirmed details yet. Unresolved items stay “To be confirmed.”</p>}
          </section>
        </div>

        <aside className="question-panel">
          <div className="subsection-heading"><h3>Ask the client</h3><span>Priority order</span></div>
          <ol className="question-list">{questions.map((question, index) => <li key={question}><span>{String(index + 1).padStart(2, "0")}</span><p>{question}</p></li>)}</ol>
          <button className="secondary-button full-width" onClick={() => void copyQuestions()}>Copy questions</button>
          <button className="text-button refresh-button" disabled={refreshing} onClick={() => void refreshAnswers()}>{refreshing ? "Refreshing…" : "Refresh client answers"}</button>
        </aside>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="signoff-row"><label><input type="checkbox" checked={agreed} onChange={(event) => setAgreed(event.target.checked)} /> Client and builder reviewed this draft together</label><span>{agreed ? "Marked for sign-off" : "Draft not signed off"}</span></div>
    </section>
  );
}
