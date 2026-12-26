import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { explore, parseBlock, type ExplorationEvent } from "../src/api/client";
import { App } from "../src/app/App";
import { arrange } from "../src/features/cluster-map/layout";
import { EXAMPLES } from "../src/features/interest-input/suggestions";
import { fakeApi, RUN, sse, stream } from "./fake-api";

async function run(text: string) {
  const seen: ExplorationEvent[] = [];
  vi.stubGlobal("fetch", vi.fn(async () => stream(text)));
  await explore("reefs", (e) => seen.push(e), new AbortController().signal);
  return seen;
}

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the stream", () => {
  it("is read in order, whatever the size of the pieces", async () => {
    const names = (await run(RUN)).map((e) => e.name);
    expect(names).toEqual(["status", "papers", "clusters", "gap", "done"]);
    expect(parseBlock(": keep-alive")).toBeNull();
  });

  it("ends with an error when it stops early", async () => {
    const seen = await run(sse("status", { step: "retrieving" }));
    expect(seen.at(-1)).toMatchObject({ name: "error", data: { title: "The connection closed early" } });
  });

  it("says how to start the API when it is not there", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 502 })));
    const seen: ExplorationEvent[] = [];
    await explore("reefs", (e) => seen.push(e), new AbortController().signal);
    expect(seen).toMatchObject([{ name: "error", data: { title: "The API is not responding" } }]);
  });
});

const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const find = (name: string) => screen.findByRole("button", { name });
const search = (text: string) => {
  fireEvent.change(screen.getByLabelText("Your interests"), { target: { value: text } });
  click("Explore");
};
/** Make a map and shortlist its gap. */
async function shortlisted() {
  search("reefs");
  await waitFor(() => expect(screen.getByRole("button", { name: "+ Add to candidates" })).toHaveProperty("disabled", false));
  click("+ Add to candidates");
  await screen.findByText("My topic candidates (1)");
}

describe("sign-in", () => {
  it("says so when the session has ended", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ type: "opaqueredirect", status: 0, ok: false, body: null }) as unknown as Response));
    const seen: ExplorationEvent[] = [];
    await explore("reefs", (e) => seen.push(e), new AbortController().signal);
    expect(seen).toMatchObject([{ name: "error", data: { title: "You are signed out" } }]);
  });

  it("shows who is signed in, and forgets them on signing out", async () => {
    const server = fakeApi();
    server.name = "ann@example.com";
    render(<App />);
    expect(await screen.findByText("ann@example.com")).toBeTruthy();
    localStorage.setItem("lotl.interests", '"reefs"');
    const link = screen.getByRole("link", { name: "Sign out" });
    expect(link.getAttribute("href")).toBe("/.auth/logout?post_logout_redirect_uri=/signed-out.html");
    link.addEventListener("click", (e) => e.preventDefault()); // jsdom cannot leave the page
    fireEvent.click(link);
    expect(localStorage.getItem("lotl.interests")).toBeNull();
  });
});

describe("a database that fails", () => {
  it("is said on screen, and can be tried again", async () => {
    const server = fakeApi();
    server.down = "The database could not be opened.";
    render(<App />);
    expect((await screen.findByRole("alert")).textContent).toContain("The database could not be opened.");
    server.down = "";
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });
});

describe("places", () => {
  it("tells someone without a place, and offers another account", async () => {
    const server = fakeApi();
    server.name = "dee@example.com";
    server.hasPlace = false;
    render(<App />);
    expect(await screen.findByText("No place is free")).toBeTruthy();
    expect(screen.queryByLabelText("Your interests")).toBeNull();
    expect(screen.getByRole("link", { name: "Use another account" }).getAttribute("href")).toContain("/.auth/logout");
  });

  it("lets the owner remove someone and let them back in", async () => {
    const server = fakeApi();
    server.name = "ann@example.com";
    server.people = [{ id: "u2", name: "ben@example.com", allowed: true }];
    render(<App />);
    await screen.findByText("People (2 of 3)");
    const more = screen.getByRole("button", { name: "More" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(more);
    expect(more.getAttribute("aria-expanded")).toBe("true");
    click("Remove ben@example.com");
    await screen.findByText("People (1 of 3)");
    click("Let back in ben@example.com");
    expect(await screen.findByText("People (2 of 3)")).toBeTruthy();
  });
});

describe("the screen", () => {
  it("brings the map and shortlist back after a refresh", async () => {
    fakeApi();
    const first = render(<App />);
    await shortlisted();
    first.unmount();
    render(<App />);
    expect(await screen.findByText("My topic candidates (1)")).toBeTruthy();
    expect(screen.getByText("The hub")).toBeTruthy();
    click("Remove Open question");
    expect(await find("+ Add to candidates")).toBeTruthy();
  });

  it("shows the problem the API reports", async () => {
    fakeApi({ run: () => sse("error", { title: "Daily limit reached", status: 429, detail: "Try tomorrow." }) });
    render(<App />);
    search("reefs");
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Try tomorrow."));
  });

  it("adds seed chips to the input once", () => {
    fakeApi();
    render(<App />);
    const offered = within(screen.getByRole("group", { name: /suggestions/ })).getAllByRole("button");
    const names = offered.map((button) => button.textContent!.replace("+ ", ""));
    expect(new Set(names).size).toBe(4);
    for (const name of names) expect(EXAMPLES).toContain(name);
    fireEvent.click(offered[0]);
    fireEvent.click(offered[0]);
    expect((screen.getByLabelText("Your interests") as HTMLInputElement).value).toBe(names[0]);
  });
});

describe("saving", () => {
  it("brings a saved exploration back after starting a new one", async () => {
    fakeApi();
    render(<App />);
    await shortlisted();
    click("Save exploration");
    await find("Saved topics (1)");
    click("+ New exploration"); // saved, so nothing to ask
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByText("My topic candidates (0)")).toBeTruthy();

    click("Saved topics (1)");
    click("Open exploration");
    expect(screen.getByText("My topic candidates (1)")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Added" })).toBeTruthy();
    expect((screen.getByLabelText("Exploration title") as HTMLInputElement).value).toBe("The hub");
    expect((screen.getByLabelText("Your interests") as HTMLInputElement).value).toBe("reefs");
  });

  it("adds a version for the same interests, and a new exploration for others", async () => {
    const server = fakeApi();
    render(<App />);
    await shortlisted();
    click("Save exploration");
    await find("Saved ✓");
    click("Generate new sparks");
    await waitFor(() => expect(server.posts.at(-1)).toBe("/v1/explorations/e1/regenerate"));
    await find("Generate new sparks");
    search("something else");
    await find("Save exploration");
    expect(server.posts.at(-1)).toBe("/v1/explorations");
    expect(server.items.get("e1")?.candidates).toHaveLength(1);
  });

  it("asks before an unsaved shortlist is left behind", async () => {
    fakeApi();
    render(<App />);
    await shortlisted();
    click("+ New exploration");
    click("Cancel");
    expect(screen.getByText("My topic candidates (1)")).toBeTruthy();
    click("+ New exploration");
    click("Save and continue");
    expect(await find("Saved topics (1)")).toBeTruthy();
    expect(await screen.findByText("My topic candidates (0)")).toBeTruthy();
  });

  it("filters and deletes saved topics", async () => {
    fakeApi();
    render(<App />);
    await shortlisted();
    click("Save exploration");
    fireEvent.click(await find("Saved topics (1)"));
    fireEvent.change(screen.getByLabelText("Filter saved topics"), { target: { value: "zebra" } });
    expect(screen.getByText("No saved topic matches this filter.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter saved topics"), { target: { value: "ecology" } });
    click("Delete topic Open question");
    await find("Saved topics (0)");
    fireEvent.change(screen.getByLabelText("Filter saved topics"), { target: { value: "" } });
    click("Delete The hub");
    click("Delete for good");
    expect(await screen.findByText(/Nothing saved yet/)).toBeTruthy();
  });

  it("does not claim a save the server refused", async () => {
    const server = fakeApi();
    render(<App />);
    await shortlisted();
    server.failSave = true;
    click("Save exploration");
    expect(await screen.findByText(/Could not save: No room/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Save exploration" })).toBeTruthy();
  });
});

describe("the map layout", () => {
  it("stacks cards by their height so they never overlap", () => {
    const { cards, height } = arrange(["a", "b", "c", "d"], { a: 500, b: 100, c: 200, d: 200 }, 90);
    expect(cards[2].position.y).toBeGreaterThan(500);
    expect(cards[3].position.y).toBeGreaterThan(100);
    expect(height).toBeGreaterThanOrEqual(cards[2].position.y + 200);
  });
});

describe("the admin page", () => {
  const openAdmin = async (server: ReturnType<typeof fakeApi>) => {
    server.admin = true;
    render(<App />);
    fireEvent.click(await find("Admin"));
    await screen.findByLabelText("Model name");
  };
  const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  it("is offered to the owner only", async () => {
    fakeApi();
    render(<App />);
    await screen.findByRole("status");
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/v1/me", expect.anything()));
    expect(screen.queryByRole("button", { name: "Admin" })).toBeNull();
  });

  it("offers Google and Microsoft to someone who is not signed in", async () => {
    const server = fakeApi();
    server.signedOut = true;
    render(<App />);
    const google = await screen.findByRole("link", { name: "Continue with Google" });
    expect(google.getAttribute("href")).toBe("/.auth/login/google?post_login_redirect_uri=/");
    expect(screen.getByRole("link", { name: "Continue with Microsoft" }).getAttribute("href")).toContain("/.auth/login/aad");
    expect(screen.queryByLabelText("Your interests")).toBeNull();
    expect(screen.getByRole("link", { name: "Privacy notice" }).getAttribute("href")).toBe("/privacy.html");
    expect(screen.getByRole("link", { name: "How it works" }).getAttribute("href")).toBe("/how-it-works.html");
  });

  it("pauses and resumes the alerts at once", async () => {
    const server = fakeApi();
    await openAdmin(server);
    const toggle = screen.getByRole("switch", { name: "Pause email alerts" });
    await screen.findByText("Alerts are on.");
    fireEvent.click(toggle);
    await screen.findByText(/Alerts are paused/);
    expect(server.alerts.paused).toBe(true);
    expect(server.changes).toEqual([]); // not part of the settings
    fireEvent.click(toggle);
    await screen.findByText("Alerts are on.");
    expect(server.alerts.paused).toBe(false);
  });

  it("cannot pause alerts that do not exist", async () => {
    const server = fakeApi();
    server.alerts = { available: false, paused: false };
    await openAdmin(server);
    await screen.findByText(/Alerts run on Azure only/);
    expect(screen.getByRole("switch")).toHaveProperty("disabled", true);
  });

  it("sends only what was changed, and empties the key afterwards", async () => {
    const server = fakeApi();
    await openAdmin(server);
    expect(screen.getByRole("button", { name: "Save changes" })).toHaveProperty("disabled", true);
    type("Model name", "another-model");
    type("Places", "5");
    type("Model API key", "sk-new");
    click("Save changes");
    await screen.findByText("Saved. The next map uses these settings.");
    expect(server.changes).toEqual([{ values: { llm_model: "another-model", max_users: 5 }, keys: { llm_api_key: "sk-new" } }]);
    expect(screen.getByLabelText("Model API key")).toHaveProperty("value", "");
    click("Use the default for Model name");
    await screen.findByText("Back to the default.");
    expect(server.changes[1]).toEqual({ reset: ["llm_model"] });
  });

  it("keeps what was typed when a change is refused", async () => {
    const server = fakeApi();
    await openAdmin(server);
    server.refuse = "A new model address needs the key for it. Enter both together.";
    type("Model address", "https://other.example/v1");
    click("Save changes");
    await screen.findByRole("alert");
    expect(screen.getByLabelText("Model address")).toHaveProperty("value", "https://other.example/v1");
  });

  it("does not send a number that is missing", async () => {
    const server = fakeApi();
    await openAdmin(server);
    type("Places", "");
    click("Save changes");
    await screen.findByText("A number is missing. Fill it in, or use the default.");
    expect(server.changes).toEqual([]);
  });
});
