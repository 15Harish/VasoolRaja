# Vercel deployment

The repository deploys as one Vercel Services project: Vite at `/` and FastAPI behind `/api`. Keep the Vercel project Root Directory set to `./`; the root `vercel.json` owns both service definitions and routing.

The catch-all frontend rewrite resolves through `index.html`, allowing `/dashboard` and `/about` to be opened or refreshed directly while React Router handles the browser route.

## Project settings

- Framework preset: `Services`
- Root Directory: `./`
- Production branch: `main`
- Project name: `vasool-raja` (or another available name)
- Build and output settings: use the values detected from `vercel.json`; do not override them in the dashboard

## Environment variables

Add these for Production, Preview, and Development as appropriate:

| Name | Required | Value |
| --- | --- | --- |
| `GEMINI_API_KEY` | No | Gemini API key for optional model-assisted extraction and narrative |
| `GEMINI_MODEL` | Only with API key | A Gemini model available to the configured key |
| `MAX_UPLOAD_BYTES` | No | `4500000` is recommended because hosted request-body limits may be lower than the local 10 MB default |
| `LOCAL_UPLOAD_ROOT` | For hosted uploads | `/tmp/vasool-raja/uploads` |
| `VITE_API_BASE_URL` | No | Leave unset for the same-origin `/api/v1` default |

Never expose `GEMINI_API_KEY` with a `VITE_` prefix. Variables with that prefix are compiled into public frontend assets.

## Important hosting constraints

The demo corpus is bundled read-only and works without persistence. User-uploaded files written to `/tmp` are temporary and may disappear between invocations. Cases, findings, conversations, events, and approvals are also held in process memory and can disappear when the function scales down or another instance handles a request. A durable database and object store are required before treating the Vercel deployment as a production recovery system.

Tesseract is not installed by the Python dependency file. The active text-backed demo corpus works, but scanned/image-only upload OCR should be expected to report unavailable on this deployment unless OCR is moved to a supported external service or container runtime.

## Verification after deployment

1. Open `/` and confirm the landing page appears.
2. Select **Open dashboard** and confirm navigation to `/dashboard`.
3. Open `/api/v1/cases`; after dashboard analysis it should return the demo cases.
4. Open `/api/v1/dashboard/summary` and confirm a JSON response.
5. Check Function logs for import, bundle-size, timeout, or missing-dataset errors.
