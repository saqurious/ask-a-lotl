/** Example interests, to show what to type. Add or change freely. */
export const EXAMPLES = [
  "Marine ecosystems", "Material science", "Artificial reefs", "Circular economy",
  "Coral bleaching", "Microplastics", "Soil microbiome", "Pollinator decline",
  "Urban heat islands", "Water desalination", "Carbon capture", "Green hydrogen",
  "Battery recycling", "Perovskite solar cells", "Mycelium materials", "Bioplastics",
  "Antimicrobial resistance", "Sleep and memory", "Neuroplasticity", "Wearable health sensors",
  "Vertical farming", "Rewilding", "Noise pollution", "Language revitalisation",
  "Digital wellbeing", "Exoplanet atmospheres", "Quantum sensing", "Wildfire smoke",
];

/** `count` different examples in random order. */
export function suggestions(count: number): string[] {
  const left = [...EXAMPLES];
  return Array.from({ length: count }, () => left.splice(Math.floor(Math.random() * left.length), 1)[0]);
}
