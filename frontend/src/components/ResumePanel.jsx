import { useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Loading } from "./Notice.jsx";

const EXAMPLE = `# Your Name
you@example.com | linkedin.com/in/you | github.com/you

## Skills
- Languages: Python, SQL
- Tools: FastAPI, PostgreSQL, Docker

## Project: Repo Analyzer | FastAPI, ChromaDB
- Built a RAG assistant over GitHub repositories for semantic search.
- Implemented a pipeline to clone, filter and index repositories.

## Education
- B.Tech in Computer Science and Engineering, Your College, 2022 - 2026`;

const MAX_PDF_BYTES = 2 * 1024 * 1024; // same limit as the backend

// Two ways in: upload a PDF (read for you, then you review) or paste the text.
// Either way, nothing is saved until you press "Save resume".
export default function ResumePanel({ userId }) {
  const [markdown, setMarkdown] = useState("");
  const [file, setFile] = useState(null);
  const [reading, setReading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [unverified, setUnverified] = useState([]); // bullets not found word-for-word in the PDF
  const [imported, setImported] = useState(null); // {skills, bullets} after reading a PDF
  const [saved, setSaved] = useState(null);
  const [error, setError] = useState("");

  function pickFile(event) {
    const chosen = event.target.files?.[0] ?? null;
    setError("");
    if (chosen && !chosen.name.toLowerCase().endsWith(".pdf")) {
      setError("Please choose a .pdf file.");
      setFile(null);
      return;
    }
    if (chosen && chosen.size > MAX_PDF_BYTES) {
      setError("The file is larger than 2 MB.");
      setFile(null);
      return;
    }
    setFile(chosen);
  }

  async function readPdf() {
    if (!file) {
      setError("Choose a PDF first.");
      return;
    }
    setReading(true);
    setError("");
    setSaved(null);
    try {
      const result = await api.importResumePdf(userId, file);
      setMarkdown(result.markdown); // put it in the box for review and editing
      setUnverified(result.unverified);
      setImported({ skills: result.skills, bullets: result.bullets });
    } catch (err) {
      setError(err.message);
    } finally {
      setReading(false);
    }
  }

  async function save(event) {
    event.preventDefault();
    if (markdown.trim().length < 20) {
      setError("Upload a PDF or paste your resume first.");
      return;
    }
    setSaving(true);
    setError("");
    setSaved(null);
    try {
      setSaved(await api.saveResume(userId, markdown));
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="panel">
      <h2>Your resume</h2>

      <div className="upload-box">
        <h3>Upload a PDF</h3>
        <p className="muted">
          It's read into the box below for you to check. Contact details are left out.
        </p>
        <div className="upload-row">
          <input type="file" accept=".pdf,application/pdf" onChange={pickFile} />
          <button type="button" onClick={readPdf} disabled={!file || reading}>
            Read PDF
          </button>
        </div>
        {reading && <Loading text="Reading your PDF and checking every bullet..." />}
        {imported && !reading && (
          <p className="success">
            Read {imported.skills} skills and {imported.bullets} bullets. Review below, then
            save.
          </p>
        )}
        {unverified.length > 0 && (
          <div className="rejected">
            <h3>Please check these bullets</h3>
            <p className="muted">
              Their exact words weren't found in your PDF, so they may have been changed while
              reading. Fix them in the box below before saving.
            </p>
            <ul>
              {unverified.map((b) => (
                <li key={b}>{b}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <h3>Or paste / edit the text</h3>
      <p className="muted">
        Use <code>## Section</code> headings and <code>- </code> bullets. Skills go under{" "}
        <code>## Skills</code> as <code>- Category: item, item</code>. Optional:{" "}
        <code># Your Name</code> and a contact line at the top, used only in the resume you
        download. Stored for this user id only.
      </p>
      <form onSubmit={save}>
        <textarea
          className="resume-input"
          rows={16}
          value={markdown}
          placeholder={EXAMPLE}
          onChange={(e) => {
            setMarkdown(e.target.value);
            if (error) setError("");
          }}
        />
        <button type="submit" disabled={saving}>
          Save resume
        </button>
      </form>
      {saving && <Loading text="Saving..." />}
      {saved && (
        <p className="success">
          Saved: {saved.skills} skills and {saved.bullets} bullets.
        </p>
      )}
      <ErrorBox message={error} />
    </section>
  );
}
