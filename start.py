import os
import sys
from pathlib import Path
import tomllib

# The server has no secrets.toml, because that file is never put on GitHub.
# Its text is kept in a server variable instead and written to the file each time the app starts.
secrets_text = os.environ.get("SECRETS_TOML")
if secrets_text:
    try:
        sections = list(tomllib.loads(secrets_text))  # try reading it the same way Streamlit will
        print(f"SECRETS_TOML found: {len(secrets_text.splitlines())} lines, sections: {sections}", flush=True)
    except tomllib.TOMLDecodeError as problem:
        print(f"SECRETS_TOML can't be read: {problem}", flush=True)  # says which line and column is wrong
    Path(".streamlit").mkdir(exist_ok=True)
    Path(".streamlit/secrets.toml").write_text(secrets_text, encoding="utf-8")
else:
    print("SECRETS_TOML is not set", flush=True)

port = os.environ.get("PORT", "8501")  # the host says which port to listen on
command = [
    sys.executable, "-m", "streamlit", "run", "app.py",
    "--server.port", port,
    "--server.address", "0.0.0.0",      # accept visitors from outside, not only this machine
    "--server.headless", "true",        # don't try to open a browser on the server
    "--browser.gatherUsageStats", "false",
    "--client.toolbarMode", "minimal",  # hides the Deploy button and developer menu from visitors
]
os.execvp(command[0], command)  # replaces this script with Streamlit, so the host watches the real app