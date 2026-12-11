"""Pinned offline MLX inference. The collector supplies messages, never hidden cases."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import time


def hash_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class LocalMLXBackend:
    def __init__(self, root):
        self.root = Path(root).resolve()
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        self.identity = json.loads((self.root / "runtime/model_identity.json").read_text(encoding="utf-8"))
        self.model_path = self.root / self.identity["model_directory"]
        for name, digest in self.identity["files_sha256"].items():
            if hash_file(self.model_path / name) != digest:
                raise ValueError(f"Pinned checkpoint changed: {name}")
        config = json.loads((self.model_path / "config.json").read_text(encoding="utf-8"))
        self.context_capacity = int(config["max_position_embeddings"])
        started = time.monotonic()
        import mlx.core as mx
        from mlx_lm import load
        self.mx = mx
        self.model, self.tokenizer = load(str(self.model_path))
        mx.eval(self.model.parameters())
        self.loading_seconds = time.monotonic() - started
        self.calls = 0

    def encode(self, messages):
        rendered = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        token_ids = self.tokenizer.encode(rendered, add_special_tokens=False)
        return rendered, token_ids

    def token_counter(self, messages):
        return len(self.encode(messages)[1])

    def transport(self, permit, messages):
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler
        settings = permit.get("settings", permit)
        if permit.get("model_id", self.identity["model_id"]) != self.identity["model_id"]:
            raise ValueError("Collector requested another model")
        if permit.get("model_revision", self.identity["model_revision"]) != self.identity["model_revision"]:
            raise ValueError("Collector revision differs from pinned local weights")
        if permit.get("model_file_sha256") != self.identity["files_sha256"]["model.safetensors"]:
            raise ValueError("Collector weight checksum differs from the verified checkpoint")
        if permit.get("tokenizer_sha256") != self.identity["files_sha256"]["tokenizer.json"]:
            raise ValueError("Collector tokenizer checksum differs from the verified checkpoint")
        template_hash = hashlib.sha256(self.tokenizer.chat_template.encode("utf-8")).hexdigest()
        if permit.get("chat_template_sha256") != template_hash:
            raise ValueError("Collector chat template differs from the actual model tokenizer")
        temperature = settings.get("temperature", 0)
        if float(temperature) != 0:
            raise ValueError("This study's local backend is registered for greedy decoding")
        max_tokens = int(settings.get("max_new_tokens", settings.get("max_tokens", 512)))
        context_limit = int(settings.get("context_window_tokens", settings.get("context_limit_tokens", 32768)))
        timeout = float(settings.get("generation_timeout_seconds", settings.get("timeout_seconds", 180)))
        rendered, prompt_ids = self.encode(messages)
        if not 1 <= max_tokens <= 4096:
            raise ValueError("Invalid registered output-token budget")
        if context_limit > self.context_capacity or len(prompt_ids) + max_tokens > context_limit:
            raise ValueError(f"Context capacity exceeded: {len(prompt_ids)} + {max_tokens} > {min(context_limit, self.context_capacity)}")
        self.mx.random.seed(int(settings.get("seed", 20261211)))
        self.mx.reset_peak_memory()
        started = time.monotonic()
        output_ids = []
        final = None
        timed_out = False
        def deadline(*_):
            raise TimeoutError("Registered local generation deadline reached")
        previous_handler = signal.signal(signal.SIGALRM, deadline)
        generator = stream_generate(self.model, self.tokenizer, prompt_ids,
                                    sampler=make_sampler(temp=0), max_tokens=max_tokens,
                                    prefill_step_size=2048)
        try:
            signal.setitimer(signal.ITIMER_REAL, timeout)
            for event in generator:
                final = event
                if event.finish_reason != "stop": output_ids.append(int(event.token))
                if time.monotonic() - started > timeout:
                    raise TimeoutError(f"Local generation exceeded {timeout:g} seconds after {len(output_ids)} content tokens")
        except TimeoutError:
            timed_out = True
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)
            generator.close()
        if final is None and not timed_out: raise RuntimeError("Model produced no generation event")
        text = self.tokenizer.decode(output_ids, skip_special_tokens=False, clean_up_tokenization_spaces=False)
        self.calls += 1
        result = {
            "id": f"local-qwen-{self.calls}", "object": "chat.completion", "model": self.identity["model_id"],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                         "finish_reason": "timeout" if timed_out else final.finish_reason}],
            "usage": {"prompt_tokens": len(prompt_ids), "completion_tokens": int(final.generation_tokens) if final else 0,
                      "total_tokens": len(prompt_ids) + (int(final.generation_tokens) if final else 0)},
            "local_execution": {"channel": "offline MLX on Apple silicon", "revision": self.identity["model_revision"],
                                "response_token_ids": output_ids,
                                "chat_template_input_sha256": hashlib.sha256(rendered.encode("utf-8")).hexdigest(),
                                "prompt_tokens_verified": len(prompt_ids), "context_limit_tokens": context_limit,
                                "elapsed_seconds": time.monotonic() - started, "prompt_tps": float(final.prompt_tps) if final else None,
                                "generation_tps": float(final.generation_tps) if final else None,
                                "peak_memory_gb": float(self.mx.get_peak_memory()) / 1e9,
                                "timed_out": timed_out, "partial_output_retained": timed_out,
                                "fresh_attention_cache_per_generation": True,
                                "completed_at_utc": datetime.now(timezone.utc).isoformat()}}
        self.mx.clear_cache()
        return result
