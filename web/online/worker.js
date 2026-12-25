// Runs the board's Python for the online sample page, away from the page itself so that the page
// never freezes while Python works.

const python = new URL(self.location).searchParams.get("python");
const failed = (error) => self.postMessage({ failed: String(error) });

// Pyodide does not report its progress, so this counts everything it fetches.
const plainFetch = self.fetch;
let loaded = 0;
self.fetch = async (...request) => {
  const answer = await plainFetch(...request);
  if (!answer.ok) throw new Error(`${answer.url} answered ${answer.status}`);
  const count = new TransformStream({
    transform(chunk, out) {
      loaded += chunk.length;
      self.postMessage({ loaded });
      out.enqueue(chunk);
    },
  });
  return new Response(answer.body.pipeThrough(count), { headers: answer.headers });
};

// When this fails, whether from a lost connection or an old browser, Pyodide only logs it and then
// waits forever.
const streamed = WebAssembly.instantiateStreaming;
WebAssembly.instantiateStreaming = async (...request) => {
  try {
    return await streamed.apply(WebAssembly, request);
  } catch (error) {
    failed(error);
    throw error;
  }
};

async function start() {
  const { loadPyodide } = await import(`./${python}/pyodide.mjs`);
  const [runtime, board] = await Promise.all([
    loadPyodide(),
    self.fetch("board.zip").then((answer) => answer.arrayBuffer()),
  ]);
  runtime.unpackArchive(board, "zip");
  return runtime.pyimport("bridge").answer;
}

start().then((answer) => {
  self.onmessage = ({ data, ports: [port] }) => {
    try {
      port.postMessage({ text: answer(data) });
    } catch (error) {
      port.postMessage({ error: String(error) });
    }
  };
  // The page asks nothing before this, because a question sent earlier could be lost.
  self.postMessage({ ready: true });
}, failed);
