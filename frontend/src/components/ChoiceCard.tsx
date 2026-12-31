import type { Card } from "../../../contracts/types";

interface ChoiceCardProps {
  card: Card;
  selected: string;
  onSelect: (value: string) => void;
}

export default function ChoiceCard({ card, selected, onSelect }: ChoiceCardProps) {
  return (
    <fieldset className="choice-card">
      <legend>{card.question}</legend>
      <div className="choice-options">
        {card.options.map((option) => (
          <label className={selected === option ? "choice-option selected" : "choice-option"} key={option}>
            <input
              type="radio"
              name={card.id}
              value={option}
              checked={selected === option}
              onChange={() => onSelect(option)}
            />
            <span>{option}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}