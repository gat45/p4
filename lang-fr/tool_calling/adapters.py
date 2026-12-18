"""Adaptateurs de modele pour tool_calling : endpoint OpenAI-compatible et
LLM local transformers (CPU). Aucun acces reseau implicite sauf HTTP explicite
vers l'URL fournie. Les reponses du modele restent des donnees non fiables.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class AdapterError(RuntimeError):
    pass


def _post_json(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    data = json.dumps(payload, allow_nan=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        raise AdapterError(f"HTTP {exc.code} from model endpoint") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AdapterError(f"model endpoint unreachable: {type(exc).__name__}") from None
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AdapterError("invalid JSON from model endpoint") from None
    if not isinstance(obj, dict):
        raise AdapterError("invalid response object")
    return obj


def openai_compatible(
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float = 60.0,
):
    """Retourne un callable `model(messages, tools, parallel_tool_calls)`."""
    base = (base_url or os.environ.get("ORBE_LLM_BASE_URL") or "http://127.0.0.1:11434/v1").rstrip("/")
    key = api_key if api_key is not None else (os.environ.get("ORBE_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or "")
    name = model or os.environ.get("ORBE_LLM_MODEL")
    if not name:
        raise AdapterError("model name required (ORBE_LLM_MODEL)")
    if not base.startswith(("http://", "https://")):
        raise AdapterError("base_url must be http(s)")
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    if not 1.0 <= timeout <= 300.0:
        raise AdapterError("invalid timeout")

    def call(messages: list[dict], tools: list[dict] | tuple = (), parallel_tool_calls: bool = False) -> dict:
        if not isinstance(messages, list) or not messages:
            raise AdapterError("messages required")
        body = {"model": name, "messages": messages, "temperature": 0, "stream": False}
        if tools:
            body["tools"] = list(tools)
            body["parallel_tool_calls"] = bool(parallel_tool_calls)
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        obj = _post_json(url, body, headers, timeout)
        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise AdapterError("missing choices")
        msg = choices[0].get("message")
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            raise AdapterError("missing assistant message")
        content = msg.get("content")
        tool_calls = msg.get("tool_calls")
        if content is not None and not isinstance(content, str):
            raise AdapterError("invalid content")
        if tool_calls:
            if not isinstance(tool_calls, list):
                raise AdapterError("invalid tool_calls")
            clean = []
            for tc in tool_calls:
                if not isinstance(tc, dict):
                    raise AdapterError("invalid tool call")
                fn = tc.get("function")
                if not isinstance(fn, dict):
                    raise AdapterError("invalid tool call function")
                args = fn.get("arguments")
                if isinstance(args, dict):
                    args = json.dumps(args, ensure_ascii=False, allow_nan=False)
                if not isinstance(args, str):
                    raise AdapterError("invalid tool arguments")
                clean.append({
                    "id": tc.get("id"),
                    "type": tc.get("type", "function"),
                    "function": {"name": fn.get("name"), "arguments": args},
                })
            return {"role": "assistant", "content": content, "tool_calls": clean}
        return {"role": "assistant", "content": content if content is not None else ""}

    return call


def parse_tool_payload(text: str):
    """Extrait le premier objet JSON equilibre de la sortie modele.

    Retourne une liste de tool_calls si l'objet est une enveloppe tool_calls,
    sinon None (texte normal).
    """
    if not isinstance(text, str):
        return None
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    end = -1
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end < 0:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    if isinstance(obj, dict) and isinstance(obj.get("tool_calls"), list):
        return obj["tool_calls"]
    return None


TOOL_INSTRUCTIONS = (
    "Tu es ORBE, assistant francophone. Les outils disponibles sont en lecture seule. "
    "Si un outil est necessaire, reponds UNIQUEMENT par un objet JSON strict de la forme "
    '{"tool_calls":[{"id":"call1","type":"function","function":{"name":"NOM","arguments":{...}}}]} '
    "sans texte autour, sans markdown, maximum 4 appels. "
    "Si aucun outil n'est necessaire, reponds en texte francais bref, sans JSON."
)


def parse_native_tool_calls(text: str):
    """Parse les blocs `<tool_call>{...}</tool_call>` (format Qwen/Hermes)."""
    if not isinstance(text, str):
        return None
    import re

    blocks = re.findall(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S)
    if not blocks:
        return None
    calls = []
    for i, block in enumerate(blocks, 1):
        try:
            obj = json.loads(block)
        except json.JSONDecodeError:
            return None
        if not isinstance(obj, dict) or set(obj) != {"name", "arguments"}:
            return None
        if not isinstance(obj["name"], str) or not isinstance(obj["arguments"], dict):
            return None
        calls.append({
            "id": f"call{i}",
            "type": "function",
            "function": {
                "name": obj["name"],
                "arguments": json.dumps(obj["arguments"], ensure_ascii=False, allow_nan=False),
            },
        })
    return calls


def _template_messages(messages: list[dict]) -> list[dict]:
    """Adapte les messages au template chat (arguments tool en objet)."""
    out = []
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            tcs = []
            for tc in m["tool_calls"]:
                fn = tc.get("function", {})
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                if not isinstance(args, dict):
                    args = {}
                tcs.append({"type": "function", "function": {"name": fn.get("name", ""), "arguments": args}})
            out.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": tcs})
        else:
            out.append({"role": m.get("role"), "content": m.get("content", "")})
    return out


class LocalTransformersModel:
    """Modele instruct local (transformers, CPU), template chat si disponible.

    Utilise `apply_chat_template(tools=...)` quand le tokenizer expose un
    template (Qwen, Hermes), sinon un prompt texte strict. Les sorties restent
    des donnees non fiables validees par tool_calling.parallel.
    """

    def __init__(self, model_name: str, max_new_tokens: int = 160, max_input_tokens: int = 1536):
        if not isinstance(model_name, str) or not model_name.strip():
            raise AdapterError("invalid model name")
        if not 1 <= max_new_tokens <= 512:
            raise AdapterError("invalid max_new_tokens")
        self.model_name = model_name.strip()
        self.max_new_tokens = max_new_tokens
        self.max_input_tokens = max_input_tokens
        self._tok = None
        self._model = None

    def _load(self):
        if self._model is None:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            self._tok = AutoTokenizer.from_pretrained(self.model_name)
            self._model = AutoModelForCausalLM.from_pretrained(
                self.model_name, dtype=torch.float32
            )
            self._model.eval()
        return self._tok, self._model

    def _plain_prompt(self, messages: list[dict], tools) -> str:
        lines = ["Systeme: " + TOOL_INSTRUCTIONS]
        if tools:
            lines.append("Outils: " + json.dumps(list(tools), ensure_ascii=False))
        for m in messages:
            role = m.get("role")
            if role == "user":
                lines.append("Utilisateur: " + str(m.get("content", "")))
            elif role == "assistant":
                if m.get("tool_calls"):
                    lines.append("Assistant(outil): " + json.dumps({"tool_calls": m["tool_calls"]}, ensure_ascii=False))
                else:
                    lines.append("Assistant: " + str(m.get("content", "")))
            elif role == "tool":
                lines.append(f"Outil[{m.get('tool_call_id','')}]: " + str(m.get("content", "")))
            elif role == "system":
                lines.append("Systeme: " + str(m.get("content", "")))
        lines.append("Si un outil est necessaire, reponds uniquement par le JSON tool_calls. Sinon reponds en texte.")
        lines.append("Assistant:")
        return "\n".join(lines)

    def _prompt(self, tok, messages: list[dict], tools) -> str:
        if getattr(tok, "chat_template", None):
            try:
                return tok.apply_chat_template(
                    _template_messages(messages),
                    tools=list(tools) if tools else None,
                    add_generation_prompt=True,
                    tokenize=False,
                )
            except Exception:
                pass
        return self._plain_prompt(messages, tools)

    def __call__(self, messages: list[dict], tools=(), parallel_tool_calls: bool = False) -> dict:
        if not isinstance(messages, list) or not messages:
            raise AdapterError("messages required")
        tok, model = self._load()
        import torch

        prompt = self._prompt(tok, messages, tools)
        enc = tok(prompt, return_tensors="pt", truncation=True, max_length=self.max_input_tokens)
        with torch.no_grad():
            out = model.generate(
                **enc,
                max_new_tokens=self.max_new_tokens,
                do_sample=False,
                pad_token_id=tok.eos_token_id,
            )
        gen = out[0][enc["input_ids"].shape[1]:]
        text = tok.decode(gen, skip_special_tokens=True).strip()
        if tools:
            calls = parse_native_tool_calls(text)
            if calls is None:
                calls = parse_tool_payload(text)
            if calls is not None:
                if not calls:
                    return {"role": "assistant", "content": text}
                return {"role": "assistant", "content": None, "tool_calls": calls}
        return {"role": "assistant", "content": text}
