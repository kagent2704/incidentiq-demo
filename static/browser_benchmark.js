import { rankInBrowser } from "./browser_model.js";

const cases = JSON.parse(document.querySelector("#cases").textContent);
const button = document.querySelector("#run");
const status = document.querySelector("#status");
const table = document.querySelector("#results");
const summarize = rows => `${rows.filter(row => row.pass).length}/${rows.length} cases, ${rows.reduce((n, row) => n + row.hits, 0)}/${rows.reduce((n, row) => n + row.total, 0)} citations`;
function score(result, test) {
  const matches = ([ticket, title, evidence]) => result.cards.some(card =>
    card.title.toLowerCase().includes(title.toLowerCase()) &&
    card.sources.some(source => source.ticket === ticket && source.text.toLowerCase().includes(evidence.toLowerCase()))
  );
  const total = test.expected.length;
  const hits = test.expected.filter(matches).length;
  const pass = test.abstain ? !result.cards.length && result.message.includes(test.abstain) : hits === total;
  return { pass, hits, total };
}
button.addEventListener("click", async () => {
  button.disabled = true;
  table.replaceChildren();
  const baseline = [], browser = [];
  let inferred = 0;
  try {
    for (const [index, test] of cases.entries()) {
      const reference = score(test.baseline, test);
      baseline.push(reference);
      let result = test.baseline, mode = "Abstained";
      if (test.baseline.model_prompt) {
        try {
          const ranking = await rankInBrowser(test.baseline.model_prompt, progress => {
            status.textContent = `${index + 1}/${cases.length} · ${progress}`;
          });
          const response = await fetch(location.pathname, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ case: test.id, ranking }),
          });
          if (!response.ok) throw new Error("Evidence validation failed");
          result = await response.json();
          if (result.mode !== "Browser model prioritization") throw new Error("No valid candidate chosen");
          inferred++;
          mode = "Qwen2.5";
        } catch (error) {
          mode = `Fallback · ${error instanceof Error ? error.message : String(error)}`;
        }
      }
      const measured = score(result, test);
      browser.push(measured);
      const row = table.insertRow();
      for (const value of [test.question, reference.pass ? "Pass" : "Miss", measured.pass ? "Pass" : "Miss", mode]) {
        row.insertCell().textContent = value;
      }
    }
    status.textContent = `Complete · Current ranker: ${summarize(baseline)} · Browser: ${summarize(browser)} · Qwen used for ${inferred}/${cases.filter(item => item.baseline.model_prompt).length} inference cases.`;
  } finally {
    button.disabled = false;
  }
});
