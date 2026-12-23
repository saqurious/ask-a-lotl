const STEPS = ["Share an interest", "Explore the cluster map", "Save candidate topics"];

export function Stepper({ active, onGo }: { active: number; onGo: (step: number) => void }) {
  return (
    <ol className="stepper">
      {STEPS.map((label, index) => (
        <li key={label}>
          <button type="button" aria-current={index === active ? "step" : undefined} onClick={() => onGo(index)}>
            <span className="step-number">{index + 1}</span>
            {label}
          </button>
        </li>
      ))}
    </ol>
  );
}
