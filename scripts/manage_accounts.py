"""Local CLI; creates one account. No default password, no overwrite or external provider."""
import argparse,getpass,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storelens import auth
from dotenv import load_dotenv
if __name__=="__main__":
 load_dotenv(Path(__file__).resolve().parents[1]/".env")
 p=argparse.ArgumentParser();p.add_argument("--tenant",required=True);p.add_argument("--username",required=True);p.add_argument("--role",choices=sorted(auth.ROLES),required=True);a=p.parse_args()
 password=getpass.getpass("New password (12+ characters): ")
 if password!=getpass.getpass("Repeat password: "):p.error("Passwords do not match")
 auth.create_account(a.tenant,a.username,a.role,password)
 print("Account created. Set STORELENS_ENTERPRISE=1 and restart the local service.")
