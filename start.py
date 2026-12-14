import os
import sys
from pathlib import Path

# The server has no secrets.toml, because that file is never put on GitHub.
# Its text is kept in a server variable instead and written to the file each time the app starts.
secrets_text = os.environ.get("SECRETS_TOML")
if secrets_text:
    Path(".streamlit").mkdir(exist_ok=True)
    Path(".streamlit/secrets.toml").write_text(secrets_text, encoding="utf-8")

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