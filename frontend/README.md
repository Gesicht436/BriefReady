# Frontend (owner: Avni Rai; brief editor: Nidhi Rai)

## Who edits what
| Path | Owner | What it is |
|---|---|---|
| `src/pages/PastePage.tsx` | Avni | Paste box |
| `src/pages/ReviewPage.tsx` | Avni | Status labels, quotes, approve cards |
| `src/pages/ClientChoicePage.tsx` | Avni | Client's answer page, mobile first |
| `src/components/` | Avni | Shared parts |
| `src/lib/api.ts` | Avni | Backend calls |
| `src/features/brief/` | Nidhi | Brief editor, checklist, copy button |
| `src/App.tsx` | Avni | Joins the pages (Nidhi asks before editing) |

`contracts/example-response.json` is a contract fixture for review data. The running app uses the backend; the paste screen’s “Load sample” button inserts made-up request text and still submits through the API.

With the backend running on port 8000, run `npm install` and `npm run dev`. The Vite server forwards `/api` requests to the backend. The paste screen creates an owner brief, review lets the owner approve choice cards, and the private client link uses a token after `#`.

## Rules
- Types come from `contracts/types.ts`.
- The frontend never decides a status. It only shows it.
- Show each status in words, not colour alone.
- Show client text as plain text, never as HTML.

The brief editor is a local working copy: editing its text does not alter source points or their proof. Confirmed points alone populate its deliverables checklist. The client page is mobile-friendly and submits only approved-card choices.
