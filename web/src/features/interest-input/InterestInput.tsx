import { useMemo, type FormEvent, type RefObject } from "react";
import { suggestions } from "./suggestions";

interface Props {
  value: string;
  round: number;
  busy: boolean;
  inputRef: RefObject<HTMLInputElement | null>;
  onChange: (value: string) => void;
  onSubmit: () => void;
}

export function InterestInput({ value, round, busy, inputRef, onChange, onSubmit }: Props) {
  // eslint-disable-next-line react-hooks/exhaustive-deps -- a new round means a new pick
  const seeds = useMemo(() => suggestions(4), [round]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (value.trim()) onSubmit();
  }

  function append(seed: string) {
    const terms = value.split(",").map((t) => t.trim()).filter(Boolean);
    if (!terms.some((t) => t.toLowerCase() === seed.toLowerCase())) onChange([...terms, seed].join(", "));
    inputRef.current?.focus();
  }

  return (
    <section className="interest" aria-labelledby="interest-title">
      <h2 id="interest-title">What are you curious about?</h2>
      <form onSubmit={submit} className="search">
        <input
          ref={inputRef}
          type="text"
          value={value}
          maxLength={500}
          onChange={(e) => onChange(e.target.value)}
          aria-label="Your interests"
          aria-describedby="interest-help"
          placeholder="marine restoration, biochar, urban runoff"
        />
        <button type="submit" className="primary" disabled={!value.trim()}>
          {busy ? "Start again" : "Explore"}
        </button>
      </form>
      <p id="interest-help" className="quiet small">Separate interests with commas. The first four are used.</p>
      <p id="suggestions-label" className="quiet small chips-label">Not sure where to start? Here are a few suggestions.</p>
      <div className="chips" role="group" aria-labelledby="suggestions-label">
        {seeds.map((seed) => (
          <button key={seed} type="button" className="chip" onClick={() => append(seed)}>
            + {seed}
          </button>
        ))}
      </div>
    </section>
  );
}
