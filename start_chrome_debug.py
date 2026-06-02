import os
import subprocess
import time
import socket
import sys

def is_port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0

def kill_chrome():
    print("Killing existing Chrome processes...")
    try:
        subprocess.run(['taskkill', '/F', '/IM', 'chrome.exe'], 
                       stdout=subprocess.DEVNULL, 
                       stderr=subprocess.DEVNULL)
        time.sleep(2)
    except Exception as e:
        print(f"Error killing Chrome: {e}")

def start_chrome():
    print("Starting Chrome with remote debugging on port 9222...")
    chrome_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")
    ]
    
    valid_path = None
    for p in chrome_paths:
        if os.path.exists(p):
            valid_path = p
            break
            
    if not valid_path:
        print("Could not find Chrome installation!")
        return False
        
    try:
        DETACHED_PROCESS = 0x00000008
        subprocess.Popen([valid_path, '--remote-debugging-port=9222'],
                         creationflags=DETACHED_PROCESS,
                         stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        print(f"Chrome launched from {valid_path}.")
        return True
    except Exception as e:
        print(f"Failed to launch Chrome: {e}")
        return False

def main():
    if is_port_open(9222):
        print("Port 9222 is already open! Chrome is already running in debug mode.")
        return
        
    kill_chrome()
    if start_chrome():
        print("Waiting for port 9222 to open...")
        for _ in range(10):
            time.sleep(1)
            if is_port_open(9222):
                print("\n✅ SUCCESS! Chrome is now listening on port 9222.")
                print("You can now run test_agent.py")
                return
        print("\n❌ FAILED! Chrome launched but port 9222 did not open.")

if __name__ == "__main__":
    main()
