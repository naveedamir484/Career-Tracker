import sys
import os

# Ensure emojis don't crash Windows terminals
sys.stdout.reconfigure(encoding='utf-8')

# Add src to python path so it can find career_tracker module
sys.path.insert(0, os.path.abspath('src'))

from career_tracker.db.repositories.user_profile_repo import UserProfileRepository
from career_tracker.agents.browser_agent import run_apply_agent_sync

def test_run():
    if len(sys.argv) < 2:
        print("Usage: python test_agent.py <apply_url>")
        print("Example: python test_agent.py \"https://www.linkedin.com/jobs/view/12345\"")
        sys.exit(1)
        
    url = sys.argv[1]
    print(f"Loading user profile from database...")
    
    try:
        profile = UserProfileRepository().get_default()
        if not profile:
            print("Warning: No user profile found in database. Using empty profile.")
            profile = {}
        else:
            print(f"Found profile for: {profile.get('name', 'Unknown')}")
    except Exception as e:
        print(f"Error loading profile: {e}")
        profile = {}
    
    print(f"\nStarting browser agent for URL:\n{url}")
    print("--------------------------------------------------")
    
    def log_fn(msg):
        print(f"[AGENT] {msg}")
        
    # Make sure Chrome is running with --remote-debugging-port=9222!
    result = run_apply_agent_sync(url, profile, headless=False, log_fn=log_fn)
    
    print("\n--------------------------------------------------")
    print("AGENT EXECUTION COMPLETE")
    print(f"Success: {result.get('success')}")
    if result.get('success'):
        print(f"Steps taken: {result.get('steps_taken', 0)}")
        print(f"Final Result: {result.get('final_result')}")
    else:
        print(f"Error: {result.get('error')}")

if __name__ == "__main__":
    test_run()
