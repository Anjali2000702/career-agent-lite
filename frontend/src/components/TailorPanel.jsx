import { useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Loading } from "./Notice.jsx";

// Tailor the saved resume to one job. Shows every accepted change side by side, and
// everything the grounding check rejected, with the reason.
export default function TailorPanel({ userId, job, onPickJob }) {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState(""); // "pdf" | "docx" | ""

  if (!job) {
    return (
      <section className="panel">
        <h2>Tailor resume</h2>
        <p className="empty">Pick a job first.</p>
        <button onClick={onPickJob}>Go to matches</button>
      </section>
    );
  }

  async function run() {
    setLoading(true);
    setError("");
    try {
      setResult(await api.tailor(userId, job.uid));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  // Save a Blob as a file: point a temporary link at it and click it.
  function saveBlob(blob, filename) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  async function downloadAs(format) {
    setDownloading(format);
    setError("");
    try {
      // Only what passed the check is sent: the reviewed headline, skill order and the
      // ACCEPTED edits. The server checks it all again anyway.
      const payload = {
        job_uid: job.uid,
        format,
        headline: result.headline,
        skills: result.skills,
        edits: result.edits
          .filter((e) => e.accepted)
          .map((e) => ({ bullet_id: e.bullet_id, rewritten: e.rewritten })),
      };
      const blob = await api.downloadDocument(userId, payload);
      const company = job.company.replace(/[^A-Za-z0-9]/g, "") || "job";
      saveBlob(blob, `resume_${company}.${format}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setDownloading("");
    }
  }

  const accepted = result?.edits.filter((e) => e.accepted) ?? [];
  const rejected = result?.edits.filter((e) => !e.accepted) ?? [];

  return (
    <section className="panel">
      <h2>Tailor resume</h2>
      <p>
        For <strong>{job.title}</strong> at {job.company}
      </p>
      <button onClick={run} disabled={loading}>
        {result ? "Tailor again" : "Tailor my resume"}
      </button>
      {loading && <Loading text="Rewriting and checking every change..." />}
      <ErrorBox message={error} />

      {result && !loading && (
        <div className="tailor-result">
          {result.headline && (
            <>
              <h3>Headline</h3>
              <p>{result.headline}</p>
            </>
          )}

          <h3>Skills, most relevant first</h3>
          <div className="chips">
            {result.skills.map((s) => (
              <span key={s} className="chip">
                {s}
              </span>
            ))}
          </div>

          <h3>Changed bullets ({accepted.length})</h3>
          {accepted.length === 0 && <p className="muted">No changes needed.</p>}
          {accepted.map((e) => (
            <div key={e.bullet_id} className="diff">
              <p className="muted">{e.section}</p>
              <p className="before">Before: {e.original}</p>
              <p className="after">After: {e.rewritten}</p>
            </div>
          ))}

          {(rejected.length > 0 || result.rejected_skills.length > 0 || result.headline_problems.length > 0) && (
            <div className="rejected">
              <h3>Rejected by the grounding check (not used)</h3>
              <p className="muted">
                The AI tried to add things your resume doesn't show. These were blocked.
              </p>
              <ul>
                {rejected.map((e) => (
                  <li key={e.bullet_id}>
                    "{e.rewritten}"<br />
                    <span className="why">Why: {e.problems.join("; ")}</span>
                  </li>
                ))}
                {result.rejected_skills.map((s) => (
                  <li key={s}>
                    Skill "{s}" <span className="why">Why: not in your resume</span>
                  </li>
                ))}
                {result.headline_problems.length > 0 && (
                  <li>
                    Headline <span className="why">Why: {result.headline_problems.join("; ")}</span>
                  </li>
                )}
              </ul>
            </div>
          )}

          <div className="download-row">
            <span className="muted">Download your tailored resume:</span>
            <button onClick={() => downloadAs("pdf")} disabled={!!downloading}>
              {downloading === "pdf" ? "Preparing..." : "PDF"}
            </button>
            <button onClick={() => downloadAs("docx")} disabled={!!downloading}>
              {downloading === "docx" ? "Preparing..." : "Word (.docx)"}
            </button>
            <button
              className="secondary"
              onClick={() =>
                saveBlob(new Blob([result.markdown], { type: "text/markdown" }), "review.md")
              }
            >
              Review notes (.md)
            </button>
          </div>
          <p className="muted small">
            Tip: add <code># Your Name</code>, a contact line and an <code>## Education</code>{" "}
            section in "Your resume" so the downloaded file is complete.
          </p>
        </div>
      )}
    </section>
  );
}
