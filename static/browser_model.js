const library = "https://cdn.jsdelivr.net/npm/@wllama/wllama@2.4.0/esm";
const modelUrl = "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf";
let loading;

async function load(progress) {
  if (!loading) {
    loading = (async () => {
      progress("Loading the browser inference engine…");
      const { Wllama } = await import(library + "/index.js");
      const model = new Wllama({
        "single-thread/wllama.wasm": library + "/single-thread/wllama.wasm",
        "multi-thread/wllama.wasm": library + "/multi-thread/wllama.wasm",
      });
      await model.loadModelFromUrl(modelUrl, {
        n_ctx: 4096,
        n_threads: 1,
        progressCallback: ({ loaded, total }) => {
          if (total > 0) progress(`Downloading Qwen2.5 · ${Math.round(loaded / total * 100)}%`);
        },
      });
      return model;
    })().catch(error => {
      loading = undefined;
      throw error;
    });
  }
  return loading;
}

export async function rankInBrowser(prompt, progress) {
  const model = await load(progress);
  progress("Qwen2.5 is ranking the supplied evidence on this device…");
  const ids = prompt.input.evidence.map(card => JSON.stringify(String(card.id))).join(" | ");
  const grammar = String.raw`root ::= ws "{" ws "\"ids\"" ws ":" ws "[" ws id (ws "," ws id){0,5} ws "]" ws "}"
id ::= ${ids}
ws ::= [ \t\r\n]*`;
  const input = {...prompt.input, evidence: prompt.input.evidence.map(card => ({
    id: card.id, title: card.title, evidence: card.evidence[0]?.slice(0, 120) || "",
  }))};
  const answer = await model.createChatCompletion([
    { role: "system", content: prompt.system },
    { role: "user", content: JSON.stringify(input) },
  ], { nPredict: 48, abortSignal: AbortSignal.timeout(120000), sampling: { temp: 0, grammar } });
  const json = answer.trim().match(/\{[^{}]*\}/s);
  const ranking = json && JSON.parse(json[0]);
  if (!Array.isArray(ranking?.ids)) throw new Error("No evidence IDs in model output");
  return { ids: ranking.ids.slice(0, 6) };
}
