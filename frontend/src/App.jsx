import { useEffect, useState } from "react";
import { USER_ID_PATTERN } from "./api.js";
import ChatPanel from "./components/ChatPanel.jsx";
import MatchesPanel from "./components/MatchesPanel.jsx";
import ResumePanel from "./components/ResumePanel.jsx";
import TailorPanel from "./components/TailorPanel.jsx";

const TABS = [
  { id: "chat", label: "1. Tell me what you want" },
  { id: "resume", label: "2. Your resume" },
  { id: "matches", label: "3. Matches" },
  { id: "tailor", label: "4. Tailor resume" },
];

// Remember the user id between visits (wrapped in try: storage can be blocked).
function loadUserId() {
  try {
    return localStorage.getItem("userId") || "demo";
  } catch {
    return "demo";
  }
}

export default function App() {
  // State that several screens share lives here, in the parent:
  const [userId, setUserId] = useState(loadUserId); // who we are
  const [draftId, setDraftId] = useState(userId); // the text box, before it's applied
  const [tab, setTab] = useState("chat"); // which screen is showing
  const [selectedJob, setSelectedJob] = useState(null); // job chosen for tailoring

  useEffect(() => {
    try {
      localStorage.setItem("userId", userId);
    } catch {
      /* storage unavailable: fine, we just won't remember */
    }
  }, [userId]);

  const idValid = USER_ID_PATTERN.test(draftId);

  function switchUser(event) {
    event.preventDefault();
    if (!idValid) return;
    setUserId(draftId);
    setSelectedJob(null);
  }

  function tailorJob(job) {
    setSelectedJob(job);
    setTab("tailor");
  }

  return (
    <div className="app">
      <header className="header">
        <div>
          <h1>Career Agent Lite</h1>
          <p className="muted">
            Tell it what you want. It finds jobs that fit, says why, and tailors your resume
            without inventing anything.
          </p>
        </div>
        <form className="user-form" onSubmit={switchUser}>
          <label htmlFor="user-id">User id</label>
          <input
            id="user-id"
            value={draftId}
            onChange={(e) => setDraftId(e.target.value.trim().toLowerCase())}
          />
          <button type="submit" disabled={!idValid || draftId === userId}>
            Switch
          </button>
          {!idValid && <span className="error-inline">Use a-z, 0-9, - or _</span>}
        </form>
      </header>

      <nav className="tabs">
        {TABS.map((t) => (
          <button
            key={t.id}
            className={tab === t.id ? "tab active" : "tab"}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {/* key={userId} remounts a panel when the user changes, resetting its local state */}
      <main>
        {tab === "chat" && <ChatPanel key={userId} userId={userId} />}
        {tab === "resume" && <ResumePanel key={userId} userId={userId} />}
        {tab === "matches" && (
          <MatchesPanel key={userId} userId={userId} onTailor={tailorJob} />
        )}
        {tab === "tailor" && (
          <TailorPanel
            key={`${userId}-${selectedJob?.uid}`}
            userId={userId}
            job={selectedJob}
            onPickJob={() => setTab("matches")}
          />
        )}
      </main>
    </div>
  );
}
