interface QuoteHighlighterProps {
  requestText: string;
  quote: string | null;
}

export default function QuoteHighlighter({ requestText, quote }: QuoteHighlighterProps) {
  if (!quote) return <p className="point-quote quote-missing">No exact quote supplied.</p>;

  const quoteIndex = requestText.indexOf(quote);
  if (quoteIndex < 0) return <p className="point-quote quote-missing">Quote does not match the saved request.</p>;

  return (
    <p className="point-quote">
      <span aria-hidden="true">“</span>
      {requestText.slice(Math.max(0, quoteIndex - 38), quoteIndex)}
      <mark>{quote}</mark>
      {requestText.slice(quoteIndex + quote.length, quoteIndex + quote.length + 38)}
      <span aria-hidden="true">”</span>
    </p>
  );
}