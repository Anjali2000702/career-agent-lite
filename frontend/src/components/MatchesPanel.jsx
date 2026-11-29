import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { ErrorBox, LabelBadge, Loading } from "./Notice.jsx";

// Recommendations: a few jobs that fit, with reasons, plus what was set aside and why.
export default function MatchesPanel({ userId, active, prefsVersion, onTailor }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // useCallback keeps the same function between renders, so useEffect runs only once.
  const load = useCallback(
    async (refresh) => {
      setLoading(true);
      setError("");
      try {
        setData(await api.getRecommendations(userId, refresh));
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    },
    [userId],
  );

  // Which preferences version the shown results belong to (null = nothing loaded yet).
  // A ref, not state: changing it shouldn't re-render anything.
  const loadedVersion = useRef(null);

  useEffect(() => {
    // Search when the tab is shown and the results are missing or out of date. Switching
    // tabs without changing preferences costs nothing (each search uses rate-limit budget).
    if (active && loadedVersion.current !== prefsVersion) {
      loadedVersion.current = prefsVersion;
      load(false); // the server's 12-hour cache makes unchanged preferences instant
    }
  }, [active, prefsVersion, load]);

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>Matches</h2>
        <button onClick={() => load(true)} disabled={loading}>
          Search again
        </button>
      </div>

      {loading && <Loading text="Searching jobs and judging the best ones (about 10 seconds)..." />}
      <ErrorBox message={error} />

      {data && !loading && (
        <>
          <p className="muted">
            Looking for: {data.summary}
            <br />
            Searched {data.searched} jobs
            {data.cached && " (saved result)"}. Judged:{" "}
            {["strong fit", "fit", "stretch", "not a fit"]
              .map((label) => `${data.label_counts[label] || 0} ${label}`)
              .join(", ")}
            .
          </p>

          {data.picks.length === 0 && (
            <p className="empty">No good matches right now. Better none than a bad one.</p>
          )}

          <div className="cards">
            {data.picks.map((pick) => (
              <article key={pick.job.uid} className="card">
                <div className="card-head">
                  <LabelBadge label={pick.label} />
                  <h3>{pick.job.title}</h3>
                </div>
                <p className="muted">
                  {pick.job.company} · {pick.job.location || "location not stated"} ·{" "}
                  {pick.job.workplace_type || "workplace not stated"}
                </p>
                <p>
                  <strong>Why:</strong> {pick.reason}
                </p>
                <p>
                  <strong>Check:</strong> {pick.to_check}
                </p>
                {pick.job.warnings.map((w) => (
                  <p key={w} className="warning">
                    ⚠ {w}
                  </p>
                ))}
                <div className="card-actions">
                  <a href={pick.job.url} target="_blank" rel="noreferrer">
                    View posting
                  </a>
                  <button onClick={() => onTailor(pick.job)}>Tailor my resume</button>
                </div>
              </article>
            ))}
          </div>

          {data.set_aside.length > 0 && (
            <details className="set-aside">
              <summary>
                Set aside {data.set_aside.reduce((n, s) => n + s.count, 0)} jobs by your rules
              </summary>
              <ul>
                {data.set_aside.map((s) => (
                  <li key={s.reason}>
                    {s.count} × {s.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}
