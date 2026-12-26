"""Provider selection for the tutoring model."""

import os
from pathlib import Path


def tutor_client():
    from dotenv import load_dotenv
    from openai import OpenAI

    project = Path(os.environ.get("BACHELOR_PROJECT_DIR", Path(__file__).resolve().parents[3]))
    load_dotenv(project / ".env")
    source = (os.getenv("SOURCE") or "cloudflare").strip().lower()
    if source == "gapgpt":
        base_url = (os.getenv("AGENT_BASE_URL") or "https://api.gapgpt.app/v1").strip()
        api_key = os.getenv("AGENT_API_KEY") or os.getenv("AGENT_API_TOKEN") or ""
        model = os.getenv("AGENT_MODEL") or ""
        if not api_key:
            raise RuntimeError("Set AGENT_API_KEY in .env to use GapGPT.")
        if not model:
            raise RuntimeError("Set AGENT_MODEL in .env to use GapGPT.")
    elif source == "cloudflare":
        account_id = (os.getenv("AGENT_CLOUDFLARE_ACCOUNT_ID") or os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip()
        if not account_id or account_id.lower() == "your-account-id" or "<" in account_id:
            raise RuntimeError("Set CLOUDFLARE_ACCOUNT_ID in .env to use Cloudflare.")
        base_url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1"
        api_key = os.getenv("CLOUDFLARE_AUTH_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN") or ""
        model = os.getenv("AGENT_CLOUDFLARE_MODEL") or os.getenv("LLM_MODEL") or "@cf/openai/gpt-oss-20b"
        if not api_key:
            raise RuntimeError("Set CLOUDFLARE_AUTH_TOKEN in .env to use Cloudflare.")
    else:
        raise RuntimeError("SOURCE must be either 'gapgpt' or 'cloudflare'.")

    return OpenAI(base_url=base_url, api_key=api_key), model
