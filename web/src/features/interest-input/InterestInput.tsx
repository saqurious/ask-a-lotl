import type { FormEvent, RefObject } from "react";

const SEEDS = ["Marine ecosystems", "Material science", "Artificial reefs", "Circular economy"];

interface Props {
  value: string;
  busy: boolean;
  inputRef: RefObject<HTMLInputElement | null>;
  onChange: (value: string) => void;
  onSubmit: () => void;
}

export function InterestInput({ value, busy, inputRef, onChange, onSubmit }: Props) {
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
      <div className="chips">
        {SEEDS.map((seed) => (
          <button key={seed} type="button" className="chip" onClick={() => append(seed)}>
            + {seed}
          </button>
        ))}
      </div>
    </section>
  );
}
