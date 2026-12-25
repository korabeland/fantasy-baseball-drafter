"use strict";

// The online sample page's version of web/static/host.js. Python runs in a worker in the reader's
// own browser, and this browser's storage holds the saved draft.
const host = (() => {
  const PROJECT = "https://github.com/korabeland/fantasy-baseball-drafter";
  // Every page on the same github.io address shares one storage, so the name says whose draft it is.
  const SAVED = "fantasy-baseball-drafter/sample-draft";
  const { python, bytes, megabytes } = document.currentScript.dataset;

  // Some browsers and settings block storage. The draft then lasts as long as the page is open.
  let storing = true;
  let unstored = null;
  let shown = null;

  function saved() {
    if (storing) {
      try {
        return localStorage.getItem(SAVED);
      } catch {
        storing = false;
      }
    }
    return unstored;
  }

  function save(text) {
    unstored = text;
    try {
      localStorage.setItem(SAVED, text);
    } catch {
      storing = false;
    }
  }

  const loading = document.createElement("section");
  loading.className = "card start";
  loading.innerHTML = `
    <header><h1>Loading the sample draft</h1></header>
    <section>
      <p>Try the draft board on an invented league. None of its players are real.</p>
      <div class="progress" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax="100"><span></span></div>
      <p id="loading-step">Downloading</p>
      <p class="muted">The first visit downloads about ${megabytes} MB. The board then runs in this browser, with no account.</p>
    </section>`;
  document.querySelector("main").prepend(loading);

  const about = document.createElement("footer");
  about.className = "foot";
  about.innerHTML = `<p>Your draft stays in this browser. This page has no account and no tracking. <a href="licenses.html">Licenses</a></p>`;

  function progress(loaded) {
    const percent = Math.min(100, Math.round((100 * loaded) / bytes));
    const bar = loading.querySelector(".progress");
    bar.setAttribute("aria-valuenow", percent);
    bar.firstElementChild.style.width = `${percent}%`;
    document.getElementById("loading-step").textContent = percent < 100 ? `Downloading, ${percent}%` : "Starting the board";
  }

  function failed(why) {
    console.error(why);
    worker.terminate();
    loading.setAttribute("role", "alert");
    loading.innerHTML = `
      <header><h1>The board did not load</h1></header>
      <section>
        <p>Check your internet connection, then try again. If this keeps happening, your browser may be too old for this page.
          You can also <a href="${PROJECT}">run the board on your own computer</a>.</p>
        <div><button type="button" class="btn">Try again</button></div>
      </section>`;
    loading.querySelector("button").addEventListener("click", () => location.reload());
  }

  const worker = new Worker(`worker.js?python=${python}`, { type: "module" });
  // When loading fails this never settles: the card above has taken over, and only a reload helps.
  const ready = new Promise((resolve) => {
    worker.onmessage = ({ data }) => {
      if (data.loaded) progress(data.loaded);
      if (data.failed) failed(data.failed);
      if (data.ready) {
        loading.remove();
        document.body.append(about);
        resolve();
      }
    };
    worker.onerror = (error) => failed(error.message);
  });

  async function ask(question) {
    await ready;
    const answer = await new Promise((resolve) => {
      const { port1, port2 } = new MessageChannel();
      port1.onmessage = ({ data }) => {
        port1.close();
        resolve(data);
      };
      worker.postMessage(JSON.stringify({ ...question, saved: saved() }), [port2]);
    });
    if (answer.error) throw new Error(answer.error);
    const { status, body, saved: now } = JSON.parse(answer.text);
    shown = now;
    return { status, body };
  }

  return {
    /** The board, or null when nothing changed since the last answer. Another tab may have changed it. */
    async read(version) {
      return version && saved() === shown ? null : ask({});
    },
    async act(request) {
      const answer = await ask({ request });
      if (answer.status === 200) save(shown);
      return answer;
    },
    ownPlayers: () => html`<a id="own-players" href="${PROJECT}">Get the board</a> to draft with your own players.${
      !storing && " This browser is not saving, so reloading the page starts the draft again."}`,
    stopped: () => (storing
      ? "The board has stopped. Your draft is saved in this browser. Reload the page to go on."
      : "The board has stopped. Reload the page to start again."),
  };
})();
