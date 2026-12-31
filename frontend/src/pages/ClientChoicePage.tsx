import { useEffect, useState } from "react";
import type { Card } from "../../../contracts/types";
import ChoiceCard from "../components/ChoiceCard";
import { getClientCards, submitClientAnswers } from "../lib/api";

interface ClientChoicePageProps {
  clientToken: string;
}

export default function ClientChoicePage({ clientToken }: ClientChoicePageProps) {
  const [cards, setCards] = useState<Card[]>([]);
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getClientCards(clientToken)
      .then((response) => setCards(response.cards))
      .catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "This link could not be opened."))
      .finally(() => setLoading(false));
  }, [clientToken]);

  async function submit() {
    setSaving(true);
    setError("");
    try {
      await submitClientAnswers(clientToken, choices);
      setSaved(true);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Your choices could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="client-page">
      <header className="client-topbar"><a className="wordmark" href="/"> <span className="wordmark-mark">B</span> BriefReady</a><span>CLIENT REVIEW</span></header>
      <section className="client-content">
        <span className="section-index">A FEW OPEN DECISIONS</span>
        <h1>Help shape<br /><em>the final brief.</em></h1>
        <p className="client-intro">Choose the option that best matches what you have in mind. Your answers will be shared with the person preparing the project.</p>
        {loading ? <p role="status">Loading choices…</p> : error ? <p className="form-error" role="alert">{error}</p> : cards.length === 0 ? <p className="empty-state">There are no open choices on this link.</p> : (
          <form className="client-choice-form" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
            {cards.map((card) => <ChoiceCard key={card.id} card={card} selected={choices[card.id] ?? ""} onSelect={(value) => { setChoices((current) => ({ ...current, [card.id]: value })); setSaved(false); }} />)}
            {error && <p className="form-error" role="alert">{error}</p>}
            {saved ? <p className="success-message" role="status">Your choices are saved. Thank you.</p> : <button className="primary-button" type="submit" disabled={saving || cards.some((card) => !choices[card.id])}>{saving ? "Saving…" : "Send choices"}<span aria-hidden="true">→</span></button>}
          </form>
        )}
      </section>
      <footer className="site-footer"><span>BriefReady</span><span>Your answers clarify the draft; they don’t create a commitment by themselves.</span></footer>
    </main>
  );
}
