import os, hashlib, hmac, secrets, base64, json, time
from fastapi import HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from .db import Session, User

SECRET=os.getenv("APP_SECRET") or secrets.token_hex(32)
if SECRET=="replace-with-a-long-random-secret": SECRET=secrets.token_hex(32)
def password_hash(password):
    salt=secrets.token_hex(16)
    return salt+":"+hashlib.scrypt(password.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()
def verify(password,saved):
    salt, digest=saved.split(":")
    return hmac.compare_digest(digest,hashlib.scrypt(password.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex())
def token(uid):
    payload=base64.urlsafe_b64encode(json.dumps({"sub":uid,"exp":int(time.time())+86400*7}).encode()).decode()
    return payload+"."+hmac.new(SECRET.encode(),payload.encode(),"sha256").hexdigest()
def get_db():
    with Session() as db:
        yield db
def current_user(auth: HTTPAuthorizationCredentials | None=Depends(HTTPBearer(auto_error=False)),db=Depends(get_db)):
    try:
        if not auth: raise ValueError()
        payload,sig=auth.credentials.split(".")
        if not hmac.compare_digest(sig,hmac.new(SECRET.encode(),payload.encode(),"sha256").hexdigest()): raise ValueError()
        data=json.loads(base64.urlsafe_b64decode(payload))
        if data["exp"]<time.time(): raise ValueError()
        user=db.get(User,data["sub"])
        if not user: raise ValueError()
        return user
    except Exception: raise HTTPException(401,"请先登录")
def admin(user=Depends(current_user)):
    if user.role!="admin": raise HTTPException(403,"需要管理员权限")
    return user
