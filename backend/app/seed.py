from datetime import date,timedelta
from sqlalchemy import select
from .db import Base, engine, Session, User, Profile, Competition, Team, Member, Source, Notification, Calendar
from .security import password_hash

def seed():
    Base.metadata.create_all(engine)
    with Session() as db:
        if db.scalar(select(User).where(User.email=="demo@jiaowosai.local")):
            seed_official(db);db.commit();return
        users=[]
        entries=[
            ("demo@jiaowosai.local","林小满","计算机科学与技术","大二",["Python","产品设计","机器学习"],["人工智能","Hackathon","创新创业"],["算法开发","产品策划"],12,"冲击获奖"),
            ("admin@jiaowosai.local","运营管理员","学生创新中心","",[],[],[],8,"积累经验"),
            ("chen@jiaowosai.local","陈一航","电子信息","大三",["Python","PyTorch","机器学习"],["人工智能","机器人"],["算法开发"],15,"冲击获奖"),
            ("zhou@jiaowosai.local","周雨晴","设计学","大二",["Figma","UI/UX","产品设计"],["Hackathon","人工智能"],["UI/UX 设计"],10,"冲击获奖"),
            ("li@jiaowosai.local","李泽宇","软件工程","大三",["React","TypeScript","前端开发"],["Hackathon","人工智能"],["前端开发"],12,"冲击获奖"),
            ("xu@jiaowosai.local","许知夏","数学与应用数学","大二",["Python","数据分析","数学建模"],["数学建模","商业分析"],["数据分析"],8,"积累经验"),
            ("wang@jiaowosai.local","王嘉树","机械工程","大三",["ROS","C++","机械设计"],["机器人","机械工程"],["嵌入式开发"],16,"冲击获奖"),
        ]
        for email,name,major,grade,skills,interests,roles,hours,goal in entries:
            u=User(email=email,password=password_hash("Demo123456!"),role="admin" if email.startswith("admin") else "student")
            db.add(u);db.flush();db.add(Profile(id=u.id,name=name,major=major,grade=grade,skills=skills,interests=interests,roles=roles,hours=hours,goal=goal,public=u.role!="admin",bio="热爱跨学科协作，寻找志同道合的竞赛伙伴。"));users.append(u)
        data=[
            ("AI 创新挑战赛 · Campus Hackathon","Hackathon","AI 应用与产品创新，48小时完成从想法到可演示原型。",["人工智能","Python","React","产品设计"],5,2,5),
            ("RoboMaster 校园机器人挑战","机器人","通过机器人设计与团队工程实践完成挑战任务。",["机器人","C++","ROS"],11,3,8),
            ("全国大学生数学建模竞赛","数学建模","运用数学模型和计算方法解决开放式实际问题。",["Python","数学建模","数据分析"],19,3,3),
            ("AI for Health 医疗创新挑战","医疗健康","围绕医疗场景的交叉学科创新，设计实用解决方案。",["人工智能","Python","医疗健康"],8,2,5),
            ("ICPC / CCPC 程序设计训练赛","ACM / ICPC / CCPC","算法与数据结构训练，提升程序设计协作效率。",["C++","算法"],15,1,3),
            ("中国国际大学生创新大赛","创新创业","从问题发现、技术方案到商业价值，构建跨学科项目。",["创新创业","产品设计","商业分析"],27,2,8),
            ("华为 ICT 大赛","电子设计","面向ICT技术方向的实践学习与竞赛。",["网络技术","Python"],32,1,3),
            ("全国大学生电子设计竞赛","电子设计","软硬件结合，完成电子系统设计与实现。",["电子设计","嵌入式"],40,2,3),
            ("美国大学生数学建模竞赛 MCM/ICM","数学建模","跨学科团队建模与论文写作。",["数学建模","数据分析"],48,1,3),
            ("VEX 机器人挑战","机器人","设计、编程与机器人团队协作。",["机器人","C++"],34,2,6),
            ("RoboCup 机器人世界杯挑战","机器人","机器人研究与实践方向探索。",["机器人","ROS"],60,2,8),
            ("挑战杯 校园创新创业项目","创新创业","发掘校园创新项目，验证创意与社会价值。",["创新创业","产品设计"],45,2,8),
        ]
        cs=[]
        for title,category,desc,tags,days,lo,hi in data:
            c=Competition(title=title,category=category,organizer="演示主办方（非官方）",description=desc,level="演示",start=(date.today()-timedelta(days=3)).isoformat(),deadline=(date.today()+timedelta(days=days)).isoformat(),event_date=(date.today()+timedelta(days=days+10)).isoformat(),min_size=lo,max_size=hi,tags=tags,is_demo=True,details={"notice":"仅用于平台体验。日期、组织方和参赛规则均为演示数据，不代表实际赛事。"});db.add(c);db.flush();cs.append(c)
        url="https://www.si.sjtu.edu.cn/content/news-detail?menuIds=3,26,28&params=ba608706abad4c0fa4bf8bdf712a79c1"
        seed_official(db)
        for idx, i, name, desc, skills, roles in [
            (0,2,"Neural Sparks","用 AI 做一个真正解决校园问题的产品，已有算法基础，期待产品和前端伙伴。",["React","UI/UX","Python"],["前端开发","UI/UX 设计"]),
            (0,3,"灵感引擎","关注 AI + 教育，希望一起做出有温度的体验。",["React","Python"],["前端开发","算法开发"]),
            (1,6,"Mecha Lab","机器人软硬件协同，期待一起打磨控制系统。",["ROS","C++","机械设计"],["嵌入式开发"]),
            (2,5,"数模研习社","准备建模和论文，希望队友有持续投入。",["Python","数学建模"],["建模","论文写作"]),
        ]:
            t=Team(competition_id=cs[idx].id,leader_id=users[i].id,name=name,description=desc,skills=skills,roles=roles,capacity=cs[idx].max_size,deadline=cs[idx].deadline,hours=10,goal="冲击获奖");db.add(t);db.flush();db.add(Member(team_id=t.id,user_id=users[i].id,role="队长"))
        db.add(Calendar(user_id=users[0].id,competition_id=cs[0].id))
        db.add(Notification(user_id=users[0].id,title="欢迎来到交我赛！",body="完善竞赛名片，发现适合你的下一场挑战。",link="/profile"))
        db.add(Source(name="上海交通大学学生创新中心 · 创客大赛历史通知",url=url,enabled=False))
        db.add(Source(name="上海交通大学学生创新中心 · 通知列表",url="https://www.si.sjtu.edu.cn/content/news-list?menuIds=2,8,18&params=5&singlePage=1",enabled=False))
        db.commit()

def seed_official(db):
    records=[
        dict(title="2026中美青年创客大赛上海交通大学校内赛",category="创新创业",organizer="上海交通大学学生创新中心",description="围绕共创未来主题开发原创产品原型，通过校内赛选拔优秀团队。",level="交大 A 类（通知注明）",start="2026-05-12",deadline="2026-05-29",min_size=1,max_size=5,tags=["人工智能","创新创业","产品设计"],source_url="https://www.si.sjtu.edu.cn/content/news-detail?menuIds=3,26,28&params=ba608706abad4c0fa4bf8bdf712a79c1",details={"cross_school":True,"eligibility":"个人或团队；18–40岁，具体国籍或居留资格请查看通知。","evidence":{"deadline":"报名安排：5月12日至5月29日","max_size":"团队人数至多5人"},"notice":"2026年5月12日发布的官方历史通知，报名已结束。"}),
        dict(title="第六届上海交通大学数学建模校内赛",category="数学建模",organizer="上海交通大学学生创新中心、数学科学学院",description="通过实战建模和论文写作训练参赛团队，校内赛与华东杯同期举行。",level="校内赛",deadline="2026-04-30",event_date="2026-04-30",max_size=3,tags=["数学建模","数据分析","Python"],source_url="https://www.si.sjtu.edu.cn/content/news-detail?menuIds=3,26,28&params=f6892470024a47358d34da787ad6a086",details={"eligibility":"本科生、研究生，专业不限。","registration_url":"https://mcm.math.sjtu.edu.cn/","notice":"2026年4月16日发布的历史通知，报名截至4月30日18:00。","evidence":{"deadline":"报名截止：4月30日18:00","max_size":"队伍人数上限为3人"}}),
        dict(title="2026长三角VEX机器人精英赛",category="机器人",organizer="长三角VEX机器人大赛组委会",description="机器人竞赛与选拔活动；官方通知含图片附件。",level="待确认",tags=["机器人","机械工程"],source_url="https://www.si.sjtu.edu.cn/content/news-detail?menuIds=3,26,28&params=a16d6fa336be4bb9bee99374024b78ba",details={"notice":"2026年6月11日官方通知。正文以图片发布，日期和参赛条件未从文本确认。"})
    ]
    for x in records:
        x["details"]["official_verified"]=True
        c=db.scalar(select(Competition).where(Competition.title==x["title"],Competition.is_demo==False))
        if c:
            c.details={**c.details,"official_verified":True}
        else:db.add(Competition(**x,verified_at="2026-11-28",is_demo=False))

if __name__=="__main__":seed()
