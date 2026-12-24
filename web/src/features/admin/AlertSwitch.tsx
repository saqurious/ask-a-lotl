import { useEffect, useState } from "react";

import { api, type Alerts } from "../../api/client";

/** Pauses the email alerts. It applies at once, without "Save changes". */
export function AlertSwitch() {
  const [alerts, setAlerts] = useState<Alerts | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    api.alerts().then(setAlerts, (error: Error) => setProblem(error.message));
  }, []);

  async function pause(paused: boolean) {
    setBusy(true);
    setProblem("");
    try {
      setAlerts(await api.pauseAlerts(paused));
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <fieldset>
      <legend>Alerts</legend>
      <div className="field">
        <label className="switch">
          <input type="checkbox" role="switch" checked={alerts?.paused ?? false} disabled={busy || !alerts?.available} onChange={(e) => void pause(e.target.checked)} />
          Pause email alerts
        </label>
        <p role="status">
          {!alerts
            ? problem ? "" : "Checking…"
            : !alerts.available
              ? "Alerts run on Azure only. After a full deployment you can pause them here."
              : alerts.paused
                ? "Alerts are paused. No email is sent about problems with the app."
                : "Alerts are on."}
        </p>
        {alerts?.available && <p>Applies at once. Budget warnings from Azure still arrive.</p>}
      </div>
      {problem && <div className="problem" role="alert">{problem}</div>}
    </fieldset>
  );
}
