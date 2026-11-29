// Small shared pieces: error box, loading line, fit-label badge.

export function ErrorBox({ message }) {
  if (!message) return null;
  return (
    <div className="error-box" role="alert">
      {message}
    </div>
  );
}

export function Loading({ text }) {
  return <p className="loading">{text}</p>;
}

const LABEL_CLASS = {
  "strong fit": "badge strong",
  fit: "badge fit",
  stretch: "badge stretch",
  "not a fit": "badge nofit",
};

export function LabelBadge({ label }) {
  return <span className={LABEL_CLASS[label] || "badge"}>{label}</span>;
}
