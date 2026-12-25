"use strict";

// Everything about the board that depends on where its Python runs. The online sample page
// replaces this file with web/online/host.js.
const host = {
  /** The board, or null when nothing changed since that version. */
  async read(version) {
    const answer = await fetch(`api/board?version=${encodeURIComponent(version)}`, { cache: "no-store" });
    return answer.status === 204 ? null : { status: answer.status, body: await answer.json() };
  },
  async act(request) {
    const answer = await fetch("api/board", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
    return { status: answer.status, body: await answer.json() };
  },
  ownPlayers: () => "Add your own players to use this for a real draft.",
  stopped: (restart) => `The board has stopped. Your draft is saved. To go on, run: ${restart || "the same command as before"}`,
};
