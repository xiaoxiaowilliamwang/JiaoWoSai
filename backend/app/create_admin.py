"""Create a real administrator interactively without storing credentials in source."""
from getpass import getpass
from sqlalchemy import select
from .db import Base,engine,Session,User,Profile
from .security import password_hash

if __name__=="__main__":
    Base.metadata.create_all(engine)
    email=input("管理员邮箱: ").strip().lower()
    password=getpass("密码（至少12字符）: ")
    if "@" not in email or len(password)<12:raise SystemExit("邮箱或密码无效")
    if password!=getpass("确认密码: "):raise SystemExit("两次密码不一致")
    with Session() as db:
        if db.scalar(select(User).where(User.email==email)):raise SystemExit("账号已存在")
        u=User(email=email,password=password_hash(password),role="admin")
        db.add(u);db.flush();db.add(Profile(id=u.id,name="运营管理员",public=False,looking=False));db.commit()
    print("管理员已创建")
