// Header, jobs, banners, toasts, dialogs and empty states.

import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Job } from "../api/types";
import { copyText } from "../hooks/hooks";
import { regenRequest } from "../text/en";
import { useApp, useStore } from "../state/react";
import * as I from "./icons";
import { SHORTCUTS } from "./keys";

const TOOL_LABEL: Record<string, string> = {
  "source.separate": "Separating stems",
  "source.analyze": "Analyzing the source",
  "source.find_chops": "Looking for chop candidates",
  "source.import": "Importing audio",
  render: "Rendering version",
  preview: "Rendering preview",
  "ears.analyze": "Computing metrics",
  "library.index": "Indexing the library",
};

export function Header({ onHelp, onSettings }: { onHelp: () => void; onSettings: () => void }) {
  const store = useStore();
  const title = useApp((s) => s.title);
  const ws = useApp((s) => s.ws);
  const theme = useApp((s) => s.theme);
  return (
    <header className="header">
      <div className="brand">
        <span className="brand-mark">muestra</span>
        {title && <span className="brand-title">{title}</span>}
      </div>
      <span className="header-spacer" />
      {ws === "open" ? (
        <span className="pill" title="Connected: new versions show up on their own" data-testid="ws-status">
          <span className="dot ok" />
          <span className="hide-narrow">live</span>
        </span>
      ) : (
        <button type="button" className="pill" onClick={() => store.reconnect()} title="No live connection to the API. It retries on its own; tap to retry now." data-testid="ws-status">
          <span className={`dot ${ws === "connecting" ? "warn" : "err"}`} />
          {ws === "connecting" ? "connecting…" : "offline · retry"}
        </button>
      )}
      <button type="button" className="icon-btn" onClick={() => store.setTheme(theme === "dark" ? "light" : "dark")} aria-label={theme === "dark" ? "Light theme" : "Dark theme"} title="Switch theme">
        {theme === "dark" ? <I.Sun /> : <I.Moon />}
      </button>
      <button type="button" className="icon-btn hide-narrow" onClick={onHelp} aria-label="Keyboard shortcuts (?)" title="Shortcuts (?)">
        <I.Keyboard />
      </button>
      <button type="button" className="icon-btn" onClick={onSettings} aria-label="Settings" title="Settings">
        <I.Settings />
      </button>
    </header>
  );
}

export function Jobs() {
  const store = useStore();
  const jobs = useApp((s) => s.jobs);
  const list = Object.values(jobs);
  if (list.length === 0) return null;
  return (
    <div className="jobs" aria-live="polite" data-testid="jobs">
      {list.map((j) => (
        <JobRow key={j.id} job={j} onDismiss={() => store.dismissJob(j.id)} />
      ))}
    </div>
  );
}

function JobRow({ job, onDismiss }: { job: Job; onDismiss: () => void }) {
  const label = TOOL_LABEL[job.tool] ?? job.tool;
  const p = job.progress;
  const running = job.status === "running" || job.status === "queued";
  return (
    <div className={`job ${job.status}`} role="status">
      {running ? <span className="spinner" aria-hidden="true" /> : job.status === "done" ? <I.Check /> : <I.Alert />}
      <div>
        <strong>{label}</strong>
        {job.message && <span className="muted"> · {job.message}</span>}
        {job.status === "queued" && <span className="muted"> · queued</span>}
      </div>
      <span className="mono muted" style={{ fontSize: 12 }}>
        {job.status === "failed" ? (
          <button type="button" className="icon-btn" onClick={onDismiss} aria-label="Close">
            <I.X />
          </button>
        ) : p != null ? (
          `${Math.round(p * 100)}%`
        ) : (
          ""
        )}
      </span>
      {running && (
        <div className={`bar${p == null ? " indet" : ""}`} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={p != null ? Math.round(p * 100) : undefined} aria-label={label}>
          <i style={{ width: `${Math.round((p ?? 0) * 100)}%` }} />
        </div>
      )}
      {job.status === "failed" && <div className="hint" style={{ gridColumn: "2 / 4", color: "var(--err)" }}>{job.result?.errors?.[0]?.message ?? "It failed. Look at the agent's terminal."}</div>}
    </div>
  );
}

export function OfferBanner() {
  const store = useStore();
  const offer = useApp((s) => s.offer);
  const metas = useApp((s) => s.metas);
  const active = useApp((s) => s.active);
  if (!offer) return null;
  const m = metas[offer];
  return (
    <div className="banner" role="status" data-testid="offer">
      <span className="tag a">new</span>
      <div className="grow">
        <strong className="mono">{offer}</strong> ready{m?.request ? <> · <em>“{m.request}”</em></> : null}
        {m?.summary && <div className="hint">{m.summary}</div>}
      </div>
      <button type="button" className="btn primary small" onClick={() => void store.compareNew(offer, true)} data-testid="offer-compare">
        Compare with {active ?? "the current one"}
      </button>
      <button type="button" className="btn ghost small" onClick={() => store.dismissOffer()}>
        Later
      </button>
    </div>
  );
}

export function Toasts() {
  const store = useStore();
  const toasts = useApp((s) => s.toasts);
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`} role={t.kind === "error" ? "alert" : "status"}>
          <span className="dot" />
          <span style={{ flex: 1 }}>{t.text}</span>
          {t.action && (
            <button
              type="button"
              className="btn small"
              onClick={() => {
                t.action?.run();
                store.dismissToast(t.id);
              }}
            >
              {t.action.label}
            </button>
          )}
          <button type="button" className="icon-btn" style={{ width: 26, height: 26 }} onClick={() => store.dismissToast(t.id)} aria-label="Dismiss notice">
            <I.X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus?.();
    };
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <div style={{ display: "flex", alignItems: "center" }}>
          <h2 style={{ flex: 1 }}>{title}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <I.X />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function HelpDialog({ onClose }: { onClose: () => void }) {
  return (
    <Dialog title="Keyboard shortcuts" onClose={onClose}>
      <dl className="keys">
        {SHORTCUTS.map(([keys, what]) => (
          <div key={what} style={{ display: "contents" }}>
            <dt>
              {keys.map((k) => (
                <kbd key={k}>{k}</kbd>
              ))}
            </dt>
            <dd>{what}</dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const store = useStore();
  const policy = useApp((s) => s.newVersionPolicy);
  const theme = useApp((s) => s.theme);
  const lm = useApp((s) => s.loudnessMatch);
  return (
    <Dialog title="Settings" onClose={onClose}>
      <div className="settings">
        <div className="settings row">
          <strong>When the agent renders a new version</strong>
          <div className="seg" role="group" aria-label="New version">
            <button type="button" aria-pressed={policy === "offer"} onClick={() => store.setNewVersionPolicy("offer")}>
              Offer it as B
            </button>
            <button type="button" aria-pressed={policy === "play"} onClick={() => store.setNewVersionPolicy("play")}>
              Play it right away
            </button>
          </div>
          <span className="hint">“Play it right away” puts it on A against the one you were listening to (if audio is already enabled).</span>
        </div>
        <div className="settings row">
          <strong>Theme</strong>
          <div className="seg" role="group" aria-label="Theme">
            <button type="button" aria-pressed={theme === "dark"} onClick={() => store.setTheme("dark")}>
              Dark
            </button>
            <button type="button" aria-pressed={theme === "light"} onClick={() => store.setTheme("light")}>
              Light
            </button>
          </div>
        </div>
        <label className="toggle">
          <input type="checkbox" checked={lm} onChange={(e) => store.setLoudnessMatch(e.target.checked)} />
          Match loudness when comparing A/B (recommended: louder always seems better)
        </label>
      </div>
    </Dialog>
  );
}

const SAY = [
  "Import nos-siguen-pegando-abajo.wav",
  "Make me a 16-bar future funk loop with the riff from the intro",
  "More filtering in the intro, a fatter bass and the sample a semitone up",
];

/** Versions exist (the project knows them) but none has audio: renders/ is
 *  derived data and was deleted. Nothing to play, so say how to get it back. */
export function NoAudioCard() {
  const store = useStore();
  const noAudio = useApp((s) => s.noAudio);
  const newest = noAudio[noAudio.length - 1];
  if (!newest) return null;
  const text = regenRequest(newest.version);
  return (
    <section className="card empty" data-testid="no-audio">
      <h2>The versions have no audio</h2>
      <p>
        I know {noAudio.length} version{noAudio.length === 1 ? "" : "s"} of this project, but there is no audio to listen to (the <code>renders/</code> folder was deleted or
        nothing was rendered yet). It can be regenerated without losing anything: the song is saved.
      </p>
      <p>
        <strong>Ask the agent to regenerate it</strong> (render {newest.version}):
      </p>
      <div className="say">
        <button
          type="button"
          data-testid="copy-regen-newest"
          onClick={async () => {
            const ok = await copyText(text);
            store.toast(ok ? "Copied: paste it to the agent" : "Could not copy. Tell it: " + text, ok ? "ok" : "warn", undefined, ok ? 3000 : 9000);
          }}
        >
          <span style={{ flex: 1 }}>{text}</span>
          <span className="hint">copy</span>
        </button>
      </div>
      <p className="hint">When it finishes rendering, the version shows up here on its own, no reload needed.</p>
    </section>
  );
}

export function EmptyState() {
  const store = useStore();
  const [copied, setCopied] = useState<string | null>(null);
  const copy = (t: string) => {
    void copyText(t).then((ok) => setCopied(ok ? t : null));
  };
  return (
    <section className="card empty" data-testid="empty">
      <h2>There are no versions yet</h2>
      <p>
        This is where you listen to, compare and comment on what the agent makes. Talk to it in the terminal (Claude Code, Codex…) and when it renders the first version it shows up
        here on its own, no reload needed.
      </p>
      <p>
        <strong>Try telling it:</strong>
      </p>
      <div className="say">
        {SAY.map((t) => (
          <button key={t} type="button" onClick={() => copy(t)} title="Copy">
            <span style={{ flex: 1 }}>{t}</span>
            <span className="hint">{copied === t ? "copied" : "copy"}</span>
          </button>
        ))}
      </div>
      <button type="button" className="btn ghost small" onClick={() => void store.init()}>
        <I.Retry /> Look for versions again
      </button>
    </section>
  );
}

export function ErrorState({ message }: { message: string | null }) {
  const store = useStore();
  return (
    <section className="card empty" role="alert" data-testid="boot-error">
      <h2>I cannot find the muestra API</h2>
      <p>The interface talks to the project's local server. Start it in a terminal and try again:</p>
      <div className="code">muestra serve --project path/to/your-project</div>
      {message && <p className="hint">Detail: {message}</p>}
      <button type="button" className="btn primary" onClick={() => void store.init()}>
        <I.Retry /> Retry
      </button>
    </section>
  );
}

/** 401/403: the server wants an access token (it is not on this computer). */
export function UnauthorizedState() {
  return (
    <section className="card empty" role="alert" data-testid="unauthorized">
      <h2>This link has no access</h2>
      <p>
        The muestra server asks for an access code when you open it from another device (for example your phone on the same Wi-Fi), and this link is missing it or it has expired.
      </p>
      <p>
        <strong>Open the link <code>muestra serve</code> shows in the terminal</strong>: it ends in <code>?token=…</code>. If you restarted the server, the code changes: use the new
        link.
      </p>
    </section>
  );
}

export function BootSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading" style={{ display: "grid", gap: 16 }}>
      <div className="skel" style={{ height: 320 }} />
      <div className="skel" style={{ height: 220 }} />
    </div>
  );
}
