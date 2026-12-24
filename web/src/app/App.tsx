import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, type Candidate, type Me, type Stored } from "../api/client";
import { Axolotl } from "../components/Axolotl";
import { Logo, TAGLINE } from "../components/Logo";
import { PaperLinks } from "../components/PaperLinks";
import { Stepper } from "../components/Stepper";
import { Account, NoPlace, SignIn } from "../features/account/Account";
import { AdminConsole } from "../features/admin/AdminConsole";
import { CandidateRail } from "../features/candidates/CandidateRail";
import { shortlist } from "../features/candidates/useCandidates";
import { ClusterMap } from "../features/cluster-map/ClusterMap";
import { InterestInput } from "../features/interest-input/InterestInput";
import { SavedTopics } from "../features/saved-topics/SavedTopics";
import { useSaved } from "../features/saved-topics/useSaved";
import { useStored } from "./storage";
import { sameInterests, useExploration, type MapCluster } from "./useExploration";
import { useHealth } from "./useHealth";

const DEFAULT_TITLE = "Discovering your research topic";

export function App() {
  const { state, start, reset, show } = useExploration();
  const [currentId, setCurrentId] = useStored<string | null>("current", null);
  const [record, setRecord] = useState<Stored | null>(null); // the server's copy of what is on screen
  const [interests, setInterests] = useStored("interests", "");
  const [title, setTitle] = useStored("title", DEFAULT_TITLE);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [view, setView] = useState<"map" | "saved" | "admin">("map");
  const [toast, setToast] = useState("");
  const [fault, setFault] = useState("");
  const [leaving, setLeaving] = useState<{ go: () => void } | null>(null);
  const online = useHealth();
  const [me, setMe] = useState<Me | null>(null);
  const [signedOut, setSignedOut] = useState(false);
  const [round, setRound] = useState(0); // counts new explorations, so each gets new suggestions
  const saved = useSaved();
  const input = useRef<HTMLInputElement>(null);
  const map = useRef<HTMLElement>(null);
  const rail = useRef<HTMLElement>(null);
  // Answers that arrive after the user has moved on are ignored.
  const wanted = useRef(currentId);

  const busy = state.phase === "retrieving" || state.phase === "generating";
  const hasMap = state.clusters.length > 0;
  const candidates = record?.candidates ?? [];
  const isSaved = !!record?.saved_at;
  const step = candidates.length > 0 && hasMap ? 2 : hasMap || busy ? 1 : 0;
  const savedTopicCount = saved.list.reduce((n, s) => n + s.candidates.length, 0);

  const point = useCallback(
    (id: string | null) => {
      wanted.current = id;
      setCurrentId(id);
    },
    [setCurrentId],
  );

  // After a refresh, or when the API comes back, fetch what was on screen.
  const { refresh } = saved;
  useEffect(() => {
    if (!online) return;
    void refresh();
    if (!currentId || record || state.phase !== "idle") return;
    api.load(currentId).then(
      (stored) => {
        if (wanted.current !== stored.id) return;
        setRecord(stored);
        show(stored);
      },
      (error: ApiError) => error.status === 404 && point(null),
    );
  }, [online]); // eslint-disable-line -- only when the connection changes

  useEffect(() => {
    if (!online) return;
    loadMe();
  }, [online]); // eslint-disable-line -- only when the connection changes

  /** Who is signed in. The first request after opening, so it is where a server fault shows. */
  function loadMe() {
    api.me().then(
      (found) => {
        setMe(found);
        setFault("");
      },
      (error: ApiError) => {
        if (error.status === 401) setSignedOut(true);
        else if (error.status >= 500) setFault(error.message);
      },
    );
  }

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  /** Run a change, and say so on screen if it fails. */
  async function attempt(change: () => Promise<unknown>, failed: string) {
    try {
      await change();
      await saved.refresh();
      return true;
    } catch (error) {
      setToast(`${failed}: ${(error as Error).message}`);
      return false;
    }
  }

  const list = shortlist((change) => setRecord((now) => now && { ...now, candidates: change(now.candidates) }));
  const papersFor = (ids: string[]) => state.works.filter((w) => ids.includes(w.id));
  const isAdded = (cluster: MapCluster) =>
    candidates.some((c) => c.version_id === state.versionId && c.gap_id === cluster.gap?.id);

  function add(cluster: MapCluster) {
    if (cluster.gap && record && state.versionId) {
      const [id, version, gap] = [record.id, state.versionId, cluster.gap.id];
      void attempt(() => list.add(id, version, gap), "Could not add it");
    }
  }

  function goTo(target: number) {
    if (target === 0) input.current?.focus();
    else if (target === 1) map.current?.scrollIntoView({ behavior: "smooth" });
    else {
      setDrawerOpen(true);
      rail.current?.focus();
    }
  }

  async function save() {
    if (!record) return false;
    const custom = title === DEFAULT_TITLE ? null : title.trim();
    const ok = await attempt(async () => {
      const stored = await api.save(record.id, custom);
      setRecord(stored);
      setTitle(stored.title);
    }, "Could not save");
    if (ok) setToast("Saved. Find it under Saved topics.");
    return ok;
  }

  function rename() {
    const name = title.trim();
    if (!name) return setTitle(isSaved ? record!.title : DEFAULT_TITLE);
    if (record && name !== DEFAULT_TITLE && name !== record.title) {
      void attempt(async () => setRecord(await api.rename(record.id, name)), "Could not rename it");
    }
  }

  /** Ask first when a shortlist that is not saved would be left behind. */
  function leave(go: () => void) {
    if (!isSaved && candidates.length > 0) setLeaving({ go });
    else go();
  }

  function clear() {
    point(null);
    setRecord(null);
    setTitle(DEFAULT_TITLE);
  }

  const newExploration = () =>
    leave(() => {
      clear();
      reset();
      setInterests("");
      setRound((n) => n + 1);
      setView("map");
      setTimeout(() => input.current?.focus());
    });

  function display(stored: Stored) {
    point(stored.id);
    setRecord(stored);
    setTitle(stored.title);
    setInterests(stored.terms.join(", "));
    show(stored);
    setView("map");
  }

  const open = (chosen: Stored) => {
    if (chosen.id === record?.id && state.phase !== "idle") return setView("map");
    leave(() => display(chosen));
  };

  function generate(text: string) {
    // Different interests on a saved exploration start a new one, so the saved map is kept.
    const fresh = isSaved && !sameInterests(text, record!.terms);
    if (fresh) clear();
    const target = fresh ? null : (record?.id ?? null); // no record: it is gone, or not stored yet
    wanted.current = target;
    start(text, target, (id) => {
      point(id);
      void attempt(async () => {
        const stored = await api.load(id);
        if (wanted.current === id) setRecord(stored);
      }, "Could not load the stored map");
    });
  }

  function deleteExploration(id: string) {
    void attempt(async () => {
      await api.remove(id);
      if (id === currentId) {
        clear();
        reset();
        setInterests("");
      }
    }, "Could not delete it");
  }

  const deleteTopic = (topic: Candidate) => void attempt(() => list.remove(topic), "Could not delete it");

  async function setAllowed(id: string, allowed: boolean) {
    try {
      await api.setAllowed(id, allowed);
      setMe(await api.me());
    } catch (error) {
      setToast((error as Error).message);
    }
  }

  if (signedOut) return <SignIn />;
  if (me && !me.has_place) return <NoPlace name={me.name} />;

  const status = busy ? "Making your map…" : online ? "Ready to explore" : "Offline";

  return (
    <div className={view === "map" ? "shell" : "shell is-wide"}>
      <nav className="sidebar" aria-label="Main">
        <a className="brand" href="/">
          <Logo />
          <span className="brand-name">Ask-a-Lotl</span>{" "}
          <span className="tagline">{TAGLINE}</span>
        </a>
        <button type="button" className="primary" onClick={newExploration}>
          + New exploration
        </button>
        <button type="button" className="nav-item" aria-current={view === "map" ? "page" : undefined} onClick={() => setView("map")}>
          Topic discovery map
        </button>
        <button type="button" className="nav-item" aria-current={view === "saved" ? "page" : undefined} onClick={() => setView("saved")}>
          Saved topics ({savedTopicCount})
        </button>
        {me?.admin && (
          <button type="button" className="nav-item" aria-current={view === "admin" ? "page" : undefined} onClick={() => setView("admin")}>
            Admin
          </button>
        )}
        <p className="status" role="status">
          <span className={online ? "dot" : "dot is-off"} />
          {status}
          <span className="quiet small">Beta v1.0</span>
        </p>
        {me?.name && <Account me={me} onChange={(id, allowed) => void setAllowed(id, allowed)} />}
      </nav>

      <main>
        {fault && (
          <div className="problem" role="alert">
            <p>{fault}</p>
            <button type="button" className="secondary" onClick={() => { loadMe(); void saved.refresh(); }}>
              Try again
            </button>
          </div>
        )}
        {view === "admin" ? (
          <AdminConsole onSaved={() => void api.me().then(setMe, () => {})} />
        ) : view === "saved" ? (
          <SavedTopics saved={saved.list} error={saved.error} onOpen={open} onDelete={deleteExploration} onDeleteTopic={deleteTopic} />
        ) : (
        <>
        <header>
          <input
            className="title"
            aria-label="Exploration title"
            value={title}
            maxLength={120}
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
            onBlur={rename}
          />
          <div className="header-actions">
            <button type="button" className="secondary" disabled={isSaved || !record || busy} onClick={() => void save()}>
              {isSaved ? "Saved ✓" : "Save exploration"}
            </button>
            <button type="button" className="drawer-toggle" aria-expanded={drawerOpen} onClick={() => setDrawerOpen(!drawerOpen)}>
              Candidates ({candidates.length})
            </button>
          </div>
          <Stepper active={step} onGo={goTo} />
        </header>

        <InterestInput
          round={round}
          value={interests}
          busy={busy}
          inputRef={input}
          onChange={setInterests}
          onSubmit={() => generate(interests)}
        />

        <section ref={map} className="map-section" aria-labelledby="map-title" aria-busy={busy}>
          <div className="map-heading">
            <h2 id="map-title">Curiosity cluster map</h2>
            {state.phase === "done" && (
              <button type="button" className="secondary" onClick={() => generate(state.terms.join(", "))}>
                Generate new sparks
              </button>
            )}
          </div>

          {state.problem && (
            <div className="problem" role="alert">
              <h3>{state.problem.title}</h3>
              <p>{state.problem.detail}</p>
            </div>
          )}
          {state.notices.map((notice) => (
            <p key={notice} className="notice">{notice}</p>
          ))}

          {busy && (
            <div className="loading" role="status">
              <Axolotl size={hasMap ? 40 : 88} busy />
              <p>
                {state.phase === "retrieving" ? "Searching published papers…"
                  : hasMap ? "Finding the open questions…"
                  : `${state.works.length} papers found. Grouping them into themes…`}
              </p>
            </div>
          )}

          {hasMap ? (
            <ClusterMap hub={state.hub} clusters={state.clusters} papersFor={papersFor} isAdded={isAdded} canAdd={!!record && !!state.versionId} onAdd={add} />
          ) : (
            state.phase === "idle" && (
              <div className="empty">
                <Axolotl size={96} />
                <p>Enter a few interests, and the themes and open questions between them appear here.</p>
              </div>
            )
          )}

          <PaperLinks papers={state.works} label="All papers searched" />
        </section>
        </>
        )}
      </main>

      <aside ref={rail} tabIndex={-1} className={drawerOpen ? "rail is-open" : "rail"} aria-label="My topic candidates">
        <button type="button" className="link drawer-close" onClick={() => setDrawerOpen(false)}>
          Close
        </button>
        <CandidateRail
          candidates={candidates}
          saved={isSaved}
          onToggleLead={(c) => void attempt(() => list.toggleLead(c), "Could not change it")}
          onRemove={(c) => void attempt(() => list.remove(c), "Could not remove it")}
        />
      </aside>

      {toast && <p className="toast" role="status">{toast}</p>}
      {leaving && (
        <div className="overlay">
          <div className="dialog" role="alertdialog" aria-modal="true" aria-labelledby="leave-title" onKeyDown={(e) => e.key === "Escape" && setLeaving(null)}>
            <h2 id="leave-title">Save this exploration first?</h2>
            <p>Your shortlist is not saved. You will not find it again if you leave it.</p>
            <div className="dialog-actions">
              <button type="button" className="primary" autoFocus onClick={() => { const { go } = leaving; setLeaving(null); void save().then((ok) => ok && go()); }}>
                Save and continue
              </button>
              <button type="button" className="link" onClick={() => { leaving.go(); setLeaving(null); }}>
                Continue without saving
              </button>
              <button type="button" className="link" onClick={() => setLeaving(null)}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
