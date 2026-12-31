import { useState } from "react";
import type { Brief } from "../../../contracts/types";
import QuoteHighlighter from "../components/QuoteHighlighter";
import StatusBadge from "../components/StatusBadge";
import { shareBrief, updateBrief } from "../lib/api";

interface ReviewPageProps {
  brief: Brief;
  ownerToken: string;
  onBriefChange: (brief: Brief) => void;
  onContinue: () => void;
}

const statuses = ["confirmed", "unclear", "missing"] as const;

export default function ReviewPage({ brief, ownerToken, onBriefChange, onContinue }: ReviewPageProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shareUrl, setShareUrl] = useState("");

  async function setApproval(cardId: string, approved: boolean) {
    const approvedCardIds = brief.cards
      .filter((card) => card.id === cardId ? approved : card.approved)
      .map((card) => card.id);
    setBusy(true);
    setError("");
    try {
      onBriefChange(await updateBrief(brief.id, ownerToken, { approved_card_ids: approvedCardIds }));
      setShareUrl("");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not update this card.");
    } finally {
      setBusy(false);
    }
  }

  async function createShareLink() {
    setBusy(true);
    setError("");
    try {
      setShareUrl(await shareBrief(brief.id, ownerToken));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not create a share link.");
    } finally {
      setBusy(false);
    }
  }

  const countFor = (status: string) => brief.points.filter((point) => point.status === status).length;

  return (
    <section className="review-view" aria-labelledby="review-title">
      <div className="review-heading">
        <div>
          <span className="section-index">02 / EVIDENCE REVIEW</span>
          <h2 id="review-title">What the request<br />does and doesn’t settle.</h2>
        </div>
        <div className="status-summary" aria-label="Point counts">
          {statuses.map((status) => (
            <span className={`summary-item summary-${status}`} key={status}>
              <b>{countFor(status)}</b>{status}
            </span>
          ))}
        </div>
      </div>

      <details className="original-request" open>
        <summary>Original request <span>Show source text</span></summary>
        <p>{brief.request_text}</p>
      </details>

      {brief.points.length === 0 ? (
        <div className="empty-state"><h3>No concrete points found yet</h3><p>Use the questions below to identify the project decisions the request leaves open.</p></div>
      ) : statuses.map((status) => {
        const points = brief.points.filter((point) => point.status === status);
        if (points.length === 0) return null;
        return (
          <section className={`point-group group-${status}`} key={status} aria-labelledby={`group-${status}`}>
            <div className="group-heading">
              <h3 id={`group-${status}`}>{status}</h3>
              <span>{points.length} {points.length === 1 ? "point" : "points"}</span>
            </div>
            <div className="point-list">
              {points.map((point) => (
                <article className="point-row" key={point.id}>
                  <div className="point-main">
                    <div className="point-meta"><StatusBadge status={point.status} /><span>{point.category}</span></div>
                    <h4>{point.text}</h4>
                    <p className="point-reason">{point.reason}</p>
                    <QuoteHighlighter requestText={brief.request_text} quote={point.quote} />
                  </div>
                  {brief.cards.filter((card) => card.point_id === point.id).map((card) => (
                    <div className="owner-choice" key={card.id}>
                      <div className="card-preview"><h5>{card.question}</h5><ul>{card.options.map((option) => <li key={option}>{option}</li>)}</ul></div>
                      <div className="choice-actions">
                        <button
                          className={card.approved ? "secondary-button selected-button" : "secondary-button"}
                          disabled={busy}
                          onClick={() => void setApproval(card.id, !card.approved)}
                        >
                          {card.approved ? "Approved for client" : "Approve choices"}
                        </button>
                        {card.approved && <button className="text-button" disabled={busy} onClick={() => void setApproval(card.id, false)}>Remove</button>}
                      </div>
                    </div>
                  ))}
                </article>
              ))}
            </div>
          </section>
        );
      })}

      {error && <p className="form-error" role="alert">{error}</p>}
      <section className="review-actions">
        <div className="share-panel">
          <div><h3>Let the client decide</h3><p>Only approved choice cards appear on the private link. BriefReady does not send it for you.</p></div>
          <button className="secondary-button" disabled={busy || !brief.cards.some((card) => card.approved)} onClick={() => void createShareLink()}>
            {busy ? "Working…" : "Create client link"}
          </button>
          {shareUrl && <label className="share-link-field">Private link<input readOnly value={shareUrl} onFocus={(event) => event.currentTarget.select()} /></label>}
        </div>
        <button className="primary-button" onClick={onContinue}>Prepare the brief <span aria-hidden="true">→</span></button>
      </section>
    </section>
  );
}
