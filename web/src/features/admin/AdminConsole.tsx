import { useEffect, useState, type FormEvent } from "react";

import { AlertSwitch } from "./AlertSwitch";
import { api, type AdminSettings, type KeyName, type SettingsChange } from "../../api/client";

interface Field {
  name: string;
  label: string;
  hint?: string;
  type?: "number" | "select";
  min?: number;
  max?: number;
  step?: string;
}

const EFFORTS = ["", "none", "minimal", "low", "medium", "high", "xhigh"];

const GROUPS: { title: string; fields: Field[]; key?: { name: KeyName; label: string; hint: string } }[] = [
  {
    title: "Language model",
    fields: [
      { name: "llm_base_url", label: "Model address", hint: "A new address needs the key for it, entered below." },
      { name: "llm_model", label: "Model name" },
      { name: "llm_reasoning_effort", label: "Reasoning effort", type: "select", hint: "Keep “none” for gpt-6-luna. Leave unset for models without reasoning." },
      { name: "llm_context_tokens", label: "Context size in tokens", type: "number", min: 4000, max: 1000000 },
      { name: "llm_max_parallel", label: "Calls at the same time", type: "number", min: 1, max: 16, hint: "Use 1 for a local model that queues requests." },
    ],
    key: { name: "llm_api_key", label: "Model API key", hint: "For the address above." },
  },
  {
    title: "Spending",
    fields: [
      { name: "daily_spend_cap_usd", label: "Daily limit in US dollars", type: "number", min: 0, max: 100, step: "any", hint: "No new maps once a day’s model cost reaches this. 0 stops them all." },
      { name: "llm_input_usd_per_mtok", label: "Price per million input tokens (US$)", type: "number", min: 0, max: 1000, step: "any", hint: "Change both prices with the model, or the daily limit counts wrongly." },
      { name: "llm_output_usd_per_mtok", label: "Price per million output tokens (US$)", type: "number", min: 0, max: 1000, step: "any" },
    ],
  },
  {
    title: "Paper search",
    fields: [{ name: "retrieval_min_year", label: "Earliest publication year", type: "number", min: 0, max: 2100, hint: "0 searches all years." }],
    key: { name: "openalex_api_key", label: "OpenAlex API key", hint: "It is tried with OpenAlex before it is saved." },
  },
  {
    title: "People",
    fields: [{ name: "max_users", label: "Places", type: "number", min: 1, max: 10, hint: "Lowering this removes nobody. Remove people in the People list." }],
  },
];

const shown = (value: string | number) => (value === "" ? "unset" : String(value));
const asText = (values: AdminSettings["values"]) => Object.fromEntries(Object.entries(values).map(([k, v]) => [k, String(v)]));

/** The owner's page for the settings that .env or Azure otherwise give. */
export function AdminConsole({ onSaved }: { onSaved: () => void }) {
  const [settings, setSettings] = useState<AdminSettings | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [keys, setKeys] = useState<Partial<Record<KeyName, string>>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");

  function take(next: AdminSettings) {
    setSettings(next);
    setDraft(asText(next.values));
  }

  useEffect(() => {
    api.settings().then(take, (error: Error) => setProblem(error.message));
  }, []);

  if (!settings) {
    return (
      <div className="admin">
        <h1>Admin</h1>
        {problem ? <div className="problem" role="alert">{problem}</div> : <p role="status">Loading the settings…</p>}
      </div>
    );
  }

  const edited = Object.keys(draft).filter((name) => draft[name] !== String(settings.values[name]));
  const entered = Object.entries(keys).filter(([, value]) => value);
  const unsaved = edited.length > 0 || entered.length > 0;

  async function send(change: SettingsChange, message: string) {
    setBusy(true);
    setProblem("");
    setDone("");
    try {
      const next = await api.changeSettings(change);
      take(next);
      setKeys({});
      setDone(message);
      onSaved();
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    const numbers = new Set(GROUPS.flatMap((g) => g.fields).filter((f) => f.type === "number").map((f) => f.name));
    const empty = edited.find((name) => numbers.has(name) && draft[name].trim() === "");
    if (empty) {
      setDone("");
      return setProblem("A number is missing. Fill it in, or use the default.");
    }
    const values = Object.fromEntries(edited.map((name) => [name, numbers.has(name) ? Number(draft[name]) : draft[name]]));
    void send({ values, keys: Object.fromEntries(entered) }, "Saved. The next map uses these settings.");
  }

  /** The model address and its key belong together, so going back covers both. */
  function useDefault(name: string) {
    const change: SettingsChange = { reset: [name] };
    if (name === "llm_base_url") {
      if (keys.llm_api_key) change.keys = { llm_api_key: keys.llm_api_key };
      else if (settings!.keys_resettable && settings!.changed.includes("llm_api_key")) change.reset!.push("llm_api_key");
    }
    void send(change, "Back to the default.");
  }

  return (
    <form className="admin" onSubmit={save} noValidate>
      <div>
        <h1>Admin</h1>
        <p className="quiet">Only you can open this page. What you save here replaces the values from .env or Azure, without a restart.</p>
      </div>

      <AlertSwitch />

      {GROUPS.map((group) => (
        <fieldset key={group.title}>
          <legend>{group.title}</legend>
          {group.fields.map((field) => {
            const id = `setting-${field.name}`;
            const props = {
              id,
              value: draft[field.name] ?? "",
              onChange: (e: { target: { value: string } }) => setDraft((now) => ({ ...now, [field.name]: e.target.value })),
            };
            return (
              <div className="field" key={field.name}>
                <label htmlFor={id}>{field.label}</label>
                {field.type === "select" ? (
                  <select {...props}>
                    {[...new Set([...EFFORTS, String(settings.values[field.name])])].map((effort) => <option key={effort} value={effort}>{effort || "unset"}</option>)}
                  </select>
                ) : (
                  <input {...props} type={field.type ?? "text"} min={field.min} max={field.max} step={field.step} spellCheck={false} autoComplete="off" />
                )}
                {field.hint && <p>{field.hint}</p>}
                {settings.changed.includes(field.name) && (
                  <p className="changed">
                    Changed here. Default: {shown(settings.defaults[field.name])}.{" "}
                    <button type="button" className="link" disabled={busy} aria-label={`Use the default for ${field.label}`} onClick={() => useDefault(field.name)}>
                      Use default
                    </button>
                  </p>
                )}
              </div>
            );
          })}
          {group.key && (
            <div className="field">
              <label htmlFor={`setting-${group.key.name}`}>{group.key.label}</label>
              <input
                id={`setting-${group.key.name}`}
                type="password"
                value={keys[group.key.name] ?? ""}
                onChange={(e) => setKeys((now) => ({ ...now, [group.key!.name]: e.target.value }))}
                placeholder={settings.keys[group.key.name] ? "Leave empty to keep the current key" : "No key is set"}
                disabled={!settings.keys_editable}
                autoComplete="new-password"
              />
              <p>
                {settings.keys_editable
                  ? `${group.key.hint} A saved key is never shown again.`
                  : "Keys cannot be changed here yet. Run a full deployment to connect the app to Key Vault."}
              </p>
              {settings.keys_resettable && settings.changed.includes(group.key.name) && (
                <p className="changed">
                  Changed here.{" "}
                  <button type="button" className="link" disabled={busy} aria-label={`Use the default for ${group.key.label}`} onClick={() => useDefault(group.key!.name)}>
                    Use default
                  </button>
                </p>
              )}
            </div>
          )}
        </fieldset>
      ))}

      {/* The bar stays on screen, so an answer is seen wherever the page was scrolled to. */}
      <div className="save-bar">
        {problem && <div className="problem" role="alert">{problem}</div>}
        <button type="submit" className="primary" disabled={busy || !unsaved}>
          {busy ? "Saving…" : "Save changes"}
        </button>
        {unsaved && !busy && (
          <button type="button" className="link" onClick={() => { take(settings); setKeys({}); setProblem(""); }}>
            Discard
          </button>
        )}
        <span role="status">{done}</span>
      </div>
    </form>
  );
}
