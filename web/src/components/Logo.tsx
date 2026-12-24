export const TAGLINE = "Ask a little. Spark a lot.";

/** The logo. The drawn Axolotl is kept for the cluster map, where it moves. */
export function Logo({ size }: { size?: number }) {
  return <img className="logo" src="/logo.png" alt="" width={size} height={size} />;
}
