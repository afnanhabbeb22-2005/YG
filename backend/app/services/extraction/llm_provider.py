"""Local-only Ollama adapter; it never downloads models or calls remote APIs."""
import json
import os
import ipaddress
import threading
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

_slots = max(1, min(int(os.getenv("EXTRACTION_LLM_CONCURRENCY", "1")), 2))
_inference_slots = threading.BoundedSemaphore(_slots)


class OllamaProvider:
    def __init__(self, model: str | None = None, base_url: str | None = None, timeout: int = 180):
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3-vl:2b-instruct")
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        parsed = urlsplit(self.base_url)
        host = parsed.hostname or ""
        try:
            local_host = host.lower() == "localhost" or ipaddress.ip_address(host).is_loopback
        except ValueError:
            local_host = False
        if parsed.scheme not in {"http", "https"} or not local_host or parsed.username or parsed.password:
            raise ValueError("Ollama endpoint must be an unauthenticated loopback URL; external inference is disabled")
        self.timeout = timeout

    def generate_json(self, system: str, prompt: str) -> dict:
        payload = json.dumps({"model": self.model, "stream": False, "format": "json",
                              "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 2048},
                              "messages": [{"role": "system", "content": system},
                                           {"role": "user", "content": prompt}]}).encode()
        req = Request(self.base_url + "/api/chat", data=payload,
                      headers={"Content-Type": "application/json"}, method="POST")
        if not _inference_slots.acquire(timeout=self.timeout):
            raise TimeoutError("Local model inference capacity was not available before timeout")
        try:
            with urlopen(req, timeout=self.timeout) as response:
                outer = json.load(response)
        finally:
            _inference_slots.release()
        value = json.loads(outer["message"]["content"])
        if not isinstance(value, dict):
            raise ValueError("Ollama response must be a JSON object")
        return value


class UnavailableProvider:
    """Injectable test provider which reports a clean unavailable error."""
    def generate_json(self, system: str, prompt: str) -> dict:
        raise ConnectionError("Local extraction model is unavailable")
