import subprocess
import sys
import time
import os

def main():
    print("===================================================")
    print("Starting Career Tracker...")
    print("===================================================")
    
    # Paths
    base_dir = os.path.dirname(os.path.abspath(__file__))
    frontend_dir = os.path.join(base_dir, "frontend")
    
    # Start Backend
    print("[1/2] Starting Backend API (FastAPI) on http://localhost:8000")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.path.join(base_dir, "src") + (os.pathsep + env["PYTHONPATH"] if "PYTHONPATH" in env else "")
    backend_process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000", "--reload"],
        cwd=base_dir,
        env=env
    )
    
    # Start Frontend
    print("[2/2] Starting Frontend UI (Next.js) on http://localhost:3000")
    # use shell=True on Windows to resolve "npm" command
    is_windows = sys.platform.startswith('win')
    frontend_process = subprocess.Popen(
        ["npm", "run", "dev"],
        cwd=frontend_dir,
        shell=is_windows
    )
    
    time.sleep(3.5)
    os.system('cls' if os.name == 'nt' else 'clear')
    
    print("\n" + "="*60)
    print("🚀 Career Tracker Services Started Successfully!")
    print("="*60)
    print("🌐 Frontend UI:        http://localhost:3000")
    print("⚙️  Backend API:        http://localhost:8000")
    
    db_path = os.path.expanduser("~/.career_tracker/db/career_tracker.db")
    print(f"🗄️  Database (SQLite):  {db_path}")
    print("\n📡 API UI Explorer:    http://localhost:8000/docs")
    print("   (Click the link above to view all exposed endpoints & info)")
    print("="*60)
    print("Streaming live application logs below. Press Ctrl+C to stop.")
    print("="*60 + "\n")
    
    try:
        # Keep the script running to stream logs to this terminal
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down services...")
        backend_process.terminate()
        frontend_process.terminate()
        backend_process.wait()
        frontend_process.wait()
        print("Goodbye!")

if __name__ == "__main__":
    main()
