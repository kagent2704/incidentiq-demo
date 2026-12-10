const runtime = "https://cdn.jsdelivr.net/npm/@wllama/wllama@4.0.0/esm";
const modelUrl = "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf";
let loading;

async function load(progress) {
  if (!loading) {
    loading = (async () => {
      progress("Loading the browser inference engine…");
      const { Wllama } = await import(runtime + "/index.js");
      const model = new Wllama({ default: runtime + "/wasm/wllama.wasm" });
      await model.loadModelFromUrl(modelUrl, {
        n_ctx: 4096,
        n_threads: crossOriginIsolated ? Math.min(navigator.hardwareConcurrency || 2, 4) : 1,
        n_gpu_layers: 0,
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

export async function rankInBrowser(prompt, progress = () => {}) {
  const model = await load(progress);
  progress("Qwen2.5 is ranking the evidence on this device…");
  const ids = prompt.input.evidence.map(card => card.id);
  const signal = AbortSignal.timeout(120000);
  const timeout = new Promise((_, reject) => {
    signal.addEventListener("abort", () => reject(new Error("Browser inference timed out")), { once: true });
  });
  const response = await Promise.race([
    model.createChatCompletion({
      messages: [
        { role: "system", content: prompt.system },
        { role: "user", content: JSON.stringify(prompt.input) },
      ],
      max_tokens: 96,
      temperature: 0,
      abortSignal: signal,
      response_format: { type: "json_schema", json_schema: {
        name: "evidence_ranking", strict: true,
        schema: {
          type: "object", required: ["ids"], additionalProperties: false,
          properties: { ids: { type: "array", minItems: 1, maxItems: 6, items: { type: "integer", enum: ids } } },
        },
      } },
    }),
    timeout,
  ]);
  const ranking = JSON.parse(response.choices[0].message.content);
  if (!Array.isArray(ranking.ids)) throw new Error("The model returned no evidence IDs.");
  return { ids: ranking.ids };
}
