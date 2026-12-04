"""Backend agent runtime. Model tool calls are dispatched through db_query."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

project = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[3])).resolve()
agent_root = project / "src" / "agent"
graph_package = agent_root / "gen_graph"
sys.path.insert(0, str(agent_root))
sys.path.insert(0, str(graph_package))

from db_query import TOOL_DEFINITIONS, authorize_document, dispatch_tool


def _client():
    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv(project / ".env")
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    base_url = (os.getenv("BASE_URL") or "").strip()
    uses_cloudflare = not base_url or "cloudflare.com" in base_url
    if uses_cloudflare:
        if not account_id or account_id.lower() == "your-account-id" or "<" in account_id:
            raise RuntimeError("Configure the LLM provider before using the agent.")
        if not re.search(r"/accounts/[^/]+/ai/v1/?$", base_url):
            base_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"
    api_key = os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("OPENROUTER_API_KEY") or ""
    if not api_key or not base_url:
        raise RuntimeError("Configure the LLM provider before using the agent.")
    return OpenAI(base_url=base_url, api_key=api_key)


def main() -> None:
    request = json.load(sys.stdin)
    document_id = request.get("document_id")
    authorized = authorize_document(document_id)
    if request.get("action") == "graph":
        result = dispatch_tool("load_graph", {}, document_id)
        print(json.dumps({"ok": True, "graph": result}, ensure_ascii=False))
        return

    messages = request.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("Send a message to start the agent chat.")
    history = []
    for item in messages[-20:]:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            continue
        content = item.get("content")
        if isinstance(content, str) and content.strip():
            history.append({"role": item["role"], "content": content[:6000]})
    if not history or history[-1]["role"] != "user":
        raise ValueError("The latest chat message must be from the user.")

    prompt = (
        "You are a teaching assistant for the selected course document. Explain clearly and "
        "ground answers in the uploaded document. First call load_graph when the user asks "
        "about a topic or asks for an explanation; then call search_chunks with the relevant "
        "topic to retrieve supporting passages. You may call fetch_chunks for cited chunk IDs. "
        "Cite source page numbers in your answer. If the graph or passages do not support an "
        "answer, say what is missing. Never claim you read a passage unless a tool returned it."
    )
    chat = [{"role": "system", "content": prompt + f" Selected course: {authorized['title']}."}, *history]
    client = _client()
    model = os.getenv("LLM_MODEL", "@cf/openai/gpt-oss-20b")
    tool_trace = []
    for _ in range(8):
        response = client.chat.completions.create(
            model=model,
            messages=chat,
            tools=TOOL_DEFINITIONS,
            tool_choice="auto",
            temperature=0.2,
            max_tokens=min(4096, int(os.getenv("LLM_MAX_TOKENS", "4096"))),
        )
        message = response.choices[0].message
        calls = message.tool_calls or []
        if not calls:
            print(json.dumps({"ok": True, "reply": message.content or "", "tools": tool_trace}, ensure_ascii=False))
            return
        chat.append(message.model_dump(exclude_none=True))
        for call in calls:
            try:
                arguments = json.loads(call.function.arguments or "{}")
                result = dispatch_tool(call.function.name, arguments, document_id)
                payload = {"ok": True, "data": result}
                tool_trace.append(call.function.name)
            except PermissionError:
                payload = {"ok": False, "error": "Access to that document is not allowed."}
            except Exception as exc:
                payload = {"ok": False, "error": str(exc)[:300]}
            chat.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(payload, ensure_ascii=False)})
    raise RuntimeError("The agent used too many database calls for one response. Please narrow the question and try again.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:400]}, ensure_ascii=False))
        raise SystemExit(1)
