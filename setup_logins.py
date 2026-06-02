import asyncio
import os
import sys
from playwright.async_api import async_playwright

sys.stdout.reconfigure(encoding='utf-8')

async def main():
    state_file = os.path.abspath("ai_agent_state.json")
    print(f"Opening browser to save logins to: {state_file}")
    
    async with async_playwright() as p:
        # Launch standard Chrome
        chrome_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")
        ]
        
        exec_path = None
        for path in chrome_paths:
            if os.path.exists(path):
                exec_path = path
                break
                
        if not exec_path:
            print("Could not find Chrome on your system!")
            return
            
        print("Launching Chrome...")
        
        # Open context. Load from state_file if it exists so we don't lose previous logins.
        if os.path.exists(state_file):
            context = await p.chromium.launch_persistent_context(
                user_data_dir=os.path.abspath("temp_login_dir"), # We just use a temp dir for the session
                executable_path=exec_path,
                headless=False,
                viewport={"width": 1280, "height": 720}
            )
            # Actually, launch_persistent_context doesn't take storage_state cleanly without overwriting.
            # It's better to launch a normal browser and inject storage state.
            await context.close()
            
        browser = await p.chromium.launch(executable_path=exec_path, headless=False)
        
        context_args = {"viewport": {"width": 1280, "height": 720}}
        if os.path.exists(state_file):
            context_args["storage_state"] = state_file
            
        context = await browser.new_context(**context_args)
        page = await context.new_page()
        
        await page.goto("https://www.linkedin.com/login")
        print("\n" + "="*50)
        print("✅ BROWSER OPENED")
        print("Please log into LinkedIn, Google, Naukri, or any other portals.")
        print("Take your time. Solve any CAPTCHAs or OTPs.")
        print("="*50 + "\n")
        
        input("🔴 When you are COMPLETELY done logging in, press ENTER here in the terminal to save your session... ")
        
        print("\nSaving your session cookies securely...")
        await context.storage_state(path=state_file)
        await browser.close()
        print("✅ Session saved successfully to ai_agent_state.json! You can now run the AI Agent.")

if __name__ == "__main__":
    asyncio.run(main())
