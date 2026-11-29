import { useEffect, useState } from "react";
import { api } from "../api.js";
import { ErrorBox, Loading } from "./Notice.jsx";

// Talk to the preference memory. Each reply shows the updated summary and what changed.
export default function ChatPanel({ userId, onPreferencesChanged }) {
  const [summary, setSummary] = useState(""); // current saved preferences, in one sentence
  const [history, setHistory] = useState([]); // [{role: "you"|"agent", text, changes}]
  const [message, setMessage] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  // On first show: load what's already remembered for this user.
  useEffect(() => {
    let cancelled = false; // ignore the answer if the user switched away meanwhile
    api
      .getPreferences(userId)
      .then((data) => !cancelled && setSummary(data.preferences.summary))
      .catch((err) => !cancelled && setError(err.message));
    return () => {
      cancelled = true;
    };
  }, [userId]);

  async function send(event) {
    event.preventDefault();
    const text = message.trim();
    if (!text) {
      setError("Type a message first.");
      return;
    }
    setError("");
    setSending(true);
    setHistory((h) => [...h, { role: "you", text }]);
    setMessage("");
    try {
      const data = await api.chat(userId, text);
      setSummary(data.preferences.summary);
      if (data.changes.length) onPreferencesChanged?.();
      setHistory((h) => [
        ...h,
        { role: "agent", text: data.preferences.summary, changes: data.changes },
      ]);
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="panel">
      <h2>Tell me what you want</h2>
      <div className="summary-card">
        <span className="muted">What I remember:</span>{" "}
        {summary || "nothing yet. Describe the roles, places and things you want or avoid."}
      </div>

      <div className="chat-log">
        {history.map((entry, i) => (
          <div key={i} className={`bubble ${entry.role}`}>
            <p>{entry.text}</p>
            {entry.changes && (
              <ul className="changes">
                {(entry.changes.length ? entry.changes : ["(no changes)"]).map((c) => (
                  <li key={c} className={c.startsWith("+") ? "add" : c.startsWith("-") ? "remove" : ""}>
                    {c}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
        {sending && <Loading text="Updating your preferences..." />}
      </div>

      <form className="chat-form" onSubmit={send}>
        <textarea
          rows={3}
          value={message}
          placeholder="e.g. ML or backend roles on LLMs and search. Bengaluru or remote. No crypto."
          onChange={(e) => {
            setMessage(e.target.value);
            if (error) setError("");
          }}
        />
        <button type="submit" disabled={sending}>
          Send
        </button>
      </form>
      <ErrorBox message={error} />
    </section>
  );
}
