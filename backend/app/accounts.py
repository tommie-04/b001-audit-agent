import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import persistence as db

router = APIRouter()
# A process restart ends local demo sessions unless a stable secret was supplied.
SECRET = os.getenv("PORTAL_JWT_SECRET") or secrets.token_urlsafe(48)
if len(SECRET.encode()) < 32:
    raise ValueError("PORTAL_JWT_SECRET too short")
PROFILE = """SELECT u.id,u.username,u.name,u.role,m.id AS merchant_id,m.shop_name
 FROM users u LEFT JOIN merchants m ON m.user_id=u.id WHERE u.active AND """
TTL = 8*3600


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=1,maxmem=64*1024*1024)
    return salt+":"+key.hex()


def bootstrap():
    path = Path("local-data/portal-accounts.txt")
    path.parent.mkdir(exist_ok=True)
    accounts = [("A001","admin","平台审核员",None),("U001","merchant","明灯生活","M001"),
                ("U002","merchant2","青禾家居","M002")]
    with db.engine().begin() as conn:
        if conn.execute(text("SELECT count(*) FROM users")).scalar():
            return
        lines = []
        for uid,username,name,mid in accounts:
            password = secrets.token_urlsafe(12)
            conn.execute(text("""INSERT INTO users(id,username,name,role,password_hash)
                VALUES (:id,:username,:name,:role,:pwd)"""),dict(id=uid,username=username,name=name,
                role="merchant" if mid else "reviewer",pwd=password_hash(password)))
            if mid:
                conn.execute(text("INSERT INTO merchants(id,user_id,shop_name,market) VALUES (:mid,:uid,:name,'Q')"),
                             dict(mid=mid,uid=uid,name=name))
            lines.append(f"{name}  {username}  {password}")
        with open(path,"x",opener=lambda name,flags: os.open(name,flags,0o600)) as f:
            f.write("角色或店铺    用户名    本机演示密码\n"+"\n".join(lines)+"\n")


class Login(BaseModel):
    username: str = Field(min_length=1,max_length=64)
    password: str = Field(min_length=1,max_length=128)


@router.post("/api/auth/login")
def login(data: Login):
    with db.engine().connect() as c:
        row = c.execute(text(PROFILE.replace("SELECT u.id","SELECT u.password_hash,u.id")+
                             "u.username=:name"),dict(name=data.username)).mappings().first()
    stored = row["password_hash"] if row else "0"*32+":"
    valid = hmac.compare_digest(password_hash(data.password,stored.split(":")[0]),stored)
    if not row or not valid:
        raise HTTPException(401,"invalid_login")
    now = int(time.time())
    token = jwt.encode(dict(sub=row["id"],iat=now,exp=now+TTL,aud="lens-portal"),SECRET,algorithm="HS256")
    return dict(token=token,user={k:v for k,v in row.items() if k!="password_hash"})


def require_access(authorization: Annotated[str | None, Header()] = None):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401,"login_required")
    try:
        claims = jwt.decode(authorization[7:],SECRET,algorithms=["HS256"],audience="lens-portal",
                            options={"require":["sub","exp","iat"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401,"session_expired") from None
    with db.engine().connect() as c:
        row = c.execute(text(PROFILE+"u.id=:id"),dict(id=claims["sub"])).mappings().first()
    if not row or (row["role"]=="merchant" and not row["merchant_id"]):
        raise HTTPException(401,"account_inactive")
    return dict(row)


Access = Annotated[dict, Depends(require_access)]


@router.get("/api/auth/me")
def me(access: Access):
    return access


def require(user,role):
    if user["role"] != role:
        raise HTTPException(403,"forbidden")


def check_case(user, case_id):
    if user["role"]=="reviewer":
        return
    with db.engine().connect() as c:
        if not c.execute(text("""SELECT 1 FROM cases WHERE workspace=:w AND id=:id AND merchant_id=:m"""),
                         dict(w=db.WORKSPACE,id=case_id,m=user["merchant_id"])).scalar():
            raise HTTPException(404,"case_not_found")


if __name__=="__main__":
    bootstrap()
