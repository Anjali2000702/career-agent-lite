# Frontend (React + Vite): how it works

> **Folder layout:** Python code lives in `backend/` (run every `python -m ...`, `pytest` and `uvicorn` command from inside `backend/`), the React app in `frontend/`.

## Why Vite + React, plain CSS, no extra libraries
- **Vite**: dev server with instant reload (`npm run dev`) and a production bundler
  (`npm run build` -> static files in `dist/`, ~72 KB gzipped). Static files are free to
  host on Vercel.
- **React 19** with function components and hooks only (`useState`, `useEffect`,
  `useCallback`). No router or state library: four screens fit in one component tree,
  and fewer dependencies means less to explain and maintain.
- **Plain CSS** in one file with CSS variables for colours.

## Folder structure
```
frontend/
  index.html            the one HTML page; React fills <div id="root">
  vite.config.js        React plugin, dev server on port 5173 (allowed by backend CORS)
  .env.example          VITE_API_URL: where the backend lives
  package.json          dependencies and scripts; package-lock.json pins exact versions
  src/
    main.jsx            entry: mounts <App/> into #root
    App.jsx             header, user id, tabs, shared state
    api.js              every backend call + error handling, in one place
    styles.css
    components/
      Notice.jsx        ErrorBox, Loading, LabelBadge (shared small pieces)
      ChatPanel.jsx     preference memory chat
      ResumePanel.jsx   paste and save resume
      MatchesPanel.jsx  recommendation cards + set-aside summary
      TailorPanel.jsx   tailored resume, accepted and rejected changes
```

## How data flows
- **App.jsx holds the shared state**: `userId`, the current `tab`, and `selectedJob`.
  Each panel keeps its own local state (input text, loading, error, result).
- "Tailor my resume" on a match card calls `onTailor(job)` -> App sets `selectedJob`
  and switches to the Tailor tab. Data goes down as props; events come up as callbacks.
- **Screens stay mounted once opened** (`visited` set in App, inactive ones get the
  `hidden` attribute), so switching tabs never loses unsaved resume text, chat history or
  a tailored result. Matches searches again only when `prefsVersion` changed (the chat
  bumps it when preferences change), tracked with a `useRef`, because every search uses
  rate-limit budget.
- `key={userId}` on each panel: when the user id changes, React throws the old panel
  away and creates a fresh one, so no data from the previous user leaks into the screen.
- The user id is remembered with `localStorage` (inside try/catch, because storage can
  be blocked).

## How API calls work (`api.js`)
- Base URL from `import.meta.env.VITE_API_URL`. Vite only exposes variables that start
  with `VITE_` to browser code. Locally `.env.local`; on Vercel a project setting.
- `request()` wraps `fetch`:
  - `fetch` itself only fails when the server can't be reached -> "Is the backend running?"
  - Non-2xx responses are turned into one readable message: FastAPI sends
    `{"detail": "text"}` for our errors and `{"detail": [{msg}, ...]}` for validation
    errors (422). 429 -> "wait a minute". 503 -> the backend's "AI quota used up" text.
- Every panel shows errors with `ErrorBox` and disables its button while loading, so
  a double-click can't send two expensive requests.

## Screens
1. **Chat**: loads current preferences on open (`GET /preferences`). Sending shows your
   message at once, then the agent's summary with the `+ added` / `- removed` changes.
   `useEffect` cleanup sets `cancelled = true` so a late reply can't update a screen the
   user already left.
2. **Resume**: two ways in.
   - **Upload a PDF**: the browser checks the extension and the 2 MB size first, then
     sends it as `FormData` to `POST /resume/pdf` (we must not set Content-Type ourselves;
     the browser adds the multipart boundary). The returned text fills the box, and any
     bullets that couldn't be verified against the PDF are listed in a red box.
   - **Paste** the text directly.
   - Either way nothing is saved until "Save resume" (`PUT /resume`), so the user always
     reviews first.
3. **Matches**: on open, `GET /recommendations` (usually the cached result, instant);
   "Search again" passes `refresh=true`. Cards show the label badge, Why, Check, ghost
   warnings and the posting link; "Set aside N jobs" expands to the reasons.
4. **Tailor**: `POST /tailor` for the selected job. Shows headline, skills, every
   accepted change as before/after, and a separate red box of what the grounding check
   rejected and why. Download buttons:
   - **PDF / Word**: `api.downloadDocument` sends the reviewed headline, skills and only
     the *accepted* edits to `POST /tailor/document`; the server re-checks them and returns
     the file. The browser receives it as a Blob and saves it via a temporary link.
   - **Review notes (.md)**: the before/after page, built in the browser.

## Validation in the browser
- User id must match the backend's rule `^[a-z0-9_-]{1,40}$`; the Switch button stays
  disabled with an inline message otherwise.
- Empty chat message or resume -> inline error, nothing is sent.
- The backend validates everything again: the browser can never be trusted.

## CI
The `frontend` job in `.github/workflows/ci.yml` runs `npm ci` (exact versions from
`package-lock.json`) and `npm run build` on every push, in parallel with the Python job.
