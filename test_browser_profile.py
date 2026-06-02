import asyncio
import os
from browser_use import Browser
from browser_use.browser.profile import BrowserProfile
import sys

# Ensure emojis don't crash Windows terminals
sys.stdout.reconfigure(encoding='utf-8')

async def main():
    state_file = os.path.abspath("test_state.json")
    print(f"Testing StorageState at: {state_file}")
    
    browser_profile = BrowserProfile(storage_state=state_file)
    b = Browser(browser_profile=browser_profile)
    
    print("Browser created! Launching context...")
    context = await b.new_context() if hasattr(b, 'new_context') else None
    
    # Just sleep enough for a manual login test
    print("Please log into something quickly. Sleeping for 15 seconds...")
    await asyncio.sleep(15)
    await b.close()
    
    if os.path.exists(state_file):
        print("✅ state.json WAS created successfully!")
    else:
        print("❌ state.json was NOT created!")

if __name__ == "__main__":
    asyncio.run(main())
