"""Optional loopback model endpoint for the local demo."""
import argparse
from pathlib import Path
from threading import Lock

from flask import Flask, request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path, help="Path to the Qwen2.5 Instruct GGUF file")
    parser.add_argument("--port", type=int, default=8068)
    args = parser.parse_args()

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(4)
    weights = args.weights.resolve(strict=True)
    params = {"gguf_file": weights.name, "local_files_only": True}
    tokenizer = AutoTokenizer.from_pretrained(weights.parent, **params)
    model = AutoModelForCausalLM.from_pretrained(weights.parent, **params).eval()
    lock = Lock()
    server = Flask(__name__)
    server.config["MAX_CONTENT_LENGTH"] = 128 * 1024

    @server.post("/v1/chat/completions")
    def chat():
        data = request.get_json()
        messages = data["messages"]
        limit = min(max(int(data.get("max_tokens", 900)), 1), 900)
        tokens = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                               return_tensors="pt", return_dict=True)
        if tokens["input_ids"].shape[-1] > 8192:
            return {"error": "Context is too long for the local demo."}, 400
        with lock, torch.inference_mode():
            reply = model.generate(**tokens, do_sample=False, max_new_tokens=limit)
        content = tokenizer.decode(reply[0, tokens["input_ids"].shape[-1]:], skip_special_tokens=True)
        # Small local models occasionally enclose the requested JSON in a Markdown fence.
        content = content.strip()
        if content.startswith("```") and content.endswith("```"):
            content = content.split("\n", 1)[-1][:-3].strip()
        return {"choices": [{"message": {"content": content}}]}

    server.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()
