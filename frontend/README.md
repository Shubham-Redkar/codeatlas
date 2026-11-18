# CodeAtlas Frontend

Web user interface for the CodeAtlas code intelligence and reasoning system.

## Tech Stack

- **Framework:** Next.js 16+ (App Router)
- **Language:** TypeScript (strict mode)
- **UI Components:** React 19, shadcn/ui
- **Styling:** Tailwind CSS v4
- **Icons:** Lucide React

## Getting Started

### 1. Environment Configuration

Copy the example environment file:

```bash
cp .env.local.example .env.local
```

Default backend URL points to `http://127.0.0.1:8000`.

### 2. Install Dependencies

```bash
npm install
```

### 3. Run Development Server

```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

### 4. Build and Lint

```bash
# Type check and build production bundle
npm run build

# Run ESLint
npm run lint

# Start production server
npm run start
```

## Backend API Proxy

API requests to `/api/backend/:path*` are proxied directly to the FastAPI backend configured in `process.env.BACKEND_API_URL` (default: `http://127.0.0.1:8000`).
