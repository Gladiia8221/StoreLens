"""Launch the local single-user prototype. Secrets remain in environment or .env."""
import os
from pathlib import Path
import uvicorn
from dotenv import load_dotenv
if __name__=="__main__":
    home=Path(__file__).resolve().parent
    os.chdir(home)
    load_dotenv(home/".env",override=False)
    uvicorn.run("storelens.app:app",host="127.0.0.1",port=int(os.getenv("STORELENS_PORT","8788")))
