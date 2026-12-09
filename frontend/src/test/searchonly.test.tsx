import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { LiveContext } from "../live";
import { Dashboard } from "../pages/Dashboard";
import type { Status } from "../types";

const status = (search_only: boolean): Status => ({
  jobs: [],
  queued: [],
  waiting_for_you: [],
  demo: false,
  search_only,
  costs: { total_usd: 0, today_usd: 0, limit_per_run_usd: 2 },
});

const run = {
  id: 3,
  status: "waiting_for_final_review",
  title: "Backend Engineer · Acme",
  verdict: null,
  score: null,
  error: null,
  cost_usd: 0.4,
  pipeline: [],
  updated_at: "2026-11-03T10:00:00",
};

function show(searchOnly: boolean, runs: unknown[]) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const body = url.startsWith("/api/runs/requirements") ? [] : url.startsWith("/api/runs") ? runs : [];
      return new Response(JSON.stringify(body), { status: 200 });
    }),
  );
  render(
    <LiveContext.Provider value={{ status: status(searchOnly), connected: true, version: () => 0 }}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/search" element={<p>the search page</p>} />
        </Routes>
      </MemoryRouter>
    </LiveContext.Provider>,
  );
}

describe("job-search-only mode on the dashboard", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("goes straight to the search when there are no applications", async () => {
    show(true, []);
    expect(await screen.findByText("the search page")).toBeInTheDocument();
  });

  it("keeps earlier applications readable but offers no new one", async () => {
    show(true, [run]);
    expect(await screen.findByText("Backend Engineer · Acme")).toBeInTheDocument();
    expect(screen.getByText("Job search only")).toBeInTheDocument();
    expect(screen.queryByText("New application")).not.toBeInTheDocument();
  });

  it("offers a new application in the normal mode", async () => {
    show(false, []);
    expect(await screen.findByText(/No applications yet/)).toBeInTheDocument();
    expect(screen.getByText("New application")).toBeInTheDocument();
  });
});
