"""Run the cloudflare.setup_ai_search skill on client-d.example.com — apply mode.
Completes Step 2 of the AI search project pattern (the bot_management toggles)
on top of the already-existing allowlist rule.
"""
import asyncio, sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

from skills.cloudflare.setup_ai_search import SetupAiSearchSkill

async def main():
    skill = SetupAiSearchSkill()
    # Dry run first so we see what would happen
    print("=" * 60)
    print("DRY RUN — what would change?")
    print("=" * 60)
    dr = await skill.run(target="client-d.example.com", mode="dry_run", changelog=False)
    print(f"Status: {dr.status.value}")
    print(f"Message: {dr.message}")
    print(f"Data: {json.dumps(dr.data, indent=2, default=str)}")

asyncio.run(main())
